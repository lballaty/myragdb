#!/usr/bin/env python3
"""Measure isolated native/legacy search switches and validate API/browser results."""

from __future__ import annotations

import argparse
import asyncio
import json
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT / "src"))

LIVE_STORES = (
    (REPO_ROOT / "data" / "meilisearch").resolve(),
    (REPO_ROOT / "data" / "indexes" / "vectors").resolve(),
)


def paths_overlap(first: str | Path, second: str | Path) -> bool:
    """Return true when either resolved path is the same as or nested in the other."""
    a, b = Path(first).resolve(), Path(second).resolve()
    return a == b or a in b.parents or b in a.parents


def validate_throwaway_paths(paths: list[str | Path]) -> None:
    """Reject any harness storage path that overlaps a live Meilisearch or Chroma store."""
    for path in paths:
        resolved = Path(path).resolve()
        for live_store in LIVE_STORES:
            if paths_overlap(resolved, live_store):
                raise ValueError(f"Throwaway storage path overlaps protected live store: {resolved}")


def write_throwaway_api_repositories_config(source: str | Path, destination: str | Path) -> list[str]:
    """Copy repository settings for the disposable API, excluding enabled paths missing locally."""
    import yaml

    source_path = Path(source)
    destination_path = Path(destination)
    config = yaml.safe_load(source_path.read_text(encoding="utf-8"))
    if not isinstance(config, dict) or not isinstance(config.get("repositories"), list):
        raise ValueError(f"Invalid repositories configuration: {source_path}")

    kept = []
    skipped = []
    for repository in config["repositories"]:
        if not isinstance(repository, dict):
            raise ValueError(f"Invalid repository entry in {source_path}")
        path = Path(str(repository.get("path", ""))).expanduser()
        if repository.get("enabled", True) and (not path.is_dir()):
            skipped.append(str(repository.get("name", path)))
            continue
        kept.append(repository)

    config["repositories"] = kept
    destination_path.parent.mkdir(parents=True, exist_ok=True)
    destination_path.write_text(yaml.safe_dump(config, sort_keys=False), encoding="utf-8")
    return skipped


def score_results(baseline_rows: list[dict[str, Any]], candidate_rows: list[dict[str, Any]]) -> dict[str, Any]:
    """Calculate top-five overlap and reciprocal rank of baseline top-three hits."""
    candidates = {str(row["id"]): row for row in candidate_rows}
    details = []
    for baseline in baseline_rows:
        candidate = candidates.get(str(baseline["id"]), {})
        base_paths = [str(hit["file_path"]) for hit in baseline.get("hits", []) if hit.get("file_path")][:5]
        candidate_paths = [str(path) for path in candidate.get("candidate_top5", [])][:5]
        base_set = set(base_paths)
        overlap = len(base_set & set(candidate_paths)) / len(base_set) if base_set else 1.0
        mrr = 0.0
        for rank, path in enumerate(candidate_paths, start=1):
            if path in set(base_paths[:3]):
                mrr = 1.0 / rank
                break
        details.append({
            "id": baseline["id"],
            "baseline_top5": base_paths,
            "candidate_top5": candidate_paths,
            "overlap": round(overlap, 4),
            "mrr": round(mrr, 4),
        })
    count = len(details)
    return {
        "query_count": count,
        "avg_overlap": round(sum(row["overlap"] for row in details) / max(count, 1), 4),
        "avg_mrr": round(sum(row["mrr"] for row in details) / max(count, 1), 4),
        "missing_results": [row["id"] for row in details if not row["candidate_top5"]],
        "queries": details,
    }


def _search(api_url: str, query: str, limit: int = 5) -> list[dict[str, Any]]:
    import httpx

    url = f"{api_url.rstrip('/')}/search/hybrid"
    response = httpx.post(
        url,
        json={"query": query, "limit": limit},
        timeout=20.0,
    )
    if response.is_error:
        raise RuntimeError(f"Search API returned HTTP {response.status_code} for {url}: {response.text}")
    response.raise_for_status()
    return response.json().get("results", [])


def api_gate(api_url: str, baseline_path: Path, output_path: Path, min_overlap: float, min_mrr: float) -> dict[str, Any]:
    baseline = json.loads(baseline_path.read_text(encoding="utf-8"))
    candidate_rows = []
    for row in baseline["results"]:
        hits = _search(api_url, row["query"], limit=5)
        candidate_rows.append({"id": row["id"], "candidate_top5": [hit["file_path"] for hit in hits if hit.get("file_path")]})
    metrics = score_results(baseline["results"], candidate_rows)
    report = {
        "mode": "staging_api_hybrid",
        "corpus_size": baseline.get("corpus_size"),
        "min_overlap": min_overlap,
        "min_mrr": min_mrr,
        **metrics,
    }
    report["passed"] = (
        report["query_count"] == 15
        and report["corpus_size"] == 23863
        and report["avg_overlap"] >= min_overlap
        and report["avg_mrr"] >= min_mrr
        and not report["missing_results"]
    )
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    return report


def wait_for_correct_result(api_url: str, query: str, expected_path: str, timeout: float, started_at: float | None = None) -> float:
    import httpx

    started = started_at if started_at is not None else time.monotonic()
    deadline = started + timeout
    expected = Path(expected_path).resolve()
    last_error = "no results"
    while time.monotonic() < deadline:
        try:
            results = _search(api_url, query, limit=5)
            returned_paths = [str(hit.get("file_path", "")) for hit in results]
            if any(path and Path(path).resolve() == expected for path in returned_paths):
                return time.monotonic() - started
            last_error = (
                f"expected marker path {expected_path!r} missing from {len(results)} result(s); "
                f"returned paths={returned_paths!r}"
            )
        except (httpx.HTTPError, RuntimeError, ValueError) as exc:
            last_error = str(exc)
        time.sleep(0.25)
    raise TimeoutError(f"No correct search result at {api_url} within {timeout:.1f}s: {last_error}")


def create_marker(path: Path, marker: str) -> None:
    """Index a unique file using the production indexer's rollback-safe dual-write path."""
    from myragdb.indexers.file_scanner import ScannedFile
    from myragdb.indexers.meilisearch_indexer import MeilisearchIndexer

    path.parent.mkdir(parents=True, exist_ok=True)
    content = f"Native hybrid rehearsal marker {marker}. This file verifies rollback search parity.\n"
    path.write_text(content, encoding="utf-8")
    scanned = ScannedFile(
        file_path=str(path),
        content=content,
        file_type=".md",
        size_bytes=path.stat().st_size,
        relative_path=path.name,
        repository_name="MyRAGDBRehearsal",
    )
    indexer = MeilisearchIndexer(index_name="files")
    indexer.index_file(scanned)
    if not indexer.last_write_task_uids:
        raise RuntimeError("Dual-write indexer did not return task IDs for the rehearsal marker")
    for task_uid in indexer.last_write_task_uids:
        task = indexer.client.wait_for_task(task_uid, timeout_in_ms=180_000)
        status = getattr(task, "status", None)
        if status is None and isinstance(task, dict):
            status = task.get("status")
        if status != "succeeded":
            raise RuntimeError(f"Rehearsal marker indexing task {task_uid} ended with status {status!r}")


def browser_smoke(api_url: str, marker_query: str, expected_path: str) -> dict[str, Any]:
    """Exercise the actual Web UI at desktop and mobile widths against the staging API."""
    try:
        from playwright.async_api import async_playwright
    except ImportError as exc:
        raise RuntimeError("System Python Playwright is required for the device-browser verification") from exc

    search_url = f"{api_url.rstrip('/')}/search/hybrid"
    search_request = urllib.request.Request(
        search_url,
        data=json.dumps({"query": marker_query, "limit": 5}).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(search_request, timeout=20) as response:
            marker_hits = json.loads(response.read().decode("utf-8")).get("results", [])
    except urllib.error.HTTPError as exc:
        raise RuntimeError(f"Search API returned HTTP {exc.code} for {search_url}: {exc.read().decode('utf-8', errors='replace')}") from exc
    expected = Path(expected_path).resolve()
    if not any(hit.get("file_path") and Path(hit["file_path"]).resolve() == expected for hit in marker_hits):
        raise AssertionError(f"Staging API search did not return marker before browser rendering: {expected_path}")
    search_fixture = json.dumps({"results": marker_hits, "repositories_searched": []})
    from myragdb.version import __version__

    async def run() -> dict[str, Any]:
        results: list[dict[str, Any]] = []
        async with async_playwright() as playwright:
            browser = await playwright.chromium.launch(headless=True)
            for label, viewport in (("desktop", {"width": 1440, "height": 900}), ("mobile", {"width": 390, "height": 844})):
                context = await browser.new_context(viewport=viewport)
                page = await context.new_page()
                console_errors: list[str] = []
                failed_requests: list[str] = []
                bad_responses: list[str] = []
                external_requests: list[str] = []
                route_errors: list[str] = []
                page.on("console", lambda message: console_errors.append(message.text) if message.type == "error" else None)
                page.on("pageerror", lambda error: console_errors.append(str(error)))
                page.on("requestfailed", lambda request: failed_requests.append(request.url))
                page.on("response", lambda response: bad_responses.append(f"{response.status} {response.url}") if response.status >= 400 else None)

                async def route_request(route):
                    source = "http://localhost:3003"
                    target = api_url.rstrip("/")
                    url = route.request.url
                    try:
                        if url.startswith(source):
                            path = url.split("?", 1)[0]
                            if path.endswith("/stats"):
                                await route.fulfill(
                                    status=200,
                                    content_type="application/json",
                                    body=json.dumps({
                                        "keyword_documents": 23863,
                                        "vector_chunks": 0,
                                        "is_indexing": False,
                                        "last_index_time": None,
                                        "current_repository": None,
                                        "repositories_total": 0,
                                        "repositories_completed": 0,
                                        "index_types": [],
                                        "current_phase": None,
                                        "files_processed": 0,
                                        "files_total": 0,
                                        "mode": None,
                                    }),
                                )
                            elif path.endswith("/search/hybrid"):
                                await route.fulfill(status=200, content_type="application/json", body=search_fixture)
                            elif path.endswith("/llm/models"):
                                await route.fulfill(status=200, content_type="application/json", body="[]")
                            elif path.endswith("/llm/providers"):
                                await route.fulfill(status=200, content_type="application/json", body=json.dumps({"providers": []}))
                            elif path.endswith("/llm/session"):
                                await route.fulfill(status=200, content_type="application/json", body=json.dumps({"status": "not_configured"}))
                            elif path.endswith("/llm/authenticated"):
                                await route.fulfill(status=200, content_type="application/json", body=json.dumps({"authenticated_providers": []}))
                            elif path.endswith("/llm/health"):
                                await route.fulfill(status=200, content_type="application/json", body=json.dumps({
                                    "status": "healthy", "current_provider": None,
                                    "authenticated_providers": [], "message": "No cloud providers configured",
                                }))
                            elif path.endswith("/health"):
                                await route.fulfill(status=200, content_type="application/json", body=json.dumps({"status": "healthy"}))
                            elif path.endswith("/api/v1/llm-config/provider"):
                                await route.fulfill(status=200, content_type="application/json", body=json.dumps({"provider_name": None}))
                            elif path.endswith("/api/v1/activities"):
                                await route.fulfill(status=200, content_type="application/json", body=json.dumps({"activities": []}))
                            elif path.endswith("/api/v1/observability/metrics"):
                                await route.fulfill(status=200, content_type="application/json", body=json.dumps({
                                    "total_searches": 0, "avg_response_time_ms": 0, "total_errors": 0,
                                    "critical_errors": 0, "error_count": 0, "database_size_bytes": 0,
                                    "total_records": 0, "min_response_time_ms": 0, "max_response_time_ms": 0,
                                    "cpu_usage": 0, "memory_usage": 0, "disk_usage": 0,
                                    "search_performance_timeline": [], "search_by_type": {},
                                }))
                            elif path.endswith("/version"):
                                await route.fulfill(status=200, content_type="application/json", body=json.dumps({"version": __version__}))
                            elif path.endswith("/repositories") or path.endswith("/api/v1/directories"):
                                await route.fulfill(status=200, content_type="application/json", body="[]")
                            else:
                                fetched = await route.fetch(url=url.replace(source, target, 1), timeout=30000)
                                await route.fulfill(response=fetched)
                        elif url.startswith(target + "/") or url == target:
                            await route.continue_()
                        else:
                            external_requests.append(url)
                            await route.abort()
                    except Exception as exc:
                        request_path = url.split("?", 1)[0]
                        route_errors.append(f"{route.request.method} {request_path}: {type(exc).__name__}: {str(exc)[:300]}")
                        try:
                            await route.abort()
                        except Exception as abort_exc:
                            route_errors.append(f"route abort failed: {type(abort_exc).__name__}")

                await page.route("**/*", route_request)
                # Keep the page origin at the UI's configured host; routing prevents any request from reaching 3003.
                await page.goto("http://localhost:3003/", wait_until="domcontentloaded", timeout=30000)
                await page.locator("#search-input").fill(marker_query)
                await page.locator("#search-button").click()
                try:
                    await page.locator("#search-results").get_by_text(Path(expected_path).name, exact=False).wait_for(timeout=30000)
                except Exception as exc:
                    try:
                        results_text = await page.locator("#search-results").inner_text(timeout=2000)
                    except Exception as read_exc:
                        results_text = f"<could not read results: {type(read_exc).__name__}>"
                    raise AssertionError(
                        f"{label} browser did not render marker {Path(expected_path).name}: "
                        f"{type(exc).__name__}; results={results_text[:1000]!r}; "
                        f"failed_requests={failed_requests[:10]!r}; bad_responses={bad_responses[:10]!r}; "
                        f"route_errors={route_errors[:10]!r}; console_errors={console_errors[:10]!r}"
                    ) from None
                await page.wait_for_timeout(300)
                body = await page.locator("#search-results").inner_text()
                if Path(expected_path).name not in body:
                    raise AssertionError(f"{label} browser search did not show marker file {Path(expected_path).name}")
                if console_errors or failed_requests or bad_responses or external_requests or route_errors:
                    raise AssertionError(
                        f"{label} browser had console/network errors: console={console_errors}, "
                        f"failed_requests={failed_requests}, bad_responses={bad_responses}, "
                        f"external_requests={external_requests}, route_errors={route_errors}"
                    )
                results.append({"viewport": label, "passed": True, "marker_visible": True, "console_errors": 0, "failed_requests": 0, "bad_responses": 0, "stats_polling_fixture": True, "search_response_fixture": True})
                await context.close()
            await browser.close()
        return {"passed": True, "runs": results}

    return asyncio.run(run())


def self_test() -> None:
    assert paths_overlap("/tmp/store", "/tmp/store/file")
    assert not paths_overlap("/tmp/store", "/tmp/other")
    try:
        validate_throwaway_paths([LIVE_STORES[0] / "subdir"])
    except ValueError:
        pass
    else:
        raise AssertionError("Live store overlap was not rejected")
    metrics = score_results(
        [{"id": "q1", "hits": [{"file_path": "a"}, {"file_path": "b"}]}],
        [{"id": "q1", "candidate_top5": ["b", "a"]}],
    )
    assert metrics["query_count"] == 1 and metrics["avg_overlap"] == 1.0 and metrics["avg_mrr"] == 1.0
    assert metrics["missing_results"] == []


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("self-test")
    gate = sub.add_parser("api-gate")
    gate.add_argument("--api-url", required=True)
    gate.add_argument("--baseline", type=Path, required=True)
    gate.add_argument("--output", type=Path, required=True)
    gate.add_argument("--min-overlap", type=float, required=True)
    gate.add_argument("--min-mrr", type=float, required=True)
    probe = sub.add_parser("probe")
    probe.add_argument("--api-url", required=True)
    probe.add_argument("--query", required=True)
    probe.add_argument("--expected-path", required=True)
    probe.add_argument("--timeout", type=float, default=180)
    probe.add_argument("--started-at", type=float)
    sub.add_parser("now")
    marker = sub.add_parser("write-marker")
    marker.add_argument("--path", type=Path, required=True)
    marker.add_argument("--marker", required=True)
    api_config = sub.add_parser("write-api-config")
    api_config.add_argument("--source", type=Path, required=True)
    api_config.add_argument("--destination", type=Path, required=True)
    browser = sub.add_parser("browser-smoke")
    browser.add_argument("--api-url", required=True)
    browser.add_argument("--query", required=True)
    browser.add_argument("--expected-path", required=True)
    args = parser.parse_args()

    if args.command == "self-test":
        self_test()
        print("measurement helper self-test passed")
    elif args.command == "api-gate":
        report = api_gate(args.api_url, args.baseline, args.output, args.min_overlap, args.min_mrr)
        print(json.dumps({key: report[key] for key in ("passed", "corpus_size", "query_count", "avg_overlap", "avg_mrr", "missing_results")}))
        return 0 if report["passed"] else 1
    elif args.command == "probe":
        print(json.dumps({"seconds": round(wait_for_correct_result(args.api_url, args.query, args.expected_path, args.timeout, args.started_at), 3), "correct": True}))
    elif args.command == "write-marker":
        validate_throwaway_paths([args.path])
        create_marker(args.path, args.marker)
        print(json.dumps({"path": str(args.path), "marker": args.marker, "indexed": True}))
    elif args.command == "write-api-config":
        skipped = write_throwaway_api_repositories_config(args.source, args.destination)
        print(json.dumps({"written": str(args.destination), "skipped_missing_enabled_repositories": skipped}))
    elif args.command == "browser-smoke":
        print(json.dumps(browser_smoke(args.api_url, args.query, args.expected_path)))
    elif args.command == "now":
        print(time.monotonic())
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

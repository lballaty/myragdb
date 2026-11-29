"""Hermetic tests for the disposable native-hybrid acceptance helper."""

import json
import httpx
import pytest

from scripts import measure_search_backend_switch as measurement


def test_storage_guard_rejects_paths_overlapping_live_stores(tmp_path):
    with pytest.raises(ValueError, match="protected live store"):
        measurement.validate_throwaway_paths([measurement.LIVE_STORES[1] / "nested"])

    measurement.validate_throwaway_paths([tmp_path / "throwaway"])


def test_throwaway_api_config_skips_only_enabled_missing_repositories(tmp_path):
    source = tmp_path / "source.yaml"
    destination = tmp_path / "temporary" / "repositories.yaml"
    existing = tmp_path / "existing"
    existing.mkdir()
    source.write_text(
        "repositories:\n"
        f"- name: Present\n  path: {existing}\n  enabled: true\n"
        "- name: MissingEnabled\n  path: /no/such/repository\n  enabled: true\n"
        "- name: MissingDisabled\n  path: /also/missing\n  enabled: false\n",
        encoding="utf-8",
    )

    skipped = measurement.write_throwaway_api_repositories_config(source, destination)
    written = __import__("yaml").safe_load(destination.read_text(encoding="utf-8"))

    assert skipped == ["MissingEnabled"]
    assert [repo["name"] for repo in written["repositories"]] == ["Present", "MissingDisabled"]


def test_score_results_calculates_top_five_overlap_and_mrr():
    metrics = measurement.score_results(
        [{"id": "q1", "hits": [{"file_path": "a"}, {"file_path": "b"}, {"file_path": "c"}]}],
        [{"id": "q1", "candidate_top5": ["x", "b", "a"]}],
    )

    assert metrics["avg_overlap"] == pytest.approx(0.6667)
    assert metrics["avg_mrr"] == 0.5
    assert metrics["missing_results"] == []


def test_api_gate_requires_fifteen_queries_corpus_and_thresholds(tmp_path, monkeypatch):
    baseline_path = tmp_path / "baseline.json"
    output_path = tmp_path / "api-gate.json"
    rows = [
        {"id": f"q{i:02}", "query": f"query {i}", "hits": [{"file_path": f"/repo/file-{i}.py"}]}
        for i in range(15)
    ]
    baseline_path.write_text(json.dumps({"corpus_size": 23863, "results": rows}), encoding="utf-8")
    monkeypatch.setattr(
        measurement,
        "_search",
        lambda _api, query, limit: [{"file_path": f"/repo/file-{int(query.split()[-1])}.py"}],
    )

    report = measurement.api_gate("http://127.0.0.1:7001", baseline_path, output_path, 0.85, 0.90)

    assert report["passed"] is True
    assert report["query_count"] == 15
    assert report["avg_overlap"] == 1.0
    assert report["avg_mrr"] == 1.0
    assert json.loads(output_path.read_text(encoding="utf-8"))["passed"] is True


def test_correct_result_probe_retries_until_expected_file(monkeypatch):
    responses = [[], [{"file_path": "/tmp/marker.md"}]]
    monkeypatch.setattr(measurement, "_search", lambda *_args, **_kwargs: responses.pop(0))
    monkeypatch.setattr(measurement.time, "sleep", lambda _seconds: None)
    moments = iter([100.0, 100.0, 101.0, 101.0])
    monkeypatch.setattr(measurement.time, "monotonic", lambda: next(moments))

    assert measurement.wait_for_correct_result("http://127.0.0.1:7001", "marker", "/tmp/marker.md", 10) == 1.0


def test_correct_result_probe_normalizes_temporary_paths(tmp_path, monkeypatch):
    marker = tmp_path / "marker.md"
    marker.write_text("marker", encoding="utf-8")
    returned_path = f"{tmp_path}//{marker.name}"
    monkeypatch.setattr(measurement, "_search", lambda *_args, **_kwargs: [{"file_path": returned_path}])
    monkeypatch.setattr(measurement.time, "monotonic", lambda: 101.0)

    assert measurement.wait_for_correct_result("http://127.0.0.1:7001", "marker", str(marker), 10, started_at=100.0) == 1.0


def test_search_http_errors_include_api_response_body(monkeypatch):
    request = httpx.Request("POST", "http://127.0.0.1:7001/search/hybrid")
    response = httpx.Response(500, json={"detail": "Search error: marker field missing"}, request=request)
    monkeypatch.setattr(httpx, "post", lambda *_args, **_kwargs: response)

    with pytest.raises(RuntimeError, match="marker field missing"):
        measurement._search("http://127.0.0.1:7001", "marker")


def test_native_hybrid_measurement_self_test():
    measurement.self_test()

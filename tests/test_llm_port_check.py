# File: /Users/liborballaty/LocalProjects/GitHubProjectsDocuments/myragdb/tests/test_llm_port_check.py
# Description: Verifies the fast, non-blocking LLM port check used by /llm/models (web UI polling).
# Author: Libor Ballaty <libor@arionetworks.com>, with Claude Opus 5.5 (myragdb-lead-05a8ae)
# Created: 2026-12-17

import socket
import time

from myragdb.api.server import check_llm_running


def test_reports_running_when_a_process_listens_on_the_port():
    """A port with a listener counts as running."""
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as listener:
        listener.bind(("127.0.0.1", 0))
        listener.listen(1)
        port = listener.getsockname()[1]
        assert check_llm_running(port) is True


def test_slow_repository_listing_does_not_block_the_event_loop():
    """/repositories walks every repo; it must stay a sync handler so FastAPI runs it off the event loop."""
    import inspect
    from myragdb.api.server import get_repositories
    assert not inspect.iscoroutinefunction(get_repositories)


def test_reports_stopped_quickly_when_nothing_listens():
    """A closed port counts as stopped and answers well under a second."""
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as probe:
        probe.bind(("127.0.0.1", 0))
        port = probe.getsockname()[1]
    started = time.monotonic()
    assert check_llm_running(port) is False
    assert time.monotonic() - started < 1.0

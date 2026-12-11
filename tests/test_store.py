"""SQLite run history persistence."""

from database.store import RunStore


def test_run_status_and_result_are_persisted(tmp_path):
    store = RunStore(tmp_path / "state" / "runs.sqlite3")
    store.initialize()
    store.create("abc", "https://example.com", {"max_pages": 2})
    store.update("abc", status="COMPLETED", progress={"stage": "done"}, result={"summary": {"PASS": 1}})
    record = store.get("abc")
    assert record["status"] == "COMPLETED"
    assert record["result"]["summary"]["PASS"] == 1
    assert store.list()[0]["id"] == "abc"


def test_legacy_completed_run_exposes_blocked_analysis_status(tmp_path):
    store = RunStore(tmp_path / "state" / "runs.sqlite3")
    store.initialize()
    store.create("legacy", "https://www.amazon.com.tr/", {})
    store.update("legacy", status="COMPLETED", result={
        "crawl": {"pages": [{"classification": {"state": "insufficient_evidence"}}]},
        "summary": {"BLOCKED": 1},
    })

    assert store.list()[0]["analysis_status"] == "BLOCKED"
    assert store.get("legacy")["result"]["analysis_status"] == "BLOCKED"

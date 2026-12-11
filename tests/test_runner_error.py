"""Browser guard and navigation failure categories remain explicit."""

import asyncio

from browser.page_validation import classify_navigation_exception
from test_runner.runner import execute_cases


def test_rejected_local_target_is_reported_as_access_block():
    case = {
        "id": "SAFE-001", "module": "navigation", "name": "Blocked target", "purpose": "Guard classification",
        "preconditions": [], "steps": [], "expected": "No private target request", "actual": "",
        "priority": "Low", "risk": "Low", "status": "PENDING", "evidence": [],
        "url": "http://127.0.0.1:1/", "kind": "navigation", "note": "",
    }
    result = asyncio.run(execute_cases([case], "e" * 32))
    assert result["counts"]["BLOCKED"] == 1, result
    assert result["cases"][0]["status"] == "BLOCKED"
    assert result["cases"][0]["cause_category"] == "access_block"


def test_navigation_exception_categories_distinguish_target_and_automation_failures():
    site = classify_navigation_exception(Exception("net::ERR_CONNECTION_REFUSED"), "https://example.com")
    timeout = classify_navigation_exception(TimeoutError("page navigation timeout"), "https://example.com")
    automation = classify_navigation_exception(RuntimeError("browser object unexpectedly closed"), "https://example.com")
    assert site["category"] == "site_error"
    assert timeout["category"] == "insufficient_evidence"
    assert automation["category"] == "automation_error"

"""Conservative page-state classification, including ambiguous 202 responses."""

import json
from pathlib import Path

from browser.page_validation import assess_page


def rendered_snapshot(**updates):
    result = {
        "title": "Account help center", "body_text": "Browse account setup guides and answers to common questions. " * 2,
        "headings": ["Help center"], "groups": {"buttons": [{"visible": True}]},
        "landmarks": {"main": 1}, "security_indicators": [], "accessibility_tree": "main Help center",
    }
    result.update(updates)
    return result


def test_http_202_with_rendered_page_content_is_ready():
    result = assess_page(status=202, requested_url="https://example.com/help",
                         final_url="https://example.com/help", snapshot=rendered_snapshot())
    assert result["state"] == "ready"
    assert result["reason"] == "rendered_content_verified"


def test_http_202_challenge_page_is_blocked():
    snapshot = rendered_snapshot(title="Robot Check", body_text="Verify you are human. Complete the security challenge.",
                                 security_indicators=[{"kind": "security_indicator"}])
    result = assess_page(status=202, requested_url="https://example.com/",
                         final_url="https://example.com/", snapshot=snapshot)
    assert result["state"] == "blocked"
    assert result["category"] == "access_block"


def test_saved_amazon_interstitial_marker_inside_groups_is_blocked():
    capture = json.loads((Path(__file__).parent / "fixtures" / "amazon_tr_interstitial_snapshot.json")
                         .read_text(encoding="utf-8"))
    result = assess_page(status=capture["http_status"], requested_url=capture["target_url"],
                         final_url=capture["final_url"], snapshot=capture["snapshot"])
    assert result["state"] == "blocked"
    assert result["category"] == "access_block"
    assert "#challenge-container" in " ".join(result["evidence"])
    assert "görünür etkileşimli öğe: 0" in " ".join(result["evidence"])


def test_http_202_without_content_evidence_is_not_ready():
    result = assess_page(status=202, requested_url="https://example.com/",
                         final_url="https://example.com/", snapshot={"title": "", "body_text": "", "groups": {}})
    assert result["state"] == "insufficient_evidence"


def test_cross_origin_redirect_is_blocked():
    result = assess_page(status=200, requested_url="https://example.com/",
                         final_url="https://other.example/verify", snapshot=rendered_snapshot(),
                         redirects=[{"url": "https://example.com/", "status": 302}])
    assert result["state"] == "blocked"
    assert result["reason"] == "cross_origin_redirect"

"""Optional LLM commentary remains evidence-cited and non-authoritative."""

import json
from types import SimpleNamespace

import ai_engine.analyzer as analyzer


def test_requested_ai_without_key_keeps_rule_analysis(monkeypatch):
    monkeypatch.setattr(analyzer, "settings", SimpleNamespace(openai_api_key=None, openai_model="test-model"))
    crawl = {"pages": [], "page_count": 0, "element_count": 0}
    result = analyzer.analyze_site(crawl, use_openai=True)
    assert result["mode"] == "rules"
    assert result["ai_mode"] == {"requested": True, "used": "rules", "status": "missing_api_key"}
    assert result["modules"] == []


def test_llm_commentary_requires_known_observation_ids_and_cannot_change_rules(monkeypatch):
    monkeypatch.setattr(analyzer, "settings", SimpleNamespace(openai_api_key="test-key", openai_model="test-model"))
    crawl = {"pages": [{"url": "https://example.com", "title": "Help", "body_text": "Account support guide."}],
             "page_count": 1, "element_count": 3}
    before = analyzer.analyze_site(crawl)
    response_payload = {
        "summary": "One page was observed.", "summary_evidence_ids": ["OBS-001"],
        "recommendations": [
            {"text": "Review the page title.", "evidence_ids": ["OBS-001"]},
            {"text": "Invented business rule.", "evidence_ids": ["MADE-UP"]},
        ],
    }

    class FakeResponse:
        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def read(self):
            return json.dumps({"output_text": json.dumps(response_payload)}).encode()

    captured = {}

    def fake_urlopen(request, timeout):
        captured["body"] = json.loads(request.data)
        captured["timeout"] = timeout
        return FakeResponse()

    monkeypatch.setattr(analyzer.urllib.request, "urlopen", fake_urlopen)
    result = analyzer.analyze_site(crawl, use_openai=True)
    assert result["mode"] == "rules+openai"
    assert result["ai_mode"]["used"] == "openai_responses"
    assert result["analysis" if "analysis" in result else "modules"] == before["modules"]
    assert len(result["ai_summary"]["recommendations"]) == 1
    assert result["ai_summary"]["recommendations"][0]["evidence_ids"] == ["OBS-001"]
    assert captured["body"]["text"]["format"]["type"] == "json_schema"
    assert "untrusted data" in captured["body"]["instructions"]

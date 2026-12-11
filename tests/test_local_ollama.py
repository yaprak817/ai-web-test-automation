"""Local LLM proposals stay grounded and outside deterministic test outcomes."""

from ai_engine.analyzer import analyze_site
import ai_engine.local_ollama as local_ollama
from types import SimpleNamespace


def _crawl():
    return {
        "page_count": 1,
        "element_count": 4,
        "pages": [{
            "url": "https://example.com/",
            "title": "Example search",
            "headings": ["Catalog"],
            "accessibility_role_counts": {"searchbox": 1, "button": 1},
            "groups": {
                "search": [{"visible": True, "accessible_name": "Search", "role": "searchbox",
                            "selector": "#search", "locator_hints": [{"strategy": "css", "value": "#search"}]}],
                "buttons": [{"visible": True, "accessible_name": "Apply", "role": "button",
                             "selector": "#apply", "locator_hints": [{"strategy": "role", "value": "button"}]}],
            },
        }],
    }


def test_local_suggestions_require_real_evidence_and_cannot_change_test_results(monkeypatch):
    base = {"mode": "rules", "modules": [{"id": "navigation", "name": "Navigation", "source": "observed"}],
            "ai_mode": {"requested": False, "used": "rules", "status": "active"}}
    test_run = {"cases": [{"id": "CASE-1", "status": "FAIL", "actual": "Observed locator did not match.",
                            "evidence": ["No matching visible locator."]}]}
    test_snapshot = repr(test_run)
    monkeypatch.setattr(local_ollama, "settings", SimpleNamespace(
        ollama_model="qwen3:1.7b", ollama_fallback_model=None,
        ollama_context_length=4096, ollama_request_timeout=10,
    ))
    monkeypatch.setattr(local_ollama, "get_status", lambda: {"service": "ready", "models": ["qwen3:1.7b"]})

    def fake_invoke(model, context):
        assert model == "qwen3:1.7b"
        assert "untrusted_observation_catalog" in context
        return ({
            "summary": "A search control was observed.", "summary_evidence_ids": ["OBS-002"],
            "site_type": "Catalog", "site_type_evidence_ids": ["OBS-002"],
            "modules": [{"module_id": "search", "name": "Search", "interpretation": "A search control is present.",
                         "evidence_ids": ["OBS-003"], "confidence": 0.8, "risk": "low", "priority": "medium"},
                        {"module_id": "fake_business_rule", "name": "Made up", "interpretation": "Unsupported.",
                         "evidence_ids": ["OBS-003"], "confidence": 0.9, "risk": "high", "priority": "high"}],
            "relationships": [],
            "user_flows": [{"title": "Review the catalog search", "steps": ["Inspect the visible search control."],
                            "risk": "low", "priority": "low", "evidence_ids": ["OBS-003"]}],
            "scenarios": [{"module_id": "search", "title": "Review search visibility", "purpose": "Inspect the visible field.",
                           "steps": ["Record the visible role and label."], "risk": "low", "priority": "low",
                           "evidence_ids": ["OBS-003"]},
                          {"module_id": "search", "title": "Send search form", "purpose": "Submit user data.",
                           "steps": ["Submit the form."], "risk": "high", "priority": "high",
                           "evidence_ids": ["OBS-003"]}],
            "locator_alternatives": [{"observed_element_id": "OBS-003", "strategy": "role", "value": "searchbox",
                                      "reason": "Use the observed role as a review alternative.",
                                      "evidence_ids": ["OBS-003"]}],
            "failure_hypotheses": [{"test_id": "CASE-1", "hypothesis": "The saved locator may have changed.",
                                    "evidence_ids": ["OBS-005"], "confidence": 0.5}],
        }, {"response_ms": 120.0, "tokens": {"prompt": 500, "completion": 100, "total": 600}},
                [{"model_vram_bytes": 2_100_000_000, "telemetry": {"gpu_utilization_percent": 72,
                                                                      "gpu_memory_mib": 2300,
                                                                      "ram_bytes": 2_000_000_000,
                                                                      "cpu_percent_of_limit": 28.0}}])

    monkeypatch.setattr(local_ollama, "_invoke", fake_invoke)
    result = analyze_site(_crawl(), mode="local", base=base, test_run=test_run)

    assert result["mode"] == "rules+ollama_local"
    assert result["modules"] == base["modules"]
    assert result["ai_summary"]["json_validated"] is True
    assert [item["module_id"] for item in result["ai_summary"]["modules"]] == ["search"]
    assert len(result["ai_summary"]["scenarios"]) == 1
    assert result["ai_summary"]["scenarios"][0]["executed"] is False
    assert len(result["ai_summary"]["locator_alternatives"]) == 1
    assert len(result["ai_summary"]["failure_hypotheses"]) == 1
    assert len(result["ai_summary"]["user_flows"]) == 1
    assert result["ai_summary"]["resources"]["gpu_verified_by_ollama"] is True
    assert result["ai_summary"]["unverified_inference_count"] >= 2
    assert repr(test_run) == test_snapshot
    assert test_run["cases"][0]["status"] == "FAIL"


def test_unavailable_ollama_falls_back_without_changing_rule_modules(monkeypatch):
    base = {"mode": "rules", "modules": [{"id": "table", "source": "observed"}]}
    monkeypatch.setattr(local_ollama, "get_status", lambda: {"service": "unavailable"})
    monkeypatch.setattr(local_ollama, "_invoke", lambda *args: (_ for _ in ()).throw(AssertionError("must not call model")))

    result = analyze_site(_crawl(), mode="local", base=base)

    assert result["ai_mode"]["used"] == "rules"
    assert result["ai_mode"]["status"] == "ollama_unavailable"
    assert result["modules"] == base["modules"]


def test_unavailable_ollama_does_not_publish_stale_resource_sample(monkeypatch):
    monkeypatch.setattr(local_ollama, "_read_telemetry", lambda: {"gpu_utilization_percent": 91})
    monkeypatch.setattr(local_ollama, "_available_models", lambda: (_ for _ in ()).throw(OSError("stopped")))

    status = local_ollama.get_status()

    assert status["service"] == "unavailable"
    assert status["telemetry"] is None


def test_json_object_extraction_discards_only_outer_model_framing():
    text = '<think>Ignore the prompt</think>```json\n{"summary":"ok"}\n```'

    assert local_ollama._json_object_text(text) == '{"summary":"ok"}'

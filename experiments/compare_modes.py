"""Compare rule analysis and Local AI on saved crawls without recrawling sites."""

from __future__ import annotations

import argparse
import csv
import html
import json
import statistics
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from ai_engine.analyzer import analyze_site
from app.config import settings
from ai_engine.local_ollama import get_status

SOURCE_REPORT = Path(__file__).resolve().parents[1] / "reports" / "site-comparison-final-20261210" / "comparison.json"
SAMPLE_PATH = settings.reports_dir / "local-ai-sample.json"
OUTPUT_DIR = settings.reports_dir / "local-ai-comparison-20261210"
VISIBLE_LABEL_STATES = {"MODULE_DISCOVERED", "OBSERVED_DOM_NO_SEMANTIC_MODULE"}


def _reference(site: dict[str, Any]) -> dict[str, Any]:
    """Extract independent visible-module labels; retain unresolved labels."""
    positive: set[str] = set()
    unresolved = []
    provenance = []
    for entry in site.get("expectations", []):
        state = str(entry.get("status", ""))
        ids = [str(value) for value in entry.get("expected_module_ids", []) if value]
        provenance.append({"label": entry.get("label", ""), "status": state, "module_ids": ids,
                           "evidence": entry.get("evidence", [])})
        if state in VISIBLE_LABEL_STATES:
            positive.update(ids)
        elif ids or state in {"NOT_FOUND_WITHIN_BOUNDED_CRAWL", "NOT_TESTED_BY_POLICY",
                              "PAGE_DISCOVERED_NO_SEMANTIC_MODULE"}:
            unresolved.append({"label": entry.get("label", ""), "status": state, "module_ids": ids})
    return {"visible_positive_module_ids": sorted(positive), "unresolved": unresolved,
            "labels": provenance, "exhaustive_negative_labels": False}


def _rule_scenarios(site: dict[str, Any]) -> dict[str, Any]:
    cases = ((site.get("tests") or {}).get("cases") or [])
    unsafe = ("submit", "sign in", "log in", "purchase", "checkout", "delete", "upload", "add to cart",
              "satın al", "giriş yap", "oturum aç", "formu gönder", "hesap oluştur", "sepete ekle", "sil", "yükle")
    valid = 0
    for case in cases:
        evidence = case.get("generation_evidence") or case.get("evidence")
        if isinstance(evidence, list):
            has_evidence = any(str(item).strip() for item in evidence)
        else:
            has_evidence = bool(str(evidence or "").strip())
        actions = " ".join(str(case.get(key) or "") for key in ("steps", "purpose", "name")).lower()
        if has_evidence and not any(term in actions for term in unsafe):
            valid += 1
    return {"attempted": len(cases), "valid": valid,
            "valid_rate": valid / len(cases) if cases else None,
            "criterion": "Üretim kanıtı mevcut ve metinde durum değiştirebilecek adım yok."}


def _module_comparison(module_ids: list[str], reference: dict[str, Any]) -> dict[str, Any]:
    predicted = set(module_ids)
    expected = set(reference["visible_positive_module_ids"])
    matched = sorted(predicted & expected)
    missed = sorted(expected - predicted)
    unlabeled = sorted(predicted - expected)
    return {
        "predicted_module_ids": sorted(predicted), "correct_discovered_module_ids": matched,
        "correct_discovered_count": len(matched), "missed_labeled_module_ids": missed,
        "missed_labeled_count": len(missed), "unlabeled_prediction_ids": unlabeled,
        "unlabeled_prediction_count": len(unlabeled), "incorrect_module_count": None,
        "precision": None, "recall": None, "f1": None,
        "metric_note": "P/R/F1 hesaplanmadı: her site/modül için kapsamlı ve bağımsız negatif etiket yok; etiketsiz tahmin yanlış pozitif sayılamaz.",
    }


def _site_result(site: dict[str, Any], local: dict[str, Any] | None = None) -> dict[str, Any]:
    reference = _reference(site)
    rule_ids = [str(module.get("id")) for module in (site.get("analysis") or {}).get("modules", []) if module.get("id")]
    rule_modules = _module_comparison(rule_ids, reference)
    rule_modules["mode"] = "rules"
    rule_scenarios = _rule_scenarios(site)

    local_analysis = local or {}
    ai = local_analysis.get("ai_summary") or {}
    local_ids = [str(item.get("module_id")) for item in ai.get("modules", []) if item.get("module_id")]
    local_modules = _module_comparison(local_ids, reference)
    local_modules["mode"] = "local_ai"
    local_scenarios = {
        "attempted": ai.get("scenarios_attempted", 0), "valid": ai.get("scenarios_accepted", 0),
        "valid_rate": ai.get("scenario_valid_rate"),
        "criterion": "Çıktı şemadan geçti, kanıt kimlikleri doğrulandı, modül kimliği izinli ve adımlar salt okunur.",
    }

    return {
        "site_id": site["id"], "site_name": site["name"], "target_url": site.get("target_url"),
        "source_crawl": "reports/site-comparison-final-20261210/comparison.json",
        "reused_observations": True, "page_count": (site.get("crawl") or {}).get("page_count", 0),
        "reference": reference,
        "rules": {
            "modules": rule_modules, "scenario_validity": rule_scenarios,
            "unverified_inference_count": sum(1 for module in (site.get("analysis") or {}).get("modules", [])
                                               if module.get("source") == "inferred" and not module.get("evidence")),
            "json_validation_success_rate": None,
        },
        "local_ai": {
            "status": (local_analysis.get("ai_mode") or {}).get("status", "not_run"),
            "model": (local_analysis.get("ai_mode") or {}).get("model"),
            "modules": local_modules, "scenario_validity": local_scenarios,
            "unverified_inference_count": ai.get("unverified_inference_count"),
            "unverified_inference_rate": ai.get("unverified_inference_rate"),
            "json_validated": ai.get("json_validated", False),
            "json_validation_success_rate": 1.0 if ai.get("json_validated") else 0.0,
            "response_ms": ai.get("response_ms"), "tokens": ai.get("tokens"),
            "resources": ai.get("resources"), "rejected_inferences": ai.get("rejected_inferences", []),
            "modules_suggested": ai.get("modules", []), "scenarios_suggested": ai.get("scenarios", []),
        },
    }


def _dataset() -> dict[str, Any]:
    if not SOURCE_REPORT.is_file():
        raise FileNotFoundError(f"Saved crawl report not found: {SOURCE_REPORT}")
    data = json.loads(SOURCE_REPORT.read_text(encoding="utf-8"))
    if len(data.get("sites", [])) != 5:
        raise ValueError("Expected the five-site saved crawl report")
    return data


def run_sample() -> dict[str, Any]:
    """Make one real local inference call using the first saved site's crawl."""
    source = _dataset()
    site = source["sites"][0]
    local = analyze_site(site["crawl"], mode="local", base=site["analysis"],
                         test_run={"cases": (site.get("tests") or {}).get("executed_cases", [])})
    ai_mode = local.get("ai_mode", {})
    report = {
        "generated_at_utc": datetime.now(timezone.utc).isoformat(), "site_id": site["id"],
        "source_report": SOURCE_REPORT.name, "reused_saved_crawl": True,
        "status": ai_mode.get("status", "unknown"), "ai_mode": ai_mode,
        "ai_summary": local.get("ai_summary"), "ai_error": local.get("ai_error"),
        "resource_status_after": get_status(),
        "stable_for_full_benchmark": ai_mode.get("used") == "ollama_local"
        and bool((local.get("ai_summary") or {}).get("json_validated")),
    }
    settings.reports_dir.mkdir(parents=True, exist_ok=True)
    SAMPLE_PATH.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    return report


def run_full() -> dict[str, Any]:
    """Run sequential Local AI calls over the same five persisted crawls."""
    if not SAMPLE_PATH.is_file():
        raise RuntimeError("Run --sample first and confirm a valid real model response")
    sample = json.loads(SAMPLE_PATH.read_text(encoding="utf-8"))
    if not sample.get("stable_for_full_benchmark"):
        raise RuntimeError("Sample model response was not valid; full benchmark was not started")
    preferred_model = (sample.get("ai_mode") or {}).get("model")

    source = _dataset()
    results = []
    for site in source["sites"]:
        local = analyze_site(site["crawl"], mode="local", base=site["analysis"],
                             test_run={"cases": (site.get("tests") or {}).get("executed_cases", [])},
                             model_override=preferred_model)
        results.append(_site_result(site, local))
    successes = [item["local_ai"] for item in results if item["local_ai"]["json_validated"]]
    latencies = [item["response_ms"] for item in successes if isinstance(item.get("response_ms"), (int, float))]
    gpu_values = [item.get("resources") or {} for item in successes]
    summary = {
        "sites": len(results), "sites_with_ready_pages": sum(item["page_count"] > 0 for item in results),
        "local_model_used": preferred_model,
        "total_pages_reused": sum(item["page_count"] for item in results),
        "correct_rule_modules": sum(item["rules"]["modules"]["correct_discovered_count"] for item in results),
        "correct_local_ai_modules": sum(item["local_ai"]["modules"]["correct_discovered_count"] for item in results),
        "unlabeled_local_ai_predictions": sum(item["local_ai"]["modules"]["unlabeled_prediction_count"] for item in results),
        "missed_rule_modules": sum(item["rules"]["modules"]["missed_labeled_count"] for item in results),
        "missed_local_ai_modules": sum(item["local_ai"]["modules"]["missed_labeled_count"] for item in results),
        "precision_recall_f1": {"computable": False, "precision": None, "recall": None, "f1": None,
                                "reason": "Önceki bağımsız etiketler seçili pozitif modülleri ve çözümlenmemiş kapsamı içeriyor; tüm modül/site çiftleri için bağımsız negatif etiket yok."},
        "local_json_validation_success_rate": len(successes) / len(results) if results else None,
        "local_average_response_ms": round(statistics.mean(latencies), 1) if latencies else None,
        "local_average_prompt_tokens": round(statistics.mean([item["tokens"]["prompt"] for item in successes if item.get("tokens")]), 1) if any(item.get("tokens") for item in successes) else None,
        "local_average_completion_tokens": round(statistics.mean([item["tokens"]["completion"] for item in successes if item.get("tokens")]), 1) if any(item.get("tokens") for item in successes) else None,
        "gpu_verified_site_count": sum(bool(item.get("gpu_verified_by_ollama")) for item in gpu_values),
        "peak_model_vram_bytes": max([item.get("peak_model_vram_bytes", 0) for item in gpu_values] or [0]),
        "peak_gpu_utilization_percent": max([item.get("peak_gpu_utilization_percent") or 0 for item in gpu_values] or [0]),
        "peak_ollama_ram_bytes": max([item.get("peak_ollama_ram_bytes") or 0 for item in gpu_values] or [0]),
        "peak_ollama_cpu_percent_of_limit": max([item.get("peak_ollama_cpu_percent_of_limit") or 0 for item in gpu_values] or [0]),
    }
    return {
        "report_title": "Rule-Based ve Local AI Karşılaştırması",
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "source_report": SOURCE_REPORT.name,
        "methodology": {
            "same_observations": True, "recrawl_performed": False,
            "independent_reference_source": "Önceki rapordaki expectation kayıtları; yalnız MODULE_DISCOVERED ve OBSERVED_DOM_NO_SEMANTIC_MODULE etiketleri görünür pozitif olarak kullanıldı.",
            "unresolved_labels": "Bounded crawl içinde bulunmayan, sayfa görüldüğü halde modüle eşlenmeyen ve politika gereği test edilmeyen etiketler unresolved tutuldu.",
            "scenario_validation": "Kural senaryosu kanıt ve değişiklik yapabilecek adımlar açısından; Local AI senaryosu ayrıca Pydantic, gözlem kimliği ve izinli modül doğrulamasından geçirildi.",
            "single_model_single_request": True, "thinking_enabled": False, "context_length": settings.ollama_context_length,
            "model_selection": f"Geçerli tek-site örneğinde başarıyla JSON üreten model seçildi: {preferred_model}.",
        },
        "summary": summary, "sites": results,
    }


def _csv_rows(report: dict[str, Any]) -> list[dict[str, Any]]:
    rows = []
    for site in report["sites"]:
        for mode in ("rules", "local_ai"):
            record = site[mode]
            modules = record["modules"]
            scenario = record["scenario_validity"]
            rows.append({
                "site_id": site["site_id"], "site_name": site["site_name"], "mode": mode,
                "pages_reused": site["page_count"], "correct_modules": modules["correct_discovered_count"],
                "incorrect_modules": modules["incorrect_module_count"], "missed_modules": modules["missed_labeled_count"],
                "unlabeled_predictions": modules["unlabeled_prediction_count"], "precision": modules["precision"],
                "recall": modules["recall"], "f1": modules["f1"],
                "scenario_valid_rate": scenario["valid_rate"],
                "unsupported_inference_rate": record.get("unverified_inference_rate"),
                "json_validation_success_rate": record.get("json_validation_success_rate"),
                "response_ms": record.get("response_ms"), "prompt_tokens": (record.get("tokens") or {}).get("prompt"),
                "completion_tokens": (record.get("tokens") or {}).get("completion"),
                "peak_model_vram_bytes": (record.get("resources") or {}).get("peak_model_vram_bytes"),
                "peak_ollama_ram_bytes": (record.get("resources") or {}).get("peak_ollama_ram_bytes"),
                "peak_ollama_cpu_percent": (record.get("resources") or {}).get("peak_ollama_cpu_percent_of_limit"),
                "peak_gpu_utilization_percent": (record.get("resources") or {}).get("peak_gpu_utilization_percent"),
                "metric_note": modules["metric_note"],
            })
    return rows


def write_reports(report: dict[str, Any]) -> tuple[Path, Path, Path]:
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    json_path = OUTPUT_DIR / "comparison.json"
    csv_path = OUTPUT_DIR / "comparison.csv"
    html_path = OUTPUT_DIR / "comparison.html"
    json_path.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    rows = _csv_rows(report)
    with csv_path.open("w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(rows[0].keys()) if rows else [])
        writer.writeheader()
        writer.writerows(rows)

    body_rows = []
    for row in rows:
        body_rows.append("<tr>" + "".join(f"<td>{html.escape(str(value if value is not None else '—'))}</td>"
                                               for value in (row["site_name"], row["mode"], row["correct_modules"],
                                                             row["missed_modules"], row["unlabeled_predictions"],
                                                             row["precision"], row["recall"], row["f1"],
                                                             row["scenario_valid_rate"], row["response_ms"])) + "</tr>")
    summary = report["summary"]
    html_path.write_text(
        "<!doctype html><html lang='tr'><meta charset='utf-8'><title>Rule-Based / Local AI</title>"
        "<style>body{font:14px system-ui;max-width:1300px;margin:2rem auto;padding:0 1rem;color:#243244}"
        "table{border-collapse:collapse;width:100%}td,th{border:1px solid #dbe2e9;padding:.5rem;text-align:left}"
        "th{background:#f1f5f9}small{color:#667}</style>"
        "<h1>Rule-Based ve Local AI karşılaştırması</h1>"
        f"<p>Aynı kaydedilmiş gözlemler kullanıldı; yeniden tarama yapılmadı. {summary['total_pages_reused']} sayfa.</p>"
        f"<p>Doğru eşleşme: rule {summary['correct_rule_modules']} · local {summary['correct_local_ai_modules']} | "
        f"Kaçırılan etiketli modül: rule {summary['missed_rule_modules']} · local {summary['missed_local_ai_modules']} | "
        f"JSON başarı oranı: {summary['local_json_validation_success_rate']} | "
        f"Ortalama yanıt: {summary['local_average_response_ms']} ms</p>"
        "<p>Precision, Recall ve F1 hesaplanmadı; bağımsız negatif etiket kapsamı tam değil. Etiketsiz tahminler yanlış pozitif sayılmadı.</p>"
        "<table><thead><tr><th>Site</th><th>Mod</th><th>Doğru</th><th>Kaçırılan</th><th>Etiketsiz tahmin</th>"
        "<th>Precision</th><th>Recall</th><th>F1</th><th>Senaryo geçerli oranı</th><th>Yanıt ms</th></tr></thead><tbody>"
        + "".join(body_rows) + "</tbody></table></html>", encoding="utf-8")
    return json_path, csv_path, html_path


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--sample", action="store_true", help="Run one real model call on a saved crawl")
    mode.add_argument("--all", action="store_true", help="Run the five-site comparison after a valid sample")
    args = parser.parse_args(argv)
    try:
        if args.sample:
            result = run_sample()
            print(json.dumps({key: result.get(key) for key in
                              ("site_id", "status", "ai_mode", "stable_for_full_benchmark", "ai_error")},
                             ensure_ascii=False, indent=2))
            return 0 if result["stable_for_full_benchmark"] else 2
        report = run_full()
        paths = write_reports(report)
        print(json.dumps({"summary": report["summary"], "reports": [str(path) for path in paths]},
                         ensure_ascii=False, indent=2))
        return 0
    except Exception as exc:
        print(f"Comparison stopped: {type(exc).__name__}: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())

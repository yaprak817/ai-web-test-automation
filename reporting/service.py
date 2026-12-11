"""Summaries, recommendations and safe multi-format report exports."""

from __future__ import annotations

import csv
import html
import io
import json
from pathlib import Path
from typing import Any

import pandas as pd
from browser.safety import redact_sensitive_text, redact_url


def build_report(run_id: str, target_url: str, crawl: dict[str, Any], analysis: dict[str, Any],
                 test_run: dict[str, Any], self_healing: list[dict[str, Any]]) -> dict[str, Any]:
    cases = [dict(case) for case in test_run.get("cases", [])]
    for case in cases:
        if case.get("status") == "PENDING":
            case["status"] = "NOT_RUN"
            case["actual"] = case.get("actual") or "Senaryo çalıştırılmadı."
            case.setdefault("evidence", [case["actual"]])
    counts = {status: sum(1 for case in cases if case.get("status") == status)
              for status in ("PASS", "FAIL", "BLOCKED", "SKIP", "ERROR", "NOT_RUN")}
    reported_test_run = {**test_run, "cases": cases, "counts": counts, "total": len(cases)}
    detected_modules = analysis.get("modules", [])
    recommendations = []
    if counts["FAIL"]:
        recommendations.append(f"{counts['FAIL']} test başarısız; kanıt ve ekran görüntülerini inceleyin.")
    if counts["BLOCKED"]:
        recommendations.append("Engellenen senaryolar için yetkili test verisi ve açık kabul ölçütü tanımlayın.")
    if analysis.get("accessibility_observations", {}).get("visible_inputs_missing_name"):
        recommendations.append("Erişilebilir adı olmayan görünür alanlara etiket veya erişilebilir ad ekleyin.")
    if not recommendations:
        recommendations.append("Gözlenen sonuçlar için belirgin öneri yok; daha derin iş akışları için onaylı test hesabı ve kabul ölçütleri sağlayın.")
    executed = counts.get("PASS", 0) + counts.get("FAIL", 0) + counts.get("ERROR", 0)
    not_executable = counts["BLOCKED"] + counts["SKIP"] + counts["NOT_RUN"]
    root_causes: dict[str, int] = {}
    root_cause_items = []
    for case in cases:
        category = case.get("cause_category") or (case.get("root_cause") or {}).get("category")
        if category:
            root_causes[category] = root_causes.get(category, 0) + 1
            root_cause_items.append({
                "test_id": case.get("id"), "test_name": case.get("name"), "status": case.get("status"),
                "category": category, "summary": (case.get("root_cause") or {}).get("summary") or case.get("actual", ""),
                "reason": (case.get("root_cause") or {}).get("reason", ""),
                "evidence": (case.get("root_cause") or {}).get("evidence") or case.get("evidence", []),
            })

    category_guidance = {
        "site_error": "Hedef HTTP/ağ yanıtını veya gözlenen sayfa kusurunu doğrulayın.",
        "automation_error": "Container, Playwright sürümü ve browser olaylarını inceleyin.",
        "locator_error": "Raporlanan DOM/ARIA locator kanıtını manuel olarak kontrol edin.",
        "access_block": "Erişim kontrolünü aşmayın; yetkili test ortamı/izin bilgisiyle yeniden planlayın.",
        "insufficient_evidence": "Eksik içerik kanıtı veya kabul ölçütünü sağlayın; doğrulanmamış sonucu PASS saymayın.",
    }
    for category, count in root_causes.items():
        guidance = category_guidance.get(category)
        if guidance:
            recommendations.append(f"{category}: {count} vaka. {guidance}")

    module_coverage = []
    for module in detected_modules:
        module_cases = [case for case in cases if case.get("feature_id") == module.get("id")]
        states = sorted({case.get("status", "") for case in module_cases})
        module_coverage.append({
            "id": module.get("id"), "name": module.get("name"),
            "state": "tested" if any(state in {"PASS", "FAIL", "ERROR"} for state in states)
            else ("blocked" if "BLOCKED" in states else ("skipped" if "SKIP" in states else "not_generated")),
            "test_ids": [case.get("id") for case in module_cases], "statuses": states,
        })

    page_modules: dict[str, list[str]] = {}
    for module in detected_modules:
        for url in module.get("page_urls", []):
            page_modules.setdefault(url, []).append(module.get("id", ""))
    map_nodes = [{
        "id": page.get("url", ""), "type": "page", "url": page.get("url", ""),
        "title": page.get("title", ""), "depth": page.get("depth", 0),
        "http_status": page.get("http_status"),
        "state": (page.get("classification") or {}).get("state", "unknown"),
        "element_count": page.get("element_count", 0),
        "module_ids": page_modules.get(page.get("url", ""), []),
    } for page in crawl.get("pages", [])]
    map_nodes.extend({
        "id": module.get("id", ""), "type": "module", "name": module.get("name", ""),
        "source": module.get("source", "inferred"), "confidence": module.get("confidence", 0),
        "page_urls": module.get("page_urls", []), "element_count": len(module.get("elements", [])),
    } for module in detected_modules)

    root_page = next(iter(crawl.get("pages", [])), {})
    root_state = (root_page.get("classification") or {}).get("state")
    analysis_status = "BLOCKED" if root_state in {"blocked", "insufficient_evidence"} else "COMPLETED"
    report = {
        "analysis_status": analysis_status,
        "run_id": run_id, "target_url": redact_url(target_url), "summary": {
            "pages": crawl["page_count"], "elements": crawl["element_count"], "tests": len(cases),
            **counts, "coverage_percent": test_run["coverage_percent"],
            "pass_rate_percent": test_run["pass_rate_percent"], "duration_ms": test_run["duration_ms"],
        },
        "crawl": crawl, "analysis": analysis, "test_run": reported_test_run,
        "system_map": {
            "nodes": map_nodes, "edges": crawl.get("edges", []),
            "relationships": analysis.get("relationships", []),
        },
        "coverage": {
            "total_cases": len(cases), "executed_cases": executed, "not_executable_cases": not_executable,
            "execution_percent": test_run.get("coverage_percent", 0),
            "modules": module_coverage,
            "untested_modules": [item for item in module_coverage if item["state"] != "tested"],
            "untestable_case_ids": [case.get("id") for case in cases if case.get("status") in {"BLOCKED", "SKIP", "NOT_RUN"}],
            "explanation": "Yürütme yüzdesi PASS/FAIL/ERROR vakalarını kapsar; BLOCKED, SKIP ve NOT_RUN ayrı listelenir.",
        },
        "root_cause_summary": root_causes, "root_causes": root_cause_items,
        "self_healing": self_healing, "recommendations": recommendations,
    }
    return sanitize_report(report)


def sanitize_report(value: Any) -> Any:
    """Redact common secrets/PII in report strings and credential query parameters."""
    if isinstance(value, dict):
        output = {}
        for key, item in value.items():
            if isinstance(item, str) and (key == "url" or key.endswith("_url") or key == "href"):
                output[key] = redact_url(redact_sensitive_text(item))
            else:
                output[key] = sanitize_report(item)
        return output
    if isinstance(value, list):
        return [sanitize_report(item) for item in value]
    if isinstance(value, str):
        return redact_sensitive_text(value)
    return value


def persist_report(report: dict[str, Any], reports_dir: Path) -> Path:
    reports_dir.mkdir(parents=True, exist_ok=True)
    destination = reports_dir / f"{report['run_id']}.json"
    destination.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    return destination


def export_csv(report: dict[str, Any]) -> str:
    """Export test cases as UTF-8 CSV through Pandas."""
    root_page = next(iter(report.get("crawl", {}).get("pages", [])), {})
    validation = root_page.get("classification") or {}
    columns = ["analysis_status", "page_http_status", "page_state", "page_reason", "id", "module", "name", "purpose", "preconditions", "steps", "expected", "actual", "priority", "risk", "status", "evidence", "url", "duration_ms", "screenshot"]
    rows = []
    for case in report["test_run"]["cases"]:
        row = {key: case.get(key, "") for key in columns}
        row.update({
            "analysis_status": report.get("analysis_status", "COMPLETED"),
            "page_http_status": root_page.get("http_status", ""),
            "page_state": validation.get("state", ""),
            "page_reason": validation.get("summary", ""),
        })
        for key in ("preconditions", "steps", "evidence"):
            row[key] = " | ".join(map(str, row[key])) if isinstance(row[key], list) else row[key]
        for key, value in row.items():
            if isinstance(value, str) and value.startswith(("=", "+", "-", "@", "\t", "\r")):
                row[key] = "'" + value
        rows.append(row)
    frame = pd.DataFrame(rows, columns=columns)
    return frame.to_csv(index=False, encoding="utf-8-sig")


def export_html(report: dict[str, Any]) -> str:
    """Render a portable HTML report with all text HTML-escaped."""
    rows = []
    for case in report["test_run"]["cases"]:
        evidence = " · ".join(map(str, case.get("evidence", [])))
        fields = [case.get("id"), case.get("module"), case.get("name"), case.get("status"), case.get("expected"), case.get("actual"), evidence, case.get("duration_ms")]
        rows.append("<tr>" + "".join(f"<td>{html.escape(str(value if value is not None else ''))}</td>" for value in fields) + "</tr>")
    summary = report["summary"]
    counts = {status: summary.get(status, 0) for status in ("PASS", "FAIL", "BLOCKED", "SKIP", "ERROR", "NOT_RUN")}
    root_page = next(iter(report.get("crawl", {}).get("pages", [])), {})
    validation = root_page.get("classification") or {}
    return "<!doctype html><html lang='tr'><meta charset='utf-8'><title>Test raporu</title>" \
        "<style>body{font:15px system-ui;max-width:1100px;margin:2rem auto;padding:0 1rem;color:#182230}table{border-collapse:collapse;width:100%}td,th{border:1px solid #d7dee8;padding:.55rem;text-align:left}th{background:#f1f5f9}</style>" \
        f"<h1>Web keşif ve test raporu</h1><p>{html.escape(report['target_url'])}</p>" \
        f"<p>Analiz durumu: {html.escape(report.get('analysis_status', 'COMPLETED'))} · HTTP: {html.escape(str(root_page.get('http_status', '—')))} · Sayfa durumu: {html.escape(str(validation.get('state', 'unknown')))} · {html.escape(str(validation.get('summary', '')))}</p>" \
        f"<p>Sayfa: {summary['pages']} · Element: {summary['elements']} · Test: {summary['tests']} · PASS: {counts['PASS']} · FAIL: {counts['FAIL']} · BLOCKED: {counts['BLOCKED']} · SKIP: {counts['SKIP']} · ERROR: {counts['ERROR']} · NOT_RUN: {counts['NOT_RUN']}</p>" \
        "<h2>Test senaryoları</h2><table><thead><tr><th>ID</th><th>Modül</th><th>Ad</th><th>Durum</th><th>Beklenen</th><th>Gerçekleşen</th><th>Kanıt</th><th>ms</th></tr></thead><tbody>" \
        + "".join(rows) + "</tbody></table></html>"


def export_json(report: dict[str, Any]) -> str:
    return json.dumps(report, ensure_ascii=False, indent=2)

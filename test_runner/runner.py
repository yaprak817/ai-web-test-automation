"""Execute evidence-backed checks and classify failures without optimistic passes."""

from __future__ import annotations

import logging
import re
import time
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

from playwright.async_api import async_playwright

from app.config import settings
from browser.page_validation import assess_page, classify_navigation_exception, collect_redirect_chain
from browser.safety import block_websocket, guarded_route, origin_of, redact_sensitive_text, redact_url
from browser.snapshot import snapshot_page
from self_healing.locator import resolve_locator

logger = logging.getLogger(__name__)


def _safe_console(message: str) -> str:
    """Redact common credentials and URL query strings before reporting errors."""
    message = re.sub(r"(?i)(password|token|secret|authorization)=([^&\s]+)", r"\1=[redacted]", message)
    message = re.sub(r"https?://[^\s?'\"]+\?[^\s'\"]*", "[URL with query redacted]", message)
    return redact_sensitive_text(message)[:400]


def _cause(item: dict[str, Any], category: str, summary: str, evidence: list[str], reason: str) -> None:
    item["cause_category"] = category
    item["root_cause"] = {
        "category": category, "summary": summary, "reason": reason,
        "confidence": 0.95, "evidence": evidence[:20],
    }


async def _take_screenshot(page, item: dict[str, Any], run_id: str) -> None:
    screenshot_dir = settings.screenshots_dir / run_id
    screenshot_dir.mkdir(parents=True, exist_ok=True)
    screenshot_path = screenshot_dir / f"{item['id']}.png"
    try:
        await page.screenshot(path=str(screenshot_path), full_page=True, timeout=5000)
        item["screenshot"] = f"/api/runs/{run_id}/screenshots/{item['id']}.png"
    except Exception as exc:
        item.setdefault("evidence", []).append(f"Ekran görüntüsü alınamadı: {type(exc).__name__}")


async def _execute_case(browser, case: dict[str, Any], run_id: str, *, allow_demo_local: bool) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    """Run one case in isolation, validating the rendered page before assertions."""
    started = time.perf_counter()
    item = dict(case)
    events: list[dict[str, Any]] = []
    context = None
    page = None
    url = item.get("url", "")
    if item.get("status") != "PENDING":
        item["actual"] = item.get("note") or "Önkoşul veya kanıt yetersizliği nedeniyle çalıştırılmadı."
        if not item.get("evidence"):
            item["evidence"] = [item["actual"]]
        item["duration_ms"] = 0
        return item, events

    try:
        allowed_origin = origin_of(url)
        context = await browser.new_context(viewport={"width": 1440, "height": 960}, service_workers="block")
        await context.route("**/*", lambda route: guarded_route(route, allowed_origin=allowed_origin,
                                                                allow_demo_local=allow_demo_local))
        await context.route_web_socket("**/*", block_websocket)
        page = await context.new_page()
        page.on("console", lambda msg: events.append({"type": "console", "message": _safe_console(msg.text)}) if msg.type == "error" else None)
        page.on("pageerror", lambda exc: events.append({"type": "pageerror", "message": _safe_console(str(exc))}))
        page.on("requestfailed", lambda request: events.append({
            "type": "request", "url": redact_url(urlsplit(request.url)._replace(query="", fragment="").geturl()),
            "message": _safe_console(request.failure or "request failed"),
        }))

        viewport = {"width": 390, "height": 844} if item["kind"] == "responsive" else {"width": 1440, "height": 960}
        await page.set_viewport_size(viewport)
        try:
            response = await page.goto(url, wait_until="domcontentloaded", timeout=settings.navigation_timeout_ms)
        except Exception as exc:
            page_validation = classify_navigation_exception(exc, url)
            page_validation["final_url"] = redact_url(page.url or url)
            item["page_validation"] = page_validation
            item["status"] = {
                "blocked": "BLOCKED", "site_error": "FAIL", "insufficient_evidence": "BLOCKED",
                "automation_error": "ERROR",
            }.get(page_validation["state"], "ERROR")
            item["actual"] = page_validation["summary"]
            item["evidence"] = page_validation["evidence"]
            _cause(item, page_validation["category"], item["actual"], item["evidence"], page_validation["reason"])
            if page is not None:
                await _take_screenshot(page, item, run_id)
            return item, events
        try:
            await page.wait_for_load_state("networkidle", timeout=1800)
        except Exception:
            pass
        await page.wait_for_timeout(100)
        snapshot = await snapshot_page(page)
        status_code = response.status if response else None
        redirects = await collect_redirect_chain(response)
        page_validation = assess_page(
            status=status_code, requested_url=url, final_url=page.url or url,
            snapshot=snapshot, redirects=redirects,
        )
        item["page_validation"] = page_validation
        evidence = list(page_validation.get("evidence", []))
        aria_evidence = snapshot.get("accessibility_summary") or {}
        evidence.append(
            f"Live accessibility tree interactive roles: {aria_evidence.get('named_interactive_roles', 0)} named / "
            f"{aria_evidence.get('interactive_roles', 0)} total."
        )

        if page_validation["state"] != "ready":
            state = page_validation["state"]
            item["status"] = {
                "blocked": "BLOCKED", "site_error": "FAIL", "insufficient_evidence": "BLOCKED",
                "automation_error": "ERROR",
            }.get(state, "BLOCKED")
            item["actual"] = page_validation["summary"]
            category = page_validation.get("category") or "insufficient_evidence"
            item["evidence"] = evidence
            _cause(item, category, item["actual"], evidence, page_validation.get("reason", "page_not_ready"))
            if item["status"] in {"FAIL", "ERROR", "BLOCKED"}:
                await _take_screenshot(page, item, run_id)
            return item, events

        evidence.append(f"Yönlendirme sonrası URL: {redact_url(page.url)}")
        if item["kind"] == "navigation":
            item["status"] = "PASS"
            item["actual"] = "Anlamlı başlık, görünür içerik ve sayfa yapısı doğrulandı."
            item["evidence"] = evidence
        elif item["kind"] == "ui" or item["kind"] in {"search_controls", "module_controls", "listing_structure"}:
            elements = item.get("elements", [])
            if item["kind"] == "listing_structure":
                elements = [entry for entry in elements if entry.get("selector")]
            inspected, missing, healed = 0, [], []
            for element in elements[:40]:
                if not element.get("selector") and not (element.get("role") and element.get("name")):
                    continue
                locator, healing = await resolve_locator(page, element, max_alternatives=2)
                inspected += 1
                if healing:
                    healing.update({"test_id": item["id"], "url": redact_url(url)})
                    healed.append(healing)
                if locator is None:
                    missing.append(element.get("name") or element.get("selector") or "adı olmayan öğe")
            item["healing_records"] = healed
            item["status"] = "PASS" if inspected and not missing else ("FAIL" if missing else "BLOCKED")
            item["actual"] = f"{inspected - len(missing)}/{inspected} gözlenen kontrol tekil ve görünür." if inspected else "Doğrulanabilir locator ipucu bulunmadı."
            evidence.append(f"Örneklenen kontrol: {inspected}; eşleşmeyen: {len(missing)}")
            if missing:
                evidence.append("Eşleşmeyen locator adları: " + ", ".join(missing[:8]))
                _cause(item, "locator_error", item["actual"], evidence, "observed_element_not_found")
            elif not inspected:
                _cause(item, "insufficient_evidence", item["actual"], evidence, "no_reusable_locator_evidence")
            item["evidence"] = evidence
        elif item["kind"] == "accessibility":
            current_groups = snapshot.get("groups", {})
            elements = [entry for group_name in ("links", "buttons", "inputs")
                        for entry in current_groups.get(group_name, []) if entry.get("visible", True)][:30]
            missing = [entry for entry in elements if not entry.get("has_accessible_name")]
            aria_summary = snapshot.get("accessibility_summary") or {}
            aria_named = int(aria_summary.get("named_interactive_roles", 0))
            aria_total = int(aria_summary.get("interactive_roles", 0))
            unnamed_aria = max(0, aria_total - aria_named)
            item["status"] = "PASS" if (elements or aria_total) and not missing and not unnamed_aria else ("FAIL" if missing or unnamed_aria else "BLOCKED")
            item["actual"] = f"{len(elements) - len(missing)}/{len(elements)} DOM kontrolünde ad sinyali var; ARIA ağacında {aria_named} adlandırılmış etkileşimli rol gözlendi."
            evidence.append(f"Örneklenen DOM kontrolü: {len(elements)}; adı olmayan: {len(missing)}; erişilebilirlik ağacı rol/ad örnekleri: {aria_named}")
            if missing:
                evidence.extend([f"Adı olmayan: {entry.get('selector', '(bilinmiyor)')}" for entry in missing[:8]])
                _cause(item, "site_error", item["actual"], evidence, "interactive_element_missing_accessible_name")
            elif unnamed_aria:
                _cause(item, "site_error", item["actual"], evidence, "aria_role_missing_accessible_name")
            elif not elements and not aria_total:
                _cause(item, "insufficient_evidence", item["actual"], evidence, "no_accessibility_sample")
            item["evidence"] = evidence
        elif item["kind"] == "responsive":
            overflow = snapshot.get("page_width", 0) > snapshot.get("viewport_width", 0) + 2
            item["status"] = "FAIL" if overflow else "PASS"
            item["actual"] = "Yatay taşma var." if overflow else "Yatay taşma gözlenmedi."
            evidence.append(f"Belge genişliği: {snapshot.get('page_width')}px; viewport: {snapshot.get('viewport_width')}px")
            item["evidence"] = evidence
            if overflow:
                _cause(item, "site_error", item["actual"], evidence, "horizontal_overflow")
        elif item["kind"] == "table":
            inspected, missing, healed = 0, [], []
            for element in item.get("elements", [])[:40]:
                if not element.get("selector") and not (element.get("role") and element.get("name")):
                    continue
                locator, healing = await resolve_locator(page, element, max_alternatives=2)
                inspected += 1
                if healing:
                    healing.update({"test_id": item["id"], "url": redact_url(url)})
                    healed.append(healing)
                if locator is None:
                    missing.append(element.get("name") or element.get("selector") or "adı olmayan tablo")
            item["healing_records"] = healed
            item["status"] = "PASS" if inspected and not missing else ("FAIL" if missing else "BLOCKED")
            item["actual"] = f"{inspected - len(missing)}/{inspected} keşfedilen tablo/ızgara tekil ve görünür." if inspected else "Doğrulanabilir tablo/ızgara locator ipucu bulunamadı."
            item["evidence"] = evidence + [f"Örneklenen tablo/ızgara: {inspected}; eşleşmeyen: {len(missing)}"]
            if missing:
                item["evidence"].append("Eşleşmeyen locator adları: " + ", ".join(missing[:8]))
                _cause(item, "locator_error", item["actual"], item["evidence"], "observed_table_not_found")
            elif not inspected:
                _cause(item, "insufficient_evidence", item["actual"], item["evidence"], "no_reusable_locator_evidence")
        elif item["kind"].startswith("demo_") and allow_demo_local:
            if item["kind"] == "demo_search":
                await page.locator("#productSearch").fill("Terra")
                count = await page.locator("#catalog-products .product-card").count()
                matched = await page.get_by_role("heading", name="Terra vazo", exact=True).count()
                ok = count == 1 and matched == 1
                evidence.append(f"Arama sonucu kartı: {count}; Terra başlığı eşleşmesi: {matched}")
            elif item["kind"] == "demo_filter_sort":
                await page.locator("#category-filter").select_option("lighting")
                filtered = await page.locator("#catalog-products .product-card").count()
                await page.locator("#category-filter").select_option("all")
                await page.locator("#sort-select").select_option("low")
                ordered = await page.locator("#catalog-products .product-card").evaluate_all("els => els.map(el => el.dataset.product)")
                ok = filtered == 1 and ordered == ["NS-014", "NS-031", "NS-022"]
                evidence.extend([f"Filtre sonucu kartı: {filtered}", f"Artan fiyat sırası: {', '.join(ordered)}"])
            elif item["kind"] == "demo_dynamic":
                await page.locator("#productSearch").fill("no-such-demo-item")
                count = await page.locator("#catalog-products .product-card").count()
                label = await page.locator("#result-count").inner_text()
                ok = count == 0 and "0 ürün" in label
                evidence.extend([f"Eşleşen kart: {count}", f"Dinamik durum metni: {label}"])
            elif item["kind"] == "demo_modal":
                await page.locator("#catalog-products [data-product='NS-014']").click()
                opened = await page.locator("#product-modal").is_visible()
                await page.locator("#modal-close").click()
                closed = not await page.locator("#product-modal").is_visible()
                ok = opened and closed
                evidence.extend([f"Açıldı: {opened}", f"Kapatıldı: {closed}"])
            else:
                valid = await page.locator("#contact-form").evaluate("form => form.checkValidity()")
                invalid_count = await page.locator("#contact-form :invalid").count()
                ok = not valid and invalid_count >= 3
                evidence.extend([f"Boş form geçerli: {valid}", f"Geçersiz required alan: {invalid_count}", "Form gönderim olayı tetiklenmedi."])
            item["status"] = "PASS" if ok else "FAIL"
            item["actual"] = "Kontrollü demo davranışı beklenen sonucu verdi." if ok else "Kontrollü demo davranışı beklenen sonuçtan farklı."
            item["evidence"] = evidence
            if not ok:
                _cause(item, "site_error", item["actual"], evidence, "controlled_demo_assertion_failed")
        else:
            item["status"] = "BLOCKED"
            item["actual"] = "Beklenen davranış tanımlı değil; otomatik doğrulama yapılmadı."
            item["evidence"] = evidence + ["Belirsiz iş davranışı PASS olarak raporlanmadı."]
            _cause(item, "insufficient_evidence", item["actual"], item["evidence"], "acceptance_criteria_missing")

        if item["status"] in {"FAIL", "ERROR", "BLOCKED"}:
            await _take_screenshot(page, item, run_id)
        if events:
            item["browser_events"] = events[:30]
        return item, events
    except Exception as exc:
        message = _safe_console(str(exc))
        lowered = message.casefold()
        if any(word in lowered for word in ("locator", "strict mode", "timeout", "not visible", "not attached")):
            category, status, reason = "locator_error", "FAIL", "locator_resolution_failed"
            summary = "Gözlenen öğe beklenen biçimde bulunamadı veya etkileşim sırasında locator doğrulanamadı."
        else:
            category, status, reason = "automation_error", "ERROR", "browser_execution_failed"
            summary = "Tarayıcı otomasyonu sırasında beklenmeyen bir hata oluştu."
        item["status"] = status
        item["actual"] = summary
        item["evidence"] = [f"Hata türü: {type(exc).__name__}", message]
        _cause(item, category, summary, item["evidence"], reason)
        logger.info("Test case %s ended as %s (%s)", item.get("id"), category, type(exc).__name__)
        if page is not None:
            await _take_screenshot(page, item, run_id)
        if events:
            item["browser_events"] = events[:30]
        return item, events
    finally:
        item["duration_ms"] = round((time.perf_counter() - started) * 1000, 1)
        if context is not None:
            await context.close()


async def execute_cases(cases: list[dict[str, Any]], run_id: str, *, allow_demo_local: bool = False) -> dict[str, Any]:
    """Run each eligible test independently and summarize observed outcomes."""
    all_cases = [dict(case) for case in cases]
    pending = [case for case in all_cases if case["status"] == "PENDING"]
    events: list[dict[str, Any]] = []
    if pending:
        try:
            async with async_playwright() as playwright:
                browser = await playwright.chromium.launch(headless=True, args=["--disable-dev-shm-usage"])
                try:
                    for index, case in enumerate(all_cases):
                        if case["status"] != "PENDING":
                            case.setdefault("actual", case.get("note") or "Önkoşul nedeniyle çalıştırılmadı.")
                            case.setdefault("evidence", [case["actual"]])
                            continue
                        result, case_events = await _execute_case(browser, case, run_id, allow_demo_local=allow_demo_local)
                        all_cases[index] = result
                        events.extend({"test_id": case["id"], **event} for event in case_events)
                finally:
                    await browser.close()
        except Exception as exc:
            message = _safe_console(str(exc))
            for case in all_cases:
                if case["status"] == "PENDING":
                    case["status"] = "ERROR"
                    case["actual"] = "Playwright tarayıcı altyapısı başlatılamadı; test yürütülemedi."
                    case["evidence"] = [f"Hata türü: {type(exc).__name__}", message]
                    _cause(case, "automation_error", case["actual"], case["evidence"], "browser_launch_failed")
    for case in all_cases:
        if case["status"] == "PENDING":
            case["status"] = "NOT_RUN"
            case["actual"] = "Senaryo çalıştırılmadı."
            case.setdefault("evidence", [case["actual"]])
    counts = {status: sum(1 for case in all_cases if case["status"] == status)
              for status in ("PASS", "FAIL", "BLOCKED", "SKIP", "ERROR", "NOT_RUN")}
    executed = counts["PASS"] + counts["FAIL"] + counts["ERROR"]
    total = len(all_cases)
    return {"cases": all_cases, "counts": counts, "total": total,
            "coverage_percent": round(executed / total * 100, 1) if total else 0,
            "pass_rate_percent": round(counts["PASS"] / (counts["PASS"] + counts["FAIL"]) * 100, 1)
            if counts["PASS"] + counts["FAIL"] else None,
            "browser_events": events[:250], "duration_ms": round(sum(c.get("duration_ms", 0) for c in all_cases), 1)}

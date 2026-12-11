"""End-to-end test against the already-running Compose service and bundled demo."""

import asyncio
import os
import time

import httpx
import pytest
from playwright.async_api import async_playwright, expect

from discovery.crawler import crawl_site
from test_runner.runner import execute_cases


@pytest.mark.skipif(os.getenv("RUN_COMPOSE_E2E") != "1", reason="Compose E2E runs only against a started container")
def test_controlled_demo_full_scan_report_exports_and_healing():
    base = os.getenv("APP_BASE_URL", "http://127.0.0.1:8000")

    async def verify_202_fixtures():
        challenge = await crawl_site(f"{base}/demo/verification-202", 1, 0, allow_demo_local=True)
        healthy = await crawl_site(f"{base}/demo/normal-202", 1, 0, allow_demo_local=True)
        empty = await crawl_site(f"{base}/demo/empty-202", 1, 0, allow_demo_local=True)
        redirected = await crawl_site(f"{base}/demo/redirected-202", 1, 0, allow_demo_local=True)
        assert challenge["pages"][0]["http_status"] == 202
        assert challenge["pages"][0]["classification"]["state"] == "blocked"
        assert healthy["pages"][0]["http_status"] == 202
        assert healthy["pages"][0]["classification"]["state"] == "ready"
        assert empty["pages"][0]["classification"]["state"] == "insufficient_evidence"
        redirect_page = redirected["pages"][0]
        assert redirect_page["classification"]["state"] == "ready"
        assert redirect_page["final_url"].endswith("/demo/normal-202")
        assert any(item["status"] == 302 for item in redirect_page["redirects"])

        def case(case_id, url):
            return {"id": case_id, "module": "page validation", "name": case_id, "purpose": "202 validation",
                    "preconditions": [], "steps": [], "expected": "Render is classified honestly", "actual": "",
                    "priority": "High", "risk": "Low", "status": "PENDING", "evidence": [],
                    "url": url, "kind": "navigation", "note": ""}

        outcomes = await execute_cases([
            case("FIXTURE-202-CHALLENGE", f"{base}/demo/verification-202"),
            case("FIXTURE-202-HEALTHY", f"{base}/demo/normal-202"),
            case("FIXTURE-202-EMPTY", f"{base}/demo/empty-202"),
        ], "f" * 32, allow_demo_local=True)
        result_by_id = {item["id"]: item for item in outcomes["cases"]}
        assert result_by_id["FIXTURE-202-CHALLENGE"]["status"] == "BLOCKED"
        assert result_by_id["FIXTURE-202-HEALTHY"]["status"] == "PASS"
        assert result_by_id["FIXTURE-202-EMPTY"]["status"] == "BLOCKED"

    asyncio.run(verify_202_fixtures())

    async def verify_dashboard():
        async with async_playwright() as playwright:
            browser = await playwright.chromium.launch(headless=True, args=["--disable-dev-shm-usage"])
            page = await browser.new_page(viewport={"width": 1280, "height": 900})
            errors = []
            page.on("pageerror", lambda error: errors.append(str(error)))
            await page.goto(base, wait_until="networkidle")
            assert await page.title() == "SiteScope · Web keşif ve test"
            assert await page.get_by_role("button", name="Demo analizini çalıştır").is_visible()
            assert await page.get_by_label("Analiz modu").is_visible()
            assert await page.locator("#system-map").count() == 1
            stored_amazon = await page.evaluate("""async () => {
                const history = await (await fetch('/api/history?limit=100')).json();
                return history.runs.find(run => run.target_url.includes('amazon.com.tr')) || null;
            }""")
            if stored_amazon:
                await expect(page.locator("#report-content")).to_be_visible()
                await page.locator(f'#history-list button[data-run="{stored_amazon["id"]}"]').click()
                await expect(page.locator("#report-subtitle")).to_contain_text("amazon.com.tr")
                await expect(page.locator("#report-content")).to_be_visible()
                assert "Engellendi" in await page.locator("#history-list").inner_text()
            assert not errors, errors
            await browser.close()

    asyncio.run(verify_dashboard())

    async def verify_rendered_report(run_id, expected_cases):
        async with async_playwright() as playwright:
            browser = await playwright.chromium.launch(headless=True, args=["--disable-dev-shm-usage"])
            page = await browser.new_page(viewport={"width": 1280, "height": 900})
            errors = []
            page.on("pageerror", lambda error: errors.append(str(error)))
            await page.goto(base, wait_until="networkidle")
            await page.evaluate("""async id => {
                const record = await (await fetch(`/api/runs/${id}`)).json();
                renderReport(record.result);
            }""", run_id)
            assert await page.locator("#system-map .map-page").count() >= 1
            assert await page.locator("#module-coverage-list .module-coverage-row").count() >= 1
            assert await page.locator("#root-cause-list .cause-row").count() >= 1
            assert await page.locator("#tests-body tr").count() == expected_cases

            blocked_only = {
                "run_id": "blocked-only-ui", "analysis_status": "BLOCKED", "target_url": "https://example.com/",
                "summary": {"pages": 1, "elements": 1, "tests": 1, "PASS": 0, "FAIL": 0,
                            "BLOCKED": 1, "SKIP": 0, "ERROR": 0, "NOT_RUN": 0},
                "crawl": {"pages": [{"url": "https://example.com/", "final_url": "https://example.com/",
                            "http_status": 202, "title": "", "element_count": 1,
                            "classification": {"state": "blocked", "category": "access_block",
                                               "summary": "Güvenlik doğrulama sayfası saptandı."},
                            "groups": {"security_indicators": [{"id": "challenge-container"}]}}], "edges": []},
                "analysis": {"modules": [], "site_type": {"name": "Belirsiz", "confidence": 0.2},
                             "ai_mode": {"used": "rules"}, "flows": [], "limitations": []},
                "test_run": {"cases": [{"id": "WEB-001", "module": "Sayfa doğrulama", "name": "Erişim durumu",
                                "status": "BLOCKED", "actual": "Sayfa doğrulanamadı.",
                                "evidence": ["HTTP 202"], "duration_ms": 0}],
                             "counts": {"PASS": 0, "FAIL": 0, "BLOCKED": 1, "SKIP": 0, "ERROR": 0, "NOT_RUN": 0},
                             "coverage_percent": 0, "pass_rate_percent": None, "duration_ms": 0},
                "system_map": {"nodes": [], "edges": [], "relationships": []},
                "coverage": {"modules": []}, "root_causes": [], "recommendations": [], "self_healing": [],
            }
            await page.evaluate("report => renderReport(report, report.run_id)", blocked_only)
            assert await page.locator("#report-content").is_visible()
            assert await page.locator("#empty-state").evaluate(
                "node => node.hidden && getComputedStyle(node).display === 'none'"
            )
            assert await page.locator("#export-actions").is_visible()
            assert await page.locator("#tests-body tr").count() == 1
            assert "BLOCKED: 1" in await page.locator("#status-breakdown").inner_text()
            assert "NOT_RUN: 0" in await page.locator("#status-breakdown").inner_text()
            assert await page.locator("#metric-pass").inner_text() == "0"
            assert await page.locator("#metric-fail").inner_text() == "0"
            assert "challenge-container" in await page.locator("#report-state-banner").inner_text()
            assert not errors, errors
            await browser.close()
    with httpx.Client(base_url=base, timeout=10) as client:
        assert client.get("/health").status_code == 200
        capabilities = client.get("/api/capabilities").json()
        assert capabilities["rule_mode_available"] is True
        assert capabilities["ollama"]["cloud_features"] == "disabled"
        assert client.get("/api/ai/status").status_code == 200
        created = client.post("/api/demo-run")
        assert created.status_code == 202
        run_id = created.json()["run_id"]
        deadline = time.time() + 150
        record = None
        while time.time() < deadline:
            record = client.get(f"/api/runs/{run_id}").json()
            if record["status"] in {"COMPLETED", "BLOCKED", "ERROR"}:
                break
            time.sleep(1)
        assert record and record["status"] == "COMPLETED", record
        report = record["result"]
        assert report["crawl"]["page_count"] >= 2
        assert report["test_run"]["counts"]["PASS"] > 0
        assert report["test_run"]["counts"]["FAIL"] > 0
        assert report["test_run"]["counts"]["SKIP"] > 0
        assert report["test_run"]["counts"]["BLOCKED"] > 0
        assert report["analysis"]["mode"] == "rules"
        assert report["system_map"]["nodes"]
        assert report["coverage"]["total_cases"] == report["test_run"]["total"]
        assert any(case.get("generation_reason") for case in report["test_run"]["cases"])
        assert "validation_summary" in report["crawl"]
        discovered_ids = {module["id"] for module in report["analysis"]["modules"]}
        assert {"search", "category", "filter", "sorting", "product_listing"} <= discovered_ids
        assert report["self_healing"]
        assert any(case.get("screenshot") for case in report["test_run"]["cases"] if case["status"] == "FAIL")
        json_export = client.get(f"/api/runs/{run_id}/export", params={"format": "json"})
        csv_export = client.get(f"/api/runs/{run_id}/export", params={"format": "csv"})
        html_export = client.get(f"/api/runs/{run_id}/export", params={"format": "html"})
        assert json_export.status_code == csv_export.status_code == html_export.status_code == 200
        assert json_export.json()["summary"]["PASS"] == report["summary"]["PASS"]
        assert "status" in csv_export.text and "PASS" in csv_export.text
        assert "Test raporu" in html_export.text and "BLOCKED:" in html_export.text
        screenshot = next(case["screenshot"] for case in report["test_run"]["cases"] if case.get("screenshot"))
        assert client.get(screenshot).status_code == 200
    asyncio.run(verify_rendered_report(run_id, len(report["test_run"]["cases"])))

"""FastAPI entry point for the Docker-first discovery and reporting service."""

from __future__ import annotations

import asyncio
import logging
import re
import uuid
from concurrent.futures import ThreadPoolExecutor
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any, Literal

from fastapi import FastAPI, HTTPException, Query
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, PlainTextResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, ConfigDict, Field, model_validator

from ai_engine.analyzer import analyze_site
from app.config import settings
from app.logging_config import configure_logging
from browser.safety import UnsafeTarget, redact_sensitive_text, redact_url, validate_url
from database.store import RunStore
from discovery.crawler import crawl_site
from reporting.service import build_report, export_csv, export_html, export_json, persist_report
from test_generator.generator import generate_cases, generate_demo_cases
from test_runner.runner import execute_cases

logger = logging.getLogger(__name__)
store = RunStore(settings.database_path)
executor = ThreadPoolExecutor(max_workers=settings.max_concurrent_runs, thread_name_prefix="scan")
FRONTEND_DIR = Path(__file__).resolve().parents[1] / "frontend"
DEMO_ORIGIN_URL = f"http://127.0.0.1:{settings.app_port}/demo"


class ScanRequest(BaseModel):
    """Validated options for an authorized, low-rate read-only scan."""

    model_config = ConfigDict(extra="forbid")
    target_url: str = Field(min_length=8, max_length=2048)
    max_pages: int = Field(default=12, ge=1, le=50)
    max_depth: int = Field(default=2, ge=0, le=5)
    ai_mode: Literal["rules", "local", "cloud"] | None = None
    use_openai: bool = False

    @model_validator(mode="after")
    def choose_mode(self):
        if self.ai_mode is None:
            self.ai_mode = "cloud" if self.use_openai else "rules"
        return self


class DemoRunRequest(BaseModel):
    """Optional selected analysis mode for the fixed, local demo target."""

    model_config = ConfigDict(extra="forbid")
    ai_mode: Literal["rules", "local", "cloud"] = "rules"


@asynccontextmanager
async def lifespan(_: FastAPI):
    configure_logging()
    store.initialize()
    yield
    executor.shutdown(wait=False, cancel_futures=True)


app = FastAPI(title="AI Web Discovery & Test Automation", version="1.0.0", lifespan=lifespan)
app.mount("/static", StaticFiles(directory=FRONTEND_DIR), name="static")


@app.middleware("http")
async def security_headers(request, call_next):
    response = await call_next(request)
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["Referrer-Policy"] = "no-referrer"
    response.headers["Content-Security-Policy"] = "default-src 'self'; img-src 'self' data:; style-src 'self'; script-src 'self'; object-src 'none'; base-uri 'self'; frame-ancestors 'none'"
    return response


@app.get("/", response_class=HTMLResponse)
async def dashboard():
    return FileResponse(FRONTEND_DIR / "index.html")


@app.get("/health")
async def health():
    return {"status": "ok", "database": settings.database_path.exists(), "playwright": "1.64.1"}


@app.get("/api/capabilities")
async def capabilities():
    """Expose optional AI availability without disclosing credentials."""
    from ai_engine.local_ollama import get_status

    ollama = await asyncio.to_thread(get_status)
    return {
        "openai_configured": bool(settings.openai_api_key),
        "openai_model": settings.openai_model if settings.openai_api_key else None,
        "ollama": ollama,
        "rule_mode_available": True,
    }


@app.get("/api/ai/status")
async def ai_status():
    """Report local model readiness and the latest Ollama resource sample."""
    from ai_engine.local_ollama import get_status

    return {"openai_configured": bool(settings.openai_api_key), "ollama": await asyncio.to_thread(get_status)}


def _submit_run(target_url: str, max_pages: int, max_depth: int, ai_mode: str, *, demo: bool = False) -> str:
    run_id = uuid.uuid4().hex
    run_settings = {"max_pages": max_pages, "max_depth": max_depth, "ai_mode": ai_mode,
                    "use_openai": ai_mode == "cloud", "demo": demo}
    store.create(run_id, redact_url(target_url), run_settings)
    executor.submit(_process_run, run_id, target_url, max_pages, max_depth, ai_mode, demo)
    return run_id


def _process_run(run_id: str, target_url: str, max_pages: int, max_depth: int, ai_mode: str, demo: bool) -> None:
    """Run the scan pipeline in a worker so API polling stays responsive."""
    try:
        store.update(run_id, status="DISCOVERING", progress={"stage": "discovery", "pages_discovered": 0})
        def progress(value: dict[str, Any]) -> None:
            safe_value = {**value}
            if safe_value.get("current_url"):
                safe_value["current_url"] = redact_url(safe_value["current_url"])
            store.update(run_id, status="DISCOVERING", progress={"stage": "discovery", **safe_value})

        crawl = asyncio.run(crawl_site(target_url, max_pages, max_depth, allow_demo_local=demo, progress=progress))
        store.update(run_id, status="ANALYZING", progress={"stage": "analysis", "pages_discovered": crawl["page_count"]})
        # Test generation always consumes deterministic findings. LLM output is
        # appended after execution, so it cannot alter assertions or outcomes.
        analysis = analyze_site(crawl, mode="rules")
        cases = generate_cases(crawl, analysis, demo=demo)
        if demo:
            cases.extend(generate_demo_cases(crawl))
            # The controlled demo intentionally presents one stale saved locator to exercise healing.
            for case in cases:
                if case["kind"] == "ui":
                    search = next((element for element in case.get("elements", []) if element.get("kind") == "inputs" and element.get("input_type") == "search"), None)
                    if search:
                        search["selector"] = "#codex-stale-search-locator"
                        break
        store.update(run_id, status="TESTING", progress={"stage": "testing", "test_cases": len(cases)})
        test_run = asyncio.run(execute_cases(cases, run_id, allow_demo_local=demo))
        if ai_mode != "rules":
            store.update(run_id, status="ANALYZING", progress={"stage": "ai_analysis", "test_cases": len(cases)})
            analysis = analyze_site(crawl, mode=ai_mode, test_run=test_run, base=analysis)
        healing = [entry for case in test_run["cases"] for entry in case.get("healing_records", [])]
        report = build_report(run_id, target_url, crawl, analysis, test_run, healing)
        persist_report(report, settings.reports_dir)
        store.update(run_id, status=report["analysis_status"], progress={"stage": "complete", "pages_discovered": crawl["page_count"],
                                                              "test_cases": len(cases)}, result=report)
    except Exception as exc:
        logger.error("Run %s ended with an error (%s)", run_id, type(exc).__name__)
        store.update(run_id, status="ERROR", error=f"{type(exc).__name__}: {redact_sensitive_text(str(exc))[:400]}",
                     progress={"stage": "error"})


@app.post("/api/scans", status_code=202)
async def create_scan(request: ScanRequest):
    try:
        target = validate_url(request.target_url, allow_localhost=False)
    except UnsafeTarget as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    run_id = _submit_run(target, request.max_pages, request.max_depth, request.ai_mode or "rules")
    return {"run_id": run_id, "status": "QUEUED"}


@app.post("/api/demo-run", status_code=202)
async def create_demo_scan(request: DemoRunRequest | None = None):
    """Run the fixed, bundled demo target; never accept an arbitrary local URL here."""
    mode = request.ai_mode if request else "rules"
    run_id = _submit_run(DEMO_ORIGIN_URL, 8, 3, mode, demo=True)
    return {"run_id": run_id, "status": "QUEUED"}


@app.get("/api/history")
async def history(limit: int = Query(default=25, ge=1, le=100)):
    return {"runs": store.list(limit)}


@app.get("/api/runs/{run_id}")
async def run_detail(run_id: str):
    record = store.get(run_id)
    if not record:
        raise HTTPException(status_code=404, detail="Çalışma bulunamadı.")
    return record


@app.get("/api/runs/{run_id}/screenshots/{filename}")
async def screenshot(run_id: str, filename: str):
    if not re.fullmatch(r"[a-f0-9]{32}", run_id) or not re.fullmatch(r"[a-zA-Z0-9_-]{1,40}\.png", filename):
        raise HTTPException(status_code=400, detail="Dosya adı geçersiz.")
    path = (settings.screenshots_dir / run_id / filename).resolve()
    base = (settings.screenshots_dir / run_id).resolve()
    if base not in path.parents or not path.is_file():
        raise HTTPException(status_code=404, detail="Ekran görüntüsü bulunamadı.")
    return FileResponse(path, media_type="image/png", filename=filename)


@app.get("/api/runs/{run_id}/export")
async def export_report(run_id: str, format: str = Query(default="json", pattern="^(json|csv|html)$")):
    record = store.get(run_id)
    if not record or "result" not in record:
        raise HTTPException(status_code=404, detail="Tamamlanmış rapor bulunamadı.")
    report = record["result"]
    if format == "csv":
        return PlainTextResponse(export_csv(report), media_type="text/csv; charset=utf-8",
                                 headers={"Content-Disposition": f'attachment; filename="{run_id}.csv"'})
    if format == "html":
        return HTMLResponse(export_html(report), headers={"Content-Disposition": f'attachment; filename="{run_id}.html"'})
    return JSONResponse(content=report, headers={"Content-Disposition": f'attachment; filename="{run_id}.json"'})


@app.get("/demo", response_class=HTMLResponse)
async def demo_page():
    return FileResponse(FRONTEND_DIR / "demo.html")


@app.get("/demo/catalog")
async def demo_catalog():
    return FileResponse(FRONTEND_DIR / "demo-catalog.html")


@app.get("/demo/verification-202", response_class=HTMLResponse)
async def demo_verification_202():
    """Controlled challenge fixture: 202 must remain BLOCKED without interaction."""
    return HTMLResponse(
        "<!doctype html><html lang='en'><head><title>Robot Check</title></head><body>"
        "<main><h1>Verify you are human</h1><p>Complete the security challenge before continuing.</p>"
        "<div id='captcha-widget'>CAPTCHA verification</div></main></body></html>", status_code=202,
    )


@app.get("/demo/normal-202", response_class=HTMLResponse)
async def demo_normal_202():
    """Controlled healthy fixture: meaningful rendered content with HTTP 202."""
    return HTMLResponse(
        "<!doctype html><html lang='en'><head><title>Demo Help Center</title></head><body>"
        "<main><h1>Welcome to the help center</h1><p>Find setup guides and product information for your account.</p>"
        "<a href='/demo'>Return to the local demo</a><button type='button' aria-label='Open help'>Help</button></main>"
        "</body></html>", status_code=202,
    )


@app.get("/demo/empty-202", response_class=HTMLResponse)
async def demo_empty_202():
    """Controlled thin-content fixture: 202 without evidence must not pass."""
    return HTMLResponse("<!doctype html><html><head></head><body></body></html>", status_code=202)


@app.get("/demo/redirected-202")
async def demo_redirected_202():
    """Redirect fixture used to confirm final URL and chain are retained."""
    return RedirectResponse("/demo/normal-202", status_code=302)

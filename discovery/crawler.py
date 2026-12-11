"""Low-frequency, same-origin Playwright crawler with rendered-page validation."""

from __future__ import annotations

import asyncio
import logging
import re
import time
from collections import deque
from typing import Any, Callable
from urllib.parse import urljoin

from playwright.async_api import async_playwright

from app.config import settings
from browser.page_validation import assess_page, classify_navigation_exception, collect_redirect_chain
from browser.safety import (
    UnsafeTarget,
    block_websocket,
    canonicalize,
    guarded_route,
    origin_of,
    redact_url,
    validate_url,
)
from browser.snapshot import snapshot_page

logger = logging.getLogger(__name__)


async def crawl_site(
    target_url: str,
    max_pages: int,
    max_depth: int,
    *,
    allow_demo_local: bool = False,
    progress: Callable[[dict[str, Any]], None] | None = None,
) -> dict[str, Any]:
    """Visit a bounded set of same-origin pages; stop expanding blocked documents."""
    start_url = validate_url(target_url, allow_localhost=allow_demo_local)
    allowed_origin = origin_of(start_url)
    pending = deque([(start_url, 0, None)])
    visited: set[str] = set()
    pages: list[dict[str, Any]] = []
    edges: list[dict[str, str]] = []
    errors: list[dict[str, str]] = []
    started = time.perf_counter()

    async with async_playwright() as playwright:
        browser = await playwright.chromium.launch(headless=True, args=["--disable-dev-shm-usage"])
        context = await browser.new_context(
            viewport={"width": 1440, "height": 960}, ignore_https_errors=False,
            service_workers="block",
        )
        await context.route(
            "**/*",
            lambda route: guarded_route(route, allowed_origin=allowed_origin, allow_demo_local=allow_demo_local),
        )
        await context.route_web_socket("**/*", block_websocket)
        page = await context.new_page()

        while pending and len(pages) < max_pages:
            url, depth, parent = pending.popleft()
            key = canonicalize(url)
            if key in visited:
                continue
            visited.add(key)
            if parent:
                edges.append({"from": redact_url(parent), "to": redact_url(key)})
            response = None
            try:
                response = await page.goto(key, wait_until="domcontentloaded", timeout=settings.navigation_timeout_ms)
                initial_element_count = await page.locator("*").count()
                try:
                    await page.wait_for_load_state("networkidle", timeout=1800)
                except Exception:
                    pass
                await page.wait_for_timeout(120)
                snap = await snapshot_page(page)
                snap["dynamic_element_delta"] = snap.get("element_count", 0) - initial_element_count
                snap["dynamic_content_detected"] = snap["dynamic_element_delta"] != 0
                status = response.status if response else None
                final_url = page.url or key
                redirects = await collect_redirect_chain(response)
                classification = assess_page(
                    status=status, requested_url=key, final_url=final_url,
                    snapshot=snap, redirects=redirects,
                )
                page_record = {
                    **snap,
                    "url": redact_url(key),
                    "requested_url": redact_url(key),
                    "final_url": redact_url(final_url),
                    "redirects": redirects,
                    "depth": depth,
                    "http_status": status,
                    "classification": classification,
                }
                pages.append(page_record)

                if classification["state"] == "site_error":
                    errors.append({"url": redact_url(key), "category": "site_error", "message": classification["summary"]})
                if classification["state"] == "ready" and depth < max_depth:
                    for link in snap.get("groups", {}).get("links", []):
                        href = link.get("href", "")
                        if not href:
                            continue
                        absolute = canonicalize(urljoin(final_url, href))
                        if origin_of(absolute) != allowed_origin or absolute in visited:
                            continue
                        try:
                            validate_url(absolute, allow_localhost=allow_demo_local)
                        except UnsafeTarget:
                            continue
                        if not any(item[0] == absolute for item in pending):
                            pending.append((absolute, depth + 1, key))
                if progress:
                    progress({
                        "pages_discovered": len(pages), "pages_queued": len(pending),
                        "current_url": redact_url(key), "page_state": classification["state"],
                    })
            except Exception as exc:
                classification = classify_navigation_exception(exc, key)
                logger.info("Discovery navigation failed for %s (%s)", redact_url(key), type(exc).__name__)
                errors.append({
                    "url": redact_url(key), "category": classification["category"],
                    "message": classification["summary"],
                })
                pages.append({
                    "url": redact_url(key), "requested_url": redact_url(key), "final_url": redact_url(page.url or key),
                    "redirects": [], "depth": depth, "http_status": None, "title": "", "headings": [],
                    "body_text": "", "element_count": 0, "groups": {}, "forms": [],
                    "accessibility_tree": "", "accessibility_nodes": [], "accessibility_role_counts": {},
                    "accessibility_summary": {"node_count": 0, "interactive_roles": 0, "named_interactive_roles": 0},
                    "classification": classification,
                })
                if progress:
                    progress({
                        "pages_discovered": len(pages), "pages_queued": len(pending),
                        "current_url": redact_url(key), "page_state": classification["state"],
                    })
            if pending and len(pages) < max_pages:
                await asyncio.sleep(settings.request_delay_seconds)

        await context.close()
        await browser.close()

    elements_count = sum(page.get("element_count", 0) for page in pages)
    return {
        "target_url": redact_url(start_url), "origin": allowed_origin, "pages": pages, "edges": edges,
        "errors": errors, "page_count": len(pages), "element_count": elements_count,
        "max_pages": max_pages, "max_depth": max_depth,
        "duration_ms": round((time.perf_counter() - started) * 1000, 1),
        "validation_summary": {
            state: sum(1 for page in pages if page.get("classification", {}).get("state") == state)
            for state in ("ready", "blocked", "site_error", "insufficient_evidence", "automation_error")
        },
    }

"""Classify a loaded document from its response and rendered evidence."""

from __future__ import annotations

import re
from typing import Any
from urllib.parse import urlsplit

from browser.safety import origin_of, redact_sensitive_text, redact_url


_CHALLENGE_PATTERNS = (
    re.compile(r"\b(?:robot check|recaptcha|hcaptcha)\b", re.I),
    re.compile(r"\bcaptcha\b.{0,100}\b(?:verification|challenge|required|solve|enter|complete|code)\b|\b(?:verification|challenge|required|solve|enter|complete|code)\b.{0,100}\bcaptcha\b", re.I),
    re.compile(r"\bverify (?:that )?you are (?:a )?human\b", re.I),
    re.compile(r"\b(?:not a robot|unusual traffic|automated requests?)\b", re.I),
    re.compile(r"\b(?:access denied|request blocked|security check|security challenge)\b", re.I),
    re.compile(r"\bautomated access (?:to|from)\b", re.I),
    re.compile(r"\b(?:complete|solve) (?:the )?(?:security )?(?:check|challenge|puzzle)\b", re.I),
    re.compile(r"\b(?:verify your browser|press and hold|one more step)\b", re.I),
    re.compile(r"\bwe just need to make sure you(?:'re| are) not a robot\b", re.I),
)
_GENERIC_TITLES = {"", "loading", "just a moment", "redirecting", "untitled"}
_ACCESS_STATUSES = {401, 403, 407, 429}


async def collect_redirect_chain(response) -> list[dict[str, Any]]:
    """Capture a bounded redirect chain for one browser navigation."""
    if response is None:
        return []
    chain = []
    request = response.request
    visited = 0
    while request is not None and visited < 10:
        try:
            request_response = await request.response()
            chain.append({
                "url": redact_url(request.url),
                "status": request_response.status if request_response else None,
            })
        except Exception:
            chain.append({"url": redact_url(request.url), "status": None})
        request = request.redirected_from
        visited += 1
    chain.reverse()
    return chain


def classify_navigation_exception(exc: Exception, requested_url: str) -> dict[str, Any]:
    """Separate target failures, blocked requests, missing evidence and automation faults."""
    message = redact_sensitive_text(str(exc))[:220]
    lowered = message.casefold()
    if "blockedbyclient" in lowered or "err_blocked_by_client" in lowered:
        state, category, reason = "blocked", "access_block", "guarded_navigation_aborted"
        summary = "Güvenlik sınırı nedeniyle navigasyon durduruldu."
    elif "timeout" in lowered:
        state, category, reason = "insufficient_evidence", "insufficient_evidence", "navigation_timeout"
        summary = "Sayfa zaman aşımında doğrulanamadı; tarama veya etkileşim sürdürülmedi."
    elif "net::err_" in lowered or "name_not_resolved" in lowered or "connection refused" in lowered:
        state, category, reason = "site_error", "site_error", "navigation_failed"
        summary = "Hedef sayfaya ağ üzerinden ulaşılamadı."
    else:
        state, category, reason = "automation_error", "automation_error", "browser_execution_failed"
        summary = "Tarayıcı otomasyonu sırasında beklenmeyen bir hata oluştu."
    return {
        "state": state, "category": category, "reason": reason, "summary": summary,
        "confidence": 0.9, "evidence": [f"Navigasyon hatası: {type(exc).__name__}", message],
        "requested_url": redact_url(requested_url), "final_url": redact_url(requested_url), "redirects": [],
    }


def assess_page(
    *,
    status: int | None,
    requested_url: str,
    final_url: str,
    snapshot: dict[str, Any],
    redirects: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Return a conservative page state; HTTP success alone is never sufficient."""
    redirects = redirects or []
    title = str(snapshot.get("title") or "").strip()
    body = str(snapshot.get("body_text") or "").strip()
    aria = str(snapshot.get("accessibility_tree") or "")
    headings = [str(item).strip() for item in snapshot.get("headings", []) if str(item).strip()]
    visible_groups = snapshot.get("groups") or {}
    visible_count = sum(
        1 for group_name in ("links", "buttons", "inputs")
        for elements in [visible_groups.get(group_name, [])]
        if isinstance(elements, list)
        for element in elements
        if isinstance(element, dict) and element.get("visible", True)
    )
    # The snapshotter stores these DOM markers in ``groups``. Accept the legacy
    # top-level shape too, so recorded external-site snapshots remain usable.
    indicators = snapshot.get("security_indicators") or visible_groups.get("security_indicators") or []
    searchable = " ".join((title, body, aria, final_url, " ".join(map(str, headings))))
    matches = [pattern.pattern for pattern in _CHALLENGE_PATTERNS if pattern.search(searchable)]
    try:
        final_parts = urlsplit(final_url)
    except ValueError:
        final_parts = urlsplit("")
    path_signal = bool(re.search(r"/(?:captcha|challenge|blocked|errors?/validatecaptcha)(?:/|$)", final_parts.path, re.I))
    response_chain = redirects or []
    evidence: list[str] = [
        f"HTTP durum kodu: {status if status is not None else 'yanıt yok'}",
        f"Başlık: {title[:160] if title else '(boş)'}",
        f"Son URL: {redact_url(final_url)}",
        f"Gövde metni: {len(body)} karakter; başlık öğesi: {len(headings)}; görünür etkileşimli öğe: {visible_count}",
    ]
    if response_chain:
        evidence.append(f"Yönlendirme zinciri: {' → '.join(str(item.get('url', '')) for item in response_chain[:8])}")
    if indicators:
        evidence.append(f"Görünür güvenlik doğrulama göstergesi: {len(indicators)}")
        marker_names = [
            f"#{item['id']}" if item.get("id") else f".{item['class']}" if item.get("class") else None
            for item in indicators if isinstance(item, dict)
        ]
        marker_names = [name for name in marker_names if name]
        if marker_names:
            evidence.append("Gösterge seçicileri: " + ", ".join(marker_names[:8]))

    if (status in _ACCESS_STATUSES or matches or path_signal or indicators):
        reason = "captcha_or_interstitial" if matches or path_signal or indicators else "access_status"
        if matches:
            evidence.append("Doğrulama/erişim engeli metni bulundu.")
        if path_signal:
            evidence.append("Son URL doğrulama veya engel yoluna yöneldi.")
        return {
            "state": "blocked", "category": "access_block", "reason": reason,
            "summary": "Güvenlik doğrulama göstergesi, CAPTCHA veya erişim engeli saptandı; etkileşim durduruldu.",
            "confidence": 0.99 if status in _ACCESS_STATUSES or indicators or matches else 0.92,
            "evidence": evidence, "requested_url": redact_url(requested_url),
            "final_url": redact_url(final_url), "redirects": response_chain,
        }

    try:
        crossed_origin = origin_of(final_url) != origin_of(requested_url)
    except ValueError:
        crossed_origin = True
    if crossed_origin:
        evidence.append("Son sayfanın origin bilgisi istenen sayfadan farklı.")
        return {
            "state": "blocked", "category": "access_block", "reason": "cross_origin_redirect",
            "summary": "İstek farklı alan adına yönlendi; bu origin dışına geçilmedi.",
            "confidence": 1.0, "evidence": evidence,
            "requested_url": redact_url(requested_url), "final_url": redact_url(final_url),
            "redirects": response_chain,
        }

    if status is not None and status >= 400:
        return {
            "state": "site_error", "category": "site_error", "reason": "http_error",
            "summary": f"Hedef sayfa HTTP {status} yanıtı verdi.", "confidence": 0.99,
            "evidence": evidence, "requested_url": redact_url(requested_url),
            "final_url": redact_url(final_url), "redirects": response_chain,
        }

    title_meaningful = title.casefold() not in _GENERIC_TITLES and len(title) >= 2
    content_signal = len(body) >= 60 or (bool(headings) and len(body) >= 25)
    structure_signal = bool(headings or visible_count or snapshot.get("landmarks", {}).get("main", 0))
    if status is not None and 200 <= status < 300 and title_meaningful and content_signal and structure_signal:
        evidence.extend([
            "Yanıt koduna ek olarak anlamlı başlık, görünür içerik ve sayfa yapısı doğrulandı.",
            f"Başlık doğrulandı: {title[:160]}",
        ])
        return {
            "state": "ready", "category": None, "reason": "rendered_content_verified",
            "summary": "Başlık, görünür içerik ve sayfa yapısı doğrulandı.", "confidence": 0.98,
            "evidence": evidence, "requested_url": redact_url(requested_url),
            "final_url": redact_url(final_url), "redirects": response_chain,
        }

    evidence.append("Sayfa başlığı, anlamlı gövde içeriği ve görünür yapı birlikte doğrulanamadı.")
    return {
        "state": "insufficient_evidence", "category": "insufficient_evidence",
        "reason": "rendered_content_unverified",
        "summary": "HTTP yanıtı alındı ancak gerçek hedef sayfanın yüklendiğini doğrulayacak içerik kanıtı yetersiz.",
        "confidence": 0.95, "evidence": evidence,
        "requested_url": redact_url(requested_url), "final_url": redact_url(final_url),
        "redirects": response_chain,
    }

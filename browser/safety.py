"""URL and browser request guards against unsafe destinations and redirects."""

from __future__ import annotations

import ipaddress
import re
import socket
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit


class UnsafeTarget(ValueError):
    """Raised when a target could address an unsupported or private network."""


def origin_of(url: str) -> str:
    parts = urlsplit(url)
    port = parts.port
    default = (parts.scheme == "http" and port in (None, 80)) or (parts.scheme == "https" and port in (None, 443))
    suffix = "" if default else f":{port}"
    return f"{parts.scheme.lower()}://{(parts.hostname or '').lower()}{suffix}"


def canonicalize(url: str) -> str:
    """Normalize a navigation URL while retaining meaningful query parameters."""
    parts = urlsplit(url)
    path = parts.path or "/"
    if path != "/":
        path = path.rstrip("/") or "/"
    return urlunsplit((parts.scheme.lower(), parts.netloc.lower(), path, parts.query, ""))


def redact_url(url: str) -> str:
    """Hide values for common credential and personal-data query parameters in reports."""
    try:
        parts = urlsplit(url)
        protected = re.compile(r"(?i)(token|secret|password|passwd|auth|authorization|session|cookie|key|api[_-]?key|email|user(name)?|code|signature|jwt|credential)")
        query = [(key, "[redacted]" if protected.search(key) else value) for key, value in parse_qsl(parts.query, keep_blank_values=True)]
        return urlunsplit((parts.scheme, parts.netloc, parts.path, urlencode(query, doseq=True), ""))
    except Exception:
        return "[URL redacted]"


def redact_sensitive_text(value: str) -> str:
    """Remove common visible credential patterns before persistence or external AI use."""
    value = re.sub(r"(?i)\b(password|passwd|token|secret|api[_-]?key|authorization)\s*[:=]\s*[^\s,;]+", r"\1=[redacted]", value)
    value = re.sub(r"\b[\w.+-]+@[\w.-]+\.[A-Za-z]{2,}\b", "[email redacted]", value)
    value = re.sub(r"\b(?:\d[ -]*?){13,19}\b", "[number redacted]", value)
    value = re.sub(r"https?://[^\s<>\"']+", lambda match: redact_url(match.group(0)), value)
    return value


def validate_url(url: str, *, allow_localhost: bool = False) -> str:
    """Validate HTTP(S) and resolve every host before a browser request is made."""
    try:
        parts = urlsplit(url)
        port = parts.port
    except ValueError as exc:
        raise UnsafeTarget("URL biçimi veya port numarası geçersiz.") from exc
    if parts.scheme not in {"http", "https"} or not parts.hostname:
        raise UnsafeTarget("Yalnızca tam HTTP veya HTTPS adresleri kabul edilir.")
    if parts.username or parts.password:
        raise UnsafeTarget("URL içinde kullanıcı adı veya parola bulunamaz.")
    if port is not None and not (1 <= port <= 65535):
        raise UnsafeTarget("Port aralığı geçersiz.")

    host = parts.hostname.rstrip(".").lower()
    if host == "localhost" or host.endswith(".localhost"):
        if allow_localhost:
            return canonicalize(url)
        raise UnsafeTarget("Yerel ağ hedeflerine istek gönderilmez.")
    try:
        literal = ipaddress.ip_address(host)
        addresses = [literal]
    except ValueError:
        try:
            answers = socket.getaddrinfo(host, port or (443 if parts.scheme == "https" else 80), type=socket.SOCK_STREAM)
            addresses = list({ipaddress.ip_address(answer[4][0]) for answer in answers})
        except (socket.gaierror, OSError, ValueError) as exc:
            raise UnsafeTarget("Hedef alan adı çözümlenemedi.") from exc
    for address in addresses:
        if address.is_loopback and allow_localhost:
            continue
        if not address.is_global:
            raise UnsafeTarget("Özel, yerel veya ayrılmış IP adreslerine istek gönderilmez.")
    return canonicalize(url)


async def guarded_route(route, *, allowed_origin: str, allow_demo_local: bool = False) -> None:
    """Block private-network requests and cross-origin top-level navigation."""
    request = route.request
    try:
        if request.method.upper() not in {"GET", "HEAD"}:
            await route.abort("blockedbyclient")
            return
        target = request.url
        target_origin = origin_of(target)
        if request.is_navigation_request() and target_origin != allowed_origin:
            await route.abort("blockedbyclient")
            return
        validate_url(target, allow_localhost=allow_demo_local and target_origin == allowed_origin)
    except UnsafeTarget:
        await route.abort("blockedbyclient")
        return
    await route.continue_()


async def block_websocket(websocket_route) -> None:
    """Close WebSockets so page scripts cannot send remote state-changing frames."""
    await websocket_route.close(code=1008, reason="Read-only discovery session")

"""Resolve locator hints with bounded, evidence-backed alternatives."""

from __future__ import annotations

from typing import Any

from playwright.async_api import Locator, Page


_MATCH_EVIDENCE_SCRIPT = r"""(el, expected) => {
  const normalize = value => String(value || '').trim().replace(/\s+/g, ' ').slice(0, 180);
  const tag = el.tagName.toLowerCase();
  const explicitRole = el.getAttribute('role') || '';
  let implicitRole = '';
  if (tag === 'a' && el.hasAttribute('href')) implicitRole = 'link';
  else if (tag === 'button' || ['button','submit','reset','image'].includes(el.type)) implicitRole = 'button';
  else if (tag === 'textarea') implicitRole = 'textbox';
  else if (tag === 'select') implicitRole = el.multiple ? 'listbox' : 'combobox';
  else if (tag === 'input') implicitRole = el.type === 'search' ? 'searchbox' :
    (['checkbox','radio'].includes(el.type) ? el.type :
    (['text','email','url','tel','number',''].includes(el.type) ? 'textbox' : ''));
  const linked = el.id ? document.querySelector(`label[for="${CSS.escape(el.id)}"]`) : null;
  const wrapping = el.closest('label');
  const labelledBy = (el.getAttribute('aria-labelledby') || '').split(/\s+/).filter(Boolean)
    .map(id => document.getElementById(id)?.innerText || document.getElementById(id)?.textContent || '')
    .filter(Boolean).join(' ');
  const valueName = ['button','submit','reset','image'].includes((el.type || '').toLowerCase()) ? (el.value || '') : '';
  const label = el.getAttribute('aria-label') || labelledBy || linked?.innerText || wrapping?.innerText ||
    valueName || el.getAttribute('title') || el.getAttribute('alt') || '';
  const text = el.innerText || el.getAttribute('aria-label') || el.getAttribute('title') || '';
  const names = [label, el.getAttribute('placeholder'), text].map(normalize).filter(Boolean);
  return (!expected.tag || tag === expected.tag) &&
    (!expected.role || (explicitRole || implicitRole) === expected.role) &&
    (!expected.name || names.includes(normalize(expected.name)));
}"""


async def _matches_evidence(locator: Locator, element: dict[str, Any], name: str) -> bool:
    """Require a unique candidate to retain its observed tag, role, and accessible name."""
    expected = {
        "tag": str(element.get("tag") or "").lower(),
        "role": str(element.get("role") or ""),
        "name": name,
    }
    try:
        return bool(await locator.evaluate(_MATCH_EVIDENCE_SCRIPT, expected))
    except Exception:
        return False


async def resolve_locator(page: Page, element: dict[str, Any], *, max_alternatives: int = 2) -> tuple[Locator | None, dict[str, Any] | None]:
    """Try the stored selector, then at most two unique role/text alternatives."""
    selector = element.get("selector")
    name = (element.get("accessible_name") or element.get("name") or element.get("text") or "").strip()
    role = element.get("role")
    tag = element.get("tag")
    attempts: list[tuple[str, Locator]] = []
    if selector:
        attempts.append((f"css:{selector}", page.locator(selector)))
    if role and name and max_alternatives >= 1:
        attempts.append((f"role:{role}[{name}]", page.get_by_role(role, name=name, exact=True)))
    elif tag == "input" and name and max_alternatives >= 1:
        attempts.append((f"placeholder:{name}", page.get_by_placeholder(name, exact=True)))
    if name and max_alternatives >= 2:
        if tag in {"input", "textarea"}:
            attempts.append((f"label:{name}", page.get_by_label(name, exact=True)))
        else:
            attempts.append((f"text:{name}", page.get_by_text(name, exact=True)))
    previous = f"css:{selector}" if selector else "unavailable"
    for index, (strategy, locator) in enumerate(attempts[: max_alternatives + 1]):
        try:
            count = await locator.count()
            if count == 1 and await locator.is_visible(timeout=750) and await _matches_evidence(locator, element, name):
                if index == 0:
                    return locator, None
                record = {"original": previous, "replacement": strategy, "evidence": ["Alternatif locator tek bir görünür öğeyle eşleşti."],
                          "decision": "recovered", "attempts": index}
                return locator, record
        except Exception:
            continue
    return None, {"original": previous, "replacement": None,
                  "evidence": ["Tekil ve görünür bir eşleşme kanıtlanamadı."],
                  "decision": "manual_review", "attempts": min(len(attempts), max_alternatives + 1)}

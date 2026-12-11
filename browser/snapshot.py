"""Extract visible, user-facing page structure and locator hints without actions."""

import re

from playwright.async_api import Page


SNAPSHOT_SCRIPT = r"""() => {
  const textOf = (el) => (el.innerText || el.getAttribute('aria-label') || el.getAttribute('title') || '').trim().replace(/\s+/g, ' ').slice(0, 180);
  const selectorOf = (el) => {
    const unique = (selector) => { try { return document.querySelectorAll(selector).length === 1; } catch (_) { return false; } };
    if (el.id) { const selector = '#' + CSS.escape(el.id); if (unique(selector)) return selector; }
    const testId = el.getAttribute('data-testid');
    if (testId) { const selector = `[data-testid="${CSS.escape(testId)}"]`; if (unique(selector)) return selector; }
    const name = el.getAttribute('name');
    if (name) { const selector = `${el.tagName.toLowerCase()}[name="${CSS.escape(name)}"]`; if (unique(selector)) return selector; }
    let node = el;
    const parts = [];
    while (node && node.nodeType === 1) {
      let part = node.tagName.toLowerCase();
      const siblings = node.parentElement ? [...node.parentElement.children].filter(item => item.tagName === node.tagName) : [];
      if (siblings.length > 1) part += `:nth-of-type(${siblings.indexOf(node) + 1})`;
      parts.unshift(part);
      const selector = parts.join(' > ');
      if (unique(selector)) return selector;
      node = node.parentElement;
    }
    return parts.join(' > ');
  };
  const labelOf = (el) => {
    const linked = el.id ? document.querySelector(`label[for="${CSS.escape(el.id)}"]`) : null;
    const wrapping = el.closest('label');
    const labelledBy = (el.getAttribute('aria-labelledby') || '').split(/\s+/).filter(Boolean)
      .map(id => document.getElementById(id)?.innerText || document.getElementById(id)?.textContent || '').filter(Boolean).join(' ');
    const alt = el.getAttribute('alt') || '';
    const valueName = ['button','submit','reset','image'].includes((el.type || '').toLowerCase()) ? (el.value || '') : '';
    return (el.getAttribute('aria-label') || labelledBy || linked?.innerText || wrapping?.innerText || valueName || el.getAttribute('title') || alt || '').trim().replace(/\s+/g, ' ').slice(0, 120);
  };
  const implicitRole = (el) => {
    if (el.getAttribute('role')) return el.getAttribute('role');
    if (el.tagName === 'A' && el.hasAttribute('href')) return 'link';
    if (el.tagName === 'BUTTON' || ['button','submit','reset','image'].includes(el.type)) return 'button';
    if (el.tagName === 'TEXTAREA') return 'textbox';
    if (el.tagName === 'SELECT') return el.multiple ? 'listbox' : 'combobox';
    if (el.tagName === 'INPUT') return el.type === 'search' ? 'searchbox' : (['checkbox','radio'].includes(el.type) ? el.type : (['text','email','url','tel','number',''].includes(el.type) ? 'textbox' : ''));
    return '';
  };
  const visible = (el) => !!(el.offsetWidth || el.offsetHeight || el.getClientRects().length);
  const pick = (el, kind) => ({
    kind, tag: el.tagName.toLowerCase(), role: implicitRole(el),
    text: textOf(el), name: labelOf(el) || el.getAttribute('placeholder') || textOf(el), id: el.id || '', selector: selectorOf(el),
    accessible_name: labelOf(el) || textOf(el),
    href: el.href || '', input_type: el.type || '', required: !!el.required, visible: visible(el),
    has_accessible_name: !!(labelOf(el) || textOf(el)),
    locator_hints: [
      ...(el.id ? [{strategy:'css', value:'#' + CSS.escape(el.id)}] : []),
      ...(el.getAttribute('data-testid') ? [{strategy:'testid', value:el.getAttribute('data-testid')}] : []),
      ...(el.getAttribute('role') || ['BUTTON','A'].includes(el.tagName) ? [{strategy:'role', value:el.getAttribute('role') || (el.tagName === 'BUTTON' ? 'button' : 'link'), name:labelOf(el) || textOf(el)}] : []),
      ...((labelOf(el) || textOf(el)) ? [{strategy:'text', value:(labelOf(el) || textOf(el)).slice(0,100)}] : [])
    ]
  });
  const selectors = {
    links: 'a[href]', buttons: 'button,[role="button"],input[type="button"],input[type="submit"],input[type="reset"],input[type="image"]',
    inputs: 'input:not([type="button"]):not([type="submit"]):not([type="reset"]):not([type="image"]),select,textarea,[contenteditable="true"]', forms: 'form', tables: 'table,[role="table"],[role="grid"]',
    dialogs: 'dialog,[role="dialog"],[aria-modal="true"]', menus: '[role="menu"],[role="navigation"]',
    filters: 'input[type="checkbox"],input[type="radio"],select,[role="combobox"]',
    search: 'input[type="search"],[role="search"] input,input[name*="search" i],input[aria-label*="search" i],input[placeholder*="search" i],input[placeholder*="ara" i]'
  };
  const groups = {};
  for (const [key, selector] of Object.entries(selectors)) groups[key] = [...document.querySelectorAll(selector)].filter(el => key === 'dialogs' || visible(el)).slice(0,100).map(el => pick(el,key));
  const labelText = (el) => `${labelOf(el)} ${textOf(el)} ${el.getAttribute('name') || ''} ${[...el.querySelectorAll('option')].map(option => option.innerText).join(' ')}`.toLocaleLowerCase();
  groups.sort_controls = [...document.querySelectorAll('select,button,[role="button"]')].filter(el => visible(el) && /\b(sort|order|relevance|price)\b|sıral|sirala|fiyata? göre/i.test(labelText(el))).slice(0,40).map(el => pick(el,'sort_controls'));
  groups.category_controls = [...document.querySelectorAll('select,input[type="checkbox"],input[type="radio"],[role="combobox"]')].filter(el => visible(el) && /\b(category|categories|department|brand|category|filter)\b|kategori|marka|süz|filtre/i.test(labelText(el))).slice(0,40).map(el => pick(el,'category_controls'));
  groups.security_indicators = [...document.querySelectorAll('iframe[src*="captcha" i],[id*="captcha" i],[class*="captcha" i],[data-sitekey],[id*="challenge" i],[class*="challenge" i],form[action*="captcha" i]')].filter(visible).slice(0,12).map(el => pick(el,'security_indicator'));
  const repeated = new Map();
  for (const container of [...document.querySelectorAll('main,section,ul,ol,[role="list"],[role="grid"]')].filter(visible).slice(0,120)) {
    const children = [...container.children].filter(visible);
    if (children.length < 2 || children.length > 80) continue;
    const groupsByShape = new Map();
    for (const child of children) {
      const classes = [...child.classList].sort().slice(0,4).join('.');
      const signature = `${child.tagName.toLowerCase()}${classes ? '.' + classes : ''}`;
      const rich = child.querySelector('a[href],button,img,[itemprop="price"],[itemprop="name"]');
      if (!rich) continue;
      if (!groupsByShape.has(signature)) groupsByShape.set(signature, []);
      groupsByShape.get(signature).push(child);
    }
    for (const [signature, nodes] of groupsByShape) {
      if (nodes.length < 2) continue;
      const key = `${selectorOf(container)}|${signature}`;
      if (!repeated.has(key)) repeated.set(key, {container:selectorOf(container), signature, count:nodes.length, examples:nodes.slice(0,8).map(node => pick(node,'repeated_item'))});
    }
  }
  const repeated_groups = [...repeated.values()].sort((a,b) => b.count-a.count).slice(0,16);
  const landmarks = {main:[...document.querySelectorAll('main,[role="main"]')].filter(visible).length,
    article:[...document.querySelectorAll('article,[itemtype*="Product" i]')].filter(visible).length,
    nav:[...document.querySelectorAll('nav,[role="navigation"]')].filter(visible).length};
  const forms = [...document.querySelectorAll('form')].filter(visible).map((form, index) => ({
    index, selector: selectorOf(form), action: form.getAttribute('action') || '', method: (form.getAttribute('method') || 'get').toLowerCase(),
    fields: [...form.querySelectorAll('input,select,textarea')].map(el => ({type:el.type || el.tagName.toLowerCase(), name:el.name || '', required:!!el.required, has_label:!!labelOf(el)})),
    submit_control_count: form.querySelectorAll('button[type="submit"],input[type="submit"],button:not([type])').length
  }));
  return {
    url: location.href, title: document.title || '', lang: document.documentElement.lang || '',
    heading_count: document.querySelectorAll('h1,h2,h3,h4,h5,h6').length,
    headings: [...document.querySelectorAll('h1,h2,h3')].slice(0,20).map(textOf),
    body_text: (document.body?.innerText || '').trim().replace(/\s+/g,' ').slice(0,2500),
    page_width: document.documentElement.scrollWidth, viewport_width: window.innerWidth,
    viewport_height: window.innerHeight, groups, forms, repeated_groups, landmarks,
    structured_product_markers: [...document.querySelectorAll('[itemtype*="Product" i],[itemprop="price"],[itemprop="offers"],[data-product]')].filter(visible).slice(0,30).map(el => ({selector:selectorOf(el), itemtype:el.getAttribute('itemtype') || '', itemprop:el.getAttribute('itemprop') || '', text:textOf(el)})),
    product_card_count: [...document.querySelectorAll('[data-product],[itemtype*="Product" i]')].filter(visible).length,
    product_detail_action_count: [...document.querySelectorAll('button,a,[role="button"]')].filter(visible).filter(el => /add to cart|buy now|product details|sepete ekle|satın al|ürün detay/i.test(labelText(el))).length,
    element_count: document.querySelectorAll('*').length
  };
}"""


async def snapshot_page(page: Page) -> dict:
    """Collect a bounded DOM and accessibility-oriented snapshot."""
    result = await page.evaluate(SNAPSHOT_SCRIPT)
    try:
        result["accessibility_tree"] = (await page.locator("body").aria_snapshot())[:7000]
    except Exception:
        result["accessibility_tree"] = ""
    from browser.safety import redact_sensitive_text
    nodes = []
    role_counts: dict[str, int] = {}
    for line in result["accessibility_tree"].splitlines():
        match = re.match(r"^\s*-\s+([a-z][a-z0-9_-]*)(?:\s+\"((?:[^\"\\]|\\.)*)\")?", line, re.I)
        if not match:
            continue
        role, name = match.group(1).lower(), match.group(2) or ""
        role_counts[role] = role_counts.get(role, 0) + 1
        nodes.append({"role": role, "name": redact_sensitive_text(name)[:160]})
        if len(nodes) >= 180:
            break
    result["accessibility_nodes"] = nodes
    result["accessibility_role_counts"] = role_counts
    result["accessibility_summary"] = {
        "node_count": sum(role_counts.values()),
        "interactive_roles": sum(role_counts.get(role, 0) for role in ("button", "link", "textbox", "searchbox", "combobox", "checkbox", "radio", "option", "tab")),
        "named_interactive_roles": sum(1 for node in nodes if node["role"] in {"button", "link", "textbox", "searchbox", "combobox", "checkbox", "radio", "option", "tab"} and node["name"]),
    }
    for key in ("title", "lang", "body_text", "accessibility_tree"):
        if isinstance(result.get(key), str):
            result[key] = redact_sensitive_text(result[key])
    result["headings"] = [redact_sensitive_text(text) for text in result.get("headings", [])]
    for group in result.get("groups", {}).values():
        for item in group:
            for key in ("text", "name"):
                if isinstance(item.get(key), str):
                    item[key] = redact_sensitive_text(item[key])
            if item.get("href"):
                from browser.safety import redact_url
                item["href"] = redact_url(item["href"])
    return result

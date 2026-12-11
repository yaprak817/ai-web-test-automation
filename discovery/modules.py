"""Evidence-led module discovery using rendered DOM and accessibility roles."""

from __future__ import annotations

import re
from typing import Any


_TEXT_SIGNALS = {
    "search": re.compile(r"\b(search|find|lookup|ara|arama|bul)\b", re.I),
    "category": re.compile(r"\b(category|categories|department|brand|filter)\b|kategori|marka|filtre|süz", re.I),
    "sort": re.compile(r"\b(sort|order|relevance|price)\b|sıral|sirala|fiyata? göre", re.I),
    "product": re.compile(r"\b(product|products|catalog|catalogue|price|sku|add to cart|buy now)\b|ürün|katalog|fiyat|sepete ekle|satın al", re.I),
    "price": re.compile(r"(?:[$€£]\s?\d|\d[\d,.]*\s?(?:USD|EUR|GBP|TRY|TL|₺))", re.I),
    "detail": re.compile(r"\b(add to cart|buy now|product details|quantity|sku)\b|sepete ekle|satın al|ürün detayı|adet", re.I),
}


def _page_url(page: dict[str, Any]) -> str:
    return str(page.get("url") or page.get("requested_url") or "")


def _all_elements(page: dict[str, Any], groups: tuple[str, ...]) -> list[dict[str, Any]]:
    result = []
    for key in groups:
        items = (page.get("groups") or {}).get(key, [])
        result.extend(item for item in items if isinstance(item, dict))
    return result


def _element_ref(page: dict[str, Any], element: dict[str, Any]) -> dict[str, Any]:
    return {
        "page_url": _page_url(page), "kind": element.get("kind", "element"),
        "tag": element.get("tag", ""), "role": element.get("role", ""),
        "name": element.get("accessible_name") or element.get("name") or element.get("text") or "",
        "selector": element.get("selector", ""), "href": element.get("href", ""),
    }


def discover_modules(crawl: dict[str, Any]) -> dict[str, Any]:
    """Detect common UI modules while retaining direct evidence and inference labels."""
    pages = crawl.get("pages", [])
    module_map: dict[str, dict[str, Any]] = {}
    page_text: dict[str, str] = {}
    page_module_ids: dict[str, list[str]] = {}
    accessibility_totals = {"node_count": 0, "interactive_roles": 0, "named_interactive_roles": 0}
    missing_accessible_names = []

    def add(
        page: dict[str, Any], module_id: str, name: str, purpose: str, *,
        source: str, confidence: float, evidence: list[str], elements: list[dict[str, Any]],
    ) -> None:
        url = _page_url(page)
        module = module_map.setdefault(module_id, {
            "id": module_id, "name": name, "purpose": purpose, "source": source,
            "confidence": confidence, "evidence": [], "page_urls": [], "elements": [],
            "verified_behavior": False,
        })
        if source == "observed":
            module["source"] = "observed"
            module["confidence"] = max(module["confidence"], confidence)
        else:
            module["confidence"] = max(module["confidence"], confidence)
        for statement in evidence:
            if statement not in module["evidence"]:
                module["evidence"].append(statement)
        if url and url not in module["page_urls"]:
            module["page_urls"].append(url)
        for element in elements:
            ref = _element_ref(page, element)
            if ref not in module["elements"] and len(module["elements"]) < 80:
                module["elements"].append(ref)
        page_module_ids.setdefault(url, [])
        if module_id not in page_module_ids[url]:
            page_module_ids[url].append(module_id)

    for page in pages:
        if (page.get("classification") or {}).get("state") not in (None, "ready"):
            continue
        url = _page_url(page)
        groups = page.get("groups") or {}
        aria_counts = page.get("accessibility_role_counts") or {}
        aria_nodes = page.get("accessibility_nodes") or []
        text = " ".join([
            str(page.get("title") or ""), str(page.get("body_text") or ""),
            " ".join(str(item) for item in page.get("headings", [])),
            str(page.get("accessibility_tree") or ""),
        ])
        page_text[url] = text
        summary = page.get("accessibility_summary") or {}
        for key in accessibility_totals:
            accessibility_totals[key] += int(summary.get(key, 0) or 0)

        controls = _all_elements(page, ("links", "buttons", "inputs", "filters", "search", "sort_controls", "category_controls"))
        for element in controls:
            if element.get("visible", True) and not element.get("has_accessible_name"):
                missing_accessible_names.append({"page_url": url, "selector": element.get("selector", ""),
                                                 "role": element.get("role", ""), "kind": element.get("kind", "")})

        search_elements = _all_elements(page, ("search",))
        search_roles = [node for node in aria_nodes if node.get("role") == "searchbox"]
        if search_elements or aria_counts.get("searchbox", 0):
            evidence = []
            if search_elements:
                evidence.append(f"DOM'da {len(search_elements)} görünür arama kontrolü bulundu.")
            if aria_counts.get("searchbox", 0):
                evidence.append(f"Erişilebilirlik ağacında {aria_counts['searchbox']} searchbox rolü bulundu.")
            add(page, "search", "Arama", "Arama sorgusu alanı gözlendi; sonuç doğruluğu iş kuralı gerektirir.",
                source="observed", confidence=0.99, evidence=evidence,
                elements=search_elements or [{"kind": "search", "role": "searchbox", "accessible_name": node.get("name", "")} for node in search_roles])

        category_elements = _all_elements(page, ("category_controls",))
        if category_elements:
            add(page, "category", "Kategori seçimi", "Kategori veya departman seçimine benzeyen kontroller gözlendi.",
                source="observed", confidence=0.96,
                evidence=[f"DOM kontrol etiketleri ve seçeneklerinde kategori sinyali olan {len(category_elements)} öğe bulundu."],
                elements=category_elements)

        filter_elements = _all_elements(page, ("filters",))
        if filter_elements:
            add(page, "filter", "Filtreleme", "Seçim veya filtre kontrolleri gözlendi; filtre sonucu iş kuralı gerektirir.",
                source="observed", confidence=0.96,
                evidence=[f"DOM'da {len(filter_elements)} görünür checkbox/radio/select/combobox kontrolü bulundu."],
                elements=filter_elements)

        sort_elements = _all_elements(page, ("sort_controls",))
        if sort_elements:
            add(page, "sorting", "Sıralama", "Sıralama seçimine benzeyen kontroller gözlendi.",
                source="observed", confidence=0.96,
                evidence=[f"DOM'da metin veya seçenekleri sıralama sinyali veren {len(sort_elements)} kontrol bulundu."],
                elements=sort_elements)

        table_elements = _all_elements(page, ("tables",))
        if table_elements:
            add(page, "table", "Tablo veya veri ızgarası", "HTML tablosu veya erişilebilir veri ızgarası gözlendi.",
                source="observed", confidence=0.99,
                evidence=[f"DOM'da {len(table_elements)} görünür table/table-role/grid öğesi bulundu."],
                elements=table_elements)

        repeated_groups = [group for group in page.get("repeated_groups", []) if int(group.get("count", 0)) >= 2]
        product_markers = page.get("structured_product_markers") or []
        product_text = bool(_TEXT_SIGNALS["product"].search(text))
        price_signal = bool(_TEXT_SIGNALS["price"].search(text)) or any(
            marker.get("itemprop") in {"price", "offers"} or marker.get("itemtype", "").lower().endswith("product")
            for marker in product_markers
        )
        # Require a product/listing token. A broad substring such as "item" also
        # matches common navigation classes like ``nav-item`` and creates false
        # product-list modules on ordinary page menus.
        product_groups = [group for group in repeated_groups if re.search(
            r"(?:^|[.\s_-])(?:product|products|book|books|catalogue|catalog|listing|result)(?:$|[.\s_-])",
            group.get("signature", ""), re.I,
        )]
        listing_evidence = []
        if product_groups:
            listing_evidence.append(f"DOM'da tekrar eden ürün/kart/listing biçimli {sum(int(group['count']) for group in product_groups)} öğe bulundu.")
        if product_markers:
            listing_evidence.append(f"Schema.org veya ürün/fiyat veri işaretleyicisi {len(product_markers)} öğede bulundu.")
        if product_text and price_signal and repeated_groups:
            listing_evidence.append("Ürün/fiyat metni ile tekrarlanan görünür içerik grubu birlikte gözlendi.")
        product_card_count = int(page.get("product_card_count", 0) or 0)
        is_listing = bool(product_groups or product_card_count >= 2 or (product_text and price_signal and repeated_groups))
        if is_listing:
            examples = [element for group in (product_groups or repeated_groups) for element in group.get("examples", [])]
            add(page, "product_listing", "Ürün veya içerik listesi", "Tekrarlanan kartlar veya yapısal ürün işaretleyicileriyle liste görünümü çıkarıldı.",
                source="observed" if product_groups or product_card_count >= 2 else "inferred",
                confidence=0.99 if product_groups or product_card_count >= 2 else 0.78,
                evidence=listing_evidence, elements=examples[:40] + product_markers[:20])

        detail_action = int(page.get("product_detail_action_count", 0) or 0) > 0
        single_product_schema = any("product" in marker.get("itemtype", "").lower() for marker in product_markers)
        detail_signal = not is_listing and (
            (bool(_TEXT_SIGNALS["detail"].search(text)) and price_signal)
            or (single_product_schema and (detail_action or price_signal))
        )
        if detail_signal:
            detail_elements = product_markers + _all_elements(page, ("buttons", "inputs"))
            add(page, "product_detail", "Ürün detayı", "Ürün/fiyat işaretleyicileri veya ürün eylemi ve fiyat bağlamı bulundu.",
                source="observed" if single_product_schema or detail_action else "inferred",
                confidence=0.98 if single_product_schema or detail_action else 0.73,
                evidence=[
                    f"Ürün yapısal işaretleyicisi {len(product_markers)} öğede bulundu." if product_markers
                    else "Fiyat sinyali ile ürün detayı/adet/satın alma ifadesi birlikte görüldü."
                ], elements=detail_elements[:20])

        if groups.get("links") or aria_counts.get("navigation", 0):
            add(page, "navigation", "Gezinme", "Sayfa bağlantıları ve gezinme landmark'ı gözlendi.",
                source="observed", confidence=0.99,
                evidence=[f"DOM'da {len(groups.get('links', []))} bağlantı ve erişilebilirlik ağacında {aria_counts.get('navigation', 0)} navigation rolü bulundu."],
                elements=_all_elements(page, ("links",))[:40])

    modules = list(module_map.values())
    for module in modules:
        module["relationships"] = [{"type": "appears_on", "page_url": url} for url in module["page_urls"]]
    relationships = [
        {"from": {"type": "page", "id": url}, "to": {"type": "module", "id": module_id},
         "type": "contains_observed_module"}
        for url, module_ids in page_module_ids.items() for module_id in module_ids
    ]
    for edge in crawl.get("edges", []):
        relationships.append({"from": {"type": "page", "id": edge.get("from", "")},
                              "to": {"type": "page", "id": edge.get("to", "")}, "type": "links_to"})

    all_text = " ".join(page_text.values())
    if any(term in all_text.lower() for term in ("cart", "checkout", "product", "sepet", "ürün", "fiyat")):
        site_type = {"name": "E-ticaret veya katalog", "confidence": 0.7, "evidence": ["Sayfa metninde ürün, sepet veya fiyat sinyali gözlendi."], "source": "inferred"}
    elif any(term in all_text.lower() for term in ("course", "lesson", "student", "kurs", "ders", "öğrenci")):
        site_type = {"name": "Eğitim platformu", "confidence": 0.7, "evidence": ["Sayfa metninde kurs veya ders sinyali gözlendi."], "source": "inferred"}
    elif any(term in all_text.lower() for term in ("dashboard", "admin", "analytics", "yönetim", "gösterge")):
        site_type = {"name": "Yönetim paneli", "confidence": 0.65, "evidence": ["Sayfa metninde yönetim veya analiz sinyali gözlendi."], "source": "inferred"}
    elif any((page.get("forms") for page in pages)) or any(term in all_text.lower() for term in ("about", "contact", "hakkımızda", "iletişim")):
        site_type = {"name": "Kurumsal veya içerik sitesi", "confidence": 0.55, "evidence": ["Form, iletişim veya kurumsal içerik sinyali gözlendi."], "source": "inferred"}
    else:
        site_type = {"name": "Belirsiz", "confidence": 0.35, "evidence": ["Gözlenen sinyaller kesin site türü sınıflandırması için yeterli değil."], "source": "inferred"}

    flows = []
    flow_titles = {
        "search": "Arama akışı", "category": "Kategori seçimi", "filter": "Filtreleme akışı",
        "sorting": "Sıralama akışı", "product_listing": "Ürün listesi inceleme", "product_detail": "Ürün detayı inceleme",
    }
    for module in modules:
        if module["id"] in flow_titles:
            flows.append({"name": flow_titles[module["id"]], "steps": ["Bileşeni incele", "Beklenen davranış için kabul ölçütünü doğrula"],
                          "confidence": module["confidence"], "evidence": module["evidence"],
                          "verified": False, "source": module["source"]})

    return {
        "mode": "rules", "ai_mode": {"requested": False, "used": "rules", "status": "active"},
        "site_type": site_type, "modules": modules, "relationships": relationships, "flows": flows,
        "observations": {
            "pages": len(pages), "elements": sum(int(page.get("element_count", 0) or 0) for page in pages),
            "dynamic_pages": sum(1 for page in pages if page.get("dynamic_content_detected")),
            "accessibility": accessibility_totals,
            "missing_accessible_names": missing_accessible_names,
            "page_validation": crawl.get("validation_summary", {}),
        },
        "limitations": [
            "Modül adları DOM ve erişilebilirlik sinyallerinden çıkarılır; iş kuralları veya beklenen sonuçlar değildir.",
            "Uzaktaki arama, filtre, sıralama ve form davranışı salt okunur güvenlik nedeniyle otomatik değiştirilmez.",
        ],
    }

"""Generate evidence-linked checks from modules observed on each page."""

from __future__ import annotations

from typing import Any
from urllib.parse import urlsplit

from discovery.modules import discover_modules


def _case(
    test_id: str,
    page: dict[str, Any],
    kind: str,
    module: str,
    name: str,
    purpose: str,
    expected: str,
    *,
    generation_reason: str,
    generation_evidence: list[str] | None = None,
    priority: str = "Medium",
    initial: str = "PENDING",
    note: str = "",
    elements: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    return {
        "id": test_id, "module": module, "name": name, "purpose": purpose,
        "preconditions": [f"Sayfa doğrulandı: {page.get('url', '')}"],
        "steps": ["Salt okunur sayfa kanıtını incele", "Gözlenen yapıyı kayıtlı locator ipuçlarıyla doğrula"],
        "expected": expected, "actual": "Henüz çalıştırılmadı", "priority": priority,
        "risk": "Low", "status": initial, "evidence": [], "url": page.get("url", ""),
        "kind": kind, "note": note, "duration_ms": 0,
        "elements": elements or [], "generation_reason": generation_reason,
        "generation_evidence": generation_evidence or [],
        "cause_category": None, "root_cause": None,
    }


def _initial_page_case(test_id: str, page: dict[str, Any]) -> dict[str, Any]:
    classification = page.get("classification") or {}
    state = classification.get("state")
    if state == "blocked":
        status, category = "BLOCKED", "access_block"
    elif state == "insufficient_evidence":
        status, category = "BLOCKED", "insufficient_evidence"
    elif state == "site_error":
        status, category = "FAIL", "site_error"
    elif state == "automation_error":
        status, category = "ERROR", "automation_error"
    else:
        status, category = "PENDING", None
    case = _case(
        test_id, page, "navigation", "Sayfa doğrulama", "Hedef sayfa içeriği doğrulanmalı",
        "Yanıt kodu, son URL, sayfa başlığı, görünür içerik ve sayfa yapısı birlikte kontrol edilir.",
        "Gerçek hedef sayfada anlamlı başlık, görünür içerik ve yapı bulunmalı; erişim engeli olmamalı.",
        generation_reason="Her ziyaret edilen sayfa için gerçek render edilmiş hedefi doğrulamak gerekir.",
        generation_evidence=(classification.get("evidence") or [f"Keşif URL'si: {page.get('url', '')}"]),
        priority="High", initial=status,
        note=classification.get("summary", ""),
    )
    if category:
        case["cause_category"] = category
        case["root_cause"] = {
            "category": category, "summary": classification.get("summary", "Sayfa doğrulanamadı."),
            "confidence": classification.get("confidence", 0.8),
            "evidence": classification.get("evidence", []), "reason": classification.get("reason", ""),
        }
        case["evidence"] = classification.get("evidence", [])
        case["actual"] = classification.get("summary", "Sayfa doğrulanamadı.")
    return case


def generate_cases(crawl: dict[str, Any], analysis: dict[str, Any] | None = None, *, demo: bool = False) -> list[dict[str, Any]]:
    """Create generic checks and behavior-specific plans only for observed modules."""
    cases = []
    seq = 1
    modules = (analysis or discover_modules(crawl)).get("modules", [])
    for page in crawl.get("pages", []):
        url = page.get("url", "")
        page_case = _initial_page_case(f"WEB-{seq:03}", page)
        cases.append(page_case)
        seq += 1
        if page_case["status"] != "PENDING":
            continue

        groups = page.get("groups", {})
        interactive = [item for group in ("links", "buttons", "inputs") for item in groups.get(group, [])]
        if interactive:
            cases.append(_case(
                f"WEB-{seq:03}", page, "ui", "Genel arayüz", "Gözlenen kontroller erişilebilir olmalı",
                "Keşif sırasında bulunan kontrollerin örneklerini sayfada yeniden bul.",
                f"{min(len(interactive), 12)} gözlenen kontrol örneği tekil ve görünür olmalı.",
                generation_reason="DOM'da görünür bağlantı, düğme veya alanlar keşfedildi.",
                generation_evidence=[f"Keşfedilen görünür kontrol sayısı: {len(interactive)}"],
                priority="Medium", note="En fazla 12 genel kontrol örneklenir.", elements=interactive[:12],
            ))
            cases[-1]["feature_id"] = "general_ui"
            seq += 1

        accessibility_nodes = page.get("accessibility_nodes", [])
        accessible_refs = [item for item in interactive if item.get("visible", True)]
        accessibility_count = int((page.get("accessibility_summary") or {}).get("interactive_roles", 0))
        if accessible_refs or accessibility_count:
            cases.append(_case(
                f"WEB-{seq:03}", page, "accessibility", "Erişilebilirlik", "Temel erişilebilir ad denetimi",
                "DOM ad ipuçlarını ve Playwright erişilebilirlik ağacını birlikte incele.",
                "Örneklenen görünür kontrollerin ve erişilebilirlik ağacındaki adlandırılmış rollerin ad sinyalleri raporlansın.",
                generation_reason="Sayfada DOM kontrolleri veya erişilebilirlik ağacında etkileşimli roller gözlendi.",
                generation_evidence=[f"DOM kontrol örneği: {len(accessible_refs)}; ARIA etkileşimli rolü: {accessibility_count}"],
                priority="Medium", elements=accessible_refs[:30],
            ))
            cases[-1]["feature_id"] = "accessibility"
            seq += 1
        else:
            cases.append(_case(
                f"WEB-{seq:03}", page, "accessibility", "Erişilebilirlik", "Etkileşimli ad kontrolü",
                "Keşifte erişilebilirlik ağacında incelenecek etkileşimli rol bulunmadı.",
                "Değerlendirilecek kontrol keşfedilirse erişilebilir adı bulunmalı.",
                generation_reason="Bu sayfada etkileşimli DOM veya ARIA rolü örneği gözlenmedi.",
                generation_evidence=["Etkileşimli DOM kontrolü ve erişilebilir rol sayısı sıfır."],
                priority="Low", initial="SKIP", note="Erişilebilirlik kontrolü için örnek bulunamadı.",
            ))
            cases[-1]["feature_id"] = "accessibility"
            seq += 1

        cases.append(_case(
            f"WEB-{seq:03}", page, "responsive", "Responsive görünüm", "Dar görünüm yatay taşma kontrolü",
            "Mobil görünümde belgenin yatay taşma miktarını ölç.",
            "Belge genişliği mobil viewport genişliğini aşmamalı.",
            generation_reason="Her doğrulanmış sayfanın dar viewport'ta temel taşma kontrolü yapılır.",
            generation_evidence=["DOM viewport ve documentElement genişlikleri karşılaştırılır."],
            priority="Low",
        ))
        cases[-1]["feature_id"] = "responsive"
        seq += 1

        if not groups.get("tables"):
            cases.append(_case(
                f"WEB-{seq:03}", page, "table", "Tablo", "Tablo etkileşimi",
                "Keşfedilen sayfada tablo olmadığından tablo kontrolü üretilemedi.",
                "Görünür tablo bileşeni bulunmalı.",
                generation_reason="Sayfa içeriği incelendi; tablo modülü sinyali yok.",
                generation_evidence=["DOM'da görünür tablo bulunmadı."], priority="Low",
                initial="SKIP", note="Keşif sırasında görünür tablo bulunmadı.",
            ))
            cases[-1]["feature_id"] = "table"
            seq += 1

        page_modules = [module for module in modules if url in module.get("page_urls", [])]
        for module in page_modules:
            module_id = module.get("id", "")
            refs = [item for item in module.get("elements", []) if item.get("page_url") == url]
            test_specs = {
                "search": ("Arama kontrolü görünürlüğü", "search_controls", "Arama alanı keşifte görünürdü; kayıtlı kontrolü yeniden doğrula."),
                "category": ("Kategori kontrolü görünürlüğü", "module_controls", "Kategori sinyali veren kontrol keşifte görünürdü."),
                "filter": ("Filtre kontrolü görünürlüğü", "module_controls", "Filtre kontrolü keşifte görünürdü."),
                "sorting": ("Sıralama kontrolü görünürlüğü", "module_controls", "Sıralama sinyali veren kontrol keşifte görünürdü."),
                "product_listing": ("Liste öğesi yapısı", "listing_structure", "Tekrarlanan liste öğeleri veya ürün işaretleyicileri görünür olmalı."),
                "product_detail": ("Ürün detayı işaretleyicileri", "module_controls", "Ürün detayı için keşfedilen yapısal işaretleyiciler görünür olmalı."),
                "table": ("Tablo veya veri ızgarası görünürlüğü", "table", "Keşfedilen tablo veya veri ızgarası görünür olmalı."),
            }
            if module_id not in test_specs:
                continue
            name, kind, expected = test_specs[module_id]
            cases.append(_case(
                f"WEB-{seq:03}", page, kind, module.get("name", module_id), name,
                module.get("purpose", "Keşfedilen modülün görünür yapısını doğrula."), expected,
                generation_reason=f"'{module.get('name', module_id)}' modülü DOM ve erişilebilirlik kanıtına göre tespit edildi.",
                generation_evidence=module.get("evidence", []), priority="Medium", elements=refs[:40],
            ))
            cases[-1]["feature_id"] = module_id
            seq += 1

            if module_id in {"search", "category", "filter", "sorting"} and not demo:
                behavior_name = {
                    "search": "Arama sonucu davranışı", "category": "Kategori sonucu davranışı",
                    "filter": "Filtre sonucu davranışı", "sorting": "Sıralama sonucu davranışı",
                }[module_id]
                cases.append(_case(
                    f"WEB-{seq:03}", page, "behavior_blocked", module.get("name", module_id), behavior_name,
                    "İşlev gözlendi; sonucun iş kuralı veya kabul ölçütü keşif verisinden çıkarılamaz.",
                    "Yetkili kabul ölçütü olmadan sonuç doğrulanmaz ve uzaktaki kontrol değiştirilmez.",
                    generation_reason=f"'{module.get('name', module_id)}' modülü bulundu, ancak doğru sonuç için iş kuralı verilmedi.",
                    generation_evidence=module.get("evidence", []), priority="Low", initial="BLOCKED",
                    note="Harici hedefte etkileşim çalıştırılmadı; sorgu/filtre/sıralama sonucu için açık kabul ölçütü gerekir.",
                ))
                cases[-1]["feature_id"] = module_id
                cases[-1]["cause_category"] = "insufficient_evidence"
                cases[-1]["root_cause"] = {
                    "category": "insufficient_evidence", "summary": "Beklenen iş sonucu veya güvenli test ölçütü tanımlanmadı.",
                    "confidence": 1.0, "evidence": module.get("evidence", []), "reason": "acceptance_criteria_missing",
                }
                seq += 1

        if page.get("forms"):
            cases.append(_case(
                f"WEB-{seq:03}", page, "form", "Form", "Form gönderim davranışı",
                "Form alanları bulundu; uzaktaki gönderim veri oluşturabilir veya değiştirebilir.",
                "Form gönderilmez; yetkili test verisi ve kabul ölçütü sağlanana kadar davranış doğrulanamaz.",
                generation_reason="DOM formu ve alanları keşfedildi; üretim/hedef durum değişikliği riski var.",
                generation_evidence=[f"Gözlenen form sayısı: {len(page['forms'])}"], priority="High",
                initial="BLOCKED", note="Form gönderimi güvenli salt okunur keşif kapsamında yapılmadı.",
            ))
            cases[-1]["feature_id"] = "form"
            cases[-1]["cause_category"] = "insufficient_evidence"
            cases[-1]["root_cause"] = {
                "category": "insufficient_evidence", "summary": "Gönderim testi için güvenli test verisi ve kabul ölçütü bulunmuyor.",
                "confidence": 1.0, "evidence": cases[-1]["generation_evidence"], "reason": "remote_submission_not_run",
            }
            seq += 1

    return cases


def generate_demo_cases(crawl: dict[str, Any]) -> list[dict[str, Any]]:
    """Add known-outcome interaction checks only for the bundled inert demo."""
    output = []
    seq = 1
    for page in crawl.get("pages", []):
        url = page.get("url", "")
        path = urlsplit(url).path.rstrip("/")
        if path == "/demo/catalog":
            specs = [
                ("demo_search", "Yerel katalog araması", "Terra sorgusu tek eşleşen ürünü göstermeli.", "Arama alanı ve üç başlangıç kartı kontrollü demo üzerinde gözlendi."),
                ("demo_filter_sort", "Yerel filtreleme ve sıralama", "Aydınlatma filtresi tek ürün göstermeli; fiyat sırası artan olmalı.", "Kategori ve sıralama kontrolleri kontrollü demo üzerinde gözlendi."),
                ("demo_dynamic", "Dinamik sonuç listesi", "Eşleşmeyen sorgu sıfır ürün ve sıfır sonuç sayısı göstermeli.", "Canlı sonuç sayacı ve tekrar oluşturulan liste DOM'u gözlendi."),
                ("demo_modal", "Ürün modalı", "Kart seçimi ayrıntı penceresini açmalı; kapatma düğmesi kapatmalı.", "Ürün kartları ile dialog semantiği kontrollü demo üzerinde gözlendi."),
            ]
        elif path == "/demo":
            specs = [("demo_form_validation", "Yerel form zorunlu alan doğrulaması",
                      "Boş demo formu HTML required doğrulamasında geçersiz kalmalı; ağ isteği gönderilmemeli.",
                      "Demo formunda required alanlar gözlendi; form submit ağ isteği üretmez.")]
        else:
            continue
        for kind, name, expected, evidence in specs:
            output.append({
                "id": f"DEMO-{seq:03}", "module": "controlled_demo", "name": name,
                "purpose": "Bilinen beklentili etkileşim yalnızca paketle gelen yerel demo üzerinde çalıştırılır.",
                "preconditions": [f"Yerel demo sayfası: {url}"],
                "steps": ["Yerel demo bileşenini kullan", "Gözlenen DOM sonucunu karşılaştır"],
                "expected": expected, "actual": "Henüz çalıştırılmadı", "priority": "Medium", "risk": "Low",
                "status": "PENDING", "evidence": [], "url": url, "kind": kind,
                "note": "Yalnızca sabit yerel demo hedefinde etkileşim izni var.", "duration_ms": 0,
                "generation_reason": "Paketle gelen yerel demo, güvenli bir bilinen davranış sonucu sağlar.",
                "generation_evidence": [evidence], "cause_category": None, "root_cause": None,
                "feature_id": kind,
            })
            seq += 1
    return output

"""Evidence-linked dynamic generation and report export behavior."""

from reporting.service import build_report, export_csv, export_html
from test_generator.generator import generate_cases


def test_unknown_search_and_forms_are_not_reported_as_pass():
    crawl = {"pages": [{"url": "https://example.com", "groups": {
        "links": [], "buttons": [], "inputs": [{"kind": "inputs", "tag": "input", "input_type": "search", "selector": "#q", "name": "Search", "has_accessible_name": True}],
        "search": [{"selector": "#q"}], "tables": [], "dialogs": [], "filters": []}, "forms": [{"index": 0}]}]}
    cases = generate_cases(crawl)
    assert any(case["status"] == "BLOCKED" and case["kind"] == "behavior_blocked"
               and case.get("feature_id") == "search" for case in cases)
    assert any(case["status"] == "BLOCKED" and case["kind"] == "form" for case in cases)
    assert any(case["status"] == "SKIP" and case["kind"] == "table" for case in cases)
    assert all(case["status"] != "PASS" for case in cases)


def test_discovered_modules_create_evidence_linked_dynamic_cases():
    page = {
        "url": "https://example.com/catalog", "title": "Product catalog",
        "body_text": "Browse products, filter by category and sort by price.",
        "groups": {
            "links": [], "buttons": [], "inputs": [
                {"kind": "inputs", "tag": "input", "input_type": "search", "selector": "#q",
                 "name": "Search products", "has_accessible_name": True, "visible": True},
            ],
            "search": [{"kind": "search", "tag": "input", "selector": "#q", "name": "Search products",
                        "role": "searchbox", "has_accessible_name": True, "visible": True}],
            "filters": [{"kind": "filters", "tag": "select", "selector": "#filter", "name": "Filter",
                         "has_accessible_name": True, "visible": True}],
            "category_controls": [{"kind": "category_controls", "tag": "select", "selector": "#category",
                                   "name": "Category", "role": "combobox", "visible": True}],
            "sort_controls": [{"kind": "sort_controls", "tag": "select", "selector": "#sort",
                               "name": "Sort by price", "role": "combobox", "visible": True}],
            "tables": [], "dialogs": [],
        },
        "repeated_groups": [{"signature": "article.product-card", "count": 3, "examples": [
            {"kind": "repeated_item", "tag": "article", "selector": "article.product-card", "name": "Vase", "visible": True},
        ]}],
        "structured_product_markers": [], "headings": ["Catalog"], "forms": [],
        "accessibility_nodes": [{"role": "searchbox", "name": "Search products"}],
        "accessibility_role_counts": {"searchbox": 1},
        "accessibility_summary": {"node_count": 1, "interactive_roles": 1, "named_interactive_roles": 1},
        "element_count": 30,
    }
    crawl = {"pages": [page], "page_count": 1, "element_count": 30, "edges": []}
    from ai_engine.analyzer import analyze_site
    analysis = analyze_site(crawl)
    module_ids = {module["id"] for module in analysis["modules"]}
    assert {"search", "category", "filter", "sorting", "product_listing"} <= module_ids
    cases = generate_cases(crawl, analysis)
    dynamic = [case for case in cases if case.get("feature_id") in module_ids]
    assert dynamic
    assert all(case.get("generation_reason") and case.get("generation_evidence") for case in dynamic)
    assert any(case["status"] == "BLOCKED" and case["kind"] == "behavior_blocked" for case in dynamic)


def test_navigation_list_items_are_not_misclassified_as_product_listing():
    from discovery.modules import discover_modules

    page = {
        "url": "https://example.com/dynamic-id", "title": "Dynamic ID",
        "body_text": "Click the button to test dynamic identifiers.",
        "groups": {"links": [{"kind": "links", "tag": "a", "text": "Home", "selector": "a"}]},
        "repeated_groups": [{"signature": "li.nav-item", "count": 2, "examples": [
            {"kind": "repeated_item", "tag": "li", "name": "Home", "selector": "li:nth-of-type(1)"},
            {"kind": "repeated_item", "tag": "li", "name": "Resources", "selector": "li:nth-of-type(2)"},
        ]}],
        "structured_product_markers": [], "product_card_count": 0,
        "product_detail_action_count": 0, "headings": ["Dynamic ID"], "forms": [],
        "classification": {"state": "ready"}, "accessibility_nodes": [],
        "accessibility_role_counts": {}, "accessibility_summary": {}, "element_count": 20,
    }
    result = discover_modules({"pages": [page], "edges": []})
    assert "navigation" in {module["id"] for module in result["modules"]}
    assert "product_listing" not in {module["id"] for module in result["modules"]}


def test_observed_tables_create_a_discoverable_module_and_test_case():
    from discovery.modules import discover_modules

    page = {
        "url": "https://example.com/table", "title": "Sortable data table",
        "body_text": "Sortable data table", "groups": {"tables": [
            {"kind": "tables", "tag": "table", "role": "", "name": "Company data",
             "accessible_name": "Company data", "selector": "table#company-data", "visible": True},
        ]},
        "classification": {"state": "ready"}, "headings": ["Sortable data table"],
        "forms": [], "element_count": 24,
    }
    crawl = {"pages": [page], "page_count": 1, "element_count": 24, "edges": []}
    analysis = discover_modules(crawl)
    cases = generate_cases(crawl, analysis)

    assert any(module["id"] == "table" and module["source"] == "observed" for module in analysis["modules"])
    table_case = next(case for case in cases if case.get("feature_id") == "table")
    assert table_case["kind"] == "table"
    assert table_case["status"] == "PENDING"


def test_csv_and_html_exports_are_created_without_raw_html_injection():
    crawl = {"page_count": 1, "element_count": 0, "pages": []}
    analysis = {"modules": [], "site_type": {"name": "Belirsiz", "confidence": .2}, "flows": [], "limitations": []}
    test_run = {"cases": [{"id": "T-1", "module": "ui", "name": "<script>alert(1)</script>",
                           "status": "FAIL", "actual": "<img src=x>", "expected": "ok", "duration_ms": 2}],
                "counts": {"PASS": 0, "FAIL": 1, "SKIP": 0, "BLOCKED": 0, "ERROR": 0}, "total": 1,
                "coverage_percent": 100, "pass_rate_percent": 0, "duration_ms": 2}
    report = build_report("abc", "https://example.com", crawl, analysis, test_run, [])
    csv_text = export_csv(report)
    html_text = export_html(report)
    assert "T-1" in csv_text
    assert "&lt;script&gt;" in html_text
    assert "<script>alert" not in html_text


def test_blocked_only_analysis_has_report_and_all_outcome_exports():
    crawl = {"page_count": 1, "element_count": 1, "pages": [{
        "url": "https://example.com/", "final_url": "https://example.com/", "http_status": 202,
        "classification": {"state": "blocked", "category": "access_block",
                            "summary": "Güvenlik doğrulama sayfası saptandı."},
        "groups": {"security_indicators": [{"id": "challenge-container"}]},
    }]}
    analysis = {"modules": [], "site_type": {"name": "Belirsiz", "confidence": .2}, "flows": [], "limitations": []}
    cases = [{"id": "WEB-001", "module": "validation", "name": "Sayfa doğrulama", "status": "BLOCKED",
              "actual": "Sayfa içeriği doğrulanamadı.", "expected": "İçerik doğrulanmalı.",
              "evidence": ["HTTP 202", "Son URL: https://example.com/"], "url": "https://example.com/"}]
    test_run = {"cases": cases, "counts": {"BLOCKED": 1}, "total": 1,
                "coverage_percent": 0, "pass_rate_percent": None, "duration_ms": 0}

    report = build_report("blocked-only", "https://example.com/", crawl, analysis, test_run, [])

    assert report["analysis_status"] == "BLOCKED"
    assert report["summary"]["PASS"] == report["summary"]["FAIL"] == 0
    assert report["summary"]["BLOCKED"] == 1
    assert report["coverage"]["not_executable_cases"] == 1
    assert "BLOCKED: 1" in export_html(report)
    assert "Güvenlik doğrulama sayfası saptandı." in export_html(report)
    assert "analysis_status" in export_csv(report)
    assert "BLOCKED" in export_csv(report)
    from reporting.service import export_json
    assert '"analysis_status": "BLOCKED"' in export_json(report)


def test_pending_cases_are_reported_as_not_run():
    crawl = {"page_count": 0, "element_count": 0, "pages": []}
    analysis = {"modules": [], "site_type": {"name": "Belirsiz", "confidence": .2}, "flows": [], "limitations": []}
    test_run = {"cases": [{"id": "T-1", "status": "PENDING", "name": "Belum çalıştı"}],
                "counts": {}, "total": 1, "coverage_percent": 0, "pass_rate_percent": None, "duration_ms": 0}

    report = build_report("not-run", "https://example.com/", crawl, analysis, test_run, [])

    assert report["test_run"]["cases"][0]["status"] == "NOT_RUN"
    assert report["summary"]["NOT_RUN"] == 1
    assert report["coverage"]["not_executable_cases"] == 1

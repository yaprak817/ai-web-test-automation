"""Unique fallback matching and manual-review behavior."""

import asyncio

from self_healing.locator import resolve_locator


class FakeLocator:
    def __init__(self, count, evidence_matches=True):
        self._count = count
        self._evidence_matches = evidence_matches

    async def count(self):
        return self._count

    async def is_visible(self, timeout=750):
        return self._count == 1

    async def evaluate(self, expression, argument=None):
        return self._evidence_matches


class FakePage:
    def locator(self, selector):
        return FakeLocator(0)

    def get_by_role(self, role, name, exact=True):
        return FakeLocator(0)

    def get_by_placeholder(self, name, exact=True):
        return FakeLocator(1 if name == "Ürün ara" else 0)

    def get_by_label(self, name, exact=True):
        return FakeLocator(0)

    def get_by_text(self, name, exact=True):
        return FakeLocator(0)


def test_stale_css_locator_recovers_to_unique_placeholder():
    element = {"selector": "#old-search", "tag": "input", "name": "Ürün ara", "input_type": "search"}
    locator, record = asyncio.run(resolve_locator(FakePage(), element))
    assert locator is not None
    assert record["decision"] == "recovered"
    assert record["replacement"] == "placeholder:Ürün ara"


def test_ambiguous_locator_requires_manual_review():
    class Ambiguous(FakePage):
        def get_by_placeholder(self, name, exact=True):
            return FakeLocator(2)
    locator, record = asyncio.run(resolve_locator(Ambiguous(), {"selector": "#missing", "tag": "input", "name": "Ürün ara"}))
    assert locator is None
    assert record["decision"] == "manual_review"


def test_unique_css_locator_for_wrong_element_is_rejected_and_healed():
    class CollisionPage(FakePage):
        def locator(self, selector):
            return FakeLocator(1, evidence_matches=False)

        def get_by_role(self, role, name, exact=True):
            return FakeLocator(1, evidence_matches=True)

    element = {"selector": "#stale-but-unique", "tag": "button", "role": "button", "name": "Save"}
    locator, record = asyncio.run(resolve_locator(CollisionPage(), element))
    assert locator is not None
    assert record["decision"] == "recovered"
    assert record["replacement"] == "role:button[Save]"

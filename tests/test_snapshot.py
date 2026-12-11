"""Browser snapshot regressions for native HTML control naming."""

import asyncio

from playwright.async_api import async_playwright

from browser.snapshot import snapshot_page


def test_submit_input_value_is_a_name_and_not_counted_twice():
    async def inspect_snapshot():
        async with async_playwright() as playwright:
            browser = await playwright.chromium.launch(headless=True, args=["--disable-dev-shm-usage"])
            try:
                page = await browser.new_page()
                await page.set_content('<form><input id="username" aria-label="Username"><input id="login" type="submit" value="Login"></form>')
                snapshot = await snapshot_page(page)
                button = next(item for item in snapshot["groups"]["buttons"] if item.get("id") == "login")
                field_ids = {item.get("id") for item in snapshot["groups"]["inputs"]}
                return button, field_ids
            finally:
                await browser.close()

    button, field_ids = asyncio.run(inspect_snapshot())
    assert button["accessible_name"] == "Login"
    assert button["has_accessible_name"] is True
    assert "login" not in field_ids
    assert "username" in field_ids

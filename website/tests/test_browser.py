#!/usr/bin/env python3
"""Browser tests of the website: the static site (served from a sub-folder and opened from disk: every page without
errors or sideways scrolling, the menus by keyboard, the language choice, the lightbox, tabs, copy buttons, the pricing
switch, content without JavaScript, reduced motion) and the build with accounts (the account pages against the mock
accounts API, the pricing page, the language switch, the phone width).

They need Playwright (pip install playwright) and a Chromium (see tests/browser.py) and are skipped without them.

    PLAYWRIGHT_BROWSERS_PATH=/opt/pw-browsers python3 website/tests/test_browser.py
"""
from __future__ import annotations

import json
import re
import sys
import unittest
import urllib.request
from contextlib import ExitStack
from pathlib import Path

TESTS = Path(__file__).resolve().parent
sys.path.insert(0, str(TESTS))

from browser import HAVE_PLAYWRIGHT, browser, served_site, static_site  # noqa: E402

PASSWORD = "follow-spot-77"
TIMEOUT = 10_000


def _launches() -> bool:
    """Whether a Chromium can actually be started here."""
    if not HAVE_PLAYWRIGHT:
        return False
    try:
        with browser():
            return True
    except Exception:  # noqa: BLE001 - any launch failure means: skip
        return False


CAN_RUN = _launches()


@unittest.skipUnless(CAN_RUN, "needs Playwright and a Chromium")
class AccountFlowTests(unittest.TestCase):
    """The whole account life cycle in a real browser."""

    @classmethod
    def setUpClass(cls) -> None:
        cls.stack = ExitStack()
        cls.base = cls.stack.enter_context(served_site())
        cls.chromium = cls.stack.enter_context(browser())

    @classmethod
    def tearDownClass(cls) -> None:
        cls.stack.close()

    def setUp(self) -> None:
        urllib.request.urlopen(urllib.request.Request(self.base + "__mock/reset", method="POST"))
        self.context = self.chromium.new_context(viewport={"width": 1280, "height": 900}, locale="en-GB")
        self.context.set_default_timeout(TIMEOUT)
        self.page = self.context.new_page()
        self.errors: list[str] = []
        self.page.on("pageerror", lambda error: self.errors.append(str(error)))
        self.page.on("console", lambda m: self.errors.append(m.text) if m.type == "error" and
                     "Failed to load resource" not in m.text else None)  # API errors the tests provoke

    def tearDown(self) -> None:
        self.context.close()
        self.assertEqual(self.errors, [])

    def outbox(self) -> list[dict]:
        return json.loads(urllib.request.urlopen(self.base + "__mock/outbox").read())

    def visible(self, selector: str):
        locator = self.page.locator(selector)
        locator.first.wait_for(state="visible")
        return locator.first

    def sign_up(self, email: str, plan: str = "") -> None:
        query = f"?plan={plan}&billing=yearly" if plan else ""
        self.page.goto(self.base + "account/signup/" + query)
        form = self.visible('[data-form="signup"]')
        form.locator('[name="name"]').fill("Alex Rigger")
        form.locator('[name="email"]').fill(email)
        form.locator('[name="password"]').fill(PASSWORD)
        form.locator('[name="acceptTerms"]').check()
        form.locator('button[type="submit"]').click()
        self.visible('[data-view="signup"] [data-step="sent"]')

    def verify_last_link(self) -> None:
        link = self.outbox()[-1]["link"]
        self.assertIn("/account/verify/#token=", link)
        self.page.goto(link)
        self.visible('[data-view="verify"] [data-step="done"]')
        self.assertNotIn("token=", self.page.url)  # the token leaves the address bar

    def sign_in(self, email: str, password: str = PASSWORD, query: str = "") -> None:
        self.page.goto(self.base + "account/signin/" + query)
        form = self.visible('[data-form="signin"]')
        form.locator('[name="email"]').fill(email)
        form.locator('[name="password"]').fill(password)
        form.locator('button[type="submit"]').click()

    def test_life_cycle(self) -> None:
        self.sign_up("alex@example.org", plan="studio")
        self.verify_last_link()
        self.sign_in("alex@example.org")
        self.page.wait_for_url(re.compile(r"/account/$"))
        self.assertEqual(self.visible('[data-user="name"]').inner_text(), "Alex Rigger")
        self.assertIn("Studio", self.visible("[data-waitlist]").inner_text())
        # The navigation shows the signed-in state.
        self.assertIn("Alex", self.page.locator("[data-account-link]").first.inner_text())

        # Joining another waiting list from the pricing page.
        self.page.goto(self.base + "pricing/")
        self.page.locator('[data-billing-switch] [data-billing="monthly"]').click()
        self.page.locator('[data-plan-action="pro"]').click()
        self.page.locator("[data-toast]").wait_for(state="visible")
        self.page.goto(self.base + "account/")
        waitlist = self.visible("[data-waitlist]").inner_text()
        self.assertIn("Pro", waitlist)
        self.assertIn("Studio", waitlist)

        # Profile.
        profile = self.page.locator('[data-form="profile"]')
        profile.locator('[name="name"]').fill("Alexandra")
        profile.locator('button[type="submit"]').click()
        self.page.wait_for_function("document.querySelector('[data-user=\"name\"]').textContent === 'Alexandra'")

        # Export: a JSON file with the account.
        with self.page.expect_download() as download:
            self.page.locator('[data-action="export"]').click()
        exported = json.loads(Path(download.value.path()).read_text(encoding="utf-8"))
        self.assertEqual(exported["user"]["email"], "alex@example.org")

        # Delete, with a wrong password first.
        self.page.locator('[data-action="delete"]').click()
        dialog = self.visible("[data-delete-dialog]")
        dialog.locator('[name="password"]').fill("not-my-password")
        dialog.locator('button[type="submit"]').click()
        self.visible('[data-delete-dialog] [data-field-error="password"]')
        dialog.locator('[name="password"]').fill(PASSWORD)
        dialog.locator('button[type="submit"]').click()
        self.visible('[data-view="deleted"]')
        self.sign_in("alex@example.org")
        self.assertIn("password", self.visible('[data-form="signin"] [data-form-error]').inner_text().lower())

    def test_sign_in_errors(self) -> None:
        self.sign_up("sam@example.org")
        self.sign_in("sam@example.org")
        error = self.visible('[data-form="signin"] [data-form-error]')
        self.assertIn("confirm", error.inner_text().lower())
        self.verify_last_link()
        self.sign_in("sam@example.org", "wrong-password-1")
        self.assertIn("password", self.visible('[data-form="signin"] [data-form-error]').inner_text().lower())

    def test_client_side_validation(self) -> None:
        self.page.goto(self.base + "account/signup/")
        form = self.visible('[data-form="signup"]')
        form.locator('[name="email"]').fill("not-an-address")
        form.locator('[name="password"]').fill("short")
        form.locator('button[type="submit"]').click()
        self.page.locator('[data-form="signup"] [aria-invalid="true"]').first.wait_for()
        self.assertEqual(self.outbox(), [])  # nothing reached the server

    def test_bad_verify_and_reset_links(self) -> None:
        self.page.goto(self.base + "account/verify/?token=nonsense")
        self.visible('[data-view="verify"] [data-step="bad-link"]')
        self.page.goto(self.base + "account/reset/?token=nonsense")
        form = self.visible('[data-form="reset"]')
        form.locator('[name="password"]').fill("brand-new-pass-1")
        form.locator('button[type="submit"]').click()
        self.visible('[data-view="reset"] [data-step="bad-link"]')

    def test_password_reset(self) -> None:
        self.sign_up("kim@example.org")
        self.verify_last_link()
        self.page.goto(self.base + "account/forgot/")
        form = self.visible('[data-form="forgot"]')
        form.locator('[name="email"]').fill("kim@example.org")
        form.locator('button[type="submit"]').click()
        self.visible('[data-view="forgot"] [data-step="sent"]')
        link = self.outbox()[-1]["link"]
        self.assertIn("/account/reset/#token=", link)
        self.page.goto(link)
        form = self.visible('[data-form="reset"]')
        form.locator('[name="password"]').fill("brand-new-pass-1")
        form.locator('button[type="submit"]').click()
        self.visible('[data-view="reset"] [data-step="done"]')
        self.sign_in("kim@example.org", "brand-new-pass-1")
        self.page.wait_for_url(re.compile(r"/account/$"))

    def test_signed_out_dashboard_goes_to_sign_in(self) -> None:
        self.page.goto(self.base + "account/")
        self.visible('[data-form="signin"]')

    def test_language_switch(self) -> None:
        self.page.goto(self.base + "pricing/")
        self.assertEqual(self.page.locator("html").get_attribute("lang"), "en")
        self.page.locator('[data-set-lang="ru"]').first.click()
        self.assertEqual(self.page.locator("html").get_attribute("lang"), "ru")
        self.assertTrue(self.page.title().startswith("Тарифы"))
        self.page.goto(self.base)
        self.assertEqual(self.page.locator("html").get_attribute("lang"), "ru")  # remembered
        self.page.goto(self.base + "?lang=en")
        self.assertEqual(self.page.locator("html").get_attribute("lang"), "en")

    def fail_next(self, path: str, status: int, error: str) -> None:
        """Makes the mock API answer the next call of `path` with that status and error code."""
        body = json.dumps({"path": path, "status": status, "error": error}).encode()
        urllib.request.urlopen(urllib.request.Request(self.base + "__mock/fail", data=body, method="POST"))

    def test_verify_link_survives_a_server_fault(self) -> None:
        # A fault of the server is not a broken link: the page offers to try the same link again.
        self.sign_up("noor@example.org")
        link = self.outbox()[-1]["link"]
        self.fail_next("/auth/verify", 503, "unavailable")
        self.page.goto(link)
        retry = self.visible('[data-view="verify"] [data-step="retry"]')
        self.assertIn("server", retry.inner_text().lower())
        self.assertTrue(self.page.locator('[data-view="verify"] [data-step="bad-link"]').is_hidden())
        retry.locator('[data-action="retry"]').click()
        self.visible('[data-view="verify"] [data-step="done"]')

    def test_unknown_server_error_code_reads_as_a_server_fault(self) -> None:
        self.fail_next("/me", 500, "internal")
        self.page.goto(self.base + "account/")
        error = self.visible('[data-dash-state="error"]')
        self.assertIn("server could not handle", error.inner_text().lower())

    def test_sign_in_with_a_plan_reports_a_failed_join(self) -> None:
        self.sign_up("ola@example.org")
        self.verify_last_link()
        self.fail_next("/me/plan", 500, "internal")
        self.sign_in("ola@example.org", query="?plan=pro&billing=yearly")
        self.page.wait_for_url(re.compile(r"/account/$"))
        toast = self.visible("[data-toast]").inner_text().lower()
        self.assertIn("did not work", toast)
        self.assertNotIn("you are on the waiting list", toast)
        self.visible('[data-dash-state="ready"]')
        self.assertEqual((self.page.locator("[data-waitlist]").text_content() or "").strip(), "")

    def test_signed_in_visitor_following_a_plan_link_joins(self) -> None:
        self.sign_up("ivo@example.org")
        self.verify_last_link()
        self.sign_in("ivo@example.org")
        self.page.wait_for_url(re.compile(r"/account/$"))
        self.page.goto(self.base + "account/signup/?plan=studio&billing=monthly")
        self.page.wait_for_url(re.compile(r"/account/$"))
        self.assertIn("Studio", self.visible("[data-waitlist] li").inner_text())
        self.assertNotIn("joined", self.page.url)  # a reload does not repeat the message

    def test_pricing_shows_an_entry_of_the_other_period(self) -> None:
        self.sign_up("eli@example.org", plan="pro")  # yearly
        self.verify_last_link()
        self.sign_in("eli@example.org")
        self.page.wait_for_url(re.compile(r"/account/$"))
        self.page.goto(self.base + "pricing/?billing=monthly")
        status = self.page.locator('.plan[data-plan="pro"] [data-plan-status]')
        self.page.wait_for_function(
            "document.querySelector('.plan[data-plan=\"pro\"] [data-plan-status]').textContent.length > 0")
        self.assertIn("yearly", status.inner_text())
        self.page.locator('[data-billing-switch] [data-billing="yearly"]').click()
        self.assertEqual(self.page.locator('[data-plan-action="pro"]').get_attribute("aria-disabled"), "true")

    def test_sign_up_picker_follows_the_billing_period(self) -> None:
        self.page.goto(self.base + "account/signup/?plan=pro&billing=yearly")
        pick = self.visible("[data-plan-pick]")
        self.assertIn("€23.20/mo", pick.inner_text())
        self.page.locator('[data-signup-billing] [data-billing="monthly"]').click()
        self.assertIn("€29/mo", pick.inner_text())
        self.assertNotIn("€23.20", pick.inner_text())

    def test_billing_switch(self) -> None:
        self.page.goto(self.base + "pricing/")
        card = self.page.locator('.plan[data-plan="pro"]')
        self.assertIn("€29", card.inner_text())
        self.page.locator('[data-billing-switch] [data-billing="yearly"]').click()
        self.assertIn("€23.20", card.inner_text())
        self.assertIn("billing=yearly", card.locator("[data-plan-action]").get_attribute("href") or "")


@unittest.skipUnless(CAN_RUN, "needs Playwright and a Chromium")
class LayoutTests(unittest.TestCase):
    """Every page at phone width, in both languages and both themes: no horizontal scroll, no script errors."""

    PAGES = ("", "pricing/", "download/", "privacy/", "terms/", "imprint/", "account/signin/", "account/signup/",
             "account/forgot/", "account/reset/?token=x", "account/verify/?token=x")

    def test_no_horizontal_scroll(self) -> None:
        with served_site() as base, browser() as chromium:
            for scheme in ("light", "dark"):
                for lang in ("ru", "en"):
                    context = chromium.new_context(viewport={"width": 390, "height": 844}, color_scheme=scheme)
                    page = context.new_page()
                    errors: list[str] = []
                    page.on("pageerror", lambda error, errors=errors: errors.append(str(error)))
                    for path in self.PAGES:
                        with self.subTest(page=path, lang=lang, scheme=scheme):
                            joiner = "&" if "?" in path else "?"
                            page.goto(f"{base}{path}{joiner}lang={lang}")
                            overflow = page.evaluate(
                                "document.documentElement.scrollWidth - document.documentElement.clientWidth")
                            self.assertLessEqual(overflow, 0)
                            self.assertEqual(errors, [])
                    context.close()

    def test_keyboard_reaches_the_menu(self) -> None:
        with served_site() as base, browser() as chromium:
            context = chromium.new_context(viewport={"width": 390, "height": 844})
            page = context.new_page()
            page.goto(base + "?lang=en")
            page.keyboard.press("Tab")
            self.assertEqual(page.evaluate("document.activeElement.getAttribute('href')"), "#main")
            toggle = page.locator(".gn [aria-expanded]").first
            toggle.focus()
            page.keyboard.press("Enter")
            self.assertEqual(toggle.get_attribute("aria-expanded"), "true")
            # The open menu is opaque: the page must not show through its links.
            background = page.evaluate("getComputedStyle(document.querySelector('.gn-links')).backgroundColor")
            self.assertRegex(background, r"^rgb\(", background)
            page.keyboard.press("Escape")
            self.assertEqual(toggle.get_attribute("aria-expanded"), "false")
            context.close()


#: Markup of the shared components (as website/README.md documents it), put into a built page so the tests exercise
#: the script whatever the page writers chose to use.
COMPONENTS = """
<section class="section" id="components-test"><div class="wrap">
<ul class="gallery">
  <li><figure><a href="../img/{a}" data-lightbox="t"><img src="../img/{a}" alt="Первая" data-en-alt="First" width="16" height="9"></a>
    <figcaption><span lang="ru">Первая картинка</span><span lang="en">The first picture</span></figcaption></figure></li>
  <li><figure><a href="../img/{b}" data-lightbox="t"><img src="../img/{b}" alt="Вторая" data-en-alt="Second" width="16" height="9"></a>
    <figcaption><span lang="ru">Вторая картинка</span><span lang="en">The second picture</span></figcaption></figure></li>
</ul>
<div class="tabs" data-tabs>
  <div class="tab-list" role="tablist" aria-label="Вкладки" data-en-aria-label="Tabs">
    <button type="button" role="tab" id="t-one" aria-controls="p-one" aria-selected="true"><span lang="ru">Один</span><span lang="en">One</span></button>
    <button type="button" role="tab" id="t-two" aria-controls="p-two" aria-selected="false"><span lang="ru">Два</span><span lang="en">Two</span></button>
  </div>
  <div class="tab-panel" role="tabpanel" id="p-one" aria-labelledby="t-one"><h3 class="tab-title"><span lang="ru">Один</span><span lang="en">One</span></h3><p><span lang="ru">Первая панель</span><span lang="en">First panel</span></p></div>
  <div class="tab-panel" role="tabpanel" id="p-two" aria-labelledby="t-two"><h3 class="tab-title"><span lang="ru">Два</span><span lang="en">Two</span></h3><p><span lang="ru">Вторая панель</span><span lang="en">Second panel</span></p></div>
</div>
<div class="codeblock"><pre><code id="code-test">candela render stages/scene.mvr --out frame.png</code></pre>
  <button class="copy" type="button" data-copy="#code-test"><span lang="ru">Копировать</span><span lang="en">Copy</span></button>
  <span class="copy-state" role="status" aria-live="polite" data-copy-state></span></div>
</div></section>
"""


@unittest.skipUnless(CAN_RUN, "needs Playwright and a Chromium")
class StaticSiteTests(unittest.TestCase):
    """The static build, served from a sub-folder of a plain file server and opened straight from disk."""

    @classmethod
    def setUpClass(cls) -> None:
        cls.stack = ExitStack()
        cls.base, cls.dist = cls.stack.enter_context(static_site())
        cls.chromium = cls.stack.enter_context(browser())
        info = json.loads((cls.dist / "build-info.json").read_text(encoding="utf-8"))
        cls.pages = info["pages"]
        pictures = sorted(p["file"] for p in info["pictures"].values())
        page = cls.dist / "faq" / "index.html"
        text = page.read_text(encoding="utf-8")
        page.write_text(text.replace("</main>", COMPONENTS.format(a=pictures[0], b=pictures[1]) + "</main>"),
                        encoding="utf-8")

    @classmethod
    def tearDownClass(cls) -> None:
        cls.stack.close()

    def open(self, width: int = 1440, **options: object):
        context = self.chromium.new_context(viewport={"width": width, "height": 900 if width > 600 else 844},
                                            **options)
        context.set_default_timeout(TIMEOUT)
        self.addCleanup(context.close)
        page = context.new_page()
        errors: list[str] = []
        page.on("pageerror", lambda error: errors.append(str(error)))
        page.on("console", lambda m: errors.append(m.text) if m.type == "error" else None)
        # A navigation cancels the favicon request of the page it leaves (net::ERR_ABORTED): not a broken link.
        page.on("requestfailed", lambda r: errors.append(f"failed: {r.url}") if "ABORTED" not in (r.failure or "")
                else None)
        page.on("response", lambda r: errors.append(f"{r.status}: {r.url}") if r.status >= 400 else None)
        return page, errors

    def test_every_page_from_a_sub_folder_on_a_phone(self) -> None:
        for scheme in ("light", "dark"):
            for lang in ("ru", "en"):
                page, errors = self.open(390, color_scheme=scheme)
                for out in self.pages:
                    with self.subTest(page=out, lang=lang, scheme=scheme):
                        page.goto(f"{self.base}{out}?lang={lang}")
                        self.assertEqual(page.evaluate("document.documentElement.lang"), lang)
                        overflow = page.evaluate(
                            "document.documentElement.scrollWidth - document.documentElement.clientWidth")
                        self.assertLessEqual(overflow, 0)
                        self.assertEqual(errors, [])

    def test_every_page_from_disk(self) -> None:
        page, errors = self.open(1440)
        for out in self.pages:
            with self.subTest(page=out):
                page.goto((self.dist / out).as_uri())
                page.wait_for_load_state("load")
                self.assertTrue(page.evaluate("document.documentElement.classList.contains('js')"))
                broken = page.evaluate("Array.from(document.images).filter(i => i.getAttribute('src') && i.complete"
                                       " && !i.naturalWidth && i.loading !== 'lazy').map(i => i.src)")
                self.assertEqual(broken, [])
                self.assertEqual(errors, [])

    def test_links_work_from_disk(self) -> None:
        page, errors = self.open(1440)
        page.goto((self.dist / "docs" / "cli" / "index.html").as_uri())
        page.locator(".gn-links a.gn-top", has_text="Pricing").or_(
            page.locator(".gn-links a.gn-top", has_text="Тарифы")).first.click()
        page.wait_for_url(re.compile(r"/pricing/index\.html$"))
        page.locator(".gn-logo").click()
        page.wait_for_url(re.compile(r"/candela/index\.html$"))
        page.locator(".footer a[href$='docs/shortcuts/index.html']").first.click()
        page.wait_for_url(re.compile(r"/docs/shortcuts/index\.html$"))
        page.locator(".prevnext .pn-next").click()
        page.wait_for_url(re.compile(r"/docs/cli/index\.html$"))
        self.assertEqual(errors, [])

    def test_language_choice_is_remembered(self) -> None:
        page, errors = self.open(1440, locale="ru-RU")
        page.goto(self.base)
        self.assertEqual(page.evaluate("document.documentElement.lang"), "ru")
        page.locator('.gn [data-set-lang="en"]').click()
        self.assertEqual(page.title(), "Candela — see the light before load-in")
        page.goto(self.base + "features/index.html")
        self.assertEqual(page.evaluate("document.documentElement.lang"), "en")
        self.assertTrue(page.locator('h1 [lang="en"]').is_visible())
        self.assertFalse(page.locator('h1 [lang="ru"]').is_visible())
        self.assertEqual(errors, [])

    def test_phone_menu_by_keyboard(self) -> None:
        page, errors = self.open(390)
        page.goto(self.base + "features/light/index.html?lang=en")
        page.keyboard.press("Tab")
        self.assertEqual(page.evaluate("document.activeElement.getAttribute('href')"), "#main")
        toggle = page.locator("[data-gn-toggle]")
        toggle.focus()
        page.keyboard.press("Enter")
        self.assertEqual(toggle.get_attribute("aria-expanded"), "true")
        links = page.locator("#gn-links")
        self.assertTrue(links.is_visible())
        box = links.bounding_box()
        self.assertGreater(box["height"], 600)  # a full-screen sheet
        background = page.evaluate("getComputedStyle(document.querySelector('.gn-links')).backgroundColor")
        self.assertRegex(background, r"^rgb\(", background)  # opaque: the page does not show through
        panel_button = page.locator('[aria-controls="gn-panel-features"]')
        panel_button.focus()
        page.keyboard.press("Enter")
        self.assertEqual(panel_button.get_attribute("aria-expanded"), "true")
        self.assertTrue(page.locator("#gn-panel-features a[href='../beams/index.html']").is_visible())
        page.keyboard.press("Escape")
        self.assertEqual(panel_button.get_attribute("aria-expanded"), "false")
        page.keyboard.press("Escape")
        self.assertEqual(toggle.get_attribute("aria-expanded"), "false")
        self.assertFalse(links.is_visible())
        self.assertEqual(errors, [])

    def test_mega_menu_by_keyboard_and_pointer(self) -> None:
        page, errors = self.open(1440)
        page.goto(self.base + "?lang=en")
        panel = page.locator("#gn-panel-docs")
        self.assertFalse(panel.is_visible())
        button = page.locator('[aria-controls="gn-panel-docs"]')
        button.focus()
        page.keyboard.press("Enter")
        self.assertTrue(panel.is_visible())
        self.assertEqual(page.evaluate("document.activeElement.closest('.gn-panel')?.id"), "gn-panel-docs")
        page.keyboard.press("Escape")
        self.assertFalse(panel.is_visible())
        self.assertEqual(page.evaluate("document.activeElement.getAttribute('aria-controls')"), "gn-panel-docs")
        page.locator(".has-panel .gn-top", has_text="Features").hover()
        self.assertTrue(page.locator("#gn-panel-features").is_visible())
        page.locator("#gn-panel-features a[href='features/atmosphere/index.html']").click()
        page.wait_for_url(re.compile(r"/features/atmosphere/index\.html$"))
        self.assertEqual(errors, [])

    def test_lightbox_tabs_and_copy(self) -> None:
        page, errors = self.open(1440, locale="en-GB", permissions=["clipboard-read", "clipboard-write"])
        page.goto(self.base + "faq/index.html?lang=en")
        first = page.locator("[data-lightbox]").first
        first.focus()
        page.keyboard.press("Enter")
        dialog = page.locator("dialog.lightbox")
        self.assertTrue(dialog.is_visible())
        self.assertEqual(page.locator(".lightbox figcaption").inner_text(), "The first picture")
        self.assertEqual(page.locator(".lb-count").inner_text(), "1 of 2")
        page.keyboard.press("ArrowRight")
        self.assertEqual(page.locator(".lightbox figcaption").inner_text(), "The second picture")
        page.keyboard.press("Escape")
        self.assertFalse(dialog.is_visible())
        self.assertEqual(page.evaluate("document.activeElement.dataset.lightbox"), "t")
        # Tabs: arrows move between them, one panel at a time.
        tab = page.locator("#t-one")
        tab.focus()
        page.keyboard.press("ArrowRight")
        self.assertEqual(page.locator("#t-two").get_attribute("aria-selected"), "true")
        self.assertTrue(page.locator("#p-two").is_visible())
        self.assertFalse(page.locator("#p-one").is_visible())
        # Copy: the clipboard, or (blocked) the text is selected for Ctrl+C; either way the state says so.
        page.locator("[data-copy='#code-test']").click()
        page.wait_for_function("document.querySelector('.codeblock [data-copy-state]').textContent.trim() !== ''")
        self.assertIn(page.locator(".codeblock [data-copy-state]").inner_text(), ("Copied.", "Selected; press Ctrl+C."))
        self.assertEqual(errors, [])

    def test_pricing_billing_switch(self) -> None:
        page, errors = self.open(1440)
        page.goto(self.base + "pricing/index.html?lang=en")
        plans = page.locator("[data-plans]")
        self.assertEqual(plans.get_attribute("data-billing"), "monthly")
        page.locator('[data-billing="yearly"]').click()
        self.assertEqual(plans.get_attribute("data-billing"), "yearly")
        self.assertFalse(page.locator('[data-plan="pro"] [data-when="monthly"]').first.is_visible())
        self.assertTrue(page.locator('[data-plan="pro"] [data-when="yearly"]').first.is_visible())
        self.assertEqual(page.locator("form").count(), 0)
        self.assertEqual(errors, [])

    def test_content_without_javascript(self) -> None:
        page, _ = self.open(1440, java_script_enabled=False)
        page.goto(self.base + "faq/index.html")
        self.assertTrue(page.locator("h1").is_visible())
        self.assertTrue(page.locator(".gn-links a.gn-top").first.is_visible())  # the menu is plain links
        self.assertTrue(page.locator("#p-one").is_visible())
        self.assertTrue(page.locator("#p-two").is_visible())  # every tab panel is shown
        self.assertFalse(page.locator(".tab-list").is_visible())
        page, _ = self.open(390, java_script_enabled=False)
        page.goto(self.base)
        self.assertTrue(page.locator("main h1").is_visible())
        self.assertTrue(page.locator(".footer a[href='pricing/index.html']").first.is_visible())

    def test_reduced_motion_shows_everything(self) -> None:
        page, errors = self.open(1440, reduced_motion="reduce")
        page.goto(self.base)
        self.assertFalse(page.evaluate("document.documentElement.classList.contains('motion')"))
        opacity = page.evaluate("getComputedStyle(document.querySelector('.reveal')).opacity")
        self.assertEqual(opacity, "1")
        self.assertEqual(errors, [])


if __name__ == "__main__":
    unittest.main(verbosity=2)

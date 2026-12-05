#!/usr/bin/env python3
"""End-to-end test of the website with the real accounts server (src/Candela.Accounts), in a real Chromium.

It builds the site with accounts (build.py --api), builds and starts candela-accounts in Development with the mail
outbox and a SQLite database in a temporary folder, and drives the browser through the whole account journey:

    pricing → Pro yearly → sign up → verification email → verify → sign in → dashboard (Free active, Pro yearly on the
    waiting list) → name and language → password → sign out → forgot → reset by the emailed link → sign in with the new
    password → export → delete → sign-in fails.

Every page is also opened in both languages and must load without console errors, Content-Security-Policy
violations or failed requests.

Needs the .NET 8 SDK, Playwright (pip install playwright) and a Chromium (see ../browser.py); skipped without them.

    PLAYWRIGHT_BROWSERS_PATH=/opt/pw-browsers python3 website/tests/e2e/test_accounts_e2e.py
    python3 website/tests/e2e/test_accounts_e2e.py --screenshots docs/images     # site-*.png from the real server

CANDELA_ACCOUNTS_DLL=<path to candela-accounts.dll> uses an already built server instead of building one;
CANDELA_E2E_REQUIRED=1 turns a missing tool into a failure instead of a skip (CI).
"""
from __future__ import annotations

import argparse
import email
import email.policy
import json
import os
import re
import shutil
import socket
import subprocess
import sys
import tempfile
import time
import unittest
import urllib.error
import urllib.request
from collections.abc import Callable, Iterator
from contextlib import ExitStack, contextmanager
from dataclasses import dataclass, field
from pathlib import Path

E2E = Path(__file__).resolve().parent
TESTS = E2E.parent
WEBSITE = TESTS.parent
REPO = WEBSITE.parent
sys.path.insert(0, str(TESTS))

from browser import HAVE_PLAYWRIGHT, browser, build_site  # noqa: E402  (the folder is put on the path just above)

EMAIL = "lighting.designer@example.org"
NAME = "Мария Светова"
NEW_NAME = "Maria Svetova"
PASSWORD = "Follow-spot over haze 7"
CHANGED_PASSWORD = "Gobo rotation, cyan 42"
RESET_PASSWORD = "Moving head at dawn 19"
TIMEOUT = 15_000

#: Collects Content-Security-Policy violations in the page (init scripts are not subject to the page's CSP).
CSP_LISTENER = """
window.__cspViolations = [];
document.addEventListener("securitypolicyviolation", (e) => {
  window.__cspViolations.push(`${e.violatedDirective} blocked ${e.blockedURI || "inline"} (${e.sourceFile || ""}:${e.lineNumber || 0})`);
});
"""


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def can_launch_chromium() -> bool:
    if not HAVE_PLAYWRIGHT:
        return False
    try:
        with browser():
            return True
    except Exception:  # noqa: BLE001 - any launch failure means: skip
        return False


def have_dotnet() -> bool:
    return bool(os.environ.get("CANDELA_ACCOUNTS_DLL")) or shutil.which("dotnet") is not None


@dataclass
class Server:
    """A running candela-accounts with its site, data folder and log."""

    base: str
    data: Path
    log: Path
    process: subprocess.Popen

    @property
    def outbox(self) -> Path:
        return self.data / "outbox"

    def emails(self) -> list[email.message.EmailMessage]:
        """Every email in the outbox, oldest first."""
        if not self.outbox.is_dir():
            return []
        messages = []
        for path in sorted(self.outbox.glob("*.eml")):
            with path.open("rb") as f:
                messages.append(email.message_from_binary_file(f, policy=email.policy.default))
        return messages

    def wait_for_email(self, kind_link: str, count_before: int, timeout: float = 15.0) -> tuple[email.message.EmailMessage, str]:
        """Waits for a new email holding a link to /account/<kind_link>/ and returns it with that link."""
        pattern = re.compile(re.escape(self.base) + rf"account/{kind_link}/#token=[A-Za-z0-9_\-]+")
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            for message in self.emails()[count_before:]:
                match = pattern.search(message.get_body(("plain",)).get_content())
                if match:
                    return message, match.group(0)
            time.sleep(0.1)
        raise AssertionError(f"no email with an /account/{kind_link}/ link arrived; server log:\n{self.tail()}")

    def tail(self, lines: int = 40) -> str:
        try:
            return "\n".join(self.log.read_text(encoding="utf-8", errors="replace").splitlines()[-lines:])
        except OSError:
            return "(no log)"


def server_dll(work: Path) -> Path:
    """candela-accounts.dll: CANDELA_ACCOUNTS_DLL, or a fresh build of src/Candela.Accounts into `work`."""
    explicit = os.environ.get("CANDELA_ACCOUNTS_DLL")
    if explicit:
        return Path(explicit)
    out = work / "server"
    result = subprocess.run(
        ["dotnet", "build", str(REPO / "src" / "Candela.Accounts" / "Candela.Accounts.csproj"), "-c", "Release",
         "-o", str(out), "--nologo", "-v", "quiet"],
        capture_output=True, text=True, check=False)
    if result.returncode != 0:
        raise RuntimeError(f"dotnet build failed:\n{result.stdout}\n{result.stderr}")
    return out / "candela-accounts.dll"


@contextmanager
def running_server() -> Iterator[Server]:
    """Builds the site with accounts and the server, starts it on a free port and stops it afterwards."""
    work = Path(tempfile.mkdtemp(prefix="candela-e2e-"))
    process: subprocess.Popen | None = None
    try:
        dist = work / "dist"
        build_site(dist, "--api")
        dll = server_dll(work)
        port = free_port()
        base = f"http://127.0.0.1:{port}/"
        data = work / "data"
        log = work / "server.log"
        env = dict(os.environ)
        env.update({
            "ASPNETCORE_ENVIRONMENT": "Development",
            "ASPNETCORE_URLS": base.rstrip("/"),
            "DOTNET_NOLOGO": "1",
            "Accounts__BaseDirectory": str(REPO),
            "Accounts__SiteRoot": str(dist),
            "Accounts__PlansFile": str(WEBSITE / "plans.json"),
            "Accounts__DataDirectory": str(data),
            "Accounts__PublicBaseUrl": base.rstrip("/"),
            "Accounts__Email__Mode": "outbox",
            # Keep the log readable: requests and SQL only when something goes wrong.
            "Logging__LogLevel__Microsoft": "Warning",
        })
        with log.open("wb") as log_file:
            process = subprocess.Popen(["dotnet", str(dll)], cwd=work, env=env, stdout=log_file,
                                       stderr=subprocess.STDOUT)
        server = Server(base, data, log, process)
        deadline = time.monotonic() + 60
        while True:
            if process.poll() is not None:
                raise RuntimeError(f"candela-accounts exited with {process.returncode}:\n{server.tail()}")
            try:
                with urllib.request.urlopen(base + "api/health", timeout=2) as response:
                    if response.status == 200:
                        break
            except (urllib.error.URLError, ConnectionError, TimeoutError):
                pass
            if time.monotonic() > deadline:
                raise RuntimeError(f"candela-accounts did not answer within a minute:\n{server.tail()}")
            time.sleep(0.25)
        yield server
    finally:
        if process is not None and process.poll() is None:
            process.terminate()
            try:
                process.wait(timeout=15)
            except subprocess.TimeoutExpired:
                process.kill()
        shutil.rmtree(work, ignore_errors=True)


@dataclass
class Watch:
    """What went wrong on the pages of one browser context: script errors, console errors, failed requests."""

    base: str
    problems: list[str] = field(default_factory=list)
    #: API answers that are expected right now, as (method, path, status); GET /api/me 401 is always expected.
    allowed: set[tuple[str, str, int]] = field(default_factory=lambda: {("GET", "/api/me", 401)})
    #: Every API answer seen, as (method, path, status).
    api_calls: list[tuple[str, str, int]] = field(default_factory=list)

    def attach(self, page) -> None:  # noqa: ANN001 - a Playwright Page
        page.on("pageerror", lambda error: self.problems.append(f"script error on {page.url}: {error}"))
        page.on("console", lambda message: self.on_console(page, message))
        page.on("response", self.on_response)
        page.on("requestfailed", self.on_request_failed)

    def on_request_failed(self, request) -> None:  # noqa: ANN001
        # ERR_ABORTED: the test moved on to the next page while the browser was still fetching (often the favicon).
        if request.url.startswith("blob:") or "ERR_ABORTED" in (request.failure or ""):
            return
        self.problems.append(f"request failed: {request.method} {request.url} ({request.failure})")

    def on_console(self, page, message) -> None:  # noqa: ANN001
        if message.type != "error":
            return
        # The browser logs every 4xx/5xx answer as "Failed to load resource"; on_response judges those itself.
        if message.text.startswith("Failed to load resource"):
            return
        self.problems.append(f"console error on {page.url}: {message.text}")

    def on_response(self, response) -> None:  # noqa: ANN001
        path = response.url[len(self.base) - 1:] if response.url.startswith(self.base) else response.url
        path = path.split("?")[0]
        if path.startswith("/api/"):
            self.api_calls.append((response.request.method, path, response.status))
        if response.status < 400:
            return
        if (response.request.method, path, response.status) in self.allowed:
            return
        self.problems.append(f"{response.request.method} {response.url} answered {response.status}")


def csp_violations(page) -> list[str]:  # noqa: ANN001
    return page.evaluate("window.__cspViolations || []")


SKIP_REASON = "needs the .NET 8 SDK, Playwright and a Chromium"
CAN_RUN = have_dotnet() and can_launch_chromium()
if not CAN_RUN and os.environ.get("CANDELA_E2E_REQUIRED") == "1":  # CI: a missing tool is a failure, not a skip
    raise SystemExit(f"end-to-end test cannot run: {SKIP_REASON}")


@unittest.skipUnless(CAN_RUN, SKIP_REASON)
class AccountsEndToEnd(unittest.TestCase):
    """The website served by the real accounts server."""

    @classmethod
    def setUpClass(cls) -> None:
        cls.stack = ExitStack()
        try:
            cls.server = cls.stack.enter_context(running_server())
            cls.chromium = cls.stack.enter_context(browser())
        except BaseException:
            cls.stack.close()
            raise

    @classmethod
    def tearDownClass(cls) -> None:
        cls.stack.close()

    def new_context(self, **options):  # noqa: ANN003, ANN201
        context = self.chromium.new_context(viewport={"width": 1280, "height": 900}, accept_downloads=True, **options)
        context.set_default_timeout(TIMEOUT)
        context.add_init_script(CSP_LISTENER)
        return context

    # -- every page ---------------------------------------------------------------------------------------------------

    def test_every_page_loads_cleanly_under_the_csp(self) -> None:
        base = self.server.base
        pages = ["", "pricing/", "download/", "privacy/", "terms/", "imprint/", "account/", "account/signin/",
                 "account/signup/", "account/signup/?plan=studio&billing=yearly", "account/forgot/",
                 "account/reset/#token=x", "account/verify/#token=x", "no/such/page/"]
        context = self.new_context()
        watch = Watch(base)
        # Opening an email link with a made-up token is answered 400 invalid_token: expected here.
        watch.allowed |= {("POST", "/api/auth/verify", 400)}
        # The 404 page is a 404 answer.
        watch.allowed |= {("GET", "/no/such/page/", 404)}
        page = context.new_page()
        watch.attach(page)
        try:
            for path in pages:
                for lang in ("ru", "en"):
                    with self.subTest(page=path, lang=lang):
                        url, _, fragment = (base + path).partition("#")
                        url += ("&" if "?" in url else "?") + f"lang={lang}" + (f"#{fragment}" if fragment else "")
                        response = page.goto(url, wait_until="load")
                        self.assertIsNotNone(response)
                        expected = 404 if path.startswith("no/such") else 200
                        self.assertEqual(response.status, expected, path)
                        headers = response.headers
                        csp = headers.get("content-security-policy", "")
                        self.assertIn("default-src 'self'", csp)
                        self.assertIn("style-src 'self';", csp)
                        self.assertNotIn("unsafe-inline", csp)
                        self.assertEqual(headers.get("content-type"), "text/html; charset=utf-8")
                        self.assertEqual(headers.get("x-content-type-options"), "nosniff")
                        page.wait_for_load_state("networkidle")
                        self.assertEqual(page.locator("html").get_attribute("lang"), lang)
                        # The stylesheet applied: the page is laid out by site.css, not by browser defaults.
                        self.assertNotEqual(page.evaluate("getComputedStyle(document.body).margin"), "8px")
                        self.assertEqual(csp_violations(page), [])
                        problems, watch.problems = watch.problems, []
                        self.assertEqual(problems, [])
            # The 404 page sits at any depth: its links lead back into the site.
            page.goto(base + "no/such/page/?lang=en")
            page.locator("main a.btn-primary").click()
            page.wait_for_url(base)
        finally:
            context.close()

    def test_api_and_static_headers(self) -> None:
        with urllib.request.urlopen(self.server.base + "api/plans") as response:
            served = json.loads(response.read())
        self.assertEqual(served, json.loads((WEBSITE / "plans.json").read_text(encoding="utf-8")))
        self.assertEqual(response.headers["Cache-Control"], "no-store")
        with urllib.request.urlopen(self.server.base + "pricing") as response:  # a clean URL without the slash
            self.assertEqual(response.status, 200)
            self.assertIn(b'data-billing-switch', response.read())

    # -- the journey --------------------------------------------------------------------------------------------------

    def test_account_journey(self) -> None:  # noqa: PLR0915 - one story, step by step
        server, base = self.server, self.server.base
        context = self.new_context(locale="ru-RU")
        watch = Watch(base)
        page = context.new_page()
        watch.attach(page)

        def step_done() -> None:
            self.assertEqual(csp_violations(page), [])
            self.assertEqual(watch.problems, [])

        def visible(selector: str):  # noqa: ANN202
            locator = page.locator(selector).first
            locator.wait_for(state="visible")
            return locator

        def sign_in(password: str) -> None:
            page.goto(base + "account/signin/")
            form = visible('[data-form="signin"]')
            form.locator('[name="email"]').fill(EMAIL)
            form.locator('[name="password"]').fill(password)
            form.locator('button[type="submit"]').click()

        try:
            # Pricing → Pro, paid yearly.
            page.goto(base + "pricing/")
            self.assertEqual(page.locator("html").get_attribute("lang"), "ru")
            pro = page.locator('.plan[data-plan="pro"]')
            self.assertIn("29", pro.inner_text())
            page.locator('[data-billing-switch] [data-billing="yearly"]').click()
            self.assertIn("23,20", pro.inner_text())
            pro.locator('[data-plan-action="pro"]').click()
            page.wait_for_url(re.compile(r"/account/signup/\?plan=pro&billing=yearly$"))
            step_done()

            # Sign up: the plan picker shows Pro and the yearly period.
            form = visible('[data-form="signup"]')
            self.assertTrue(page.locator('[data-plan-pick] input[value="pro"]').is_checked())
            self.assertEqual(page.locator('[data-signup-billing] [data-billing="yearly"]').get_attribute("aria-checked")
                             or page.locator('[data-signup-billing] [data-billing="yearly"]').get_attribute("aria-pressed"),
                             "true")
            form.locator('[name="name"]').fill(NAME)
            form.locator('[name="email"]').fill(EMAIL)
            form.locator('[name="password"]').fill(PASSWORD)
            form.locator('[name="acceptTerms"]').check()
            mails = len(server.emails())
            form.locator('button[type="submit"]').click()
            visible('[data-view="signup"] [data-step="sent"]')
            step_done()

            # The verification email (in Russian: the account's language is the page's) and its link.
            message, link = server.wait_for_email("verify", mails)
            self.assertEqual(message["To"], EMAIL)
            self.assertIn("подтвердите", message["Subject"])
            page.goto(link)
            visible('[data-view="verify"] [data-step="done"]')
            self.assertNotIn("token", page.url)  # the token leaves the address bar
            step_done()

            # A second use of the same link is refused.
            watch.allowed.add(("POST", "/api/auth/verify", 400))
            page.goto(base + "pricing/")
            page.goto(link)
            visible('[data-view="verify"] [data-step="bad-link"]')
            watch.allowed.discard(("POST", "/api/auth/verify", 400))
            step_done()

            # Sign in → the dashboard: Free is active, Pro yearly waits for payments to open.
            sign_in(PASSWORD)
            page.wait_for_url(base + "account/")
            visible('[data-dash-state="ready"]')
            self.assertEqual(page.locator('[data-user="name"]').inner_text(), NAME)
            self.assertEqual(page.locator('[data-user="email"]').inner_text(), EMAIL)
            self.assertIn("Free", page.locator('[data-user="plan"]').inner_text())
            waitlist = visible("[data-waitlist] li").inner_text()
            self.assertIn("Pro", waitlist)
            self.assertRegex(waitlist.lower(), r"год|year")
            self.assertTrue(page.locator("[data-user-verified]").is_visible())
            # The navigation shows who is signed in.
            self.assertIn("Мария", page.locator("[data-account-link]").first.inner_text())
            step_done()

            # Name and language: the page switches to English and the server keeps both.
            profile = page.locator('[data-form="profile"]')
            visible('[data-form="profile"] fieldset:not([disabled])')
            profile.locator('[name="name"]').fill(NEW_NAME)
            profile.locator('[name="lang"]').select_option("en")
            profile.locator('button[type="submit"]').click()
            page.wait_for_function(f"() => document.querySelector('[data-user=\"name\"]').textContent === {json.dumps(NEW_NAME)}")
            page.wait_for_function("() => document.documentElement.lang === 'en'")
            page.reload()
            visible('[data-dash-state="ready"]')
            self.assertEqual(page.locator('[data-user="name"]').inner_text(), NEW_NAME)
            self.assertEqual(page.locator('[data-form="profile"] [name="lang"]').input_value(), "en")
            step_done()

            # Password change: a wrong current password first.
            watch.allowed.add(("POST", "/api/me/password", 401))
            password = page.locator('[data-form="password"]')
            password.locator('[name="current"]').fill("not my password at all")
            password.locator('[name="password"]').fill(CHANGED_PASSWORD)
            password.locator('button[type="submit"]').click()
            visible('[data-form="password"] [data-field-error="current"]')
            watch.allowed.discard(("POST", "/api/me/password", 401))
            mails = len(server.emails())
            password.locator('[name="current"]').fill(PASSWORD)
            password.locator('[name="password"]').fill(CHANGED_PASSWORD)
            password.locator('button[type="submit"]').click()
            # Success empties the form (an error would keep it filled and show a message).
            page.wait_for_function("() => document.querySelector('[data-form=\"password\"] [name=\"current\"]').value === ''")
            self.assertTrue(page.locator('[data-form="password"] [data-form-error]').is_hidden())
            self.wait_for_kind(mails, "password_changed")
            # This session was kept (rotated): the dashboard still loads.
            page.reload()
            visible('[data-dash-state="ready"]')
            step_done()

            # Sign out.
            page.locator('[data-action="logout"]').click()
            page.wait_for_url(base)
            self.assertNotIn("candela_session", {c["name"] for c in context.cookies()})
            page.goto(base + "account/")
            visible('[data-form="signin"]')
            step_done()

            # Forgot → the reset email (now in English) → a new password.
            page.goto(base + "account/forgot/")
            form = visible('[data-form="forgot"]')
            form.locator('[name="email"]').fill(EMAIL)
            mails = len(server.emails())
            form.locator('button[type="submit"]').click()
            visible('[data-view="forgot"] [data-step="sent"]')
            message, link = server.wait_for_email("reset", mails)
            self.assertIn("password", message["Subject"].lower())
            page.goto(link)
            form = visible('[data-form="reset"]')
            self.assertNotIn("token", page.url)
            form.locator('[name="password"]').fill(RESET_PASSWORD)
            form.locator('button[type="submit"]').click()
            visible('[data-view="reset"] [data-step="done"]')
            step_done()

            # The old password no longer works, the new one does.
            watch.allowed.add(("POST", "/api/auth/login", 401))
            sign_in(CHANGED_PASSWORD)
            visible('[data-form="signin"] [data-form-error]')
            watch.allowed.discard(("POST", "/api/auth/login", 401))
            sign_in(RESET_PASSWORD)
            page.wait_for_url(base + "account/")
            visible('[data-dash-state="ready"]')
            step_done()

            # Export: one JSON file with everything about the account.
            with page.expect_download() as download:
                page.locator('[data-action="export"]').click()
            exported = json.loads(Path(download.value.path()).read_text(encoding="utf-8"))
            self.assertEqual(exported["user"]["email"], EMAIL)
            self.assertEqual(exported["user"]["name"], NEW_NAME)
            self.assertEqual(exported["user"]["lang"], "en")
            self.assertEqual(exported["user"]["plan"], {"id": "free", "billing": None})
            self.assertEqual([(w["plan"], w["billing"]) for w in exported["waitlist"]], [("pro", "yearly")])
            self.assertNotIn(PASSWORD, json.dumps(exported))
            step_done()

            # Delete: a wrong password first, then the right one.
            watch.allowed.add(("DELETE", "/api/me", 401))
            page.locator('[data-action="delete"]').click()
            dialog = visible("[data-delete-dialog]")
            dialog.locator('[name="password"]').fill("not my password at all")
            dialog.locator('button[type="submit"]').click()
            visible('[data-delete-dialog] [data-field-error="password"]')
            watch.allowed.discard(("DELETE", "/api/me", 401))
            dialog.locator('[name="password"]').fill(RESET_PASSWORD)
            dialog.locator('button[type="submit"]').click()
            visible('[data-view="deleted"]')
            step_done()

            # The account is gone: signing in fails like for any unknown address.
            watch.allowed.add(("POST", "/api/auth/login", 401))
            sign_in(RESET_PASSWORD)
            error = visible('[data-form="signin"] [data-form-error]').inner_text().lower()
            self.assertIn("password", error)
            step_done()
        except AssertionError:
            print(f"\nserver log:\n{server.tail()}", file=sys.stderr)
            raise
        finally:
            context.close()

    def test_unverified_sign_in_csrf_renewal_and_joining_from_pricing(self) -> None:
        server, base = self.server, self.server.base
        address = "second.designer@example.org"
        context = self.new_context(locale="en-GB")
        watch = Watch(base)
        page = context.new_page()
        watch.attach(page)
        try:
            page.goto(base + "account/signup/")
            form = page.locator('[data-form="signup"]')
            form.locator('[name="name"]').fill("Sam Rigger")
            form.locator('[name="email"]').fill(address)
            form.locator('[name="password"]').fill(PASSWORD)
            form.locator('[name="acceptTerms"]').check()
            mails = len(server.emails())
            form.locator('button[type="submit"]').click()
            page.locator('[data-view="signup"] [data-step="sent"]').wait_for()

            # Signing in before confirming: the server says 403 email_not_verified, the page offers a new link.
            watch.allowed.add(("POST", "/api/auth/login", 403))
            page.goto(base + "account/signin/")
            form = page.locator('[data-form="signin"]')
            form.locator('[name="email"]').fill(address)
            form.locator('[name="password"]').fill(PASSWORD)
            form.locator('button[type="submit"]').click()
            error = page.locator('[data-form="signin"] [data-form-error]')
            error.wait_for(state="visible")
            self.assertIn("confirm", error.inner_text().lower())
            _, link = server.wait_for_email("verify", mails)
            page.goto(link)
            page.locator('[data-view="verify"] [data-step="done"]').wait_for()

            page.goto(base + "account/signin/?next=pricing")
            form = page.locator('[data-form="signin"]')
            form.locator('[name="email"]').fill(address)
            form.locator('[name="password"]').fill(PASSWORD)
            form.locator('button[type="submit"]').click()
            page.wait_for_url(base + "pricing/")

            # A stale CSRF cookie: the first request is refused (403 csrf), the page renews the cookie and retries.
            context.add_cookies([{"name": "candela_csrf", "value": "stale", "url": base}])
            first_call = len(watch.api_calls)
            watch.allowed.add(("POST", "/api/me/plan", 403))
            page.locator('[data-billing-switch] [data-billing="monthly"]').click()
            page.locator('[data-plan-action="studio"]').click()
            page.wait_for_function(
                "() => document.querySelector('.plan[data-plan=\"studio\"] [data-plan-status]').textContent.length > 0")
            status = page.locator('.plan[data-plan="studio"] [data-plan-status]').inner_text()
            self.assertIn("on the list: monthly", status.lower())
            plan_calls = [call for call in watch.api_calls[first_call:] if call[:2] in {("POST", "/api/me/plan"), ("GET", "/api/csrf")}]
            self.assertEqual(plan_calls, [("POST", "/api/me/plan", 403), ("GET", "/api/csrf", 204), ("POST", "/api/me/plan", 200)])
            page.goto(base + "account/")
            page.locator('[data-dash-state="ready"]').wait_for()
            waitlist = page.locator("[data-waitlist]").inner_text()
            self.assertIn("Studio", waitlist)
            self.assertIn("monthly", waitlist.lower())
            self.assertIn("Free", page.locator('[data-user="plan"]').inner_text())
            self.assertEqual(csp_violations(page), [])
            self.assertEqual(watch.problems, [])
        finally:
            context.close()

    def wait_for_kind(self, count_before: int, kind: str, timeout: float = 15.0) -> None:
        """Waits for a new outbox email of a kind (the kind is part of the .eml file name)."""
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            names = sorted(p.name for p in self.server.outbox.glob("*.eml"))[count_before:]
            if any(f"-{kind}-" in name for name in names):
                return
            time.sleep(0.1)
        self.fail(f"no '{kind}' email arrived")


# -- screenshots ----------------------------------------------------------------------------------------------------


def take_screenshots(out: Path, lang: str = "ru") -> list[Path]:
    """Screenshots of home, pricing (monthly and yearly), sign-up and a real dashboard at 1440 and 390 px."""
    out.mkdir(parents=True, exist_ok=True)
    written: list[Path] = []
    with running_server() as server, browser() as chromium:
        base = server.base

        # An account for the dashboard: registered with Pro yearly, confirmed through the emailed link.
        setup = chromium.new_context()
        page = setup.new_page()
        page.goto(f"{base}account/signup/?plan=pro&billing=yearly&lang={lang}")
        form = page.locator('[data-form="signup"]')
        form.locator('[name="name"]').fill(NAME if lang == "ru" else NEW_NAME)
        form.locator('[name="email"]').fill(EMAIL)
        form.locator('[name="password"]').fill(PASSWORD)
        form.locator('[name="acceptTerms"]').check()
        form.locator('button[type="submit"]').click()
        page.locator('[data-view="signup"] [data-step="sent"]').wait_for()
        _, link = server.wait_for_email("verify", 0)
        page.goto(link)
        page.locator('[data-view="verify"] [data-step="done"]').wait_for()
        setup.close()

        shots: list[tuple[str, str, Callable | None]] = [
            ("home", "", None),
            ("pricing-monthly", "pricing/", None),
            ("pricing-yearly", "pricing/", lambda p: p.locator('[data-billing-switch] [data-billing="yearly"]').click()),
            ("dashboard", "account/", None),
        ]
        for width, height, label in ((1440, 900, "desktop"), (390, 844, "phone")):
            context = chromium.new_context(viewport={"width": width, "height": height}, device_scale_factor=1,
                                           locale="ru-RU" if lang == "ru" else "en-GB")
            page = context.new_page()
            page.goto(f"{base}account/signin/?lang={lang}")
            form = page.locator('[data-form="signin"]')
            form.locator('[name="email"]').fill(EMAIL)
            form.locator('[name="password"]').fill(PASSWORD)
            form.locator('button[type="submit"]').click()
            page.wait_for_url(base + "account/")
            for name, path, action in shots:
                joiner = "&" if "?" in path else "?"
                page.goto(f"{base}{path}{joiner}lang={lang}")
                page.wait_for_load_state("networkidle")
                if name == "dashboard":
                    page.locator('[data-dash-state="ready"]').wait_for()
                if action:
                    action(page)
                if name.startswith("pricing"):
                    # The plan cards, not the headline: the billing switch just under the sticky navigation.
                    page.evaluate("() => window.scrollTo(0, document.querySelector('[data-billing-switch]')"
                                  ".getBoundingClientRect().top + window.scrollY - 130)")
                page.wait_for_timeout(400)
                target = out / f"site-{name}-{label}-{lang}.png"
                page.screenshot(path=str(target), full_page=False)
                written.append(target)
            context.close()

        # The sign-up form, signed out (a signed-in visitor following a plan link joins the waiting list at once).
        for width, height, label in ((1440, 900, "desktop"), (390, 844, "phone")):
            context = chromium.new_context(viewport={"width": width, "height": height}, device_scale_factor=1)
            page = context.new_page()
            page.goto(f"{base}account/signup/?plan=pro&billing=yearly&lang={lang}")
            page.locator('[data-form="signup"]').wait_for()
            page.wait_for_timeout(400)
            target = out / f"site-signup-{label}-{lang}.png"
            page.screenshot(path=str(target), full_page=False)
            written.append(target)
            context.close()
    return written


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--screenshots", metavar="DIR", help="take screenshots against the real server instead of testing")
    parser.add_argument("--lang", choices=("ru", "en"), default="ru", help="language of the screenshots (default ru)")
    args, rest = parser.parse_known_args()
    if args.screenshots:
        for path in take_screenshots(Path(args.screenshots), args.lang):
            print(path)
        return 0
    program = unittest.main(argv=[sys.argv[0], *rest], verbosity=2, exit=False)
    return 0 if program.result.wasSuccessful() else 1


if __name__ == "__main__":
    sys.exit(main())

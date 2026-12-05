#!/usr/bin/env python3
"""Takes screenshots of every page of the website at 1440 and 390 px, in Russian and English.

The site is built with accounts and served by the mock accounts API (tests/mock_api.py), so the account pages show
their real states: the sign-in and sign-up forms, and the dashboard of a confirmed test account.

    PLAYWRIGHT_BROWSERS_PATH=/opt/pw-browsers python3 website/tests/screenshots.py --out /tmp/shots
    python3 website/tests/screenshots.py --out /tmp/shots --only pricing --widths 390 --langs en

Needs Playwright (pip install playwright) and a Chromium (see tests/browser.py).
"""
from __future__ import annotations

import argparse
import http.cookiejar
import json
import sys
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from browser import browser, served_site  # noqa: E402

PAGES = {
    "home": "",
    "pricing": "pricing/",
    "download": "download/",
    "privacy": "privacy/",
    "terms": "terms/",
    "imprint": "imprint/",
    "signin": "account/signin/",
    "signup": "account/signup/?plan=pro&billing=yearly",
    "forgot": "account/forgot/",
    "verify-bad": "account/verify/?token=nonsense",
    "dashboard": "account/",
}
TEST_ACCOUNT = {"email": "lena@example.org", "password": "rigging-plot-42", "name": "Елена Светова"}


def create_account(base: str) -> None:
    """Registers and confirms the test account through the mock API, as the site would."""
    jar = http.cookiejar.CookieJar()
    opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(jar))
    opener.open(base + "api/csrf")
    token = next(c.value for c in jar if c.name == "candela_csrf")

    def post(path: str, body: dict) -> None:
        request = urllib.request.Request(base + "api" + path, data=json.dumps(body).encode(), method="POST",
                                         headers={"Content-Type": "application/json", "X-CSRF-Token": token})
        opener.open(request)

    post("/auth/register", {**TEST_ACCOUNT, "lang": "ru", "plan": "pro", "billing": "yearly", "acceptTerms": True})
    outbox = json.loads(urllib.request.urlopen(base + "__mock/outbox").read())
    post("/auth/verify", {"token": outbox[-1]["link"].split("token=")[1]})


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="screenshots.py", description=__doc__.split("\n\n")[0])
    parser.add_argument("--out", required=True, help="folder for the PNG files")
    parser.add_argument("--only", nargs="*", choices=sorted(PAGES), help="only these pages")
    parser.add_argument("--widths", nargs="*", type=int, default=[1440, 390])
    parser.add_argument("--langs", nargs="*", choices=("ru", "en"), default=["ru", "en"])
    parser.add_argument("--dark", action="store_true", help="emulate the dark OS theme")
    parser.add_argument("--viewport-only", action="store_true", help="only the first screen, not the whole page")
    args = parser.parse_args(argv)
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    with served_site() as base, browser() as chromium:
        create_account(base)
        for width in args.widths:
            for lang in args.langs:
                context = chromium.new_context(  # type: ignore[attr-defined]
                    viewport={"width": width, "height": 900 if width > 600 else 844},
                    device_scale_factor=1 if width > 600 else 2,
                    locale="ru-RU" if lang == "ru" else "en-GB",
                    color_scheme="dark" if args.dark else "light",
                )
                page = context.new_page()
                errors: list[str] = []
                page.on("pageerror", lambda error: errors.append(str(error)))
                page.goto(base + "account/signin/")
                page.fill("#signin-email", TEST_ACCOUNT["email"])
                page.fill("#signin-password", TEST_ACCOUNT["password"])
                page.click('[data-form="signin"] [type="submit"]')
                page.wait_for_url("**/account/")
                for name, path in PAGES.items():
                    if args.only and name not in args.only:
                        continue
                    if name in ("signin", "signup", "forgot"):
                        page.context.clear_cookies()
                    page.goto(base + path + ("&" if "?" in path else "?") + f"lang={lang}")
                    page.wait_for_load_state("networkidle")
                    if not args.viewport_only:  # load the lazy pictures and let the reveal-on-scroll finish
                        page.evaluate(
                            "async () => { for (let y = 0; y < document.body.scrollHeight; y += 600) {"
                            " window.scrollTo(0, y); await new Promise(r => setTimeout(r, 60)); }"
                            " window.scrollTo(0, 0);"
                            " document.querySelectorAll('.reveal').forEach(e => e.classList.add('in'));"
                            " await Promise.all(Array.from(document.images).map(i => i.complete ? 0 :"
                            " new Promise(r => { i.onload = i.onerror = r; }))); }"
                        )
                    page.wait_for_timeout(400)
                    target = out / f"{name}-{width}-{lang}{'-dark' if args.dark else ''}.png"
                    page.screenshot(path=str(target), full_page=not args.viewport_only)
                    scroll = page.evaluate("document.documentElement.scrollWidth - document.documentElement.clientWidth")
                    note = f"  horizontal overflow {scroll}px" if scroll > 0 else ""
                    print(f"{target}{note}")
                    if name in ("signin", "signup", "forgot"):
                        page.goto(base + "account/signin/")
                        page.fill("#signin-email", TEST_ACCOUNT["email"])
                        page.fill("#signin-password", TEST_ACCOUNT["password"])
                        page.click('[data-form="signin"] [type="submit"]')
                        page.wait_for_url("**/account/")
                for error in errors:
                    print(f"page error ({width}, {lang}): {error}", file=sys.stderr)
                context.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())

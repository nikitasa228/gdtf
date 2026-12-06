#!/usr/bin/env python3
"""Takes screenshots of the website's pages at 1440 and 390 px, in Russian and English.

By default the static site is built and served from a sub-folder of a plain file server (as on an ordinary host), and
every page of the build is shot (the names are the page paths: "index", "features-light", "docs-cli", …). With --api
the build with accounts is served by the mock accounts API instead, so the account pages show their real states (the
sign-in and sign-up forms, the dashboard of a confirmed test account).

    PLAYWRIGHT_BROWSERS_PATH=/opt/pw-browsers python3 website/tests/screenshots.py --out /tmp/shots
    python3 website/tests/screenshots.py --out /tmp/shots --only index pricing --widths 390 --langs en --dark
    python3 website/tests/screenshots.py --out /tmp/shots --api --only signin dashboard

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

from browser import browser, served_site, static_site  # noqa: E402

API_PAGES = {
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
SIGNED_OUT = ("signin", "signup", "forgot")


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


def static_pages(dist: Path) -> dict[str, str]:
    """name → path of every page of a static build (from its build-info.json)."""
    info = json.loads((dist / "build-info.json").read_text(encoding="utf-8"))
    pages = {}
    for out in info["pages"]:
        name = out[: -len("/index.html")].replace("/", "-") if out.endswith("/index.html") else out.removesuffix(".html")
        pages[name] = out
    return pages


def sign_in(page: object, base: str) -> None:
    page.goto(base + "account/signin/")  # type: ignore[attr-defined]
    page.fill("#signin-email", TEST_ACCOUNT["email"])  # type: ignore[attr-defined]
    page.fill("#signin-password", TEST_ACCOUNT["password"])  # type: ignore[attr-defined]
    page.click('[data-form="signin"] [type="submit"]')  # type: ignore[attr-defined]
    page.wait_for_url("**/account/")  # type: ignore[attr-defined]


def shoot(page: object, url: str, target: Path, full: bool) -> None:
    page.goto(url)  # type: ignore[attr-defined]
    page.wait_for_load_state("networkidle")  # type: ignore[attr-defined]
    if full:  # load the lazy pictures and let the reveal-on-scroll finish
        page.evaluate(  # type: ignore[attr-defined]
            "async () => { for (let y = 0; y < document.body.scrollHeight; y += 600) {"
            " window.scrollTo(0, y); await new Promise(r => setTimeout(r, 60)); }"
            " window.scrollTo(0, 0);"
            " document.querySelectorAll('.reveal').forEach(e => e.classList.add('in'));"
            # only the pictures that are drawn: a lazy one in the other language's hidden text never loads
            " await Promise.race([new Promise(r => setTimeout(r, 5000)), Promise.all(Array.from(document.images)"
            ".filter(i => i.getClientRects().length).map(i => i.complete ? 0 :"
            " new Promise(r => { i.onload = i.onerror = r; })))]); }"
        )
    page.wait_for_timeout(400)  # type: ignore[attr-defined]
    page.screenshot(path=str(target), full_page=full)  # type: ignore[attr-defined]
    scroll = page.evaluate("document.documentElement.scrollWidth - document.documentElement.clientWidth")  # type: ignore[attr-defined]
    print(f"{target}{f'  horizontal overflow {scroll}px' if scroll > 0 else ''}")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="screenshots.py", description=__doc__.split("\n\n")[0])
    parser.add_argument("--out", required=True, help="folder for the PNG files")
    parser.add_argument("--only", nargs="*", help="only these pages (names as printed, e.g. index pricing docs-cli)")
    parser.add_argument("--widths", nargs="*", type=int, default=[1440, 390])
    parser.add_argument("--langs", nargs="*", choices=("ru", "en"), default=["ru", "en"])
    parser.add_argument("--dark", action="store_true", help="emulate the dark OS theme")
    parser.add_argument("--viewport-only", action="store_true", help="only the first screen, not the whole page")
    parser.add_argument("--api", action="store_true", help="the build with accounts, served by the mock API")
    parser.add_argument("--file", action="store_true", help="static build: open the pages from disk (file://)")
    args = parser.parse_args(argv)
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    suffix = "-dark" if args.dark else ""

    if args.api:
        site = served_site()
    else:
        site = static_site()
    with site as served, browser() as chromium:
        if args.api:
            base, pages = served, API_PAGES  # type: ignore[assignment]
            create_account(base)
        else:
            base, dist = served  # type: ignore[misc]
            pages = static_pages(dist)
            if args.file:
                base = dist.as_uri() + "/"
        unknown = set(args.only or ()) - set(pages)
        if unknown:
            parser.error(f"unknown page(s): {', '.join(sorted(unknown))}; known: {', '.join(sorted(pages))}")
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
                if args.api:
                    sign_in(page, base)
                for name, path in pages.items():
                    if args.only and name not in args.only:
                        continue
                    if args.api and name in SIGNED_OUT:
                        page.context.clear_cookies()
                    url = base + path + ("&" if "?" in path else "?") + f"lang={lang}"
                    shoot(page, url, out / f"{name}-{width}-{lang}{suffix}.png", not args.viewport_only)
                    if args.api and name in SIGNED_OUT:
                        sign_in(page, base)
                for error in errors:
                    print(f"page error ({width}, {lang}): {error}", file=sys.stderr)
                context.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())

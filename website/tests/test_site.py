#!/usr/bin/env python3
"""Tests of the website scripts (build.py, check.py), of the page sources' rules and of the mock accounts API.

Every build runs in a throw-away copy of the parts of the repository the build reads (website/, Directory.Build.props,
_specs/fixtures_index.json and docs/images as links), so a test can break any input without touching the real files.
Standard library only; Pillow with WebP support is needed for the builds (as in the Pages workflow), the tests that
simulate a Pillow without WebP or no Pillow at all patch it away. The browser tests are in test_browser.py.

    python3 website/tests/test_site.py            # about a minute
    python3 -m unittest discover -s website/tests
"""
from __future__ import annotations

import http.cookiejar
import importlib.util
import json
import os
import re
import shutil
import socket
import subprocess
import sys
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
import zipfile
from pathlib import Path

TESTS = Path(__file__).resolve().parent
WEBSITE = TESTS.parent
REPO = WEBSITE.parent
SOURCE = WEBSITE / "src"
SITE_URL = "https://nikitasa228.github.io/gdtf/"
MAIN_SITE = "https://candela.example/"
#: The site map of the static build (website/README.md "Карта сайта"); no fixture catalogue, by the owner's wish.
STATIC_PAGES = (
    "index.html", "features/index.html", "features/light/index.html", "features/beams/index.html",
    "features/rendering/index.html", "features/library/index.html", "features/mvr/index.html",
    "features/control/index.html", "features/cabling/index.html", "features/atmosphere/index.html",
    "gallery/index.html", "use-cases/index.html", "specs/index.html", "pricing/index.html", "download/index.html",
    "docs/index.html", "docs/install/index.html", "docs/first-scene/index.html", "docs/editor/index.html",
    "docs/shortcuts/index.html", "docs/cli/index.html", "docs/protocols/index.html", "releases/index.html",
    "roadmap/index.html", "faq/index.html", "about/index.html", "contact/index.html", "privacy/index.html",
    "terms/index.html", "imprint/index.html", "404.html",
)
ACCOUNT_PAGES = ("account/index.html", "account/signin/index.html", "account/signup/index.html",
                 "account/forgot/index.html", "account/reset/index.html", "account/verify/index.html")
#: The pages of the build with accounts that the tests look at.
PAGES = ("index.html", "pricing/index.html", "download/index.html", "privacy/index.html", "terms/index.html",
         "imprint/index.html", *ACCOUNT_PAGES)

try:
    from PIL import features

    HAVE_WEBP = bool(features.check("webp"))
except ImportError:  # pragma: no cover - depends on the machine
    HAVE_WEBP = False

sys.path.insert(0, str(TESTS))
from mock_api import make_server  # noqa: E402  (the folder is put on the path just above)


def load_build_module():
    """build.py as a module, for its pure functions."""
    spec = importlib.util.spec_from_file_location("candela_site_build", WEBSITE / "build.py")
    module = importlib.util.module_from_spec(spec)  # type: ignore[arg-type]
    sys.modules[spec.name] = module  # type: ignore[union-attr]
    spec.loader.exec_module(module)  # type: ignore[union-attr]
    return module


def make_tree(root: Path) -> Path:
    """Copies what build.py reads into root (pictures as per-file links); returns the copy's website folder."""
    site = root / "website"
    site.mkdir(parents=True)
    for name in ("build.py", "check.py", "release.json", "images.json", "plans.json", "legal.json", "nav.json"):
        shutil.copy2(WEBSITE / name, site / name)
    shutil.copytree(SOURCE, site / "src")
    shutil.copy2(REPO / "Directory.Build.props", root / "Directory.Build.props")
    (root / "_specs").mkdir()
    shutil.copy2(REPO / "_specs" / "fixtures_index.json", root / "_specs" / "fixtures_index.json")
    images = root / "docs" / "images"
    images.mkdir(parents=True)
    for picture in (REPO / "docs" / "images").iterdir():
        if picture.is_file():
            os.symlink(picture, images / picture.name)
    return site


def run(args: list[str], cwd: Path | None = None, prelude: str = "") -> subprocess.CompletedProcess:
    """Runs a website script (args[0]) with Python; `prelude` is Python code run first in the same interpreter."""
    if prelude:
        code = (
            f"{prelude}\nimport runpy, sys\nsys.argv = {args!r}\n"
            f"runpy.run_path({args[0]!r}, run_name='__main__')"
        )
        command = [sys.executable, "-c", code]
    else:
        command = [sys.executable, *args]
    return subprocess.run(command, cwd=cwd, capture_output=True, text=True, timeout=600, check=False)


#: check.py accepts the skeleton pages marked "draft" while the page writers fill them in; the published site is
#: checked without it (the Pages workflow), and test_drafts_are_refused proves the flag matters.
DRAFTS = ("--allow-drafts",)

NO_PILLOW = "import sys\nsys.modules['PIL'] = None"
NO_WEBP = (
    "from PIL import features\n_check = features.check\n"
    "features.check = lambda feature, *a, **k: False if feature == 'webp' else _check(feature, *a, **k)"
)


def luminance(colour: str) -> float:
    channels = [int(colour[i:i + 2], 16) / 255 for i in (1, 3, 5)]
    lin = [c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4 for c in channels]
    return 0.2126 * lin[0] + 0.7152 * lin[1] + 0.0722 * lin[2]


def contrast(a: str, b: str) -> float:
    high, low = sorted((luminance(a), luminance(b)), reverse=True)
    return (high + 0.05) / (low + 0.05)


class SourceTests(unittest.TestCase):
    """The page sources, stylesheet and scripts keep the site's rules."""

    css = (SOURCE / "assets" / "site.css").read_text(encoding="utf-8")
    js = (SOURCE / "assets" / "site.js").read_text(encoding="utf-8")
    account_js = (SOURCE / "assets" / "account.js").read_text(encoding="utf-8")
    boot = (SOURCE / "assets" / "boot.js").read_text(encoding="utf-8")
    pages = {p.name: p.read_text(encoding="utf-8") for p in (SOURCE / "pages").glob("*.html")}
    partials = {p.name: p.read_text(encoding="utf-8") for p in (SOURCE / "partials").glob("*.html")}

    def all_html(self) -> dict[str, str]:
        return {**self.pages, **self.partials}

    def test_every_page_starts_with_its_header(self) -> None:
        outs = set()
        for name, text in self.pages.items():
            with self.subTest(page=name):
                self.assertRegex(text, r"\A<!--page\s*\{")
                header = json.loads(re.match(r"<!--page\s*(\{.*?\})\s*-->", text, re.DOTALL).group(1))  # type: ignore[union-attr]
                if "static" in header.get("modes", ["static"]):
                    outs.add(header["out"])
        self.assertEqual(outs, set(STATIC_PAGES))
        self.assertNotIn("fixtures.html", self.pages)  # no fixture catalogue on the site

    def test_pages_link_with_placeholders(self) -> None:
        """Page links are {{link:…}} (checked, relative, explicit index.html in the static build) and pictures are
        {{root}}img/…, so a page works at any depth; no source writes a root-relative address."""
        for name, text in self.all_html().items():
            with self.subTest(page=name):
                self.assertIsNone(re.search(r'\s(?:href|src)="/(?!/)', text), name)
                if name != "account.html":
                    self.assertIsNone(re.search(r'\ssrc="img/', text), f"{name}: use {{{{root}}}}img/…")

    def test_no_document_skeleton_or_inline_code(self) -> None:
        for name, text in self.all_html().items():
            with self.subTest(page=name):
                for tag in ("!doctype", "html", "head", "body", "style"):
                    self.assertIsNone(re.search(rf"<{tag}[\s>]", text, re.IGNORECASE), f"<{tag}> in {name}")
                self.assertNotIn(" style=", text)
                for script in re.finditer(r"<script\b([^>]*)>", text):
                    self.assertIn('type="application/json"', script.group(1), f"an inline script in {name}")

    def test_no_external_resources(self) -> None:
        for name, text in self.all_html().items():
            with self.subTest(page=name):
                self.assertIsNone(re.search(r'<(?:link|script|img|source)\b[^>]*\b(?:href|src)="https?://', text))
        self.assertNotRegex(self.css, r"url\(\s*['\"]?https?:")
        self.assertNotIn("@import", self.css)
        self.assertNotIn("fonts.googleapis.com", self.css + "".join(self.all_html().values()))

    def test_no_download_attribute_on_links(self) -> None:
        for name, text in self.all_html().items():
            self.assertIsNone(re.search(r"<a\b[^>]*\sdownload[\s=>]", text), name)

    def test_safe_area_gutter(self) -> None:
        self.assertIn("--gutter: max(20px, env(safe-area-inset-left, 0px));", self.css)
        self.assertIn("--gutter-r: max(20px, env(safe-area-inset-right, 0px));", self.css)

    def test_both_colour_schemes(self) -> None:
        self.assertIn("color-scheme: light dark;", self.css)
        self.assertIn("@media (prefers-color-scheme: dark) {\n  :root {", self.css)
        self.assertRegex(self.css, r"body \{[^}]*background: var\(--bg\);")
        # Marketing sections keep their own tone in either theme.
        for tone in (".tone-light", ".tone-dark"):
            self.assertIn(tone, self.css)

    def test_text_contrast(self) -> None:
        """WCAG AA: body text 4.5:1 and the amber used as text / focus ring on its ground, in both palettes."""
        light = self.css[self.css.index(":root {"):self.css.index("@media (prefers-color-scheme: dark)")]
        dark = self.css[self.css.index("@media (prefers-color-scheme: dark) {\n  :root {"):]
        dark = dark[:dark.index("}\n}")]

        def token(block: str, name: str) -> str:
            match = re.search(rf"--{name}:\s*(#[0-9a-fA-F]{{6}})", block)
            self.assertIsNotNone(match, name)
            return match.group(1)  # type: ignore[union-attr]

        for block in (light, dark):
            for name in ("text", "text-2", "link"):
                self.assertGreaterEqual(contrast(token(block, name), token(block, "bg")), 4.5, name)
        self.assertGreaterEqual(contrast(token(light, "on-amber"), token(light, "amber")), 4.5)
        self.assertIn(":focus-visible { outline: 3px solid var(--link);", self.css)

    def test_every_ground_sets_its_link_colour(self) -> None:
        """A rule that redefines the text colour for its own ground (a dark tile, a tone, the footer) also sets the
        amber used for links and the focus ring there; else a link keeps the amber of the page's ground (the light
        page's dark amber on a black tile is 4.2:1)."""
        for rule in re.finditer(r"([^{}]+)\{([^{}]*--text:\s*#[0-9a-fA-F]{6}[^{}]*)\}", self.css):
            selector, body = rule.group(1).strip(), rule.group(2)
            if selector == ":root":
                continue
            with self.subTest(rule=selector):
                text = re.search(r"--text:\s*(#[0-9a-fA-F]{6})", body).group(1)  # type: ignore[union-attr]
                link = re.search(r"--link:\s*(#[0-9a-fA-F]{6})", body)
                self.assertIsNotNone(link, f"{selector} sets --text but not --link")
                ground = re.search(r"--(?:bg|surface):\s*(#[0-9a-fA-F]{3,6})\b", body)
                if ground:
                    value = ground.group(1)
                    if len(value) == 4:
                        value = "#" + "".join(c * 2 for c in value[1:])
                    self.assertGreaterEqual(contrast(link.group(1), value), 4.5, selector)  # type: ignore[union-attr]
                    self.assertGreaterEqual(contrast(text, value), 4.5, selector)

    def test_hero_pictures_are_not_blown_up_or_cut(self) -> None:
        """The hero picture is drawn up to 1280 px wide with a vignette and, on a phone, cropped at the sides: fine for
        a render, wrong for an editor screenshot (its panels fade out or are cut off) or a small picture."""
        for name, text in self.pages.items():
            for figure in re.finditer(r'<figure class="hero-figure([^"]*)">\s*<img src="\{\{root\}\}img/([\w-]+)', text):
                classes, picture = figure.group(1).split(), figure.group(2)
                with self.subTest(page=name, picture=picture):
                    if picture.startswith(("editor-", "install-")):
                        self.assertIn("ui", classes, f"{name}: an editor screenshot in the hero needs .ui")
                    source = REPO / "docs" / "images" / f"{picture}.png"
                    if source.exists() and "ui" not in classes:
                        with source.open("rb") as file:
                            width = int.from_bytes(file.read(24)[16:20], "big")  # the PNG header's width
                        if width < 900:
                            self.assertIn("compact", classes, f"{name}: {picture} is {width} px wide")
        self.assertIn(".hero-figure.ui img", self.css)
        self.assertIn(".hero-figure.compact", self.css)

    def test_reduced_motion(self) -> None:
        self.assertIn("@media (prefers-reduced-motion: reduce)", self.css)
        # Content is visible at rest: only the script's .motion class hides what has not scrolled in yet.
        self.assertNotRegex(self.css, r"(?m)^\.reveal\s*\{[^}]*opacity:\s*0")
        self.assertIn(".motion .reveal { opacity: 0;", self.css)
        self.assertIn("prefers-reduced-motion: reduce", self.js)

    def test_language_is_set_before_the_page_is_drawn(self) -> None:
        self.assertIn('root.setAttribute("lang", lang)', self.boot)
        self.assertIn('getItem("candela-lang")', self.boot)
        self.assertIn('const LANG_KEY = "candela-lang";', self.js)

    def test_account_forms_exist_only_with_accounts(self) -> None:
        self.assertRegex(self.pages["account.html"], r'"modes": \["api"\]')
        for name, text in self.all_html().items():
            if name != "account.html":
                self.assertNotIn("<form", text, name)

    def test_script_writes_no_html_from_data(self) -> None:
        """Texts from the server are put in with textContent; innerHTML only takes the script's own icon."""
        for js in (self.js, self.account_js):
            for match in re.finditer(r"\.innerHTML\s*=\s*([^;]+);", js):
                self.assertEqual(match.group(1).strip(), "CHECK_SVG")
            self.assertNotIn("insertAdjacentHTML", js)
            self.assertNotIn("eval(", js)

    def test_site_script_works_from_disk(self) -> None:
        """site.js runs in the static build too: a classic script that never calls a server."""
        for js in (self.js, self.boot):
            self.assertNotRegex(js, r"\bfetch\s*\(|XMLHttpRequest|^\s*import\s|^\s*export\s")
        self.assertNotIn("/api", self.js)

    def test_api_calls_follow_the_contract(self) -> None:
        js = self.account_js
        self.assertIn('credentials: "same-origin"', js)
        self.assertIn('headers["X-CSRF-Token"] = readCookie("candela_csrf")', js)
        for call in ('"/auth/register"', '"/auth/verify"', '"/auth/resend"', '"/auth/login"', '"/auth/logout"',
                     '"/auth/forgot"', '"/auth/reset"', '"/me"', '"/me/password"', '"/me/plan"', '"/me/export"',
                     '"/plans"'):
            self.assertIn(call, js)
        for code in ("invalid_email", "weak_password", "name_required", "terms_required", "rate_limited",
                     "invalid_token", "expired_token", "invalid_credentials", "email_not_verified", "csrf", "network"):
            self.assertRegex(js, rf"\b{code}\b", code)


class PlanMathTests(unittest.TestCase):
    """Prices from plans.json."""

    build = load_build_module()

    def test_yearly_prices(self) -> None:
        prices = self.build.plan_prices({"monthly": 29}, 20)
        self.assertEqual(prices, {"monthly": 29.0, "yearly-month": 23.2, "yearly": 278.4, "saving": 69.6})
        self.assertEqual(self.build.plan_prices({"monthly": 79}, 20)["yearly"], 758.4)

    def test_money_in_both_languages(self) -> None:
        fmt = self.build.format_money
        self.assertEqual(fmt(29, "EUR", "en"), "€29")
        self.assertEqual(fmt(23.2, "EUR", "en"), "€23.20")
        self.assertEqual(fmt(23.2, "EUR", "ru"), "23,20 €")
        self.assertEqual(fmt(1758.4, "EUR", "ru"), "1 758,40 €")
        self.assertEqual(fmt(0, "EUR", "ru"), "0 €")

    def test_the_real_plans_file_is_valid(self) -> None:
        plans = self.build.load_plans(WEBSITE / "plans.json")
        self.assertEqual([p["id"] for p in plans["plans"]], ["free", "pro", "studio"])
        self.assertEqual([p["monthly"] for p in plans["plans"]], [0, 29, 79])
        self.assertEqual(plans["yearlyDiscountPercent"], 20)
        self.assertFalse(plans["paymentsEnabled"])
        self.assertEqual(plans["plans"][0]["limits"]["liveUniverses"], 1)
        self.assertTrue(plans["plans"][1].get("highlight"))


class BuildTests(unittest.TestCase):
    """build.py in a throw-away copy of the repository."""

    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp(prefix="candela-site-"))
        self.site = make_tree(self.tmp)
        self.build = str(self.site / "build.py")
        self.check = str(self.site / "check.py")
        self.dist = self.site / "dist"

    def tearDown(self) -> None:
        shutil.rmtree(self.tmp, ignore_errors=True)

    def assert_exit(self, result: subprocess.CompletedProcess, code: int) -> None:
        self.assertEqual(result.returncode, code, f"stdout:\n{result.stdout}\nstderr:\n{result.stderr}")

    def page(self, name: str = "index.html") -> str:
        return (self.dist / name).read_text(encoding="utf-8")

    @unittest.skipUnless(HAVE_WEBP, "needs Pillow with WebP")
    def test_default_build_passes_check(self) -> None:
        self.assert_exit(run([self.build, "--base-url", SITE_URL, "--quiet"]), 0)
        self.assert_exit(run([self.check, *DRAFTS]), 0)
        for name in STATIC_PAGES:
            self.assertTrue((self.dist / name).is_file(), name)
        self.assertFalse((self.dist / "account").exists())
        self.assertFalse((self.dist / "fixtures").exists())
        info = json.loads((self.dist / "build-info.json").read_text(encoding="utf-8"))
        self.assertEqual((info["mode"], info["accounts"], info["api"]), ("static", False, None))
        page = self.page()
        self.assertTrue(page.startswith('<!doctype html>\n<html lang="ru" data-default-lang="ru">'))
        self.assertIn('<meta name="viewport" content="width=device-width, initial-scale=1, viewport-fit=cover">', page)
        self.assertIn(f'<meta property="og:image" content="{SITE_URL}img/og.jpg">', page)
        self.assertIn(f'<link rel="canonical" href="{SITE_URL}pricing/">', self.page("pricing/index.html"))
        # The language picker runs in <head>, before the body is drawn; the rest is a classic deferred script (a
        # module would be refused on file://).
        head = page[:page.index("</head>")]
        self.assertRegex(head, r'<script src="assets/boot\.js\?v=[0-9a-f]{10}"></script>')
        self.assertRegex(head, r'<script defer src="assets/site\.js\?v=[0-9a-f]{10}"></script>')
        self.assertNotIn('type="module"', page)
        self.assertIn('src="../../assets/boot.js?v=', self.page("docs/cli/index.html"))
        for name in (".nojekyll", "sitemap.xml", "robots.txt", "img/og.jpg", "favicon.svg", "assets/site.css"):
            self.assertTrue((self.dist / name).is_file(), name)
        self.assertFalse((self.dist / "assets" / "account.js").exists())
        sitemap = (self.dist / "sitemap.xml").read_text(encoding="utf-8")
        self.assertIn(f"<loc>{SITE_URL}features/</loc>", sitemap)
        drafts = [out[: -len("index.html")] for out in info["drafts"]]
        self.assertFalse([d for d in drafts if f"<loc>{SITE_URL}{d}</loc>" in sitemap])  # drafts are not indexed
        self.assertNotIn("account", (self.dist / "robots.txt").read_text(encoding="utf-8"))

    @unittest.skipUnless(HAVE_WEBP, "needs Pillow with WebP")
    def test_static_links_are_relative_and_name_their_file(self) -> None:
        """The static build works in any folder of a host and from disk: every link is relative and names its file."""
        self.assert_exit(run([self.build, "--quiet"]), 0)
        for name in STATIC_PAGES:
            page = self.page(name)
            body = page[page.index("<body"):]
            with self.subTest(page=name):
                for url in re.findall(r'\s(?:href|src)="([^"]*)"', body):
                    if url.startswith(("https:", "mailto:", "#")):
                        continue
                    self.assertFalse(url.startswith("/"), url)
                    path = url.split("#")[0].split("?")[0]
                    self.assertTrue(path.endswith((".html", ".webp", ".jpg", ".png", ".svg", ".css", ".js")), url)
        docs = self.page("docs/cli/index.html")
        self.assertIn('href="../../index.html"', docs)  # the logo, two folders down
        self.assertIn('href="../../pricing/index.html"', docs)
        self.assertIn('href="../shortcuts/index.html"', docs)  # previous / next
        self.assertIn('class="gn-logo" href="index.html"', self.page())  # the home page's own logo

    @unittest.skipUnless(HAVE_WEBP, "needs Pillow with WebP")
    def test_static_navigation(self) -> None:
        """The menu, its panels, the section bar, breadcrumbs, previous / next and the footer come from nav.json."""
        self.assert_exit(run([self.build, "--quiet"]), 0)
        page = self.page("features/beams/index.html")
        menu = page[page.index('<ul class="gn-links"'):page.index("</header>")]
        for label in ("Обзор", "Возможности", "Галерея", "Документация", "Тарифы", "Скачать"):
            self.assertIn(f'<span lang="ru">{label}</span>', menu)
        self.assertNotIn("Приборы<", menu)
        self.assertIn('aria-controls="gn-panel-features"', menu)
        self.assertIn('href="../light/index.html"', menu)
        self.assertIn('<a class="gn-top is-current" href="../index.html">', menu)
        start = page.index('<nav class="sn')
        bar = page[start:page.index("</nav>", start)]
        self.assertIn('href="./index.html" aria-current="page"', bar)
        self.assertIn('class="crumbs"', page)
        footer = page[page.index("<footer"):]
        for out in ("privacy", "terms", "imprint", "roadmap", "releases", "docs/cli", "use-cases"):
            self.assertIn(f'href="../../{out}/index.html"', footer, out)
        docs = self.page("docs/install/index.html")
        self.assertIn('class="pn-prev" href="../index.html" rel="prev"', docs)
        self.assertIn('class="pn-next" href="../first-scene/index.html" rel="next"', docs)

    @unittest.skipUnless(HAVE_WEBP, "needs Pillow with WebP")
    def test_not_found_page_links_from_the_site_root(self) -> None:
        # A host sends 404.html for a missing address at any depth: with a known base URL its links start from a
        # <base href>; without one they are relative to the site's top folder.
        self.assert_exit(run([self.build, "--base-url", SITE_URL, "--quiet"]), 0)
        page = self.page("404.html")
        self.assertIn('<base href="/gdtf/">', page)
        self.assertIn('<meta name="robots" content="noindex">', page)
        self.assertIn('href="./pricing/index.html"', page)
        self.assertNotIn("404", (self.dist / "sitemap.xml").read_text(encoding="utf-8"))
        self.assert_exit(run([self.build, "--api", "--quiet"]), 0)
        self.assertIn('<base href="/">', self.page("404.html"))
        self.assertIn('href="./pricing/"', self.page("404.html"))
        self.assert_exit(run([self.check, *DRAFTS]), 0)
        self.assert_exit(run([self.build, "--quiet"]), 0)
        self.assertNotIn("<base", self.page("404.html"))

    @unittest.skipUnless(HAVE_WEBP, "needs Pillow with WebP")
    def test_static_build_has_no_server_parts(self) -> None:
        for flag in ("--static", "--no-accounts"):
            with self.subTest(flag=flag):
                result = run([self.build, flag, "--site-url", MAIN_SITE, "--quiet"])
                self.assert_exit(result, 0)
                self.assertIn("--site-url is ignored", result.stderr)
                for name in STATIC_PAGES:
                    page = self.page(name).split('<script type="application/json"')[0]
                    for word in ("<form", "candela:api", "data-account", "account/", "/api", MAIN_SITE,
                                 'type="module"', "fixtures-data"):
                        self.assertNotIn(word, page, f"{word} in {name}")
                for script in (self.dist / "assets").glob("*.js"):
                    self.assertNotRegex(script.read_text(encoding="utf-8"), r"\bfetch\s*\(", script.name)
                self.assert_exit(run([self.check, *DRAFTS]), 0)

    @unittest.skipUnless(HAVE_WEBP, "needs Pillow with WebP")
    def test_static_pricing_has_no_sign_up(self) -> None:
        self.assert_exit(run([self.build, "--quiet"]), 0)
        pricing = self.page("pricing/index.html")
        self.assertIn('href="../download/index.html" data-plan-action="free"', pricing)
        self.assertNotIn("signup", pricing)
        # No contact address yet: the button is an inert "coming soon", and the missing address is highlighted.
        self.assertIn('aria-disabled="true" data-plan-action="pro"', pricing)
        self.assertIn('data-legal="email"', pricing)
        legal = json.loads((self.site / "legal.json").read_text(encoding="utf-8"))
        legal["email"] = "hello@candela.example"
        (self.site / "legal.json").write_text(json.dumps(legal, ensure_ascii=False), encoding="utf-8")
        self.assert_exit(run([self.build, "--quiet"]), 0)
        pricing = self.page("pricing/index.html")
        self.assertIn('href="mailto:hello@candela.example?subject=Candela%20Studio" data-plan-action="studio"', pricing)
        self.assertEqual(pricing.count('<p class="plan-soon">'), 2)  # Pro and Studio: coming soon
        self.assertIn("mailto:hello@candela.example", self.page("contact/index.html"))

    @unittest.skipUnless(HAVE_WEBP, "needs Pillow with WebP")
    def test_zip_for_upload(self) -> None:
        target = self.tmp / "upload.zip"
        self.assert_exit(run([self.build, "--zip", str(target), "--quiet"]), 0)
        with zipfile.ZipFile(target) as archive:
            names = set(archive.namelist())
        self.assertIn("index.html", names)
        self.assertIn("docs/cli/index.html", names)
        self.assertIn("assets/site.css", names)
        self.assertNotIn("build-info.json", names)
        self.assertEqual(names, {p.relative_to(self.dist).as_posix() for p in self.dist.rglob("*")
                                 if p.is_file() and p.name != "build-info.json"})

    @unittest.skipUnless(HAVE_WEBP, "needs Pillow with WebP")
    def test_drafts_are_refused(self) -> None:
        source = self.site / "src" / "pages" / "contact.html"
        text = source.read_text(encoding="utf-8")
        if '"draft": true' not in text:
            source.write_text(text.replace('"nav": "contact",', '"nav": "contact",\n  "draft": true,', 1),
                              encoding="utf-8")
        self.assert_exit(run([self.build, "--quiet"]), 0)
        self.assertIn('<meta name="robots" content="noindex">', self.page("contact/index.html"))
        result = run([self.check])
        self.assert_exit(result, 1)
        self.assertIn("contact/index.html", result.stderr)
        self.assertIn("drafts", result.stderr)
        self.assert_exit(run([self.check, "--allow-drafts"]), 0)

    @unittest.skipUnless(HAVE_WEBP, "needs Pillow with WebP")
    def test_with_accounts(self) -> None:
        self.assert_exit(run([self.build, "--api", "--quiet"]), 0)
        for name in PAGES:
            self.assertIn('<meta name="candela:api" content="/api">', self.page(name), name)
        self.assertIn('data-accounts="on"', self.page())
        signup = self.page("account/signup/index.html")
        self.assertIn('data-initial-view="signup"', signup)
        self.assertIn('<form class="form" data-form="signup" novalidate>', signup)
        self.assertIn("<fieldset disabled data-ready>", signup)  # enabled by the script only
        self.assertIn('id="plans-data"', signup)
        self.assertIn('<meta name="robots" content="noindex">', signup)
        self.assertIn('<meta name="referrer" content="no-referrer">', self.page("account/reset/index.html"))
        self.assertNotIn("Аккаунты — на основном сайте.", signup)
        self.assert_exit(run([self.check, *DRAFTS]), 0)
        self.assert_exit(run([self.build, "--api", "/accounts/v1/", "--quiet"]), 0)
        self.assertIn('<meta name="candela:api" content="/accounts/v1">', self.page())

    @unittest.skipUnless(HAVE_WEBP, "needs Pillow with WebP")
    def test_english_default(self) -> None:
        self.assert_exit(run([self.build, "--lang", "en", "--quiet"]), 0)
        page = self.page()
        self.assertIn('<html lang="en" data-default-lang="en"', page)
        self.assertRegex(page, r'<meta name="description" content="Candela is a stage lighting visualiser')
        self.assertRegex(page, r"<title [^>]*>Candela — see the light before load-in</title>")
        self.assert_exit(run([self.check, *DRAFTS]), 0)

    def test_usage_errors_exit_2_and_write_nothing(self) -> None:
        before = (self.site / "release.json").read_text(encoding="utf-8")
        for args in (
            ["--serve", "0"],
            ["--lang", "de"],
            ["--write-release"],
            ["--base-url", "ftp://example.org/"],
            ["--site-url", "javascript:alert(1)"],
            ["--site-url", 'https://example.org/a"onmouseover="x'],  # would break out of an href attribute
            ["--site-url", "https://example.org/<b>"],
            ["--site-url", "https://example.org/?from=pages"],  # the account paths are appended to it
            ["--base-url", "https://example.org/#top"],
            ["--download-url", "https://example.org/setup .exe"],
            ["--download-url", "http://example.org/setup.exe"],
            ["--repo-url", "not a url"],
            ["--api", "https://api.example.org/"],
            ["--api", "/"],
            ["--api", "/a b"],
            ["--api", "--no-accounts"],
            ["--no-accounts", "--api", "/api"],
        ):
            with self.subTest(args=args):
                result = run([self.build, *args])
                self.assert_exit(result, 2)
                self.assertIn("error:", result.stderr)
        self.assertFalse(self.dist.exists())
        self.assertEqual((self.site / "release.json").read_text(encoding="utf-8"), before)

    def test_missing_source_picture_fails(self) -> None:
        (self.tmp / "docs" / "images" / "editor-walls-floors.png").unlink()
        result = run([self.build, "--quiet"])
        self.assert_exit(result, 1)
        self.assertIn("docs/images/editor-walls-floors.png does not exist", result.stderr)
        # No page is written, and the half-written folder is marked as an unfinished build.
        self.assertFalse((self.dist / "index.html").exists())
        self.assertEqual(json.loads((self.dist / "build-info.json").read_text(encoding="utf-8")), {"complete": False})
        self.assert_exit(run([self.check, *DRAFTS]), 2)

    def test_stale_release_stops_the_build(self) -> None:
        props = self.tmp / "Directory.Build.props"
        props.write_text(re.sub(r"<CandelaPreview>\d+<", "<CandelaPreview>9<", props.read_text(encoding="utf-8")),
                         encoding="utf-8")
        result = run([self.build, "--quiet"])
        self.assert_exit(result, 1)
        self.assertIn("Directory.Build.props is at 0.1.0-preview.9", result.stderr)

    def test_malformed_release_json(self) -> None:
        for content in ("[]", "{", '{"version": "0.1.0-preview.2"}',
                        json.dumps({"version": "0.1.0-preview.2", "installer": "x.exe", "size_bytes": True,
                                    "sha256": "zz"})):
            with self.subTest(content=content):
                (self.site / "release.json").write_text(content, encoding="utf-8")
                result = run([self.build, "--quiet"])
                self.assert_exit(result, 1)
                self.assertIn("release.json", result.stderr)
                self.assertNotIn("Traceback", result.stderr)

    def test_malformed_plans_json(self) -> None:
        good = json.loads((self.site / "plans.json").read_text(encoding="utf-8"))

        def variant(change) -> dict:
            data = json.loads(json.dumps(good))
            change(data)
            return data

        cases = {
            "not json": "{",
            "a list": "[]",
            "negative price": variant(lambda d: d["plans"][1].update(monthly=-1)),
            "free costs money": variant(lambda d: d["plans"][0].update(monthly=5)),
            "missing plan": variant(lambda d: d["plans"].pop()),
            "plans out of order": variant(lambda d: d["plans"].reverse()),
            "no English feature": variant(lambda d: d["plans"][1]["features"][0].pop("en")),
            "discount 100": variant(lambda d: d.update(yearlyDiscountPercent=100)),
            "boolean price": variant(lambda d: d["plans"][2].update(monthly=True)),
            "seats zero": variant(lambda d: d["plans"][2]["limits"].update(seats=0)),
            "two highlights": variant(lambda d: d["plans"][2].update(highlight=True)),
            "table row misses a plan": variant(lambda d: d["comparison"][0]["rows"][0]["values"].pop("studio")),
        }
        for name, content in cases.items():
            with self.subTest(case=name):
                text = content if isinstance(content, str) else json.dumps(content)
                (self.site / "plans.json").write_text(text, encoding="utf-8")
                result = run([self.build, "--quiet"])
                self.assert_exit(result, 1)
                self.assertIn("plans.json", result.stderr)
                self.assertNotIn("Traceback", result.stderr)

    @unittest.skipUnless(HAVE_WEBP, "needs Pillow with WebP")
    def test_prices_come_from_plans_json(self) -> None:
        plans = json.loads((self.site / "plans.json").read_text(encoding="utf-8"))
        plans["plans"][1]["monthly"] = 35
        plans["yearlyDiscountPercent"] = 25
        (self.site / "plans.json").write_text(json.dumps(plans, ensure_ascii=False), encoding="utf-8")
        self.assert_exit(run([self.build, "--quiet"]), 0)
        pricing = self.page("pricing/index.html")
        self.assertIn('<span lang="en">€35</span>', pricing)
        self.assertIn('<span lang="en">€26.25</span>', pricing)  # 35 × (1 − 0.25)
        self.assertIn("€315 a year — you save €105", pricing)
        self.assertIn("−25&nbsp;%", pricing)
        embedded = re.search(r'<script type="application/json" id="plans-data">(.*?)</script>', pricing)
        self.assertEqual(json.loads(embedded.group(1)), plans)  # type: ignore[union-attr]
        self.assert_exit(run([self.check, *DRAFTS]), 0)

    @unittest.skipUnless(HAVE_WEBP, "needs Pillow with WebP")
    def test_legal_details_fill_the_placeholders(self) -> None:
        legal = json.loads((self.site / "legal.json").read_text(encoding="utf-8"))
        legal["email"] = "privacy@candela.example"
        legal["country"] = {"ru": "Германии", "en": "Germany"}
        (self.site / "legal.json").write_text(json.dumps(legal, ensure_ascii=False), encoding="utf-8")
        self.assert_exit(run([self.build, "--quiet"]), 0)
        for name in ("imprint/index.html", "pricing/index.html"):
            page = self.page(name)
            self.assertIn("privacy@candela.example", page)
            self.assertNotIn('data-legal="email"', page)
        self.assert_exit(run([self.build, "--api", "--quiet"]), 0)  # the accounts build's legal texts
        self.assertIn("privacy@candela.example", self.page("privacy/index.html"))
        terms = self.page("terms/index.html")
        self.assertIn("законом Германии", terms.replace("закон Германии", "законом Германии"))
        self.assertIn("The law of Germany applies", terms)
        result = run([self.check, *DRAFTS])
        self.assert_exit(result, 0)
        self.assertIn("placeholder(s) for the site owner", result.stdout)
        self.assert_exit(run([self.check, *DRAFTS, "--require-legal"]), 1)

    def test_page_source_errors(self) -> None:
        pricing = self.site / "src" / "pages" / "pricing.html"
        original = pricing.read_text(encoding="utf-8")
        cases = {
            "no header": original[original.index("-->") + 3:],
            "bad JSON": original.replace('"nav": "pricing",', '"nav": "pricing",,', 1),
            "unknown placeholder": original + "{{nonsense}}",
            "bad argument": original + "{{price:pro:weekly:en}}",
            "unclosed block": original + "<!--if:accounts-->",
            "unknown condition": original + "<!--if:moon-->x<!--/if:moon-->",
            "same output as another page": original.replace('"out": "pricing/index.html"', '"out": "index.html"', 1),
        }
        for name, text in cases.items():
            with self.subTest(case=name):
                pricing.write_text(text, encoding="utf-8")
                result = run([self.build, "--quiet"])
                self.assert_exit(result, 1)
                self.assertIn("pricing.html" if name != "same output as another page" else "index.html",
                              result.stderr)
                self.assertNotIn("Traceback", result.stderr)

    def test_malformed_images_json(self) -> None:
        (self.site / "images.json").write_text('{"images": []}', encoding="utf-8")
        result = run([self.build, "--quiet"])
        self.assert_exit(result, 1)
        self.assertNotIn("Traceback", result.stderr)

    def test_crop_outside_the_picture(self) -> None:
        manifest = json.loads((self.site / "images.json").read_text(encoding="utf-8"))
        manifest["images"]["editor-library-hover-panel"]["crop"] = [0, 0, 99999, 10]
        (self.site / "images.json").write_text(json.dumps(manifest), encoding="utf-8")
        result = run([self.build, "--quiet"])
        self.assert_exit(result, 1)
        self.assertIn("lies outside", result.stderr)

    def test_refuses_to_empty_a_foreign_folder(self) -> None:
        foreign = self.tmp / "mine"
        foreign.mkdir()
        (foreign / "keep.txt").write_text("precious", encoding="utf-8")
        result = run([self.build, "--out", str(foreign), "--quiet"])
        self.assert_exit(result, 1)
        self.assertEqual((foreign / "keep.txt").read_text(encoding="utf-8"), "precious")

    @unittest.skipUnless(HAVE_WEBP, "needs Pillow with WebP")
    def test_unreadable_fixture_index_keeps_the_counts(self) -> None:
        (self.tmp / "_specs" / "fixtures_index.json").write_text("{broken", encoding="utf-8")
        result = run([self.build, "--quiet"])
        self.assert_exit(result, 0)
        self.assertIn("the page keeps its fixture counts", result.stderr)

    @unittest.skipUnless(HAVE_WEBP, "needs Pillow with WebP")
    def test_fixture_counts_from_the_index(self) -> None:
        self.assert_exit(run([self.build, "--quiet"]), 0)
        records = json.loads((self.tmp / "_specs" / "fixtures_index.json").read_text(encoding="utf-8"))
        wash = sum(1 for r in records if isinstance(r, dict) and str(r.get("category", "")).strip().upper() == "WASH")
        self.assertIn(f'data-fill="cat-WASH">{wash}<', self.page())
        self.assertIn(f'data-fill="fixtures-en">{len(records):,}<', self.page())

    @unittest.skipUnless(HAVE_WEBP, "needs Pillow with WebP")
    def test_source_with_byte_order_mark(self) -> None:
        page = self.site / "src" / "pages" / "home.html"
        page.write_text("﻿" + page.read_text(encoding="utf-8"), encoding="utf-8")
        self.assert_exit(run([self.build, "--quiet"]), 0)
        self.assertIn("Candela — свет до монтажа</title>", self.page()[:1200])

    @unittest.skipUnless(HAVE_WEBP, "needs Pillow with WebP")
    def test_installer_write_release_round_trip(self) -> None:
        version = json.loads((self.site / "release.json").read_text(encoding="utf-8"))["version"]
        release = json.loads((self.site / "release.json").read_text(encoding="utf-8"))
        release["download_url"] = "https://downloads.example.org/candela/"
        (self.site / "release.json").write_text(json.dumps(release), encoding="utf-8")
        installer = self.tmp / f"Candela-Setup-{version}-win-x64.exe"
        installer.write_bytes(b"MZ" + bytes(1000))
        self.assert_exit(run([self.build, "--installer", str(installer), "--write-release", "--quiet"]), 0)
        written = json.loads((self.site / "release.json").read_text(encoding="utf-8"))
        self.assertEqual(written["size_bytes"], 1002)
        self.assertEqual(written["download_url"], "https://downloads.example.org/candela/")  # kept
        page = self.page("download/index.html")
        self.assertIn('href="https://downloads.example.org/candela/"', page)
        self.assertIn("1&nbsp;002&nbsp;байта", page)
        # The release.json just written builds again by itself, and the site passes its checks (another host too).
        self.assert_exit(run([self.build, "--quiet"]), 0)
        self.assert_exit(run([self.check, *DRAFTS]), 0)

    def test_write_release_refuses_an_unreadable_name(self) -> None:
        before = (self.site / "release.json").read_text(encoding="utf-8")
        installer = self.tmp / "setup.exe"
        installer.write_bytes(b"MZ")
        result = run([self.build, "--installer", str(installer), "--write-release", "--quiet"])
        self.assert_exit(result, 1)
        self.assertIn("rename the file", result.stderr)
        self.assertEqual((self.site / "release.json").read_text(encoding="utf-8"), before)

    @unittest.skipUnless(HAVE_WEBP, "needs Pillow with WebP")
    def test_download_on_another_host_passes_check(self) -> None:
        url = "https://downloads.example.org/Candela-Setup.exe"
        self.assert_exit(run([self.build, "--download-url", url, "--api", "--quiet"]), 0)
        self.assertEqual(self.page("download/index.html").count(f'href="{url}"'), 1)
        self.assertEqual(self.page("account/index.html").count(f'href="{url}"'), 1)
        self.assert_exit(run([self.check, *DRAFTS]), 0)

    @unittest.skipUnless(HAVE_WEBP, "needs Pillow with WebP")
    def test_repo_url(self) -> None:
        self.assert_exit(run([self.build, "--repo-url", "https://github.com/someone/fork", "--quiet"]), 0)
        for name in STATIC_PAGES:
            page = self.page(name)
            self.assertNotIn("https://github.com/nikitasa228/gdtf", page, name)
        self.assertIn('href="https://github.com/someone/fork/issues"', self.page())
        self.assertIn('href="https://github.com/someone/fork/releases/tag/v', self.page("download/index.html"))

    @unittest.skipUnless(HAVE_WEBP, "needs Pillow with WebP")
    def test_http_base_url_for_a_local_preview(self) -> None:
        self.assert_exit(run([self.build, "--base-url", "http://127.0.0.1:8000/", "--api", "--quiet"]), 0)
        self.assert_exit(run([self.check, *DRAFTS]), 0)

    def test_without_pillow(self) -> None:
        result = run([self.build], prelude=NO_PILLOW)
        self.assert_exit(result, 0)
        self.assertIn("Pillow is not installed", result.stderr)
        pictures = sorted(p.suffix for p in (self.dist / "img").iterdir())
        self.assertEqual(set(pictures), {".png"})
        check = run([self.check, *DRAFTS])
        # The PNG screenshots, uncropped, may or may not fit the budget; nothing else may fail.
        problems = [line for line in check.stderr.splitlines() if line.startswith("problem:")]
        self.assertTrue(all("it must stay under 25 MB" in p for p in problems), check.stderr)

    @unittest.skipUnless(HAVE_WEBP, "needs Pillow")
    def test_pillow_without_webp_writes_jpeg(self) -> None:
        result = run([self.build, "--quiet"], prelude=NO_WEBP)
        self.assert_exit(result, 0)
        self.assertIn("no WebP support", result.stderr)
        self.assertEqual({p.suffix for p in (self.dist / "img").iterdir()}, {".jpg"})
        for name in STATIC_PAGES:
            self.assertNotIn(".webp", self.page(name))
        self.assert_exit(run([self.check, *DRAFTS]), 0)

    @unittest.skipUnless(HAVE_WEBP, "needs Pillow with WebP")
    def test_serve_on_a_taken_port(self) -> None:
        with socket.socket() as taken:
            taken.bind(("127.0.0.1", 0))
            taken.listen(1)
            port = taken.getsockname()[1]
            result = run([self.build, "--serve", str(port), "--quiet"])
        self.assert_exit(result, 1)
        self.assertIn(f"cannot listen on port {port}", result.stderr)


@unittest.skipUnless(HAVE_WEBP, "needs Pillow with WebP")
class CheckTests(unittest.TestCase):
    """check.py on a good build and on copies broken on purpose."""

    @classmethod
    def setUpClass(cls) -> None:
        cls.tmp = Path(tempfile.mkdtemp(prefix="candela-check-"))
        cls.site = make_tree(cls.tmp)
        result = run([str(cls.site / "build.py"), "--base-url", SITE_URL, "--quiet"])
        if result.returncode != 0:
            raise RuntimeError(result.stderr)
        shutil.copytree(cls.site / "dist", cls.tmp / "dist-static")
        result = run([str(cls.site / "build.py"), "--api", "--quiet"])
        if result.returncode != 0:
            raise RuntimeError(result.stderr)
        shutil.copytree(cls.site / "dist", cls.tmp / "dist-accounts")

    @classmethod
    def tearDownClass(cls) -> None:
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def setUp(self, flavour: str = "static") -> None:
        self.dist = Path(tempfile.mkdtemp(prefix="dist-", dir=self.tmp)) / "dist"
        shutil.copytree(self.tmp / f"dist-{flavour}", self.dist)
        self.release = self.dist.parent / "release.json"
        shutil.copy2(self.site / "release.json", self.release)
        self.plans = self.dist.parent / "plans.json"
        shutil.copy2(self.site / "plans.json", self.plans)

    def use_accounts_build(self) -> None:
        shutil.rmtree(self.dist.parent)
        self.setUp("accounts")

    def check(self, *extra: str) -> subprocess.CompletedProcess:
        return run([str(self.site / "check.py"), "--dist", str(self.dist), "--release", str(self.release),
                    "--plans", str(self.plans), *DRAFTS, *extra])

    def edit(self, old: str, new: str, page: str = "index.html", count: int = 1) -> None:
        path = self.dist / page
        text = path.read_text(encoding="utf-8")
        self.assertIn(old, text)
        path.write_text(text.replace(old, new, count), encoding="utf-8")

    def assert_problem(self, text: str, *extra: str) -> None:
        result = self.check(*extra)
        self.assertEqual(result.returncode, 1, result.stderr)
        self.assertNotIn("Traceback", result.stderr)
        self.assertIn(text, result.stderr)

    def test_good_builds_pass(self) -> None:
        result = self.check()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("placeholder(s) for the site owner", result.stdout)
        self.use_accounts_build()
        result = self.check()
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_base_only_on_the_not_found_page(self) -> None:
        self.edit("<head>", '<head><base href="/">', page="pricing/index.html")
        self.assert_problem("<base href> is allowed on 404.html only")

    def test_missing_site(self) -> None:
        self.assertEqual(run([str(self.site / "check.py"), "--dist", str(self.tmp / "nowhere")]).returncode, 2)

    def test_missing_picture(self) -> None:
        (self.dist / "img" / "editor-walls-floors.webp").unlink()
        self.assert_problem("img/editor-walls-floors.webp, which does not exist")

    def test_missing_social_picture(self) -> None:
        (self.dist / "img" / "og.jpg").unlink()
        self.assert_problem(f"points to {SITE_URL}img/og.jpg, which is not in the site")

    def test_missing_page(self) -> None:
        shutil.rmtree(self.dist / "terms")
        self.assert_problem("terms/index.html is listed in build-info.json but missing")
        self.assert_problem("points to ../terms/index.html, which does not exist")

    def test_stray_page(self) -> None:
        shutil.copy2(self.dist / "index.html", self.dist / "old.html")
        self.assert_problem("old.html is not a page of this build")

    def test_unreachable_page(self) -> None:
        for page in STATIC_PAGES:
            path = self.dist / page
            path.write_text(re.sub(r'href="(?:\.\./|\./)*imprint/index\.html"', 'href="#main"',
                                   path.read_text(encoding="utf-8")), encoding="utf-8")
        self.assert_problem("imprint/index.html cannot be reached by links from the home page")

    def test_fragment_on_another_page(self) -> None:
        self.edit('href="../index.html"', 'href="../index.html#nowhere"', "pricing/index.html")
        self.assert_problem('but index.html has no id "nowhere"')

    def test_external_script(self) -> None:
        self.edit("</body>", '<script src="https://cdn.example.com/x.js"></script></body>')
        self.assert_problem("cdn.example.com")

    def test_inline_script(self) -> None:
        self.edit("</body>", "<script>alert(1)</script></body>", "pricing/index.html")
        self.assert_problem("pricing/index.html: line")
        self.assert_problem("an inline script")

    def test_style_attribute_and_element(self) -> None:
        self.edit('<main id="main">', '<main id="main" style="color:red">')
        self.assert_problem("has a style attribute")
        self.edit("</head>", "<style>p{}</style></head>", "download/index.html")
        self.assert_problem("a <style> element")

    def test_external_stylesheet(self) -> None:
        self.edit("</head>", '<link rel="stylesheet" href="https://fonts.googleapis.com/css2?family=X"></head>')
        self.assert_problem("from another host")

    def test_external_picture(self) -> None:
        self.edit('src="img/editor-walls-floors.webp"', 'src="https://images.example.com/a.webp"')
        self.assert_problem("the external host images.example.com")

    def test_root_relative_link(self) -> None:
        self.edit('href="pricing/index.html"', 'href="/pricing/index.html"')
        self.assert_problem("root-relative address")

    def test_folder_link_in_the_static_build(self) -> None:
        self.edit('href="pricing/index.html"', 'href="pricing/"')
        self.assert_problem("names a folder")
        self.use_accounts_build()
        self.assertEqual(self.check().returncode, 0)  # served by a server, folders open their index.html

    def test_form_in_the_static_build(self) -> None:
        self.edit("</main>", '<form action="mailto:a@b.c"><button>Send</button></form></main>', "contact/index.html")
        self.assert_problem("a <form> in the static build")

    def test_account_leftovers_in_the_static_build(self) -> None:
        self.edit("</head>", '<meta name="candela:api" content="/api"></head>', "faq/index.html")
        self.assert_problem("names an accounts API although the build has no accounts")
        self.assert_problem("account or API leftover")
        (self.dist / "assets" / "extra.js").write_text("fetch('data.json');\n", encoding="utf-8")
        self.assert_problem("assets/extra.js calls fetch()")

    def test_module_script(self) -> None:
        self.edit('<script defer src="', '<script type="module" src="')
        self.assert_problem("a module script")

    def test_page_without_english(self) -> None:
        path = self.dist / "imprint" / "index.html"
        text = re.sub(r'<(span|p|div|h1|h2|li|td|th)\b[^>]*\slang="en"[^>]*>.*?</\1>', "",
                      path.read_text(encoding="utf-8"), flags=re.DOTALL)
        path.write_text(re.sub(r'(<\w+[^>]*?)\slang="ru"', r"\1", text), encoding="utf-8")
        self.assert_problem("imprint/index.html: has no English text")

    def test_data_download_link(self) -> None:
        self.edit('<a class="skip" href="#main">', '<a class="skip" href="data:application/octet-stream,MZ">')
        self.assert_problem("data: URL")

    def test_download_attribute(self) -> None:
        self.edit('data-fill-href="download"', 'data-fill-href="download" download', "download/index.html")
        self.assert_problem("download attribute")

    def test_external_link_in_the_same_tab(self) -> None:
        self.edit('target="_blank" rel="noopener"', "", "imprint/index.html")
        self.assert_problem('needs target="_blank" rel="noopener"')

    def test_untranslated_text(self) -> None:
        self.edit('<span lang="en">Skip to content</span>', "", "terms/index.html")
        self.assert_problem('has no lang="en" twin')

    def test_untranslated_alt(self) -> None:
        page = (self.dist / "index.html").read_text(encoding="utf-8")
        (self.dist / "index.html").write_text(re.sub(r' data-en-alt="[^"]*"', "", page, count=1), encoding="utf-8")
        self.assert_problem("has no data-en-alt")

    def test_untranslated_title(self) -> None:
        page = (self.dist / "pricing/index.html").read_text(encoding="utf-8")
        page = re.sub(r'<title data-en-text="[^"]*"', "<title", page, count=1)
        (self.dist / "pricing/index.html").write_text(page, encoding="utf-8")
        self.assert_problem("<title> has no data-en-text twin")

    def test_sha_mismatch(self) -> None:
        release = json.loads(self.release.read_text(encoding="utf-8"))
        release["sha256"] = "0" * 64
        self.release.write_text(json.dumps(release), encoding="utf-8")
        self.assert_problem("release.json says '" + "0" * 64)

    def test_size_mismatch(self) -> None:
        release = json.loads(self.release.read_text(encoding="utf-8"))
        release["size_bytes"] += 1
        self.release.write_text(json.dumps(release), encoding="utf-8")
        self.assert_problem("the site shows the size as")

    def test_version_mismatch_on_one_page(self) -> None:
        version = json.loads(self.release.read_text(encoding="utf-8"))["version"]
        self.edit(f'data-fill="version">{version}<', 'data-fill="version">9.9.9<', "terms/index.html")
        self.assert_problem("the site shows version '9.9.9'")

    def test_plans_out_of_date(self) -> None:
        plans = json.loads(self.plans.read_text(encoding="utf-8"))
        plans["plans"][1]["monthly"] = 30
        self.plans.write_text(json.dumps(plans), encoding="utf-8")
        self.assert_problem("does not embed the current plans.json")

    def test_account_form_without_accounts(self) -> None:
        self.edit("</main>", '<form data-form="signin"></form></main>', "pricing/index.html")
        self.assert_problem("an account form in a build without accounts")

    def test_api_meta_missing_with_accounts(self) -> None:
        self.use_accounts_build()
        self.edit('<meta name="candela:api" content="/api">', "", "pricing/index.html")
        self.assert_problem("the build has accounts at /api")

    def test_require_legal(self) -> None:
        self.assert_problem("placeholder(s) for the site owner", "--require-legal")

    def test_release_json_not_an_object(self) -> None:
        self.release.write_text("[1, 2]", encoding="utf-8")
        self.assert_problem("is not a JSON object")

    def test_build_info_not_an_object(self) -> None:
        (self.dist / "build-info.json").write_text("[true]", encoding="utf-8")
        self.assert_problem("build-info.json is not a JSON object")

    def test_page_not_utf8(self) -> None:
        path = self.dist / "download" / "index.html"
        path.write_bytes(path.read_bytes() + b"\xff\xfe\xfa")
        self.assert_problem("cannot read download/index.html")

    def test_unclosed_element(self) -> None:
        self.edit("</main>", "")
        self.assert_problem("closes <main>")

    def test_duplicate_id(self) -> None:
        self.edit('id="light"', 'id="beams"')
        self.assert_problem('the id "beams" is used twice')

    def test_wrong_picture_size(self) -> None:
        page = (self.dist / "index.html").read_text(encoding="utf-8")
        page = re.sub(r'(<img height="\d+" width=")\d+(" src="img/editor-walls-floors\.webp")', r"\g<1>400\2", page,
                      count=1)
        (self.dist / "index.html").write_text(page, encoding="utf-8")
        self.assert_problem("the picture is")

    def test_unused_picture(self) -> None:
        shutil.copy2(self.dist / "img" / "og.jpg", self.dist / "img" / "stray.jpg")
        self.assert_problem("img/stray.jpg is not referenced")

    def test_over_budget(self) -> None:
        (self.dist / "padding.bin").write_bytes(bytes(25 * 1024 * 1024))
        self.assert_problem("it must stay under 25 MB")
        self.assert_problem("it must stay under 1 MB", "--max-mb", "1")

    def test_missing_nojekyll(self) -> None:
        (self.dist / ".nojekyll").unlink()
        self.assert_problem(".nojekyll is missing")


class MockApiTests(unittest.TestCase):
    """The mock accounts server follows the API contract (the browser tests and screenshots rely on it)."""

    @classmethod
    def setUpClass(cls) -> None:
        cls.folder = Path(tempfile.mkdtemp(prefix="candela-mock-"))
        (cls.folder / "index.html").write_text("<!doctype html><title>x</title>", encoding="utf-8")
        cls.server = make_server(cls.folder, 0)
        cls.thread = threading.Thread(target=cls.server.serve_forever, daemon=True)
        cls.thread.start()
        cls.base = f"http://127.0.0.1:{cls.server.server_address[1]}"

    @classmethod
    def tearDownClass(cls) -> None:
        cls.server.shutdown()
        cls.server.server_close()
        shutil.rmtree(cls.folder, ignore_errors=True)

    def setUp(self) -> None:
        urllib.request.urlopen(urllib.request.Request(self.base + "/__mock/reset", method="POST"))
        self.jar = http.cookiejar.CookieJar()
        self.opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(self.jar))

    def call(self, method: str, path: str, body: object = None, csrf: bool = True) -> tuple[int, object]:
        if method != "GET" and csrf and not any(c.name == "candela_csrf" for c in self.jar):
            self.opener.open(self.base + "/api/csrf")
        token = next((c.value for c in self.jar if c.name == "candela_csrf"), "")
        headers = {"Content-Type": "application/json"}
        if csrf:
            headers["X-CSRF-Token"] = token
        data = None if body is None else json.dumps(body).encode()
        request = urllib.request.Request(self.base + "/api" + path, data=data, method=method, headers=headers)
        try:
            with self.opener.open(request) as response:
                text = response.read().decode()
                return response.status, json.loads(text) if text else None
        except urllib.error.HTTPError as error:
            text = error.read().decode()
            return error.code, json.loads(text) if text else None

    def outbox(self) -> list[dict]:
        return json.loads(urllib.request.urlopen(self.base + "/__mock/outbox").read())

    def register_and_verify(self, email: str = "a@example.org", password: str = "lighting-desk-9") -> None:
        status, body = self.call("POST", "/auth/register", {"email": email, "password": password, "name": "A",
                                                            "lang": "en", "acceptTerms": True})
        self.assertEqual((status, body), (202, {"status": "verification_sent"}))
        token = self.outbox()[-1]["link"].split("token=")[1]
        self.assertEqual(self.call("POST", "/auth/verify", {"token": token}), (200, {"status": "verified"}))

    def test_csrf_is_required(self) -> None:
        self.assertEqual(self.call("POST", "/auth/login", {"email": "x", "password": "y"}, csrf=False),
                         (403, {"error": "csrf"}))

    def test_register_validation_and_no_enumeration(self) -> None:
        base = {"email": "b@example.org", "password": "lighting-desk-9", "name": "B", "lang": "ru", "acceptTerms": True}
        for change, code in (({"email": "nope"}, "invalid_email"), ({"password": "short"}, "weak_password"),
                             ({"password": "b@example.org"}, "weak_password"), ({"name": " "}, "name_required"),
                             ({"acceptTerms": False}, "terms_required")):
            self.assertEqual(self.call("POST", "/auth/register", {**base, **change}), (400, {"error": code}))
        self.assertEqual(self.call("POST", "/auth/register", base)[0], 202)
        self.assertEqual(self.call("POST", "/auth/register", base)[0], 202)  # the same answer for a known address
        self.assertEqual(self.outbox()[-1]["subject"], "You already have a Candela account")

    def test_account_life_cycle(self) -> None:
        self.call("POST", "/auth/register", {"email": "c@example.org", "password": "lighting-desk-9", "name": "C",
                                             "lang": "en", "acceptTerms": True})
        self.assertEqual(self.call("POST", "/auth/login", {"email": "c@example.org", "password": "lighting-desk-9"}),
                         (403, {"error": "email_not_verified"}))
        token = self.outbox()[-1]["link"].split("token=")[1]
        self.assertEqual(self.call("POST", "/auth/verify", {"token": token})[0], 200)
        self.assertEqual(self.call("POST", "/auth/verify", {"token": token}), (400, {"error": "invalid_token"}))
        self.assertEqual(self.call("GET", "/me"), (401, {"error": "unauthenticated"}))
        status, body = self.call("POST", "/auth/login", {"email": "c@example.org", "password": "lighting-desk-9",
                                                         "remember": True})
        self.assertEqual(status, 200)
        user = body["user"]  # type: ignore[index]
        self.assertEqual(set(user), {"id", "email", "name", "lang", "emailVerified", "createdAt", "plan", "waitlist"})
        self.assertEqual(user["plan"], {"id": "free", "billing": None})
        status, body = self.call("POST", "/me/plan", {"plan": "studio", "billing": "yearly"})
        self.assertEqual(body["user"]["plan"]["id"], "free")  # type: ignore[index]
        self.assertEqual([(w["plan"], w["billing"]) for w in body["user"]["waitlist"]], [("studio", "yearly")])  # type: ignore[index]
        status, body = self.call("PATCH", "/me", {"name": "Cee", "lang": "ru"})
        self.assertEqual((body["user"]["name"], body["user"]["lang"]), ("Cee", "ru"))  # type: ignore[index]
        self.assertEqual(self.call("POST", "/me/password", {"current": "wrong", "password": "another-pass-1"}),
                         (401, {"error": "invalid_credentials"}))
        self.assertEqual(self.call("POST", "/me/password", {"current": "lighting-desk-9", "password": "short"}),
                         (400, {"error": "weak_password"}))
        self.assertEqual(self.call("POST", "/me/password", {"current": "lighting-desk-9", "password": "another-pass-1"}),
                         (204, None))
        status, body = self.call("GET", "/me/export")
        self.assertEqual(body["user"]["email"], "c@example.org")  # type: ignore[index]
        self.assertEqual(self.call("DELETE", "/me", {"password": "lighting-desk-9"}), (401, {"error": "invalid_credentials"}))
        self.assertEqual(self.call("DELETE", "/me", {"password": "another-pass-1"}), (204, None))
        self.assertEqual(self.call("GET", "/me")[0], 401)

    def test_reset_revokes_sessions(self) -> None:
        self.register_and_verify("d@example.org")
        self.call("POST", "/auth/login", {"email": "d@example.org", "password": "lighting-desk-9"})
        self.assertEqual(self.call("POST", "/auth/forgot", {"email": "d@example.org"})[0], 202)
        self.assertEqual(self.call("POST", "/auth/forgot", {"email": "nobody@example.org"})[0], 202)
        token = next(m["link"] for m in reversed(self.outbox()) if m["link"] and "/reset/" in m["link"]).split("token=")[1]
        self.assertEqual(self.call("POST", "/auth/reset", {"token": token, "password": "short"}),
                         (400, {"error": "weak_password"}))
        self.assertEqual(self.call("POST", "/auth/reset", {"token": token, "password": "new-pass-word-1"}),
                         (200, {"status": "password_changed"}))
        self.assertEqual(self.call("GET", "/me")[0], 401)

    def test_rate_limit(self) -> None:
        self.register_and_verify("e@example.org")
        for _ in range(5):
            self.assertEqual(self.call("POST", "/auth/login", {"email": "e@example.org", "password": "x"})[0], 401)
        self.assertEqual(self.call("POST", "/auth/login", {"email": "e@example.org", "password": "lighting-desk-9"}),
                         (429, {"error": "rate_limited"}))

    def test_plans_and_health(self) -> None:
        status, body = self.call("GET", "/plans")
        self.assertEqual(body, json.loads((WEBSITE / "plans.json").read_text(encoding="utf-8")))
        self.assertEqual(self.call("GET", "/health"), (200, {"status": "ok", "version": "mock"}))


if __name__ == "__main__":
    unittest.main(verbosity=2)

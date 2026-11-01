#!/usr/bin/env python3
"""Tests of the website scripts (build.py, check.py) and of the page source's contract.

Every build runs in a throw-away copy of the parts of the repository the build reads (website/, Directory.Build.props,
_specs/fixtures_index.json and docs/images as links), so a test can break any input without touching the real files.
Standard library only; Pillow with WebP support is needed for the builds (as in the Pages workflow), the tests that
simulate a Pillow without WebP or no Pillow at all patch it away.

    python3 website/tests/test_site.py            # about a minute
    python3 -m unittest discover -s website/tests
"""
from __future__ import annotations

import json
import os
import re
import shutil
import socket
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

WEBSITE = Path(__file__).resolve().parent.parent
REPO = WEBSITE.parent
SOURCE = WEBSITE / "src" / "index.html"
SITE_URL = "https://nikitasa228.github.io/gdtf/"

try:
    from PIL import features

    HAVE_WEBP = bool(features.check("webp"))
except ImportError:  # pragma: no cover - depends on the machine
    HAVE_WEBP = False


def make_tree(root: Path) -> Path:
    """Copies what build.py reads into root (pictures as per-file links); returns the copy's website folder."""
    site = root / "website"
    (site / "src").mkdir(parents=True)
    for name in ("build.py", "check.py", "release.json", "images.json"):
        shutil.copy2(WEBSITE / name, site / name)
    shutil.copy2(SOURCE, site / "src" / "index.html")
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


NO_PILLOW = "import sys\nsys.modules['PIL'] = None"
NO_WEBP = (
    "from PIL import features\n_check = features.check\n"
    "features.check = lambda feature, *a, **k: False if feature == 'webp' else _check(feature, *a, **k)"
)


class PageSourceTests(unittest.TestCase):
    """The page source keeps the artifact page contract."""

    source = SOURCE.read_text(encoding="utf-8")

    def test_no_document_skeleton(self) -> None:
        for tag in ("!doctype", "html", "head", "body", "/html", "/head", "/body"):
            found = re.search(rf"<{tag}[\s>]", self.source, re.IGNORECASE)
            self.assertIsNone(found, f"the page source contains <{tag}>")

    def test_starts_with_title_and_contract_metas(self) -> None:
        self.assertTrue(self.source.startswith("<title>Candela</title>\n"))
        self.assertIn('<meta name="claude:viewport-fit-sides" content="cover">', self.source[:400])
        self.assertRegex(self.source[:2000], r'<meta name="description" content="[^"]+" data-en-content="[^"]+">')

    def test_safe_area_gutter(self) -> None:
        self.assertIn("padding-left: max(16px, env(safe-area-inset-left, 0px));", self.source)
        self.assertIn("padding-right: max(16px, env(safe-area-inset-right, 0px));", self.source)

    def test_only_allowed_external_resources(self) -> None:
        for match in re.finditer(r'<(?:link|script|img)\b[^>]*\b(?:href|src)="(https?://[^"]+)"', self.source):
            host = re.match(r"https?://([^/]+)", match.group(1)).group(1)  # type: ignore[union-attr]
            self.assertIn(host, {"fonts.googleapis.com", "fonts.gstatic.com"}, match.group(0))
        self.assertNotRegex(self.source, r"<script\b[^>]*\bsrc=")
        self.assertIsNone(re.search(r"<a\b[^>]*\sdownload[\s=>]", self.source), "a link has a download attribute")

    def test_both_colour_schemes(self) -> None:
        self.assertIn('@media (prefers-color-scheme: dark) {\n  :root:not([data-theme="light"]) {', self.source)
        self.assertIn(':root[data-theme="dark"] {', self.source)
        self.assertGreaterEqual(self.source.count("color-scheme: dark;"), 2)
        self.assertRegex(self.source, r"body \{[^}]*background: var\(--paper\);")

    def test_reduced_motion(self) -> None:
        self.assertIn("@media (prefers-reduced-motion: reduce) { .shot-frame::after { animation: none; } }", self.source)

    def test_focus_ring_is_visible_on_paper(self) -> None:
        """WCAG 1.4.11: the focus ring needs 3:1 against the paper it is drawn on, in both palettes."""

        def token(block: str, name: str) -> str:
            match = re.search(rf"--{name}:\s*(#[0-9a-fA-F]{{6}})", block)
            self.assertIsNotNone(match, name)
            return match.group(1)  # type: ignore[union-attr]

        def luminance(colour: str) -> float:
            channels = [int(colour[i:i + 2], 16) / 255 for i in (1, 3, 5)]
            lin = [c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4 for c in channels]
            return 0.2126 * lin[0] + 0.7152 * lin[1] + 0.0722 * lin[2]

        def ratio(a: str, b: str) -> float:
            high, low = sorted((luminance(a), luminance(b)), reverse=True)
            return (high + 0.05) / (low + 0.05)

        light = self.source[self.source.index(":root {"):self.source.index("@media (prefers-color-scheme: dark)")]
        dark = self.source[self.source.index(':root[data-theme="dark"] {'):]
        dark = dark[:dark.index("}")]
        self.assertIn("outline: 2px solid var(--focus-ring)", self.source)
        for block in (light, dark):
            self.assertGreaterEqual(ratio(token(block, "focus-ring"), token(block, "paper")), 3.0)
        # --focus is the gallery pictures' focal point (object-position); a root token of that name would break it.
        self.assertNotRegex(light, r"--focus:")

    def test_language_is_set_before_the_content(self) -> None:
        """A remembered English choice must apply before the Russian text is drawn (no flash of the wrong language)."""
        early = self.source.index("document.documentElement.lang = lang")
        self.assertLess(early, self.source.index('<header class="masthead'))
        self.assertIn('localStorage.getItem("candela-site-lang")', self.source[:early])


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

    @unittest.skipUnless(HAVE_WEBP, "needs Pillow with WebP")
    def test_default_build_passes_check(self) -> None:
        self.assert_exit(run([self.build, "--base-url", SITE_URL, "--quiet"]), 0)
        self.assert_exit(run([self.check]), 0)
        page = (self.dist / "index.html").read_text(encoding="utf-8")
        self.assertTrue(page.startswith("<!doctype html>\n<html lang=\"ru\""))
        self.assertIn('<meta name="viewport" content="width=device-width, initial-scale=1, viewport-fit=cover">', page)
        self.assertIn(f'<meta property="og:image" content="{SITE_URL}img/og.jpg">', page)
        self.assertNotIn("claude:viewport-fit-sides", page)
        for name in (".nojekyll", "sitemap.xml", "robots.txt", "img/og.jpg"):
            self.assertTrue((self.dist / name).is_file(), name)

    @unittest.skipUnless(HAVE_WEBP, "needs Pillow with WebP")
    def test_english_default(self) -> None:
        self.assert_exit(run([self.build, "--lang", "en", "--quiet"]), 0)
        page = (self.dist / "index.html").read_text(encoding="utf-8")
        self.assertIn('<html lang="en" data-default-lang="en">', page)
        self.assertRegex(page, r'<meta name="description" content="Candela is a stage lighting visualiser')
        self.assert_exit(run([self.check]), 0)

    def test_usage_errors_exit_2_and_write_nothing(self) -> None:
        before = (self.site / "release.json").read_text(encoding="utf-8")
        for args in (
            ["--serve", "0"],
            ["--lang", "de"],
            ["--write-release"],
            ["--base-url", "ftp://example.org/"],
            ["--download-url", "http://example.org/setup.exe"],
            ["--repo-url", "not a url"],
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
        # No index.html is written, and the half-written folder is marked as an unfinished build.
        self.assertFalse((self.dist / "index.html").exists())
        self.assertEqual(json.loads((self.dist / "build-info.json").read_text(encoding="utf-8")), {"complete": False})
        self.assert_exit(run([self.check]), 2)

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
        self.assertIn('data-fill="cat-WASH">293<', (self.dist / "index.html").read_text(encoding="utf-8"))

    @unittest.skipUnless(HAVE_WEBP, "needs Pillow with WebP")
    def test_source_with_byte_order_mark(self) -> None:
        page = self.site / "src" / "index.html"
        page.write_text("﻿" + page.read_text(encoding="utf-8"), encoding="utf-8")
        self.assert_exit(run([self.build, "--quiet"]), 0)
        self.assertIn("<title>Candela</title>", (self.dist / "index.html").read_text(encoding="utf-8")[:400])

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
        page = (self.dist / "index.html").read_text(encoding="utf-8")
        self.assertIn('href="https://downloads.example.org/candela/"', page)
        self.assertIn("1&nbsp;002&nbsp;байта", page)
        # The release.json just written builds again by itself, and the site passes its checks (another host too).
        self.assert_exit(run([self.build, "--quiet"]), 0)
        self.assert_exit(run([self.check]), 0)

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
        self.assert_exit(run([self.build, "--download-url", url, "--quiet"]), 0)
        self.assertEqual((self.dist / "index.html").read_text(encoding="utf-8").count(f'href="{url}"'), 2)
        self.assert_exit(run([self.check]), 0)

    @unittest.skipUnless(HAVE_WEBP, "needs Pillow with WebP")
    def test_repo_url_keeps_an_explicit_download_url(self) -> None:
        url = "https://github.com/nikitasa228/gdtf/releases/download/v1/Candela-Setup.exe"
        self.assert_exit(
            run([self.build, "--repo-url", "https://github.com/someone/fork", "--download-url", url, "--quiet"]), 0
        )
        page = (self.dist / "index.html").read_text(encoding="utf-8")
        self.assertEqual(page.count(f'href="{url}"'), 2)
        self.assertIn('href="https://github.com/someone/fork/issues"', page)
        self.assertNotIn("https://github.com/nikitasa228/gdtf/issues", page)

    @unittest.skipUnless(HAVE_WEBP, "needs Pillow with WebP")
    def test_http_base_url_for_a_local_preview(self) -> None:
        self.assert_exit(run([self.build, "--base-url", "http://127.0.0.1:8000/", "--quiet"]), 0)
        self.assert_exit(run([self.check]), 0)

    def test_without_pillow(self) -> None:
        result = run([self.build], prelude=NO_PILLOW)
        self.assert_exit(result, 0)
        self.assertIn("Pillow is not installed", result.stderr)
        pictures = sorted(p.suffix for p in (self.dist / "img").iterdir())
        self.assertEqual(set(pictures), {".png"})
        check = run([self.check])
        self.assert_exit(check, 1)  # only the 6 MB budget fails: everything else is in place
        problems = [line for line in check.stderr.splitlines() if line.startswith("problem:")]
        self.assertEqual(len(problems), 1, check.stderr)
        self.assertIn("it must stay under 6 MB", problems[0])

    @unittest.skipUnless(HAVE_WEBP, "needs Pillow")
    def test_pillow_without_webp_writes_jpeg(self) -> None:
        result = run([self.build, "--quiet"], prelude=NO_WEBP)
        self.assert_exit(result, 0)
        self.assertIn("no WebP support", result.stderr)
        self.assertEqual({p.suffix for p in (self.dist / "img").iterdir()}, {".jpg"})
        page = (self.dist / "index.html").read_text(encoding="utf-8")
        self.assertNotIn(".webp", page)
        self.assert_exit(run([self.check]), 0)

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

    @classmethod
    def tearDownClass(cls) -> None:
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def setUp(self) -> None:
        self.dist = Path(tempfile.mkdtemp(prefix="dist-", dir=self.tmp)) / "dist"
        shutil.copytree(self.site / "dist", self.dist)
        self.release = self.dist.parent / "release.json"
        shutil.copy2(self.site / "release.json", self.release)
        self.index = self.dist / "index.html"

    def check(self) -> subprocess.CompletedProcess:
        return run([str(self.site / "check.py"), "--dist", str(self.dist), "--release", str(self.release)])

    def edit(self, old: str, new: str, count: int = 1) -> None:
        page = self.index.read_text(encoding="utf-8")
        self.assertIn(old, page)
        self.index.write_text(page.replace(old, new, count), encoding="utf-8")

    def assert_problem(self, text: str) -> None:
        result = self.check()
        self.assertEqual(result.returncode, 1, result.stderr)
        self.assertNotIn("Traceback", result.stderr)
        self.assertIn(text, result.stderr)

    def test_good_build_passes(self) -> None:
        result = self.check()
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_missing_site(self) -> None:
        self.assertEqual(run([str(self.site / "check.py"), "--dist", str(self.tmp / "nowhere")]).returncode, 2)

    def test_missing_picture(self) -> None:
        (self.dist / "img" / "editor-walls-floors.webp").unlink()
        self.assert_problem("img/editor-walls-floors.webp, which does not exist")

    def test_missing_english_variant(self) -> None:
        (self.dist / "img" / "editor-cable-tool.webp").unlink()
        self.assert_problem("img/editor-cable-tool.webp, which does not exist")

    def test_missing_social_picture(self) -> None:
        (self.dist / "img" / "og.jpg").unlink()
        self.assert_problem(f"points to {SITE_URL}img/og.jpg, which is not in the site")

    def test_external_script(self) -> None:
        self.edit("</body>", '<script src="https://cdn.example.com/x.js"></script></body>')
        self.assert_problem("cdn.example.com")

    def test_external_picture(self) -> None:
        self.edit('src="img/editor-walls-floors.webp"', 'src="https://images.example.com/a.webp"')
        self.assert_problem("the external host images.example.com")

    def test_data_download_link(self) -> None:
        self.edit('<a class="skip" href="#main">', '<a class="skip" href="data:application/octet-stream,MZ">')
        self.assert_problem("data: URL")

    def test_download_attribute(self) -> None:
        self.edit('data-fill-href="download"', 'data-fill-href="download" download')
        self.assert_problem("download attribute")

    def test_untranslated_text(self) -> None:
        self.edit('<span lang="en">Skip to content</span>', "")
        self.assert_problem('has no lang="en" twin')

    def test_untranslated_alt(self) -> None:
        page = self.index.read_text(encoding="utf-8")
        self.index.write_text(re.sub(r' data-en-alt="[^"]*"', "", page, count=1), encoding="utf-8")
        self.assert_problem("has no data-en-alt")

    def test_sha_mismatch(self) -> None:
        release = json.loads(self.release.read_text(encoding="utf-8"))
        release["sha256"] = "0" * 64
        self.release.write_text(json.dumps(release), encoding="utf-8")
        self.assert_problem("release.json says '" + "0" * 64)

    def test_size_mismatch(self) -> None:
        release = json.loads(self.release.read_text(encoding="utf-8"))
        release["size_bytes"] += 1
        self.release.write_text(json.dumps(release), encoding="utf-8")
        self.assert_problem("the page shows the size as")

    def test_release_json_not_an_object(self) -> None:
        self.release.write_text("[1, 2]", encoding="utf-8")
        self.assert_problem("is not a JSON object")

    def test_build_info_not_an_object(self) -> None:
        (self.dist / "build-info.json").write_text("[true]", encoding="utf-8")
        self.assert_problem("build-info.json is not a JSON object")

    def test_index_not_utf8(self) -> None:
        self.index.write_bytes(self.index.read_bytes() + b"\xff\xfe\xfa")
        self.assert_problem("cannot read")

    def test_unclosed_element(self) -> None:
        self.edit("</main>", "")
        self.assert_problem("closes <main>")

    def test_wrong_picture_size(self) -> None:
        page = self.index.read_text(encoding="utf-8")
        page = re.sub(r'(<img src="img/editor-walls-floors\.webp" width=")\d+', r"\g<1>400", page, count=1)
        self.index.write_text(page, encoding="utf-8")
        self.assert_problem("the picture is")

    def test_unused_picture(self) -> None:
        shutil.copy2(self.dist / "img" / "og.jpg", self.dist / "img" / "stray.jpg")
        self.assert_problem("img/stray.jpg is not referenced")

    def test_over_budget(self) -> None:
        (self.dist / "padding.bin").write_bytes(bytes(6 * 1024 * 1024))
        self.assert_problem("it must stay under 6 MB")

    def test_missing_nojekyll(self) -> None:
        (self.dist / ".nojekyll").unlink()
        self.assert_problem(".nojekyll is missing")


if __name__ == "__main__":
    unittest.main(verbosity=2)

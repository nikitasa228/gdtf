#!/usr/bin/env python3
"""Content checks of the site's pages: the Russian and English texts say the same, and the facts the pages quote
match their sources (docs/*.md, _specs/fixtures_index.json, the program's code).

Run: python3 website/tests/test_content.py (or python3 -m unittest discover -s website/tests -p 'test_*.py').
"""

from __future__ import annotations

import html
import json
import re
import unittest
from html.parser import HTMLParser
from pathlib import Path

TESTS = Path(__file__).resolve().parent
WEBSITE = TESTS.parent
REPO = WEBSITE.parent
PAGES = WEBSITE / "src" / "pages"
VOID = {"area", "base", "br", "col", "embed", "hr", "img", "input", "link", "meta", "source", "track", "wbr"}


class _Node:
    def __init__(self, tag: str, attrs: dict[str, str | None]) -> None:
        self.tag = tag
        self.attrs = attrs
        self.children: list[_Node | str] = []

    def text(self) -> str:
        return "".join(c if isinstance(c, str) else c.text() for c in self.children)


class _Tree(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.root = _Node("#root", {})
        self.stack = [self.root]

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        node = _Node(tag, dict(attrs))
        self.stack[-1].children.append(node)
        if tag not in VOID:
            self.stack.append(node)

    def handle_endtag(self, tag: str) -> None:
        for i in range(len(self.stack) - 1, 0, -1):
            if self.stack[i].tag == tag:
                del self.stack[i:]
                return

    def handle_data(self, data: str) -> None:
        self.stack[-1].children.append(data)


def language_pairs(source: str) -> list[tuple[str, str]]:
    """Every element with lang="ru" directly followed (whitespace aside) by its lang="en" sibling, as text pairs."""
    source = re.sub(r"<!--.*?-->", "", source, flags=re.S)
    source = re.sub(r"\{\{[^}]*\}\}", " ", source)
    tree = _Tree()
    tree.feed(source)
    pairs: list[tuple[str, str]] = []

    def walk(node: _Node) -> None:
        kids = [c for c in node.children if not (isinstance(c, str) and not c.strip())]
        for a, b in zip(kids, kids[1:]):
            if isinstance(a, _Node) and isinstance(b, _Node) and a.attrs.get("lang") == "ru" \
                    and b.attrs.get("lang") == "en":
                pairs.append((a.text(), b.text()))
        for c in node.children:
            if isinstance(c, _Node):
                walk(c)

    walk(tree.root)
    return pairs


def numbers(text: str, lang: str) -> list[str]:
    """The numbers of a text, written the same way for both languages (1 091 / 1,091 → 1091; 0,05 / 0.05 → 0.05)."""
    text = html.unescape(text).replace("‑", "-")
    text = re.sub(r"(?<=\d)[\s   ](?=\d{3}\b)", "", text)
    if lang == "ru":
        text = re.sub(r"(?<=\d),(?=\d)", ".", text)
    else:
        text = re.sub(r"(?<=\d),(?=\d{3}\b)", "", text)
    return sorted(re.findall(r"\d+(?:\.\d+)?", text))


def page_text(name: str) -> str:
    return (PAGES / name).read_text(encoding="utf-8")


def static_pages() -> list[Path]:
    out = []
    for path in sorted(PAGES.glob("*.html")):
        header = re.match(r"<!--page\s*(\{.*?\})\s*-->", path.read_text(encoding="utf-8"), re.S)
        modes = json.loads(header.group(1)).get("modes", ["static", "api"]) if header else []
        if "static" in modes:
            out.append(path)
    return out


class LanguageTests(unittest.TestCase):
    def test_russian_and_english_quote_the_same_numbers(self) -> None:
        problems = []
        for path in static_pages():
            for ru, en in language_pairs(path.read_text(encoding="utf-8")):
                if numbers(ru, "ru") != numbers(en, "en"):
                    problems.append(f"{path.name}: {ru.strip()[:80]!r} / {en.strip()[:80]!r}")
        self.assertEqual(problems, [], "Russian and English texts differ in their numbers")

    def test_pairs_are_found(self) -> None:
        self.assertGreater(len(language_pairs(page_text("specs.html"))), 50)
        self.assertEqual(numbers("1 091 прибор, 0,05 1/м", "ru"), numbers("1,091 fixtures, 0.05 1/m", "en"))


class FactTests(unittest.TestCase):
    """Numbers that have a single source and are easy to get wrong when the source changes."""

    def test_ports_match_the_protocols_doc(self) -> None:
        doc = (REPO / "docs" / "protocols.md").read_text(encoding="utf-8")
        for port in ("6454", "5568", "8000", "8001", "56565"):
            self.assertIn(port, doc)
        specs = page_text("specs.html")
        for line in ("UDP 6454", "UDP 5568", "UDP 8000", "UDP 8001", "UDP 56565", "236.10.10.10"):
            self.assertIn(line, specs)

    def test_library_size_matches_the_fixture_index(self) -> None:
        count = len(json.loads((REPO / "_specs" / "fixtures_index.json").read_text(encoding="utf-8")))
        for name in ("home.html", "features-library.html"):
            text = page_text(name)
            ru = f"{count // 1000}&thinsp;{count % 1000:03d}"
            en = f"{count // 1000},{count % 1000:03d}"
            self.assertTrue(ru in text or en in text or str(count) in text, f"{name}: the library has {count} files")

    def test_final_render_defaults_match_the_code(self) -> None:
        settings = (REPO / "src" / "Candela.Rendering" / "RenderTypes.cs").read_text(encoding="utf-8")
        cli = (REPO / "src" / "Candela.Cli" / "RenderCommand.cs").read_text(encoding="utf-8")
        editor_samples = re.search(r"SamplesPerPixel \{ get; set; \} = (\d+);", settings).group(1)
        bounces = re.search(r"MaxBounces \{ get; set; \} = (\d+);", settings).group(1)
        volume = re.search(r"MaxVolumeBounces \{ get; set; \} = (\d+);", settings).group(1)
        cli_samples = re.search(r"DefaultSamples = (\d+);", cli).group(1)
        specs = page_text("specs.html")
        self.assertIn(f"{editor_samples} samples per pixel in the editor and {cli_samples} from the command line", specs)
        self.assertIn(f"{bounces} surface and {volume} haze bounces", specs)
        self.assertRegex(page_text("docs-cli.html"), rf"<code>--samples N</code></th><td>{cli_samples}<")

    def test_no_claims_without_a_source(self) -> None:
        """Claims removed in review because nothing in docs/ or the code backs them."""
        unsourced = {
            "Vectorworks": "which programs use MVR is not in the docs",
            "выдержит ли ферма": "truss overload is never reported in the editor (AUDIT-PLAN WP-10)",
            "will the truss hold": "truss overload is never reported in the editor (AUDIT-PLAN WP-10)",
            "against the truss rating": "truss ratings cannot be set yet (AUDIT-PLAN WP-10)",
            "по сети она только слушает": "Candela also answers ArtPoll",
            "only listens to your console": "Candela also answers ArtPoll",
        }
        for path in static_pages():
            text = path.read_text(encoding="utf-8")
            for phrase, why in unsourced.items():
                self.assertNotIn(phrase, text, f"{path.name}: {why}")

    def test_no_invented_social_proof(self) -> None:
        words = re.compile(r"testimonial|\bотзывы\b|award|\bнаград[аы]?\b|trusted by|нам доверяют|our customers|наши клиенты|"
                           r"as seen in|press says", re.I)
        for path in static_pages():
            self.assertIsNone(words.search(path.read_text(encoding="utf-8")), path.name)


if __name__ == "__main__":
    unittest.main()

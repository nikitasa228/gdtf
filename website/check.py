#!/usr/bin/env python3
"""Checks a built Candela website (website/dist, written by build.py).

* the document: <!doctype>, <html lang="ru|en">, a non-empty <title> and description, a viewport with
  viewport-fit=cover, every non-void element closed;
* languages: every lang="ru" element has a lang="en" twin right after it (and the other way round), neither empty;
  every alt / aria-label / title / description with Russian text has a data-en-… twin;
* pictures and local links: every img/…, href and src that points into the site exists; every <img> has an alt and
  width/height in the picture's real proportions; pictures nobody references are reported;
* hosts: no scripts, styles, pictures or links to hosts other than fonts.googleapis.com, fonts.gstatic.com,
  github.com, the site's own address and the download and repository addresses the build was given (build-info.json);
  the site's own absolute addresses (og:image) exist in dist; external links open in a new tab with rel="noopener" and
  carry no download attribute, and no link is a data: URL;
* release data: the version, installer name, size and SHA-256 shown match website/release.json, and no {{…}}
  placeholder is left;
* size: the whole site is under 6 MB.

Standard library only. Exit codes: 0 all checks passed, 1 problems found (each listed), 2 the site is missing.
"""
from __future__ import annotations

import argparse
import json
import re
import struct
import sys
import urllib.parse
from html.parser import HTMLParser
from pathlib import Path

WEBSITE = Path(__file__).resolve().parent
DEFAULT_DIST = WEBSITE / "dist"
RELEASE_JSON = WEBSITE / "release.json"
ALLOWED_HOSTS = {"fonts.googleapis.com", "fonts.gstatic.com", "github.com"}
MAX_TOTAL_BYTES = 6 * 1024 * 1024
VOID = {"area", "base", "br", "col", "embed", "hr", "img", "input", "link", "meta", "source", "track", "wbr"}
TRANSLATED_ATTRS = ("alt", "aria-label", "title", "placeholder")
URL_ATTRS = ("href", "src", "data-en-href", "data-en-src", "poster", "action")
CYRILLIC = re.compile("[\u0400-\u04ff]")
NBSP = "\u00a0"


class Node:
    """An open element while the page is parsed."""

    __slots__ = ("tag", "attrs", "line", "children", "text")

    def __init__(self, tag: str, attrs: dict[str, str], line: int) -> None:
        self.tag = tag
        self.attrs = attrs
        self.line = line
        self.children: list[tuple[str, str | None, int]] = []  # (tag, lang, line) of child elements
        self.text: list[str] = []


class PageScan(HTMLParser):
    """Walks the page once and records everything the checks need."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.problems: list[str] = []
        self.stack: list[Node] = [Node("#document", {}, 0)]
        self.html_lang: str | None = None
        self.title = ""
        self.in_title = False
        self.metas: list[dict[str, str]] = []
        self.urls: list[tuple[str, str, int, str]] = []  # (url, attribute, line, tag)
        self.images: list[tuple[dict[str, str], int]] = []
        self.fills: dict[str, list[str]] = {}
        self.fill_stack: list[tuple[str, list[str]]] = []
        self.links: list[tuple[dict[str, str], int]] = []
        self.styles: list[str] = []
        self.in_style = False
        self.ids: set[str] = set()

    # -- tree --------------------------------------------------------------------------------------------------
    def handle_starttag(self, tag: str, attrs_list: list[tuple[str, str | None]]) -> None:
        attrs = {name: (value if value is not None else "") for name, value in attrs_list}
        line = self.getpos()[0]
        lang = attrs.get("lang")
        if "id" in attrs:
            if attrs["id"] in self.ids:
                self.problems.append(f'line {line}: the id "{attrs["id"]}" is used twice')
            self.ids.add(attrs["id"])
        self.stack[-1].children.append((tag, lang if tag != "html" else None, line))
        if tag == "html":
            self.html_lang = lang
        elif tag == "title":
            self.in_title = True
        elif tag == "meta":
            self.metas.append(attrs)
        elif tag == "img":
            self.images.append((attrs, line))
        elif tag == "a":
            self.links.append((attrs, line))
        elif tag == "style":
            self.in_style = True
        for name in URL_ATTRS:
            if name in attrs:
                self.urls.append((attrs[name], name, line, tag))
        is_social = tag == "meta" and (
            attrs.get("property", "").startswith("og:") or attrs.get("name", "").startswith("twitter:")
        )
        if is_social and attrs.get("content", "").startswith("http"):
            self.urls.append((attrs["content"], "content", line, "meta"))
        if "srcset" in attrs:
            for candidate in attrs["srcset"].split(","):
                if candidate.strip():
                    self.urls.append((candidate.strip().split()[0], "srcset", line, tag))
        self.check_translated_attributes(tag, attrs, line)
        if tag in VOID:
            return
        node = Node(tag, attrs, line)
        self.stack.append(node)
        if "data-fill" in attrs:
            self.fill_stack.append((attrs["data-fill"], node.text))

    def handle_startendtag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        self.handle_starttag(tag, attrs)
        if tag not in VOID:
            self.handle_endtag(tag)

    def handle_endtag(self, tag: str) -> None:
        if tag in VOID:
            return
        if tag == "title":
            self.in_title = False
        if tag == "style":
            self.in_style = False
        line = self.getpos()[0]
        if len(self.stack) < 2 or self.stack[-1].tag != tag:
            open_tag = self.stack[-1].tag if len(self.stack) > 1 else "nothing"
            self.problems.append(f"line {line}: </{tag}> closes <{open_tag}> (opened on line {self.stack[-1].line})")
            # Recover: pop up to the matching element if there is one.
            for depth in range(len(self.stack) - 1, 0, -1):
                if self.stack[depth].tag == tag:
                    del self.stack[depth:]
                    break
            return
        node = self.stack.pop()
        self.check_language_pairs(node)
        if node.attrs.get("lang") in ("ru", "en") and node.tag != "html":
            text = "".join(node.text).strip()
            if not text and node.tag not in ("img",):
                self.problems.append(f'line {node.line}: <{node.tag} lang="{node.attrs["lang"]}"> is empty')
        if "data-fill" in node.attrs and self.fill_stack:
            key, parts = self.fill_stack.pop()
            self.fills.setdefault(key, []).append("".join(parts).strip())
        # Text of a child counts for its parent too (an element's text is all the text inside it).
        if len(self.stack) > 0:
            self.stack[-1].text.extend(node.text)

    def handle_data(self, data: str) -> None:
        if self.in_title:
            self.title += data
        if self.in_style:
            self.styles.append(data)
        self.stack[-1].text.append(data)

    # -- checks during the walk -----------------------------------------------------------------------------------
    def check_language_pairs(self, node: Node) -> None:
        """Each lang="ru" child must be followed directly by a lang="en" child, and each "en" preceded by a "ru"."""
        children = node.children
        for position, (tag, lang, line) in enumerate(children):
            if lang == "ru":
                following = children[position + 1] if position + 1 < len(children) else None
                if not following or following[1] != "en":
                    self.problems.append(f'line {line}: <{tag} lang="ru"> has no lang="en" twin right after it')
            elif lang == "en":
                preceding = children[position - 1] if position > 0 else None
                if not preceding or preceding[1] != "ru":
                    self.problems.append(f'line {line}: <{tag} lang="en"> has no lang="ru" twin right before it')

    def check_translated_attributes(self, tag: str, attrs: dict[str, str], line: int) -> None:
        names = list(TRANSLATED_ATTRS)
        if tag == "meta" and attrs.get("name") == "description":
            names.append("content")
        for name in names:
            value = attrs.get(name)
            twin = attrs.get(f"data-en-{name}")
            if value and CYRILLIC.search(value) and not twin:
                self.problems.append(f'line {line}: <{tag} {name}="{value[:40]}…"> has no data-en-{name}')
            if twin is not None and not twin.strip():
                self.problems.append(f"line {line}: <{tag}> has an empty data-en-{name}")
            if twin is not None and value is None:
                self.problems.append(f"line {line}: <{tag}> has data-en-{name} but no {name}")


def picture_size(path: Path) -> tuple[int, int] | None:
    """Width and height of a WebP, PNG or JPEG file from its header; None when the format is not recognised."""
    try:
        data = path.read_bytes()
    except OSError:
        return None
    if data[:8] == b"\x89PNG\r\n\x1a\n" and data[12:16] == b"IHDR":
        return struct.unpack(">II", data[16:24])
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        chunk = data[12:16]
        if chunk == b"VP8 " and len(data) >= 30:
            width, height = struct.unpack("<HH", data[26:30])
            return width & 0x3FFF, height & 0x3FFF
        if chunk == b"VP8L" and len(data) >= 25:
            bits = int.from_bytes(data[21:25], "little")
            return (bits & 0x3FFF) + 1, ((bits >> 14) & 0x3FFF) + 1
        if chunk == b"VP8X" and len(data) >= 30:
            return int.from_bytes(data[24:27], "little") + 1, int.from_bytes(data[27:30], "little") + 1
        return None
    if data[:2] == b"\xff\xd8":
        position = 2
        while position + 9 < len(data):
            if data[position] != 0xFF:
                position += 1
                continue
            marker = data[position + 1]
            if marker in (0xC0, 0xC1, 0xC2, 0xC3, 0xC5, 0xC6, 0xC7, 0xC9, 0xCA, 0xCB, 0xCD, 0xCE, 0xCF):
                height, width = struct.unpack(">HH", data[position + 5 : position + 9])
                return width, height
            length = struct.unpack(">H", data[position + 2 : position + 4])[0]
            position += 2 + length
    return None


def check(dist: Path, release_path: Path) -> list[str]:
    """Runs every check on dist; returns the problems found."""
    problems: list[str] = []
    index = dist / "index.html"
    try:
        page = index.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError) as exc:
        return [f"cannot read {index}: {exc}"]

    if not page.lstrip().lower().startswith("<!doctype html>"):
        problems.append("index.html does not start with <!doctype html>")
    scan = PageScan()
    scan.feed(page)
    scan.close()
    problems += scan.problems
    for node in scan.stack[1:]:
        problems.append(f"line {node.line}: <{node.tag}> is never closed")

    if scan.html_lang not in ("ru", "en"):
        problems.append(f'<html lang> is "{scan.html_lang}", expected "ru" or "en"')
    if not scan.title.strip():
        problems.append("the page has no <title>")
    description = next((m.get("content", "") for m in scan.metas if m.get("name") == "description"), "")
    if not description.strip():
        problems.append('the page has no <meta name="description">')
    viewport = next((m.get("content", "") for m in scan.metas if m.get("name") == "viewport"), "")
    if "viewport-fit=cover" not in viewport:
        problems.append("the viewport meta lacks viewport-fit=cover")
    if re.search(r"\{\{.*?\}\}", page):
        problems.append("an unfilled {{…}} placeholder is left in the page")

    # Hosts and local files.
    info: dict = {}
    try:
        loaded = json.loads((dist / "build-info.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        problems.append("build-info.json is missing or unreadable (was the site built with build.py?)")
    else:
        if isinstance(loaded, dict):
            info = loaded
        else:
            problems.append("build-info.json is not a JSON object (was the site built with build.py?)")
    if info and info.get("complete") is not True:
        problems.append("build-info.json says the build did not complete")
    allowed = set(ALLOWED_HOSTS)
    # The site's own address and the addresses the build was told to use (--base-url, --download-url, --repo-url).
    base_url = info.get("base_url") if isinstance(info.get("base_url"), str) else None
    base_host = urllib.parse.urlparse(base_url).netloc if base_url else None
    for key in ("base_url", "download_url", "repo_url"):
        value = info.get(key)
        if isinstance(value, str) and value:
            allowed.add(urllib.parse.urlparse(value).netloc)
    referenced: set[Path] = set()
    for url, attr, line, tag in scan.urls:
        parsed = urllib.parse.urlparse(url)
        if url.startswith("#"):
            if len(url) > 1 and url[1:] not in scan.ids:
                problems.append(f"line {line}: <{tag} {attr}> points to {url}, which is not an id on the page")
            continue
        if parsed.scheme == "data" and tag == "a":
            problems.append(f"line {line}: a link points to a data: URL; downloads must be plain https links")
            continue
        if parsed.scheme in ("data", "mailto", "tel"):
            continue
        if parsed.scheme in ("http", "https"):
            if parsed.netloc not in allowed:
                problems.append(f"line {line}: <{tag} {attr}> points to the external host {parsed.netloc} ({url})")
            if parsed.scheme == "http" and parsed.netloc != base_host:
                problems.append(f"line {line}: <{tag} {attr}> uses plain http ({url})")
            if base_url and url.startswith(base_url) and len(url) > len(base_url):
                # An absolute address of the site itself (og:image, twitter:image): the file must be in dist.
                own = urllib.parse.urlparse(url[len(base_url):]).path
                if not (dist / urllib.parse.unquote(own)).is_file():
                    problems.append(f"line {line}: <{tag} {attr}> points to {url}, which is not in the site")
            continue
        if parsed.scheme:
            problems.append(f"line {line}: <{tag} {attr}> uses the scheme {parsed.scheme}: ({url})")
            continue
        target = (dist / urllib.parse.unquote(parsed.path)).resolve()
        if dist.resolve() not in target.parents and target != dist.resolve():
            problems.append(f"line {line}: <{tag} {attr}> points outside the site ({url})")
            continue
        if parsed.path and not target.exists():
            problems.append(f"line {line}: <{tag} {attr}> points to {url}, which does not exist")
        referenced.add(target)
    for css in scan.styles:
        for url in re.findall(r"url\(\s*['\"]?([^'\")]+)", css):
            parsed = urllib.parse.urlparse(url)
            if parsed.scheme in ("http", "https") and parsed.netloc not in allowed:
                problems.append(f"a stylesheet loads from the external host {parsed.netloc}")
    for match in re.finditer(r"<script\b[^>]*\bsrc=\"([^\"]+)\"", page):
        problems.append(f"the page loads a script from {match.group(1)}; scripts must be inline")

    for attrs, line in scan.links:
        href = attrs.get("href", "")
        if "download" in attrs:
            problems.append(f"line {line}: a link has a download attribute ({href})")
        opens_in_new_tab = attrs.get("target") == "_blank" and "noopener" in attrs.get("rel", "")
        if href.startswith("http") and not opens_in_new_tab:
            problems.append(f'line {line}: the external link {href} needs target="_blank" rel="noopener"')

    for attrs, line in scan.images:
        src = attrs.get("src", "")
        if "alt" not in attrs:
            problems.append(f"line {line}: <img src={src}> has no alt")
        if src.startswith("data:"):
            continue
        width, height = attrs.get("width"), attrs.get("height")
        if not (width and height and width.isdigit() and height.isdigit()):
            problems.append(f"line {line}: <img src={src}> needs width and height")
            continue
        size = picture_size(dist / src)
        if size is None:
            if (dist / src).exists():
                problems.append(f"line {line}: {src} is not a WebP, PNG or JPEG picture")
            continue
        if abs(size[0] / size[1] - int(width) / int(height)) > 0.01 * size[0] / size[1]:
            problems.append(f"line {line}: <img src={src}> says {width}x{height}, the picture is {size[0]}x{size[1]}")

    image_dir = dist / "img"
    if image_dir.is_dir():
        social = {urllib.parse.urlparse(u).path.rsplit("/", 1)[-1] for u, a, _, t in scan.urls if t == "meta"}
        for picture in sorted(image_dir.iterdir()):
            if picture.resolve() not in referenced and picture.name not in social:
                problems.append(f"img/{picture.name} is not referenced by the page")

    # Release data.
    try:
        release = json.loads(release_path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        problems.append(f"cannot read {release_path}: {exc}")
        release = {}
    if not isinstance(release, dict):
        problems.append(f"{release_path} is not a JSON object")
        release = {}
    expected = {
        "sha256": str(release.get("sha256", "")).lower(),
        "version": str(release.get("version", "")),
        "installer": str(release.get("installer", "")),
    }
    for key, value in expected.items():
        shown = scan.fills.get(key, [])
        if not shown:
            problems.append(f'the page shows no {key} (no data-fill="{key}" element)')
        for text in shown:
            if text.lower() != value.lower():
                problems.append(f"the page shows {key} {text!r}, release.json says {value!r}")
    size_bytes = release.get("size_bytes")
    if isinstance(size_bytes, int):
        digits = {re.sub(r"\D", "", text) for key in ("bytes-ru", "bytes-en") for text in scan.fills.get(key, [])}
        if digits != {str(size_bytes)}:
            problems.append(f"the page shows the size as {sorted(digits)} bytes, release.json says {size_bytes}")

    total = sum(f.stat().st_size for f in dist.rglob("*") if f.is_file())
    if total >= MAX_TOTAL_BYTES:
        problems.append(f"the site is {total / 1048576:.2f} MB; it must stay under {MAX_TOTAL_BYTES // 1048576} MB")
    if not (dist / ".nojekyll").is_file():
        problems.append(".nojekyll is missing")
    if base_url:
        for name in ("sitemap.xml", "robots.txt"):
            if not (dist / name).is_file():
                problems.append(f"{name} is missing although the site has a base URL")
    return problems


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="check.py",
        description="Checks the built Candela website (run build.py first).",
    )
    parser.add_argument("--dist", default=str(DEFAULT_DIST), help="the built site (default: website/dist)")
    parser.add_argument("--release", default=str(RELEASE_JSON), help="release data to compare with "
                        "(default: website/release.json)")
    args = parser.parse_args(sys.argv[1:] if argv is None else argv)
    dist = Path(args.dist)
    if not (dist / "index.html").is_file():
        print(f"error: {dist / 'index.html'} does not exist; build it with website/build.py first", file=sys.stderr)
        return 2
    problems = check(dist, Path(args.release))
    for problem in problems:
        print(f"problem: {problem}", file=sys.stderr)
    total = sum(f.stat().st_size for f in dist.rglob("*") if f.is_file())
    if problems:
        print(f"{len(problems)} problem(s) in {dist}", file=sys.stderr)
        return 1
    print(f"{dist}: all checks passed ({total / 1048576:.2f} MB)")
    return 0


if __name__ == "__main__":
    sys.exit(main())

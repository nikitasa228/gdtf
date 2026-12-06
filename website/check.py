#!/usr/bin/env python3
"""Checks a built Candela website (website/dist, written by build.py).

Every page (build-info.json lists them, and no other HTML file may be there):

* the document: <!doctype>, <html lang="ru|en">, a <title> with its data-en-text twin, a description with its
  data-en-content twin, a viewport with viewport-fit=cover, every non-void element closed, no id used twice;
* languages: every lang="ru" element has a lang="en" twin right after it (and the other way round), neither empty;
  every alt / aria-label / title / placeholder with Russian text has a data-en-… twin;
* a strict Content-Security-Policy works: no inline scripts (only <script src> from the site itself and JSON data
  blocks), no <style> elements, no style="…" attributes;
* links: every link, picture, script and stylesheet inside the site is relative (no leading "/") and exists (a folder
  link needs its index.html), and every #fragment exists on the page it points to; every page can be reached from
  the home page;
* hosts: nothing is loaded from another host; links go only to github.com, the site's own address and the download,
  repository and main-site addresses the build was given (build-info.json); external links open in a new tab with
  rel="noopener" (links to the main site may stay in the tab), carry no download attribute and are no data: URLs;
* pictures: every <img> has an alt and width/height in the picture's real proportions; no unreferenced pictures;
* release data: the version, installer name, size and SHA-256 shown match website/release.json;
* plans: the pricing page embeds exactly website/plans.json and has a card for every plan;
* accounts: a build with accounts names its API on every page; a build without accounts has no API and no account
  form anywhere, so no form pretends to work;
* the static build (build-info.json "mode": "static", the default of build.py) works from any folder of any host and
  straight from disk (file://): links to pages name their file ("../pricing/index.html", not "../pricing/" or "./"),
  there are no forms, no account pages, links or scripts, no module scripts and no fetch() in the scripts (file://
  blocks it), and no page is a draft (--allow-drafts accepts the skeleton pages while the site is being written);
* every page has its texts in both languages (at least one lang="en" text next to the Russian one);
* legal pages: the owner's placeholders still open are listed (with --require-legal they are problems);
* size: the whole site is under 25 MB (--max-mb); .nojekyll is there, and sitemap.xml / robots.txt with a base URL.

Standard library only. Exit codes: 0 all checks passed, 1 problems found (each listed), 2 the site is missing.
"""
from __future__ import annotations

import argparse
import json
import posixpath
import re
import struct
import sys
import urllib.parse
from collections import deque
from html.parser import HTMLParser
from pathlib import Path

WEBSITE = Path(__file__).resolve().parent
DEFAULT_DIST = WEBSITE / "dist"
RELEASE_JSON = WEBSITE / "release.json"
PLANS_JSON = WEBSITE / "plans.json"
ALLOWED_HOSTS = {"github.com"}
MAX_TOTAL_BYTES = 25 * 1024 * 1024
#: Words that only the build with accounts may contain (in pages and scripts of the static build they are leftovers).
ACCOUNT_LEFTOVERS = re.compile(r"candela:api|data-account|data-form=|/api/|account\.js|account/(?:signin|signup)")
VOID = {"area", "base", "br", "col", "embed", "hr", "img", "input", "link", "meta", "source", "track", "wbr"}
TRANSLATED_ATTRS = ("alt", "aria-label", "title", "placeholder")
URL_ATTRS = ("href", "src", "data-en-href", "data-en-src", "poster", "action")
CYRILLIC = re.compile("[Ѐ-ӿ]")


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
    """Walks one page once and records everything the checks need."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.problems: list[str] = []
        self.stack: list[Node] = [Node("#document", {}, 0)]
        self.html_lang: str | None = None
        self.html_attrs: dict[str, str] = {}
        self.title = ""
        self.title_attrs: dict[str, str] = {}
        self.in_title = False
        self.metas: list[dict[str, str]] = []
        self.urls: list[tuple[str, str, int, str]] = []  # (url, attribute, line, tag)
        self.images: list[tuple[dict[str, str], int]] = []
        self.fills: dict[str, list[str]] = {}
        self.fill_stack: list[tuple[str, list[str]]] = []
        self.links: list[tuple[dict[str, str], int]] = []
        self.ids: set[str] = set()
        self.scripts: list[tuple[dict[str, str], int]] = []
        self.script_text: list[str] = []
        self.in_script = False
        self.json_blocks: dict[str, str] = {}
        self.forms: list[tuple[dict[str, str], int]] = []
        self.placeholders = 0
        self.plan_cards: set[str] = set()
        self.english = 0

    # -- tree --------------------------------------------------------------------------------------------------
    def handle_starttag(self, tag: str, attrs_list: list[tuple[str, str | None]]) -> None:
        attrs = {name: (value if value is not None else "") for name, value in attrs_list}
        line = self.getpos()[0]
        lang = attrs.get("lang")
        if lang == "en" and tag != "html":
            self.english += 1
        if "id" in attrs:
            if attrs["id"] in self.ids:
                self.problems.append(f'line {line}: the id "{attrs["id"]}" is used twice')
            self.ids.add(attrs["id"])
        self.stack[-1].children.append((tag, lang if tag != "html" else None, line))
        if "style" in attrs:
            self.problems.append(f"line {line}: <{tag}> has a style attribute (use a class; it breaks a strict CSP)")
        if tag == "html":
            self.html_lang = lang
            self.html_attrs = attrs
        elif tag == "title":
            self.in_title = True
            self.title_attrs = attrs
        elif tag == "meta":
            self.metas.append(attrs)
        elif tag == "link":
            rel = set(attrs.get("rel", "").lower().split())
            loads = rel & {"stylesheet", "icon", "preload", "modulepreload", "prefetch", "preconnect"}
            if loads and urllib.parse.urlparse(attrs.get("href", "")).netloc:
                self.problems.append(f"line {self.getpos()[0]}: <link rel=\"{attrs.get('rel')}\"> loads "
                                     f"{attrs.get('href')} from another host")
        elif tag == "img":
            self.images.append((attrs, line))
        elif tag == "a":
            self.links.append((attrs, line))
        elif tag == "style":
            self.problems.append(f"line {line}: a <style> element (styles belong in assets/site.css)")
        elif tag == "script":
            self.scripts.append((attrs, line))
            self.in_script = True
            self.script_text = []
        elif tag == "form":
            self.forms.append((attrs, line))
        elif tag == "mark" and "placeholder" in attrs.get("class", "").split():
            self.placeholders += 1
        elif tag == "article" and "data-plan" in attrs:
            self.plan_cards.add(attrs["data-plan"])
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
        if tag == "script" and self.in_script:
            self.in_script = False
            attrs, line = self.scripts[-1]
            text = "".join(self.script_text)
            if attrs.get("type") == "application/json":
                if "id" in attrs:
                    self.json_blocks[attrs["id"]] = text
            elif text.strip():
                self.problems.append(f"line {line}: an inline script (scripts must be files in assets/)")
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
            if not text:
                self.problems.append(f'line {node.line}: <{node.tag} lang="{node.attrs["lang"]}"> is empty')
        if "data-fill" in node.attrs and self.fill_stack:
            key, parts = self.fill_stack.pop()
            self.fills.setdefault(key, []).append("".join(parts).strip())
        # Text of a child counts for its parent too (an element's text is all the text inside it).
        if self.stack:
            self.stack[-1].text.extend(node.text)

    def handle_data(self, data: str) -> None:
        if self.in_title:
            self.title += data
        if self.in_script:
            self.script_text.append(data)
            return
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


def load_json(path: Path, problems: list[str], what: str) -> dict:
    """Reads a JSON object; a problem (and {}) when it is missing or not an object."""
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        problems.append(f"cannot read {path}: {exc}")
        return {}
    if not isinstance(data, dict):
        problems.append(f"{what} is not a JSON object")
        return {}
    return data


def resolve(page: str, url_path: str) -> str:
    """The site-relative file a relative URL path of `page` points to ("" means the site root)."""
    base = posixpath.dirname(page)
    joined = posixpath.normpath(posixpath.join(base, urllib.parse.unquote(url_path))) if url_path else page
    if url_path.endswith("/") or joined == ".":
        joined = posixpath.join("" if joined == "." else joined, "index.html")
    return joined


def is_folder_link(path: str) -> bool:
    """A relative link path that names a folder, not a file ("", ".", "..", "pricing/", "../")."""
    return path in ("", ".", "..") or path.endswith(("/", "/.", "/.."))


def check(dist: Path, release_path: Path, plans_path: Path = PLANS_JSON,
          require_legal: bool = False, allow_drafts: bool = False,
          max_bytes: int = MAX_TOTAL_BYTES) -> tuple[list[str], list[str]]:
    """Runs every check on dist; returns (problems, notes)."""
    problems: list[str] = []
    notes: list[str] = []

    info = {}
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
    listed = info.get("pages") if isinstance(info.get("pages"), list) else None
    found = sorted(str(p.relative_to(dist)).replace("\\", "/") for p in dist.rglob("*.html"))
    if listed is not None:
        for name in sorted(set(found) - set(listed)):
            problems.append(f"{name} is not a page of this build (build-info.json does not list it)")
        for name in sorted(set(listed) - set(found)):
            problems.append(f"{name} is listed in build-info.json but missing")
    pages = sorted(set(found) | set(listed or []), key=lambda n: (n != "index.html", n))

    base_url = info.get("base_url") if isinstance(info.get("base_url"), str) else None
    base_host = urllib.parse.urlparse(base_url).netloc if base_url else None
    site_url = info.get("site_url") if isinstance(info.get("site_url"), str) else None
    same_tab_hosts = {h for h in (base_host, urllib.parse.urlparse(site_url).netloc if site_url else None) if h}
    allowed = set(ALLOWED_HOSTS)
    for key in ("base_url", "download_url", "repo_url", "site_url"):
        value = info.get(key)
        if isinstance(value, str) and value:
            allowed.add(urllib.parse.urlparse(value).netloc)
    accounts = info.get("accounts") is True
    api = info.get("api") if accounts else None
    static = info.get("mode") == "static"
    drafts = info.get("drafts") if isinstance(info.get("drafts"), list) else []
    if drafts:
        message = f"{len(drafts)} page(s) are drafts (skeletons still to be written): {', '.join(drafts)}"
        (notes if allow_drafts else problems).append(message)
    if static:
        if (dist / "account").exists():
            problems.append("the static build has account pages (account/)")
        assets = dist / "assets"
        for script in sorted(assets.glob("*.js")) if assets.is_dir() else []:
            code = script.read_text(encoding="utf-8", errors="replace")
            code = re.sub(r"/\*.*?\*/|^\s*//.*$", "", code, flags=re.DOTALL | re.MULTILINE)  # comments may name them
            if re.search(r"\bfetch\s*\(|XMLHttpRequest", code):
                problems.append(f"assets/{script.name} calls fetch() / XMLHttpRequest; the static site must work from "
                                "disk (file://), so data a script needs is shipped as a .js file that sets a global")
            if ACCOUNT_LEFTOVERS.search(code) or script.name == "account.js":
                problems.append(f"assets/{script.name}: account or API code in the static build")

    scans: dict[str, PageScan] = {}
    for name in pages:
        path = dist / name
        try:
            text = path.read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError) as exc:
            problems.append(f"cannot read {name}: {exc}")
            continue
        scan = PageScan()
        scan.feed(text)
        scan.close()
        scans[name] = scan
        where = f"{name}: "
        problems += [where + p for p in scan.problems]
        for node in scan.stack[1:]:
            problems.append(f"{where}line {node.line}: <{node.tag}> is never closed")
        if not text.lstrip().lower().startswith("<!doctype html>"):
            problems.append(f"{where}does not start with <!doctype html>")
        if scan.html_lang not in ("ru", "en"):
            problems.append(f'{where}<html lang> is "{scan.html_lang}", expected "ru" or "en"')
        if not scan.title.strip():
            problems.append(f"{where}the page has no <title>")
        elif not scan.title_attrs.get("data-en-text", "").strip():
            problems.append(f"{where}<title> has no data-en-text twin")
        metas = {m.get("name"): m for m in scan.metas if m.get("name")}
        if not metas.get("description", {}).get("content", "").strip():
            problems.append(f'{where}the page has no <meta name="description">')
        if "viewport-fit=cover" not in metas.get("viewport", {}).get("content", ""):
            problems.append(f"{where}the viewport meta lacks viewport-fit=cover")
        if re.search(r"\{\{.*?\}\}", text):
            problems.append(f"{where}an unfilled {{{{…}}}} placeholder is left")
        if "<!--if:" in text:
            problems.append(f"{where}an unresolved <!--if:…--> block is left")
        # Accounts.
        page_api = metas.get("candela:api", {}).get("content")
        if accounts and page_api != api:
            problems.append(f"{where}the build has accounts at {api}, but the page names the API {page_api!r}")
        if not accounts:
            if page_api is not None:
                problems.append(f"{where}names an accounts API although the build has no accounts")
            for attrs, line in scan.forms:
                if "data-form" in attrs:
                    problems.append(f"{where}line {line}: an account form in a build without accounts")
        # Scripts: local files only.
        for attrs, line in scan.scripts:
            src = attrs.get("src")
            if src is None:
                continue
            parsed = urllib.parse.urlparse(src)
            if parsed.scheme or parsed.netloc:
                problems.append(f"{where}line {line}: loads a script from {src}; scripts must come from the site")
        if not scan.english:
            problems.append(f"{where}has no English text (every text is written in Russian and English)")
        if static:
            for attrs, line in scan.forms:
                problems.append(f"{where}line {line}: a <form> in the static build (no server receives it)")
            for attrs, line in scan.scripts:
                if attrs.get("type") == "module":
                    problems.append(f"{where}line {line}: a module script (browsers refuse them on file://)")
            # The plans JSON block quotes plans.json, whose notes mention the accounts server: not page code.
            markup = re.sub(r'<script type="application/json"[^>]*>.*?</script>', lambda m: "\n" * m.group(0).count("\n"),
                            text, flags=re.DOTALL)
            leftover = ACCOUNT_LEFTOVERS.search(markup)
            if leftover:
                line = markup.count("\n", 0, leftover.start()) + 1
                problems.append(f"{where}line {line}: account or API leftover in the static build ({leftover.group(0)})")
        if scan.placeholders:
            message = f"{name} has {scan.placeholders} placeholder(s) for the site owner to fill (website/legal.json)"
            (problems if require_legal else notes).append(message)

    # Links, pictures and fragments, now that every page's ids are known.
    referenced: set[str] = set()
    graph: dict[str, set[str]] = {name: set() for name in scans}
    for name, scan in scans.items():
        where = f"{name}: "
        for url, attr, line, tag in scan.urls:
            parsed = urllib.parse.urlparse(url)
            if parsed.scheme == "data" and tag == "a":
                problems.append(f"{where}line {line}: a link points to a data: URL; downloads must be plain https links")
                continue
            if parsed.scheme in ("data", "mailto", "tel"):
                continue
            if tag == "base":
                # Only the 404 page may set a base: the server sends it for missing addresses at any depth, so its
                # relative links start from the site's root path.
                if name != "404.html":
                    problems.append(f"{where}line {line}: <base href> is allowed on 404.html only")
                elif not (parsed.path.startswith("/") and parsed.path.endswith("/")) or parsed.scheme or parsed.netloc:
                    problems.append(f"{where}line {line}: <base href> of 404.html must be the site's root path ({url})")
                continue
            if parsed.scheme in ("http", "https"):
                if parsed.netloc not in allowed:
                    problems.append(f"{where}line {line}: <{tag} {attr}> points to the external host {parsed.netloc} ({url})")
                if parsed.scheme == "http" and parsed.netloc not in same_tab_hosts:
                    problems.append(f"{where}line {line}: <{tag} {attr}> uses plain http ({url})")
                if tag in ("script", "img", "source") and attr in ("src", "srcset"):
                    problems.append(f"{where}line {line}: <{tag}> loads {url} from another host")
                if base_url and url.startswith(base_url) and len(url) > len(base_url):
                    own = urllib.parse.urlparse(url[len(base_url):]).path
                    if not (dist / resolve("index.html", own)).is_file():
                        problems.append(f"{where}line {line}: <{tag} {attr}> points to {url}, which is not in the site")
                continue
            if parsed.scheme:
                problems.append(f"{where}line {line}: <{tag} {attr}> uses the scheme {parsed.scheme}: ({url})")
                continue
            if url.startswith("#"):
                if len(url) > 1 and url[1:] not in scan.ids:
                    problems.append(f"{where}line {line}: <{tag} {attr}> points to {url}, which is not an id on the page")
                continue
            if parsed.path.startswith("/"):
                problems.append(f"{where}line {line}: <{tag} {attr}> uses a root-relative address ({url}); the site "
                                "must work in a sub-folder (GitHub Pages), so use a relative one")
                continue
            if static and tag == "a" and is_folder_link(parsed.path) and not (not parsed.path and parsed.fragment):
                problems.append(f"{where}line {line}: <a {attr}=\"{url}\"> names a folder; in the static build a link "
                                "to a page names its file (…/index.html), so it also works opened from disk")
            target = resolve(name, parsed.path)
            if target.startswith("../") or target == "..":
                problems.append(f"{where}line {line}: <{tag} {attr}> points outside the site ({url})")
                continue
            if not (dist / target).is_file():
                problems.append(f"{where}line {line}: <{tag} {attr}> points to {url}, which does not exist")
                continue
            referenced.add(target)
            if target.endswith(".html"):
                graph[name].add(target)
                if parsed.fragment and target in scans and parsed.fragment not in scans[target].ids:
                    problems.append(f"{where}line {line}: <{tag} {attr}> points to {url}, but {target} has no id "
                                    f'"{parsed.fragment}"')

        for attrs, line in scan.links:
            href = attrs.get("href", "")
            if "download" in attrs:
                problems.append(f"{where}line {line}: a link has a download attribute ({href})")
            if href.startswith("http"):
                host = urllib.parse.urlparse(href).netloc
                new_tab = attrs.get("target") == "_blank" and "noopener" in attrs.get("rel", "")
                if host not in same_tab_hosts and not new_tab:
                    problems.append(f'{where}line {line}: the external link {href} needs target="_blank" rel="noopener"')

        for attrs, line in scan.images:
            src = attrs.get("src", "")
            if "alt" not in attrs:
                problems.append(f"{where}line {line}: <img src={src}> has no alt")
            if src.startswith("data:") or src.startswith("http"):
                continue
            width, height = attrs.get("width"), attrs.get("height")
            if not (width and height and width.isdigit() and height.isdigit()):
                problems.append(f"{where}line {line}: <img src={src}> needs width and height")
                continue
            file = dist / resolve(name, urllib.parse.urlparse(src).path)
            size = picture_size(file)
            if size is None:
                if file.exists():
                    problems.append(f"{where}line {line}: {src} is not a WebP, PNG or JPEG picture")
                continue
            if abs(size[0] / size[1] - int(width) / int(height)) > 0.01 * size[0] / size[1]:
                problems.append(f"{where}line {line}: <img src={src}> says {width}x{height}, the picture is "
                                f"{size[0]}x{size[1]}")

    # Every page can be reached from the home page.
    if "index.html" in graph:
        seen = {"index.html"}
        queue = deque(["index.html"])
        while queue:
            for target in graph.get(queue.popleft(), ()):
                if target not in seen:
                    seen.add(target)
                    queue.append(target)
        # Account pages (noindex) are also opened from emails and redirects; the rest must be linked.
        hidden = {name for name, scan in scans.items()
                  if any(m.get("name") == "robots" and "noindex" in m.get("content", "") for m in scan.metas)}
        for name in sorted(set(scans) - seen - hidden):
            problems.append(f"{name} cannot be reached by links from the home page")
    else:
        problems.append("index.html (the home page) is missing")

    image_dir = dist / "img"
    if image_dir.is_dir():
        social = {
            urllib.parse.urlparse(u).path.rsplit("/", 1)[-1]
            for scan in scans.values() for u, _, _, t in scan.urls if t == "meta"
        }
        for picture in sorted(image_dir.iterdir()):
            if f"img/{picture.name}" not in referenced and picture.name not in social:
                problems.append(f"img/{picture.name} is not referenced by any page")

    # Release data.
    release = load_json(release_path, problems, str(release_path))
    fills: dict[str, list[str]] = {}
    for scan in scans.values():
        for key, values in scan.fills.items():
            fills.setdefault(key, []).extend(values)
    expected = {
        "sha256": str(release.get("sha256", "")).lower(),
        "version": str(release.get("version", "")),
        "installer": str(release.get("installer", "")),
    }
    for key, value in expected.items():
        shown = fills.get(key, [])
        if not shown:
            problems.append(f'no page shows the {key} (no data-fill="{key}" element)')
        for text in sorted(set(shown)):
            if text.lower() != value.lower():
                problems.append(f"the site shows {key} {text!r}, release.json says {value!r}")
    size_bytes = release.get("size_bytes")
    if isinstance(size_bytes, int):
        digits = {re.sub(r"\D", "", text) for key in ("bytes-ru", "bytes-en") for text in fills.get(key, [])}
        if digits != {str(size_bytes)}:
            problems.append(f"the site shows the size as {sorted(digits)} bytes, release.json says {size_bytes}")

    # Plans.
    plans = load_json(plans_path, problems, str(plans_path))
    pricing = scans.get("pricing/index.html")
    if pricing is None:
        problems.append("the pricing page (pricing/index.html) is missing")
    elif plans:
        try:
            embedded = json.loads(pricing.json_blocks.get("plans-data", ""))
        except ValueError:
            embedded = None
        if embedded != plans:
            problems.append(f"the pricing page does not embed the current {plans_path.name} (rebuild the site)")
        for plan in plans.get("plans", []):
            if isinstance(plan, dict) and plan.get("id") not in pricing.plan_cards:
                problems.append(f"the pricing page has no card for the plan {plan.get('id')!r}")

    total = sum(f.stat().st_size for f in dist.rglob("*") if f.is_file())
    if total >= max_bytes:
        problems.append(f"the site is {total / 1048576:.2f} MB; it must stay under {max_bytes / 1048576:g} MB")
    if not (dist / ".nojekyll").is_file():
        problems.append(".nojekyll is missing")
    if base_url:
        for name in ("sitemap.xml", "robots.txt"):
            if not (dist / name).is_file():
                problems.append(f"{name} is missing although the site has a base URL")
    return problems, notes


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="check.py",
        description="Checks the built Candela website (run build.py first).",
    )
    parser.add_argument("--dist", default=str(DEFAULT_DIST), help="the built site (default: website/dist)")
    parser.add_argument("--release", default=str(RELEASE_JSON), help="release data to compare with "
                        "(default: website/release.json)")
    parser.add_argument("--plans", default=str(PLANS_JSON), help="plans to compare with (default: website/plans.json)")
    parser.add_argument("--require-legal", action="store_true",
                        help="treat unfilled placeholders on the legal pages as problems (before going live)")
    parser.add_argument("--allow-drafts", action="store_true",
                        help="accept pages marked \"draft\" in their header (while the site is being written)")
    parser.add_argument("--max-mb", type=float, default=MAX_TOTAL_BYTES / 1048576,
                        help=f"size budget of the whole site in MB (default {MAX_TOTAL_BYTES // 1048576})")
    args = parser.parse_args(sys.argv[1:] if argv is None else argv)
    dist = Path(args.dist)
    if not (dist / "index.html").is_file():
        print(f"error: {dist / 'index.html'} does not exist; build it with website/build.py first", file=sys.stderr)
        return 2
    problems, notes = check(dist, Path(args.release), Path(args.plans), args.require_legal, args.allow_drafts,
                            int(args.max_mb * 1048576))
    for note in notes:
        print(f"note: {note}")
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

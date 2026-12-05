#!/usr/bin/env python3
"""Builds the Candela website into website/dist.

The site is a handful of static pages (home, pricing, account, download, privacy, terms, imprint) made from:

* website/src/pages/*.html — each page's body, starting with a <!--page {…}--> header (JSON: output path, title
  and description in Russian and English, navigation entry; the account page lists one output per view);
* website/src/partials/header.html and footer.html — the global navigation and the footer around every page;
* website/src/assets/ — the one stylesheet (site.css), the one script module (site.js) and the tiny language
  picker that runs before the page is drawn (boot.js); copied to dist/assets with a content hash in their URLs;
* website/plans.json — prices and plan features (the pricing page's cards, comparison table and the plan picker of
  the sign-up form; the accounts server serves the same file at /api/plans);
* website/legal.json — the operator's details filled into the legal pages' placeholders (empty values stay marked);
* website/release.json (or --installer) — the installer's version, name, size and SHA-256, filled into the
  elements marked data-fill="…" and the links marked data-fill-href="download"; the version must match
  Directory.Build.props;
* _specs/fixtures_index.json — the fixture library counts (data-fill="fixtures-…", "cat-…");
* docs/images — every picture referenced as img/<name>.webp, converted to WebP at most 1600 px wide (or as
  website/images.json says), with each <img>'s width and height set to the picture's real size.

Templates use {{name}} or {{name:argument}} placeholders (the page's relative root, links, plan prices, icons…)
and <!--if:flag-->…<!--/if:flag--> blocks (flags: accounts, site_url; <!--if:!flag--> for the opposite).

Accounts: built with --api [/api] the pages talk to the accounts server at that same-origin path (the server
serves this build and the API together). Without --api, or with --no-accounts (the GitHub Pages copy), the account
pages show a notice instead of forms, and sign-in links lead to --site-url (the main site) when it is given.

Python 3.9+ standard library; Pillow (pip install Pillow) for WebP pictures. Exit codes: 0 built, 1 build error
(every problem is listed on stderr), 2 usage error.
"""
from __future__ import annotations

import argparse
import dataclasses
import datetime
import functools
import hashlib
import html
import http.server
import json
import re
import shutil
import sys
import urllib.parse
import xml.etree.ElementTree as ET
from collections import Counter
from collections.abc import Callable, Mapping
from pathlib import Path

try:  # Pillow is optional: without it the screenshots are copied as PNG.
    from PIL import Image, UnidentifiedImageError, features

    HAVE_PIL = True
except ImportError:  # pragma: no cover - depends on the machine
    HAVE_PIL = False

WEBSITE = Path(__file__).resolve().parent
REPO = WEBSITE.parent
SOURCE = WEBSITE / "src"
PAGES_DIR = SOURCE / "pages"
PARTIALS_DIR = SOURCE / "partials"
ASSETS_DIR = SOURCE / "assets"
RELEASE_JSON = WEBSITE / "release.json"
IMAGES_JSON = WEBSITE / "images.json"
PLANS_JSON = WEBSITE / "plans.json"
LEGAL_JSON = WEBSITE / "legal.json"
PROPS = REPO / "Directory.Build.props"
SPECS_INDEX = REPO / "_specs" / "fixtures_index.json"
DEFAULT_OUT = WEBSITE / "dist"

#: The repository the pages link to (--repo-url replaces it).
DEFAULT_REPO_URL = "https://github.com/nikitasa228/gdtf"
#: The Pages address the workflow builds for (the site works at any address; this only feeds the docs/help).
DEFAULT_SITE_URL = "https://nikitasa228.github.io/gdtf/"
#: The API path of a build with accounts (--api without a value).
DEFAULT_API = "/api"
#: Files of website/src/assets copied into dist/assets.
ASSETS = ("site.css", "site.js", "boot.js")
INSTALLER_PATTERN = re.compile(r"^Candela-Setup-(?P<version>[0-9][0-9A-Za-z.+-]*)-win-x64\.exe$")
SHA256_PATTERN = re.compile(r"^[0-9a-f]{64}$")
IMAGE_REF = re.compile(r"\bimg/(?P<name>[A-Za-z0-9][A-Za-z0-9_-]*)\.(?P<ext>webp|jpg|png)\b")
FILL_ELEMENT = re.compile(
    r"<(?P<tag>[a-zA-Z][a-zA-Z0-9]*)(?P<attrs>\s[^<>]*?\bdata-fill=\"(?P<key>[^\"]+)\"[^<>]*)>"
    r"(?P<body>[^<]*)</(?P=tag)>"
)
FILL_HREF = re.compile(r"<a\b[^<>]*\bdata-fill-href=\"(?P<key>[^\"]+)\"[^<>]*>")
IMG_TAG = re.compile(r"<img\b[^<>]*>")
PAGE_HEADER = re.compile(r"\A\s*<!--page\s*(?P<json>\{.*?\})\s*-->[ \t]*\n?", re.DOTALL)
PLACEHOLDER = re.compile(r"\{\{(?P<name>[a-z_]+)(?::(?P<arg>[^{}\s]*))?\}\}")
CONDITION = re.compile(r"<!--if:(?P<neg>!?)(?P<flag>[a-z_]+)-->\n?(?P<body>.*?)<!--/if:(?P=neg)(?P=flag)-->\n?", re.DOTALL)
LEGAL_MARK = re.compile(r'<mark class="placeholder" data-legal="(?P<key>[a-z_]+)(?:\.(?P<lang>ru|en))?">[^<]*</mark>')
OUT_PATTERN = re.compile(r"^(?:(?:[a-z0-9-]+/)*index|404)\.html$")
#: The "page not found" page: a web server sends it for any missing address, at any depth, so its links are resolved
#: against a <base href> of the site's root path instead of the page's own place.
NOT_FOUND_PAGE = "404.html"
NBSP = " "

#: The Candela mark (a stage light throwing an amber beam onto a pool of light); {{mark:id}} inlines it with ids
#: suffixed, and favicon.svg is the same drawing.
MARK_SVG = (
    '<svg viewBox="0 0 32 32" aria-hidden="true" focusable="false">'
    '<defs><linearGradient id="beam-{id}" x1="0" y1="0" x2="0" y2="1">'
    '<stop offset="0" stop-color="#ffc06a"/><stop offset="1" stop-color="#ff7a00" stop-opacity=".45"/>'
    "</linearGradient></defs>"
    '<rect width="32" height="32" rx="7" fill="#10131a"/>'
    '<rect x="9.5" y="3.6" width="13" height="8" rx="3" fill="#3d424d" stroke="#8a909e" stroke-width="1.2"/>'
    '<path d="M12.6 11.2h6.8L27.5 27H4.5z" fill="url(#beam-{id})"/>'
    '<ellipse cx="16" cy="27.2" rx="12.5" ry="2.7" fill="#ff9636"/>'
    '<ellipse cx="16" cy="11" rx="3.8" ry="1.5" fill="#ffefd6"/></svg>'
)

#: Small line icons for {{icon:name}} (24 px grid, currentColor).
ICONS = {
    "info": '<circle cx="12" cy="12" r="9.2"/><path d="M12 11v5.5M12 7.6v.2"/>',
    "alert": '<path d="M12 3.5l9.5 16.5h-19z"/><path d="M12 10v4.5M12 17.3v.2"/>',
    "check": '<path d="M5 12.5l4.5 4.5L19 7.5"/>',
    "mail": '<rect x="3" y="5.5" width="18" height="13" rx="2.5"/><path d="M3.8 7l8.2 6 8.2-6"/>',
    "person": '<circle cx="12" cy="8.5" r="4"/><path d="M4.5 20c.9-3.8 3.9-6 7.5-6s6.6 2.2 7.5 6"/>',
}
CHECK_SVG = (
    '<svg viewBox="0 0 20 20" aria-hidden="true" focusable="false"><path d="M4.5 10.5l3.5 3.5 7.5-8" fill="none" '
    'stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round"/></svg>'
)
CURRENCY_SIGNS = {"EUR": "€", "USD": "$", "GBP": "£"}

class BuildError(Exception):
    """A problem that stops the build; the message says what is wrong and how to fix it."""


@dataclasses.dataclass(frozen=True)
class Release:
    """The Windows installer the site offers.

    Attributes:
        version: the Candela version, e.g. "0.1.0-preview.2".
        installer: the installer's file name, e.g. "Candela-Setup-0.1.0-preview.2-win-x64.exe".
        size_bytes: the installer's size in bytes.
        sha256: the installer's SHA-256, 64 lower-case hex digits.
        download_url: where the download button points; None for the default (the release page on GitHub).
        source: where the data came from (release.json or the installer path), for messages.
    """

    version: str
    installer: str
    size_bytes: int
    sha256: str
    download_url: str | None
    source: str


@dataclasses.dataclass(frozen=True)
class Picture:
    """A picture written into dist/img.

    Attributes:
        file: the file name in dist/img (e.g. "editor-fokina.webp").
        width: width in pixels.
        height: height in pixels.
    """

    file: str
    width: int
    height: int


class Log:
    """Collects warnings and errors so that one build reports every problem at once."""

    def __init__(self, quiet: bool) -> None:
        self.quiet = quiet
        self.errors: list[str] = []
        self.warnings: list[str] = []

    def info(self, message: str) -> None:
        if not self.quiet:
            print(message)

    def warn(self, message: str) -> None:
        self.warnings.append(message)
        print(f"warning: {message}", file=sys.stderr)

    def error(self, message: str) -> None:
        self.errors.append(message)
        print(f"error: {message}", file=sys.stderr)


# ----------------------------------------------------------------------------------------------------------------
# Release data


def read_props_version(props: Path) -> str:
    """Returns the version of Directory.Build.props: CandelaVersion, plus -preview.N when CandelaPreview is set."""
    try:
        tree = ET.parse(props)
    except (OSError, ET.ParseError) as exc:
        raise BuildError(f"cannot read the version from {props}: {exc}") from exc
    version = (tree.findtext(".//CandelaVersion") or "").strip()
    preview = (tree.findtext(".//CandelaPreview") or "").strip()
    if not re.fullmatch(r"\d+\.\d+\.\d+", version):
        raise BuildError(f"{props}: CandelaVersion '{version}' is not a version like 0.1.0")
    if preview and not preview.isdigit():
        raise BuildError(f"{props}: CandelaPreview '{preview}' is not a number")
    return f"{version}-preview.{preview}" if preview else version


def load_release_json(path: Path) -> Release:
    """Reads website/release.json: {"version", "installer", "size_bytes", "sha256"[, "download_url"]}."""
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise BuildError(f"cannot read {path}: {exc}") from exc
    if not isinstance(data, dict):
        raise BuildError(f"{path}: expected a JSON object")
    problems = []
    version = data.get("version")
    installer = data.get("installer")
    size = data.get("size_bytes")
    sha = data.get("sha256")
    url = data.get("download_url")
    if not isinstance(version, str) or not version:
        problems.append("'version' must be a non-empty string")
    if not isinstance(installer, str) or not INSTALLER_PATTERN.match(installer or ""):
        problems.append("'installer' must be a file name like Candela-Setup-<version>-win-x64.exe")
    if isinstance(size, bool) or not isinstance(size, int) or size <= 0:
        problems.append("'size_bytes' must be a positive integer")
    if not isinstance(sha, str) or not SHA256_PATTERN.match(sha.lower()):
        problems.append("'sha256' must be 64 hex digits")
    if url is not None and (not isinstance(url, str) or not url.startswith("https://")):
        problems.append("'download_url' must be an https:// URL when present")
    if problems:
        raise BuildError(f"{path}: " + "; ".join(problems))
    assert isinstance(version, str) and isinstance(installer, str) and isinstance(size, int) and isinstance(sha, str)
    match = INSTALLER_PATTERN.match(installer)
    if match and match.group("version") != version:
        raise BuildError(f"{path}: 'installer' {installer} does not carry 'version' {version}")
    return Release(version, installer, size, sha.lower(), url, str(path))


def release_from_installer(path: Path, fallback_version: str, log: Log, strict: bool = False) -> Release:
    """Reads the size and SHA-256 of an installer file; the version comes from its name.

    With `strict` (used by --write-release) a file not named Candela-Setup-<version>-win-x64.exe is refused, because
    release.json could not be read back with that name; otherwise the version of Directory.Build.props is assumed.
    """
    if not path.is_file():
        raise BuildError(f"--installer: {path} is not a file")
    digest = hashlib.sha256()
    try:
        with path.open("rb") as stream:
            for chunk in iter(lambda: stream.read(1 << 20), b""):
                digest.update(chunk)
        size = path.stat().st_size
    except OSError as exc:
        raise BuildError(f"cannot read {path}: {exc}") from exc
    match = INSTALLER_PATTERN.match(path.name)
    if match:
        version = match.group("version")
    elif strict:
        raise BuildError(
            f"--write-release: {path.name} is not named Candela-Setup-<version>-win-x64.exe (the name the installer "
            "build gives it and release.json expects); rename the file first"
        )
    else:
        version = fallback_version
        log.warn(f"{path.name} is not named Candela-Setup-<version>-win-x64.exe; assuming version {version}")
    return Release(version, path.name, size, digest.hexdigest(), None, str(path))


def default_download_url(repo_url: str, release: Release) -> str:
    """The release page of the version on GitHub.

    GitHub's /releases/latest skips pre-releases, and the installer workflow publishes every preview (a version with
    a '-' suffix) as a pre-release, so a preview links to its own tag; a release links to /releases/latest.
    """
    if "-" in release.version:
        return f"{repo_url}/releases/tag/v{release.version}"
    return f"{repo_url}/releases/latest"


def group_digits(value: int, separator: str) -> str:
    """1091 → '1<sep>091'."""
    return f"{value:,}".replace(",", separator)


def russian_plural(value: int, one: str, few: str, many: str) -> str:
    """Picks the Russian noun form for a count: 1 байт, 2 байта, 5 байт."""
    if value % 10 == 1 and value % 100 != 11:
        return one
    if 2 <= value % 10 <= 4 and not 12 <= value % 100 <= 14:
        return few
    return many


def release_values(release: Release) -> dict[str, str]:
    """The data-fill values of a release, in both languages (sizes in MiB, as Windows Explorer shows them)."""
    mib = release.size_bytes / (1024 * 1024)
    return {
        "version": release.version,
        "installer": release.installer,
        "sha256": release.sha256,
        "size-ru": f"{mib:.1f}".replace(".", ",") + f"{NBSP}МБ",
        "size-en": f"{mib:.1f}{NBSP}MB",
        "bytes-ru": group_digits(release.size_bytes, NBSP) + NBSP
        + russian_plural(release.size_bytes, "байт", "байта", "байт"),
        "bytes-en": group_digits(release.size_bytes, ",") + NBSP + ("byte" if release.size_bytes == 1 else "bytes"),
    }


def library_values(index: Path, log: Log) -> dict[str, str] | None:
    """The fixture count and per-category counts of _specs/fixtures_index.json, or None when it cannot be read."""
    try:
        records = json.loads(index.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        log.warn(f"cannot read {index} ({exc}); the page keeps its fixture counts")
        return None
    if not isinstance(records, list):
        log.warn(f"{index}: expected a JSON list; the page keeps its fixture counts")
        return None
    counts: Counter = Counter()
    skipped = 0
    for record in records:
        category = record.get("category") if isinstance(record, dict) else None
        if isinstance(category, str) and category.strip():
            counts[category.strip().upper()] += 1
        else:
            skipped += 1
    if skipped:
        log.warn(f"{index}: {skipped} record(s) without a category are counted in the total only")
    values = {
        "fixtures-ru": group_digits(len(records), NBSP),
        "fixtures-en": group_digits(len(records), ","),
    }
    for category, count in counts.items():
        values["cat-" + category.replace(" ", "-")] = str(count)
    return values


# ----------------------------------------------------------------------------------------------------------------
# Filling release and library data


def fill_text(page: str, values: Mapping[str, str], keep: set, log: Log) -> str:
    """Replaces the text of every element marked data-fill="key" with values[key].

    Keys in `keep` (data that could not be read) keep the page's text; any other unknown key is an error, and so is
    a marked element with markup inside (only plain text can be filled).
    """
    used = set()

    def replace(match: re.Match[str]) -> str:
        key = match.group("key")
        if key in values:
            used.add(key)
            text = html.escape(values[key], quote=False).replace(NBSP, "&nbsp;")
            return f"<{match.group('tag')}{match.group('attrs')}>{text}</{match.group('tag')}>"
        if key not in keep and not any(key.startswith(prefix) for prefix in keep):
            log.error(f'data-fill="{key}" is not a known value (known: {", ".join(sorted(values))})')
        return match.group(0)

    filled = FILL_ELEMENT.sub(replace, page)
    marked = len(re.findall(r'\bdata-fill="', page))
    matched = len(FILL_ELEMENT.findall(page))
    if marked != matched:
        log.error(f"{marked - matched} data-fill element(s) contain markup; a filled element may only hold text")
    return filled


def fill_hrefs(page: str, hrefs: Mapping[str, str], log: Log) -> str:
    """Points every <a data-fill-href="key"> at hrefs[key]."""

    def replace(match: re.Match[str]) -> str:
        key = match.group("key")
        tag = match.group(0)
        if key not in hrefs:
            log.error(f'data-fill-href="{key}" is not a known link (known: {", ".join(sorted(hrefs))})')
            return tag
        new_href = 'href="' + html.escape(hrefs[key], quote=True) + '"'
        if re.search(r'\bhref="[^"]*"', tag):
            return re.sub(r'\bhref="[^"]*"', lambda _: new_href, tag, count=1)
        return tag[:-1] + " " + new_href + ">"

    return FILL_HREF.sub(replace, page)

# ----------------------------------------------------------------------------------------------------------------
# Pictures


def load_manifest(path: Path) -> tuple[dict[str, dict], dict, dict]:
    """Reads website/images.json: (per-picture entries, defaults, social image entry)."""
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise BuildError(f"cannot read {path}: {exc}") from exc
    images = data.get("images", {}) if isinstance(data, dict) else {}
    defaults = data.get("defaults", {}) if isinstance(data, dict) else {}
    social = data.get("social", {}) if isinstance(data, dict) else {}
    if not isinstance(images, dict) or not isinstance(defaults, dict) or not isinstance(social, dict):
        raise BuildError(f"{path}: 'images', 'defaults' and 'social' must be objects")
    return images, defaults, social


def picture_format() -> str:
    """The format pictures are written in: webp, jpg (Pillow without WebP) or png (no Pillow: copied as they are)."""
    if not HAVE_PIL:
        return "png"
    return "webp" if features.check("webp") else "jpg"


def png_size(path: Path) -> tuple[int, int]:
    """Width and height of a PNG from its IHDR chunk (for builds without Pillow)."""
    with path.open("rb") as stream:
        header = stream.read(24)
    if len(header) < 24 or header[:8] != b"\x89PNG\r\n\x1a\n" or header[12:16] != b"IHDR":
        raise BuildError(f"{path} is not a PNG file")
    return int.from_bytes(header[16:20], "big"), int.from_bytes(header[20:24], "big")


def checked_crop(box: object, size: tuple[int, int], where: str) -> tuple[int, int, int, int]:
    """Validates a crop [left, top, right, bottom] against the picture size."""
    if (
        not isinstance(box, list)
        or len(box) != 4
        or not all(isinstance(v, int) and not isinstance(v, bool) for v in box)
    ):
        raise BuildError(f"{where}: 'crop' must be four integers [left, top, right, bottom]")
    left, top, right, bottom = box
    width, height = size
    if not (0 <= left < right <= width and 0 <= top < bottom <= height):
        raise BuildError(f"{where}: crop {box} lies outside the {width} x {height} picture")
    return left, top, right, bottom


def convert_picture(source: Path, target: Path, crop: object, max_width: int, quality: int, fmt: str) -> Picture:
    """Writes one picture: crops, scales down to max_width and encodes it (or copies it without Pillow)."""
    if fmt == "png":
        shutil.copyfile(source, target)
        width, height = png_size(target)
        return Picture(target.name, width, height)
    try:
        with Image.open(source) as opened:
            opened.load()
            image = opened
            if crop is not None:
                image = image.crop(checked_crop(crop, image.size, str(source)))
            if image.mode == "RGBA" and image.getextrema()[3][0] == 255:
                image = image.convert("RGB")  # opaque screenshots: drop the alpha channel
            elif image.mode not in ("RGB", "RGBA"):
                image = image.convert("RGBA" if "A" in image.getbands() else "RGB")
            if image.width > max_width:
                height = max(1, round(image.height * max_width / image.width))
                image = image.resize((max_width, height), Image.LANCZOS)
            if fmt == "webp":
                image.save(target, "WEBP", quality=quality, method=6)
            else:
                if image.mode == "RGBA":
                    image = image.convert("RGB")
                image.save(target, "JPEG", quality=min(95, quality + 4), optimize=True, progressive=True)
            return Picture(target.name, image.width, image.height)
    except (OSError, UnidentifiedImageError, ValueError) as exc:
        raise BuildError(f"cannot convert {source}: {exc}") from exc


def build_pictures(page: str, out_img: Path, manifest: dict[str, dict], defaults: dict, log: Log) -> dict[str, Picture]:
    """Writes every picture the page references into out_img; returns name → Picture."""
    fmt = picture_format()
    if fmt != "webp":
        log.warn(
            "Pillow is not installed; screenshots are copied as PNG, uncropped, and the site grows past check.py's "
            "6 MB budget (pip install Pillow for WebP)"
            if fmt == "png"
            else "this Pillow has no WebP support; pictures are written as JPEG"
        )
    max_width = int(defaults.get("max_width", 1600))
    quality = int(defaults.get("quality", 82))
    names = sorted({m.group("name") for m in IMAGE_REF.finditer(page)})
    pictures: dict[str, Picture] = {}
    for name in names:
        entry = manifest.get(name, {})
        if not isinstance(entry, dict):
            log.error(f"images.json: the entry of '{name}' must be an object")
            continue
        source = REPO / entry.get("source", f"docs/images/{name}.png")
        if not source.is_file():
            log.error(f"img/{name}: the source picture {source.relative_to(REPO)} does not exist")
            continue
        crop = entry.get("crop")
        if crop is not None and fmt == "png":
            log.warn(f"img/{name}: no Pillow, so the crop {crop} is not applied")
            crop = None
        target = out_img / f"{name}.{fmt}"
        try:
            pictures[name] = convert_picture(
                source,
                target,
                crop,
                int(entry.get("max_width", max_width)),
                int(entry.get("quality", quality)),
                fmt,
            )
        except BuildError as exc:
            log.error(str(exc))
    return pictures


def build_social_image(out_img: Path, social: dict, log: Log) -> Picture | None:
    """Writes the Open Graph picture (JPEG, about 1.91:1) from images.json's 'social' entry; None without Pillow."""
    if not social:
        return None
    if not HAVE_PIL:
        log.warn("no Pillow, so no og:image is written")
        return None
    source = REPO / str(social.get("source", ""))
    name = str(social.get("name", "og.jpg"))
    if not source.is_file() or not re.fullmatch(r"[A-Za-z0-9_-]+\.jpg", name):
        log.error("images.json: 'social' needs an existing 'source' and a 'name' like og.jpg")
        return None
    target = out_img / name
    try:
        with Image.open(source) as opened:
            opened.load()
            image = opened.convert("RGB")
            if social.get("crop") is not None:
                image = image.crop(checked_crop(social["crop"], image.size, "images.json social"))
            if image.width > 1200:
                image = image.resize((1200, max(1, round(image.height * 1200 / image.width))), Image.LANCZOS)
            image.save(target, "JPEG", quality=86, optimize=True, progressive=True)
            return Picture(name, image.width, image.height)
    except (OSError, UnidentifiedImageError, ValueError, BuildError) as exc:
        log.error(f"cannot write the social picture from {source}: {exc}")
        return None


def update_picture_refs(page: str, pictures: Mapping[str, Picture]) -> str:
    """Points img/<name>.<ext> at the file actually written (the extension changes without WebP)."""

    def replace(match: re.Match[str]) -> str:
        picture = pictures.get(match.group("name"))
        return f"img/{picture.file}" if picture else match.group(0)

    return IMAGE_REF.sub(replace, page)


def set_image_sizes(page: str, pictures: Mapping[str, Picture], log: Log) -> str:
    """Sets width/height of every <img> to its picture's real size, so the browser reserves the right box."""
    by_file = {p.file: p for p in pictures.values()}

    def replace(match: re.Match[str]) -> str:
        tag = match.group(0)
        src = re.search(r'\bsrc="(?:\.\./)*img/([^"]+)"', tag)
        if not src or src.group(1) not in by_file:
            return tag
        picture = by_file[src.group(1)]
        for attr, value in (("width", picture.width), ("height", picture.height)):
            current = re.search(rf'\b{attr}="(\d+)"', tag)
            if current is None:
                tag = tag.replace("<img", f'<img {attr}="{value}"', 1)
            elif int(current.group(1)) != value:
                log.info(f"  img/{picture.file}: {attr} {current.group(1)} → {value}")
                tag = tag[: current.start()] + f'{attr}="{value}"' + tag[current.end():]
        return tag

    return IMG_TAG.sub(replace, page)



def prepare_out_dir(out: Path) -> None:
    """Empties the output folder; refuses a non-empty folder that is not an earlier build (no build-info.json)."""
    if out.exists():
        if not out.is_dir():
            raise BuildError(f"--out {out} exists and is not a folder")
        if any(out.iterdir()) and not (out / "build-info.json").is_file():
            raise BuildError(f"--out {out} is not empty and was not written by this script; choose another folder")
        shutil.rmtree(out)
    (out / "img").mkdir(parents=True)
    # Mark the folder as ours at once, so that the next build may empty it even if this one stops half-way.
    (out / "build-info.json").write_text('{"complete": false}\n', encoding="utf-8")


def site_root_url(value: str, option: str) -> str:
    """A site address option (--base-url, --site-url): an http(s) URL without query or fragment, ending in '/'."""
    value = normalise_url(value, option, require_https=False)
    parsed = urllib.parse.urlparse(value)
    if parsed.query or parsed.fragment or value.endswith(("?", "#")):
        raise BuildError(f"{option}: '{value}' must be the site's address without '?…' or '#…'")
    return value if value.endswith("/") else value + "/"


def normalise_url(value: str, option: str, require_https: bool) -> str:
    """Checks an http(s) URL option; returns it unchanged apart from surrounding blanks."""
    value = value.strip()
    parsed = urllib.parse.urlparse(value)
    schemes = ("https",) if require_https else ("http", "https")
    if parsed.scheme not in schemes or not parsed.netloc:
        raise BuildError(f"{option}: '{value}' is not an {' or '.join(schemes)} URL")
    # The URL goes into HTML attributes and sitemap.xml as it is: characters that a URL never holds unescaped
    # (quotes, angle brackets, blanks, backslashes, control characters) would break the markup.
    bad = sorted({ch for ch in value if ch in "\"'<>`\\{}|^" or ch.isspace() or ord(ch) < 0x20 or ord(ch) == 0x7F})
    if bad:
        shown = " ".join(repr(ch) for ch in bad)
        raise BuildError(f"{option}: '{value}' holds characters a URL cannot contain unescaped: {shown}")
    return value



def serve(out: Path, port: int) -> None:
    """Serves the built site on http://127.0.0.1:<port>/ until Ctrl+C."""
    handler = functools.partial(http.server.SimpleHTTPRequestHandler, directory=str(out))
    try:
        server = http.server.ThreadingHTTPServer(("127.0.0.1", port), handler)
    except OSError as exc:
        raise BuildError(f"cannot listen on port {port}: {exc}") from exc
    print(f"Serving {out} on http://127.0.0.1:{port}/ — Ctrl+C stops")
    with server:
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            print()



# ----------------------------------------------------------------------------------------------------------------
# Plans (website/plans.json)

PLAN_IDS = ("free", "pro", "studio")


def _bilingual(value: object, where: str) -> tuple[str, str]:
    """Checks a {"ru": …, "en": …} text and returns (ru, en)."""
    if (
        not isinstance(value, dict)
        or not isinstance(value.get("ru"), str)
        or not isinstance(value.get("en"), str)
        or not value["ru"].strip()
        or not value["en"].strip()
    ):
        raise BuildError(f"{where} must be {{\"ru\": \"…\", \"en\": \"…\"}} with both texts")
    return value["ru"], value["en"]


def load_plans(path: Path) -> dict:
    """Reads and validates website/plans.json; returns it as parsed (the page embeds it unchanged)."""
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise BuildError(f"cannot read {path}: {exc}") from exc
    where = path.name
    if not isinstance(data, dict):
        raise BuildError(f"{where}: expected a JSON object")
    if not isinstance(data.get("currency"), str) or not re.fullmatch(r"[A-Z]{3}", data["currency"]):
        raise BuildError(f"{where}: 'currency' must be a three-letter code such as EUR")
    discount = data.get("yearlyDiscountPercent")
    if isinstance(discount, bool) or not isinstance(discount, (int, float)) or not 0 <= discount < 100:
        raise BuildError(f"{where}: 'yearlyDiscountPercent' must be a number from 0 to 99")
    if not isinstance(data.get("paymentsEnabled"), bool):
        raise BuildError(f"{where}: 'paymentsEnabled' must be true or false")
    plans = data.get("plans")
    if not isinstance(plans, list) or [p.get("id") if isinstance(p, dict) else None for p in plans] != list(PLAN_IDS):
        raise BuildError(f"{where}: 'plans' must list the plans {', '.join(PLAN_IDS)} in this order")
    for plan in plans:
        at = f"{where}: plan '{plan['id']}'"
        _bilingual(plan.get("name"), f"{at} 'name'")
        _bilingual(plan.get("tagline"), f"{at} 'tagline'")
        monthly = plan.get("monthly")
        if isinstance(monthly, bool) or not isinstance(monthly, (int, float)) or monthly < 0:
            raise BuildError(f"{at}: 'monthly' must be a price of zero or more")
        if (monthly == 0) != (plan["id"] == "free"):
            raise BuildError(f"{at}: only the free plan costs nothing")
        features = plan.get("features")
        if not isinstance(features, list) or not features:
            raise BuildError(f"{at}: 'features' must be a non-empty list")
        for number, feature in enumerate(features, 1):
            _bilingual(feature, f"{at} feature {number}")
        limits = plan.get("limits")
        if not isinstance(limits, dict):
            raise BuildError(f"{at}: 'limits' must be an object")
        universes = limits.get("liveUniverses")
        if universes is not None and (isinstance(universes, bool) or not isinstance(universes, int) or universes < 1):
            raise BuildError(f"{at}: 'limits.liveUniverses' must be a positive integer or null (no limit)")
        if not isinstance(limits.get("finalRender"), bool):
            raise BuildError(f"{at}: 'limits.finalRender' must be true or false")
        seats = limits.get("seats")
        if isinstance(seats, bool) or not isinstance(seats, int) or seats < 1:
            raise BuildError(f"{at}: 'limits.seats' must be a positive integer")
        if "highlight" in plan and not isinstance(plan["highlight"], bool):
            raise BuildError(f"{at}: 'highlight' must be true or false")
    if sum(1 for plan in plans if plan.get("highlight")) > 1:
        raise BuildError(f"{where}: at most one plan can be highlighted")
    comparison = data.get("comparison", [])
    if not isinstance(comparison, list):
        raise BuildError(f"{where}: 'comparison' must be a list of groups")
    for number, group in enumerate(comparison, 1):
        at = f"{where}: comparison group {number}"
        if not isinstance(group, dict) or not isinstance(group.get("rows"), list) or not group["rows"]:
            raise BuildError(f"{at} needs 'group' and a non-empty 'rows' list")
        _bilingual(group.get("group"), f"{at} 'group'")
        for row_number, row in enumerate(group["rows"], 1):
            row_at = f"{at} row {row_number}"
            if not isinstance(row, dict):
                raise BuildError(f"{row_at} must be an object")
            _bilingual(row.get("label"), f"{row_at} 'label'")
            values = row.get("values")
            if not isinstance(values, dict) or set(values) != set(PLAN_IDS):
                raise BuildError(f"{row_at}: 'values' must have exactly the keys {', '.join(PLAN_IDS)}")
            for plan_id, value in values.items():
                if isinstance(value, dict):
                    _bilingual(value, f"{row_at} value of {plan_id}")
                elif not isinstance(value, (bool, str)) or value == "":
                    raise BuildError(f"{row_at}: the value of {plan_id} must be true, false, a text or {{ru, en}}")
    return data


def plan_prices(plan: dict, discount_percent: float) -> dict[str, float]:
    """A plan's prices: monthly, per month when paid yearly, per year, and the yearly saving (rounded to cents)."""
    monthly = float(plan["monthly"])
    factor = 1 - discount_percent / 100
    yearly = round(monthly * 12 * factor, 2)
    return {
        "monthly": monthly,
        "yearly-month": round(monthly * factor, 2),
        "yearly": yearly,
        "saving": round(monthly * 12 - yearly, 2),
    }


def format_money(value: float, currency: str, lang: str) -> str:
    """'23,20 €' / '€23.20'; whole amounts without decimals ('29 €' / '€29')."""
    sign = CURRENCY_SIGNS.get(currency, currency)
    whole = abs(value - round(value)) < 0.005
    if lang == "ru":
        number = group_digits(int(round(value)), NBSP) if whole else f"{value:,.2f}".replace(",", NBSP).replace(".", ",")
        return f"{number}{NBSP}{sign}"
    number = f"{int(round(value)):,}" if whole else f"{value:,.2f}"
    return f"{sign}{number}"


def bi(ru: str, en: str, tag: str = "span") -> str:
    """Both language variants of a text; one plain text when they are the same."""
    if ru == en:
        return html.escape(ru, quote=False)
    return f'<{tag} lang="ru">{html.escape(ru, quote=False)}</{tag}><{tag} lang="en">{html.escape(en, quote=False)}</{tag}>'


@dataclasses.dataclass(frozen=True)
class PlanLinks:
    """Where the pricing page's buttons go.

    Attributes:
        free: the Free button's link (sign up, or the download page when there are no accounts anywhere).
        paid: the base link of the Pro and Studio buttons (sign up); the plan and billing are added as a query.
        free_label: the Free button's text (ru, en).
    """

    free: str
    paid: str
    free_label: tuple[str, str]


def render_plan_cards(plans: dict, links: PlanLinks) -> str:
    """The three plan cards with both billing periods (the switch shows one)."""
    discount = float(plans["yearlyDiscountPercent"])
    currency = plans["currency"]
    cards = []
    for plan in plans["plans"]:
        prices = plan_prices(plan, discount)
        highlight = bool(plan.get("highlight"))
        parts = [f'<article class="plan{" highlight" if highlight else ""}" data-plan="{plan["id"]}" '
                 f'aria-labelledby="plan-{plan["id"]}-name">']
        if highlight:
            parts.append(f'<p class="plan-badge">{bi("Рекомендуем", "Recommended")}</p>')
        parts.append(f'<h2 id="plan-{plan["id"]}-name">{bi(plan["name"]["ru"], plan["name"]["en"])}</h2>')
        parts.append(f'<p class="plan-tagline">{bi(plan["tagline"]["ru"], plan["tagline"]["en"])}</p>')
        for billing in ("monthly", "yearly"):
            value = prices["monthly"] if billing == "monthly" else prices["yearly-month"]
            parts.append(
                f'<div class="price" data-when="{billing}"><span class="price-value">'
                f'{bi(format_money(value, currency, "ru"), format_money(value, currency, "en"))}</span>'
                f'<span class="price-unit">{bi("/мес.", "/mo")}</span></div>'
            )
            if prices["monthly"] == 0:
                note = bi("Скачайте и работайте — аккаунт не обязателен.", "Download and work; no account required.")
            elif billing == "monthly":
                note = bi("при помесячной оплате", "billed monthly")
            else:
                note = bi(
                    f"{format_money(prices['yearly'], currency, 'ru')} в год — экономия "
                    f"{format_money(prices['saving'], currency, 'ru')}",
                    f"{format_money(prices['yearly'], currency, 'en')} a year — you save "
                    f"{format_money(prices['saving'], currency, 'en')}",
                )
            parts.append(f'<p class="price-note" data-when="{billing}">{note}</p>')
        if plan["id"] == "free":
            href, label = links.free, links.free_label
        else:
            href = f"{links.paid}?plan={plan['id']}&amp;billing=monthly"
            label = ("Встать в очередь", "Join the waiting list")
        style = "btn-primary" if highlight else "btn-secondary"
        parts.append(
            f'<a class="btn {style} btn-l btn-block" href="{href}" data-plan-action="{plan["id"]}">'
            f'<span data-label>{bi(*label)}</span></a>'
        )
        parts.append('<p class="plan-status" role="status" aria-live="polite" data-plan-status></p>')
        features = "".join(
            f"<li>{CHECK_SVG}<span>{bi(feature['ru'], feature['en'])}</span></li>" for feature in plan["features"]
        )
        parts.append(f'<ul class="plan-features">{features}</ul>')
        parts.append("</article>")
        cards.append("".join(parts))
    return '<div class="plans" data-plans data-billing="monthly">' + "".join(cards) + "</div>"


def render_plan_table(plans: dict) -> str:
    """The feature comparison table."""
    head = "".join(f'<th scope="col">{bi(p["name"]["ru"], p["name"]["en"])}</th>' for p in plans["plans"])
    rows = []
    for group in plans.get("comparison", []):
        rows.append(f'<tr class="group"><th colspan="{len(plans["plans"]) + 1}" scope="colgroup">'
                    f'{bi(group["group"]["ru"], group["group"]["en"])}</th></tr>')
        for row in group["rows"]:
            cells = []
            for plan in plans["plans"]:
                value = row["values"][plan["id"]]
                if value is True:
                    cell = f'{CHECK_SVG}<span class="sr-only">{bi("есть", "included")}</span>'
                elif value is False:
                    cell = f'<span class="no" aria-hidden="true">—</span><span class="sr-only">{bi("нет", "not included")}</span>'
                elif isinstance(value, dict):
                    cell = bi(value["ru"], value["en"])
                else:
                    cell = html.escape(value, quote=False)
                cells.append(f"<td>{cell}</td>")
            rows.append(f'<tr><th scope="row">{bi(row["label"]["ru"], row["label"]["en"])}</th>{"".join(cells)}</tr>')
    return (
        f'<table class="cmp"><caption class="sr-only">{bi("Сравнение тарифов", "Plan comparison")}</caption>'
        f'<thead><tr><th scope="col">{bi("Функция", "Feature")}</th>{head}</tr></thead>'
        f"<tbody>{''.join(rows)}</tbody></table>"
    )


def render_plan_pick(plans: dict) -> str:
    """The plan radio buttons of the sign-up form."""
    currency = plans["currency"]
    discount = float(plans["yearlyDiscountPercent"])
    items = []
    for plan in plans["plans"]:
        prices = plan_prices(plan, discount)
        if prices["monthly"]:
            per = "".join(
                f'<span data-when="{when}">'
                + bi(f"{format_money(value, currency, 'ru')}/мес.", f"{format_money(value, currency, 'en')}/mo")
                + "</span>"
                for when, value in (("monthly", prices["monthly"]), ("yearly", prices["yearly-month"]))
            )
        else:
            per = bi("бесплатно", "free")
        checked = " checked" if plan["id"] == "free" else ""
        items.append(
            f'<label><input type="radio" name="plan" value="{plan["id"]}"{checked}>'
            f'<b>{bi(plan["name"]["ru"], plan["name"]["en"])}</b><span>{per}</span></label>'
        )
    return "".join(items)


def render_plans_json(plans: dict) -> str:
    """plans.json embedded for the script (prices without a server, plan names in the account)."""
    text = json.dumps(plans, ensure_ascii=False, separators=(",", ":")).replace("</", "<\\/")
    return f'<script type="application/json" id="plans-data">{text}</script>'


# ----------------------------------------------------------------------------------------------------------------
# Legal details (website/legal.json)


def load_legal(path: Path, log: Log) -> dict[str, object]:
    """Reads website/legal.json: key → text, or {"ru": …, "en": …}; a missing file leaves every placeholder."""
    if not path.exists():
        return {}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise BuildError(f"cannot read {path}: {exc}") from exc
    if not isinstance(data, dict):
        raise BuildError(f"{path}: expected a JSON object")
    values: dict[str, object] = {}
    for key, value in data.items():
        if key.startswith("_"):
            continue
        if isinstance(value, str) or (isinstance(value, dict) and all(isinstance(value.get(k), str) for k in ("ru", "en"))):
            values[key] = value
        else:
            log.error(f"{path.name}: '{key}' must be a text or {{\"ru\": …, \"en\": …}}")
    return values


def fill_legal(page: str, legal: Mapping[str, object]) -> str:
    """Replaces <mark class="placeholder" data-legal="key[.lang]"> with the owner's text where it is given."""

    def replace(match: re.Match[str]) -> str:
        value = legal.get(match.group("key"))
        if isinstance(value, dict):
            value = value.get(match.group("lang") or "ru", "")
        if not isinstance(value, str) or not value.strip():
            return match.group(0)
        return html.escape(value.strip(), quote=False).replace("\n", "<br>")

    return LEGAL_MARK.sub(replace, page)


# ----------------------------------------------------------------------------------------------------------------
# Pages


@dataclasses.dataclass(frozen=True)
class Page:
    """One HTML file of the site.

    Attributes:
        source: the page source in website/src/pages.
        out: the output path inside dist, e.g. "pricing/index.html".
        nav: the navigation entry marked as the current page.
        view: the account view the page opens with (account pages only), else None.
        title: (ru, en) document title.
        description: (ru, en) meta description.
        nav_class: extra classes of the global navigation (" dark", " sticky").
        noindex: kept out of search engines and the sitemap (account pages).
        body: the page body (after its header comment), still with placeholders.
    """

    source: Path
    out: str
    nav: str
    view: str | None
    title: tuple[str, str]
    description: tuple[str, str]
    nav_class: str
    noindex: bool
    body: str

    @property
    def root(self) -> str:
        """The relative path from this page to the site root: "", "../" or "../../" ("./" for the 404 page, whose
        links resolve against its <base href>; a bare "#id" would point into the 404 page itself)."""
        if self.out == NOT_FOUND_PAGE:
            return "./"
        return "../" * self.out.count("/")

    @property
    def url_path(self) -> str:
        """The page's address relative to the site root: "" for the home page, "pricing/" and so on."""
        return self.out[: -len("index.html")]


def load_pages(directory: Path) -> list[Page]:
    """Reads every website/src/pages/*.html with its <!--page {…}--> header."""
    pages: list[Page] = []
    sources = sorted(directory.glob("*.html"))
    if not sources:
        raise BuildError(f"{directory} has no pages")
    for source in sources:
        try:
            text = source.read_text(encoding="utf-8-sig")
        except (OSError, UnicodeDecodeError) as exc:
            raise BuildError(f"cannot read {source}: {exc}") from exc
        match = PAGE_HEADER.match(text)
        if not match:
            raise BuildError(f"{source.name}: the page must start with a <!--page {{…}}--> header")
        try:
            header = json.loads(match.group("json"))
        except ValueError as exc:
            raise BuildError(f"{source.name}: the page header is not valid JSON: {exc}") from exc
        if not isinstance(header, dict):
            raise BuildError(f"{source.name}: the page header must be a JSON object")
        nav = header.get("nav")
        if not isinstance(nav, str) or not nav:
            raise BuildError(f"{source.name}: the header needs 'nav'")
        description = _bilingual(header.get("description"), f"{source.name}: 'description'")
        nav_class = str(header.get("nav_class", ""))
        if header.get("sticky_nav"):
            nav_class += " sticky"
        body = text[match.end():]
        views = header.get("views")
        outputs: list[tuple[str, str | None, tuple[str, str]]] = []
        if views is not None:
            if not isinstance(views, dict) or not views:
                raise BuildError(f"{source.name}: 'views' must map view names to {{out, title}}")
            for view, entry in views.items():
                if not isinstance(entry, dict):
                    raise BuildError(f"{source.name}: view '{view}' must be an object")
                outputs.append((entry.get("out"), view, _bilingual(entry.get("title"), f"{source.name}: view '{view}' 'title'")))
        else:
            outputs.append((header.get("out"), None, _bilingual(header.get("title"), f"{source.name}: 'title'")))
        for out, view, title in outputs:
            if not isinstance(out, str) or not OUT_PATTERN.match(out):
                raise BuildError(f"{source.name}: 'out' must be a path like pricing/index.html (got {out!r})")
            pages.append(Page(source, out, nav, view, title, description, nav_class, bool(header.get("noindex")), body))
    seen = Counter(page.out for page in pages)
    duplicates = [out for out, count in seen.items() if count > 1]
    if duplicates:
        raise BuildError(f"two pages write {', '.join(duplicates)}")
    if "index.html" not in seen:
        raise BuildError("no page writes index.html (the home page)")
    return pages


def read_partial(name: str) -> str:
    path = PARTIALS_DIR / name
    try:
        return path.read_text(encoding="utf-8-sig")
    except (OSError, UnicodeDecodeError) as exc:
        raise BuildError(f"cannot read {path}: {exc}") from exc


def icon(name: str) -> str:
    """{{icon:name}}: a small line icon."""
    paths = ICONS.get(name)
    if paths is None:
        raise KeyError(name)
    return (
        '<svg class="icon" viewBox="0 0 24 24" aria-hidden="true" focusable="false" fill="none" stroke="currentColor" '
        f'stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round">{paths}</svg>'
    )


def password_rules(element_id: str) -> str:
    """{{password_rules:id}}: the live requirements list under a new-password field (site.js ticks them)."""
    if not re.fullmatch(r"[a-z][a-z0-9-]*", element_id):
        raise KeyError(element_id)
    rules = (
        ("length", "Не короче 10 символов", "At least 10 characters"),
        ("email", "Не совпадает с адресом почты", "Not the same as your email address"),
        ("common", "Не из списка распространённых паролей", "Not a common password"),
    )
    items = "".join(f'<li data-rule="{key}">{bi(ru, en)}</li>' for key, ru, en in rules)
    return f'<ul class="rules" id="{element_id}">{items}</ul>'


def expand(text: str, flags: Mapping[str, bool], values: Mapping[str, Callable[[str | None], str]], where: str,
           log: Log) -> str:
    """Resolves <!--if:flag--> blocks, then {{name}} / {{name:arg}} placeholders."""

    def condition(match: re.Match[str]) -> str:
        flag = match.group("flag")
        if flag not in flags:
            log.error(f"{where}: unknown condition <!--if:{flag}--> (known: {', '.join(sorted(flags))})")
            return ""
        keep = flags[flag] != bool(match.group("neg"))
        return match.group("body") if keep else ""

    previous = None
    while previous != text:  # blocks may nest
        previous = text
        text = CONDITION.sub(condition, text)
    if "<!--if:" in text or "<!--/if:" in text:
        log.error(f"{where}: an <!--if:…--> block is not closed by its matching <!--/if:…-->")

    def placeholder(match: re.Match[str]) -> str:
        name, arg = match.group("name"), match.group("arg")
        handler = values.get(name)
        if handler is None:
            log.error(f"{where}: unknown placeholder {match.group(0)}")
            return match.group(0)
        try:
            return handler(arg)
        except (KeyError, ValueError, IndexError):
            log.error(f"{where}: {match.group(0)} has an unknown argument")
            return match.group(0)

    return PLACEHOLDER.sub(placeholder, text)


@dataclasses.dataclass(frozen=True)
class SiteConfig:
    """Addresses and switches of one build.

    Attributes:
        repo_url: the GitHub repository (no trailing slash).
        base_url: this build's public address (ends with "/"), or None.
        site_url: the main site with accounts (ends with "/"), or None.
        api: the accounts API path ("/api"), or None for a build without accounts.
        download_url: where the download buttons go.
        lang: the language of a first visit.
    """

    repo_url: str
    base_url: str | None
    site_url: str | None
    api: str | None
    download_url: str
    lang: str


def page_values(page: Page, config: SiteConfig, plans: dict) -> dict[str, Callable[[str | None], str]]:
    """The placeholder handlers of one page."""
    root = page.root
    accounts = config.api is not None

    def account_link(path: str) -> str:
        if not accounts and config.site_url:
            return config.site_url + "account/" + path
        return root + "account/" + path

    discount = float(plans["yearlyDiscountPercent"])
    by_id = {plan["id"]: plan for plan in plans["plans"]}
    if accounts or config.site_url:
        links = PlanLinks(account_link("signup/") + "?plan=free", account_link("signup/"),
                          ("Начать бесплатно", "Start free"))
    else:
        links = PlanLinks(root + "download/", account_link("signup/"), ("Скачать бесплатно", "Download free"))

    def price(arg: str | None) -> str:
        plan_id, kind, lang = (arg or "").split(":")
        if lang not in ("ru", "en"):
            raise ValueError(lang)
        return format_money(plan_prices(by_id[plan_id], discount)[kind], plans["currency"], lang).replace(NBSP, "&nbsp;")

    def plans_part(arg: str | None) -> str:
        renderers = {
            "cards": lambda: render_plan_cards(plans, links),
            "table": lambda: render_plan_table(plans),
            "pick": lambda: render_plan_pick(plans),
            "json": lambda: render_plans_json(plans),
        }
        return renderers[arg or ""]()

    def no_arg(value: str) -> Callable[[str | None], str]:
        def handler(arg: str | None) -> str:
            if arg is not None:
                raise ValueError(arg)
            return value

        return handler

    view_paths = {"dashboard": "", "signin": "signin/", "signup": "signup/", "forgot": "forgot/", "reset": "reset/",
                  "verify": "verify/"}
    discount_text = f"{discount:g}"
    return {
        "root": no_arg(root),
        "nav_class": no_arg(page.nav_class),
        "account_href": no_arg(account_link("")),
        "signin_href": no_arg(account_link("signin/")),
        "signup_href": no_arg(account_link("signup/")),
        "account_attrs": no_arg(""),
        "repo_url": no_arg(config.repo_url),
        "site_url": no_arg(config.site_url or root),
        "year": no_arg(str(datetime.date.today().year)),
        "discount": no_arg(discount_text),
        "view": no_arg(page.view or ""),
        "view_path": no_arg(view_paths.get(page.view or "", "")),
        "mark": lambda arg: MARK_SVG.replace("{id}", arg) if arg and re.fullmatch(r"[a-z0-9-]+", arg) else icon(""),
        "icon": lambda arg: icon(arg or ""),
        "plans": plans_part,
        "price": price,
        "seats": lambda arg: str(by_id[arg or ""]["limits"]["seats"]),
        "password_rules": lambda arg: password_rules(arg or ""),
    }


# ----------------------------------------------------------------------------------------------------------------
# Document


def social_tags(page: Page, config: SiteConfig, lang: str, social: Picture | None) -> str:
    """Canonical link, Open Graph and Twitter tags (absolute URLs only with a base URL)."""
    esc = functools.partial(html.escape, quote=True)
    title = page.title[0] if lang == "ru" else page.title[1]
    description = page.description[0] if lang == "ru" else page.description[1]
    tags = [
        '<meta property="og:type" content="website">',
        '<meta property="og:site_name" content="Candela">',
        f'<meta property="og:title" content="{esc(title)}">',
        f'<meta property="og:description" content="{esc(description)}">',
        f'<meta property="og:locale" content="{"ru_RU" if lang == "ru" else "en_US"}">',
        f'<meta property="og:locale:alternate" content="{"en_US" if lang == "ru" else "ru_RU"}">',
        f'<meta name="twitter:title" content="{esc(title)}">',
        f'<meta name="twitter:description" content="{esc(description)}">',
    ]
    if config.base_url:
        url = config.base_url + page.url_path
        tags.insert(0, f'<link rel="canonical" href="{esc(url)}">')
        tags.append(f'<meta property="og:url" content="{esc(url)}">')
        if social:
            image_url = config.base_url + "img/" + social.file
            alt = (
                "Фокина.mvr: лучи в дымке, трассировка путей"
                if lang == "ru"
                else "Фокина.mvr: beams in haze, path traced"
            )
            tags += [
                f'<meta property="og:image" content="{esc(image_url)}">',
                f'<meta property="og:image:width" content="{social.width}">',
                f'<meta property="og:image:height" content="{social.height}">',
                f'<meta property="og:image:alt" content="{esc(alt)}">',
                '<meta name="twitter:card" content="summary_large_image">',
                f'<meta name="twitter:image" content="{esc(image_url)}">',
            ]
    if not any("twitter:card" in tag for tag in tags):
        tags.append('<meta name="twitter:card" content="summary">')
    return "\n".join(tags)


def not_found_base(config: SiteConfig) -> str | None:
    """The root path the 404 page's relative links start from: the path of --base-url, else "/" for a build with
    accounts (the accounts server serves the site at the root of its domain), else None (the page then works for
    missing addresses in the site's top folder only)."""
    if config.base_url:
        return urllib.parse.urlparse(config.base_url).path or "/"
    return "/" if config.api is not None else None


def render_document(page: Page, body: str, config: SiteConfig, assets: Mapping[str, str], social: Picture | None) -> str:
    """Wraps a page body into a complete HTML document."""
    esc = functools.partial(html.escape, quote=True)
    lang = config.lang
    root = page.root
    ru_title, en_title = page.title
    ru_description, en_description = page.description
    shown_title = ru_title if lang == "ru" else en_title
    shown_description = ru_description if lang == "ru" else en_description
    head = [
        '<meta charset="utf-8">',
        '<meta name="viewport" content="width=device-width, initial-scale=1, viewport-fit=cover">',
        f'<title data-en-text="{esc(en_title)}" data-ru-text="{esc(ru_title)}">{html.escape(shown_title)}</title>',
        f'<meta name="description" content="{esc(shown_description)}" data-en-content="{esc(en_description)}" '
        f'data-ru-content="{esc(ru_description)}">',
        social_tags(page, config, lang, social),
        f'<meta name="candela:root" content="{root}">',
    ]
    if config.api:
        head.append(f'<meta name="candela:api" content="{esc(config.api)}">')
    if page.out == NOT_FOUND_PAGE and (base := not_found_base(config)):
        head.insert(1, f'<base href="{esc(base)}">')
    if page.noindex:
        head.append('<meta name="robots" content="noindex">')
        head.append('<meta name="referrer" content="no-referrer">')  # the email links carry one-time tokens
    else:
        head.append('<meta name="referrer" content="strict-origin-when-cross-origin">')
    dark_nav = "dark" in page.nav_class.split()
    head += [
        f'<meta name="theme-color" content="{"#161617" if dark_nav else "#fbfbfd"}" media="(prefers-color-scheme: light)">',
        '<meta name="theme-color" content="#161617" media="(prefers-color-scheme: dark)">',
        f'<link rel="icon" href="{root}favicon.svg" type="image/svg+xml">',
        f'<link rel="stylesheet" href="{root}assets/{assets["site.css"]}">',
        f'<script src="{root}assets/{assets["boot.js"]}"></script>',
        f'<script type="module" src="{root}assets/{assets["site.js"]}"></script>',
    ]
    accounts = "on" if config.api else "off"
    return (
        "<!doctype html>\n"
        f'<html lang="{lang}" data-default-lang="{lang}" data-accounts="{accounts}">\n'
        "<head>\n" + "\n".join(head) + "\n</head>\n"
        + ('<body class="dark-top">\n' if dark_nav else "<body>\n") + body.strip() + "\n</body>\n</html>\n"
    )


def write_assets(out: Path) -> dict[str, str]:
    """Copies the stylesheet and scripts into dist/assets; returns name → name?v=<content hash> for the pages."""
    target = out / "assets"
    target.mkdir(parents=True, exist_ok=True)
    versioned: dict[str, str] = {}
    for name in ASSETS:
        source = ASSETS_DIR / name
        try:
            data = source.read_bytes()
        except OSError as exc:
            raise BuildError(f"cannot read {source}: {exc}") from exc
        (target / name).write_bytes(data)
        versioned[name] = f"{name}?v={hashlib.sha256(data).hexdigest()[:10]}"
    return versioned


def mark_current_nav(body: str, nav: str) -> str:
    """Adds aria-current="page" to the navigation links of the page's own entry."""
    return body.replace(f'data-nav="{nav}"', f'data-nav="{nav}" aria-current="page"')


def build(args: argparse.Namespace, log: Log) -> Path:
    """Builds the site; returns the output folder."""
    out = Path(args.out).resolve()
    props_version = read_props_version(PROPS)
    if args.installer:
        release = release_from_installer(Path(args.installer), props_version, log, strict=args.write_release)
    else:
        release = load_release_json(RELEASE_JSON)
    if release.version != props_version:
        message = (
            f"{release.source} describes {release.version}, but Directory.Build.props is at {props_version}: "
            "update website/release.json (or build with --installer <file> --write-release)"
        )
        if not args.allow_stale_release:
            raise BuildError(message)
        log.warn(message + "; the site shows the installer's version")
    if args.write_release:
        data: dict[str, object] = {"version": release.version, "installer": release.installer,
                                   "size_bytes": release.size_bytes, "sha256": release.sha256}
        # A download address configured in release.json belongs to the site, not to the installer: keep it.
        try:
            previous = json.loads(RELEASE_JSON.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            previous = None
        if isinstance(previous, dict) and isinstance(previous.get("download_url"), str):
            data["download_url"] = previous["download_url"]
            release = dataclasses.replace(release, download_url=previous["download_url"])
        RELEASE_JSON.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
        log.info(f"Wrote {RELEASE_JSON.relative_to(REPO)} for {release.installer}")

    repo_url = normalise_url(args.repo_url, "--repo-url", require_https=True).rstrip("/")
    base_url = site_root_url(args.base_url, "--base-url") if args.base_url else None
    site_url = site_root_url(args.site_url, "--site-url") if args.site_url else None
    if args.download_url:
        download_url = normalise_url(args.download_url, "--download-url", require_https=True)
    else:
        download_url = release.download_url or default_download_url(repo_url, release)
    api = None if args.no_accounts else normalise_api(args.api) if args.api else None
    config = SiteConfig(repo_url, base_url, site_url, api, download_url, args.lang)

    plans = load_plans(PLANS_JSON)
    legal = load_legal(LEGAL_JSON, log)
    pages = load_pages(PAGES_DIR)
    header, footer = read_partial("header.html"), read_partial("footer.html")

    values = release_values(release)
    keep: set[str] = set()
    library = library_values(SPECS_INDEX, log)
    all_text = "".join(page.body for page in pages)
    if library is None:
        keep = {"fixtures-", "cat-"}
    else:
        values.update(library)
        # Categories a page lists but the index does not have (yet) count zero.
        for key in set(re.findall(r'data-fill="(cat-[A-Z-]+)"', all_text)) - set(values):
            values[key] = "0"

    flags = {"accounts": api is not None, "site_url": site_url is not None}
    bodies: dict[str, str] = {}
    for page in pages:
        where = f"{page.source.name} ({page.out})"
        body = expand(header + page.body + footer, flags, page_values(page, config, plans), where, log)
        body = mark_current_nav(body, page.nav)
        body = fill_legal(body, legal)
        body = fill_text(body, values, keep, log)
        body = fill_hrefs(body, {"download": download_url}, log)
        bodies[page.out] = body
    if log.errors:
        raise BuildError(f"{len(log.errors)} problem(s) in the page sources")

    prepare_out_dir(out)
    manifest, defaults, social_entry = load_manifest(IMAGES_JSON)
    pictures = build_pictures("\n".join(bodies.values()), out / "img", manifest, defaults, log)
    social = build_social_image(out / "img", social_entry, log) if base_url else None
    if log.errors:
        raise BuildError(f"{len(log.errors)} problem(s); the site in {out} is incomplete")
    assets = write_assets(out)
    for page in pages:
        body = update_picture_refs(bodies[page.out], pictures)
        body = set_image_sizes(body, pictures, log)
        target = out / page.out
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(render_document(page, body, config, assets, social), encoding="utf-8")
    (out / "favicon.svg").write_text(
        '<svg xmlns="http://www.w3.org/2000/svg"' + MARK_SVG.replace("{id}", "f")[4:], encoding="utf-8"
    )
    (out / ".nojekyll").write_text("", encoding="utf-8")
    if base_url:
        urls = "".join(
            f"  <url><loc>{html.escape(base_url + page.url_path)}</loc></url>\n" for page in pages if not page.noindex
        )
        (out / "sitemap.xml").write_text(
            '<?xml version="1.0" encoding="UTF-8"?>\n'
            '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n' + urls + "</urlset>\n",
            encoding="utf-8",
        )
        base_path = urllib.parse.urlparse(base_url).path or "/"
        robots = f"User-agent: *\nAllow: /\nDisallow: {base_path}account/\n\nSitemap: {base_url}sitemap.xml\n"
        (out / "robots.txt").write_text(robots, encoding="utf-8")
    info = {
        "complete": True,
        "version": release.version,
        "installer": release.installer,
        "size_bytes": release.size_bytes,
        "sha256": release.sha256,
        "release_source": "installer" if args.installer else "release.json",
        "download_url": download_url,
        "repo_url": repo_url,
        "base_url": base_url,
        "site_url": site_url,
        "accounts": api is not None,
        "api": api,
        "lang": args.lang,
        "pages": [page.out for page in pages],
        "pictures": {
            name: {"file": p.file, "width": p.width, "height": p.height} for name, p in sorted(pictures.items())
        },
    }
    (out / "build-info.json").write_text(json.dumps(info, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")

    total = sum(f.stat().st_size for f in out.rglob("*") if f.is_file())
    accounts_note = f"accounts at {api}" if api else "no accounts" + (f" (sign-in on {site_url})" if site_url else "")
    log.info(
        f"Built {out} — Candela {release.version}, {len(pages)} pages, {len(pictures)} pictures ({picture_format()}), "
        f"{total / (1024 * 1024):.2f} MB, {accounts_note}, download → {download_url}"
    )
    return out


def normalise_api(value: str) -> str:
    """Checks the --api path: same origin, so a path such as /api (no scheme, no host); returned without a trailing /."""
    value = value.strip()
    if not re.fullmatch(r"(?:/[A-Za-z0-9_~-][A-Za-z0-9._~-]*)+/?", value):
        raise BuildError(f"--api: '{value}' must be a path on the site's own server, such as /api")
    return value.rstrip("/")



def parse_args(argv: list[str]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        prog="build.py",
        description="Builds the Candela website (website/src → website/dist).",
        epilog=(
            "Examples:\n"
            "  python3 website/build.py                                  # static copy, no accounts\n"
            f"  python3 website/build.py --base-url {DEFAULT_SITE_URL} --site-url https://candela.example/\n"
            "  python3 website/build.py --api --base-url https://candela.example/   # served by the accounts server\n"
            "  python3 website/build.py --installer artifacts/windows/Candela-Setup-0.1.0-preview.3-win-x64.exe "
            "--write-release\n"
            "  python3 website/build.py --serve 8080\n"
            "Then check the result: python3 website/check.py"
        ),
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument("--out", default=str(DEFAULT_OUT), help="output folder (default: website/dist; emptied first)")
    parser.add_argument("--base-url", help=f"public address of this build, e.g. {DEFAULT_SITE_URL}: adds canonical "
                        "and og:url/og:image tags, sitemap.xml and robots.txt")
    accounts = parser.add_mutually_exclusive_group()
    accounts.add_argument("--api", nargs="?", const=DEFAULT_API, metavar="PATH",
                          help=f"build with accounts: the pages call the accounts API at this same-origin path "
                          f"(default {DEFAULT_API}); the accounts server serves the built site")
    accounts.add_argument("--no-accounts", action="store_true",
                          help="build without accounts (the default): account pages show a notice instead of forms")
    parser.add_argument("--site-url", help="the main site, where accounts live; a build without accounts sends "
                        "sign-in and sign-up links there")
    parser.add_argument("--installer", help="take version, size and SHA-256 from this installer file instead of "
                        "website/release.json")
    parser.add_argument("--write-release", action="store_true",
                        help="with --installer: also write its data into website/release.json")
    parser.add_argument("--download-url", help="where the download buttons point (default: the version's release "
                        "page on GitHub, /releases/latest for a non-preview version)")
    parser.add_argument("--repo-url", default=DEFAULT_REPO_URL, help=f"GitHub repository (default: {DEFAULT_REPO_URL})")
    parser.add_argument("--lang", choices=("ru", "en"), default="ru",
                        help="language of a first visit when the browser prefers neither (default: ru)")
    parser.add_argument("--allow-stale-release", action="store_true",
                        help="build even when the installer's version differs from Directory.Build.props")
    parser.add_argument("--serve", nargs="?", type=int, const=8000, metavar="PORT",
                        help="after building, serve the site on http://127.0.0.1:PORT/ (default port 8000)")
    parser.add_argument("--quiet", action="store_true", help="print only warnings and errors")
    args = parser.parse_args(argv)
    if args.serve is not None and not 0 < args.serve < 65536:
        parser.error("--serve: the port must be between 1 and 65535")
    if args.write_release and not args.installer:
        parser.error("--write-release needs --installer")
    for option, value, https_only in (
        ("--repo-url", args.repo_url, True),
        ("--base-url", args.base_url, False),
        ("--site-url", args.site_url, False),
        ("--download-url", args.download_url, True),
    ):
        if value is not None:
            try:
                if option in ("--base-url", "--site-url"):
                    site_root_url(value, option)
                else:
                    normalise_url(value, option, require_https=https_only)
            except BuildError as exc:
                parser.error(str(exc))
    if args.api is not None:
        try:
            normalise_api(args.api)
        except BuildError as exc:
            parser.error(str(exc))
    return args


def main(argv: list[str] | None = None) -> int:
    args = parse_args(sys.argv[1:] if argv is None else argv)
    log = Log(args.quiet)
    try:
        out = build(args, log)
        if args.serve is not None:
            serve(out, args.serve)
    except BuildError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())

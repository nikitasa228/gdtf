#!/usr/bin/env python3
"""Builds the Candela website into website/dist.

The page source, website/src/index.html, is a page body in the artifact format (no <html>, <head> or <body>; it
starts with <title>, its metas, the font link and <style>), so the same file can be previewed as a Claude artifact.
This script turns it into a site:

* fills the release data into the elements marked data-fill="…" (version, installer name, size, SHA-256) and the
  download link marked data-fill-href="download", from website/release.json or from an installer file (--installer);
  the version must match Directory.Build.props;
* fills the fixture library counts (data-fill="fixtures-…", "cat-…") from _specs/fixtures_index.json;
* converts every picture the page references as img/<name>.webp from docs/images (or the source named in
  website/images.json, optionally cropped) to WebP, at most 1600 px wide (JPEG when Pillow has no WebP support, the
  PNG as it is without Pillow), and sets each <img>'s width and height to the picture's real size;
* writes dist/index.html as a complete HTML document (charset, viewport with viewport-fit=cover, description, Open
  Graph and Twitter tags, favicon, the artifact skeleton's small reset), dist/.nojekyll, dist/build-info.json and,
  with --base-url, an og:image, sitemap.xml and robots.txt.

Python 3.9+ standard library; Pillow (pip install Pillow) for WebP pictures. Exit codes: 0 built, 1 build error
(every problem is listed on stderr), 2 usage error.
"""
from __future__ import annotations

import argparse
import dataclasses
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
from collections.abc import Mapping
from pathlib import Path

try:  # Pillow is optional: without it the screenshots are copied as PNG.
    from PIL import Image, UnidentifiedImageError, features

    HAVE_PIL = True
except ImportError:  # pragma: no cover - depends on the machine
    HAVE_PIL = False

WEBSITE = Path(__file__).resolve().parent
REPO = WEBSITE.parent
SOURCE_PAGE = WEBSITE / "src" / "index.html"
RELEASE_JSON = WEBSITE / "release.json"
IMAGES_JSON = WEBSITE / "images.json"
PROPS = REPO / "Directory.Build.props"
SPECS_INDEX = REPO / "_specs" / "fixtures_index.json"
DEFAULT_OUT = WEBSITE / "dist"

#: The repository the page links to; --repo-url replaces this prefix everywhere in the page.
DEFAULT_REPO_URL = "https://github.com/nikitasa228/gdtf"
#: The Pages address the workflow builds for (the site works at any address; this only feeds the docs/help).
DEFAULT_SITE_URL = "https://nikitasa228.github.io/gdtf/"
INSTALLER_PATTERN = re.compile(r"^Candela-Setup-(?P<version>[0-9][0-9A-Za-z.+-]*)-win-x64\.exe$")
SHA256_PATTERN = re.compile(r"^[0-9a-f]{64}$")
IMAGE_REF = re.compile(r"\bimg/(?P<name>[A-Za-z0-9][A-Za-z0-9_-]*)\.(?P<ext>webp|jpg|png)\b")
FILL_ELEMENT = re.compile(
    r"<(?P<tag>[a-zA-Z][a-zA-Z0-9]*)(?P<attrs>\s[^<>]*?\bdata-fill=\"(?P<key>[^\"]+)\"[^<>]*)>"
    r"(?P<body>[^<]*)</(?P=tag)>"
)
FILL_HREF = re.compile(r"<a\b[^<>]*\bdata-fill-href=\"(?P<key>[^\"]+)\"[^<>]*>")
IMG_TAG = re.compile(r"<img\b[^<>]*>")
HEAD_ELEMENT = re.compile(
    r"\s*(?:<!--.*?-->|<title>.*?</title>|<meta\b[^<>]*>|<link\b[^<>]*>|<style\b[^<>]*>.*?</style>)",
    re.DOTALL | re.IGNORECASE,
)
NBSP = "\u00a0"

#: The artifact skeleton's reset: light colour scheme, safe-area padding of :root, no body margin, a 14 px system
#: font, images no wider than their box, [hidden] always hidden. The page's own styles come after it.
RESET_CSS = (
    ":root{color-scheme:light;padding-top:env(safe-area-inset-top,0px);"
    "padding-bottom:env(safe-area-inset-bottom,0px)}"
    "body{margin:0;font:14px/1.4 system-ui,-apple-system,'Segoe UI',Roboto,sans-serif}"
    "img{max-width:100%}[hidden]{display:none!important}"
)

#: The Candela mark (a stage light throwing an amber beam onto a pool of light), as the favicon.
FAVICON_SVG = (
    "<svg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 32 32'>"
    "<defs><linearGradient id='b' x1='0' y1='0' x2='0' y2='1'>"
    "<stop offset='0' stop-color='#ffc06a'/><stop offset='1' stop-color='#ff7a00' stop-opacity='.45'/>"
    "</linearGradient></defs>"
    "<rect width='32' height='32' rx='7' fill='#10131a'/>"
    "<rect x='9.5' y='3.6' width='13' height='8' rx='3' fill='#3d424d' stroke='#8a909e' stroke-width='1.2'/>"
    "<path d='M12.6 11.2h6.8L27.5 27H4.5z' fill='url(#b)'/>"
    "<ellipse cx='16' cy='27.2' rx='12.5' ry='2.7' fill='#ff9636'/>"
    "<ellipse cx='16' cy='11' rx='3.8' ry='1.5' fill='#ffefd6'/></svg>"
)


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
# Page


def split_head(source: str) -> tuple[str, str, str]:
    """Splits the artifact page into (title, head elements, body).

    The leading <title>, <meta>, <link> and <style> elements (and comments between them) belong in the <head>; the
    rest is the body. The artifact-only claude:viewport-fit-sides meta is dropped.
    """
    position = 0
    head_parts: list[str] = []
    title = ""
    while True:
        match = HEAD_ELEMENT.match(source, position)
        if not match:
            break
        element = match.group(0).strip()
        position = match.end()
        if element.lower().startswith("<title>"):
            title = element
        elif "claude:viewport-fit-sides" not in element:
            head_parts.append(element)
    if not title:
        raise BuildError(f"{SOURCE_PAGE}: the page must start with its <title>")
    return title, "\n".join(head_parts), source[position:].strip()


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


def localise_meta_description(head: str, lang: str) -> tuple[str, str, str]:
    """Returns (head, ru, en) descriptions; for an English default page the head's description becomes English.

    The page keeps both texts (content + data-en-content); its script switches them with the language. For an English
    default the Russian text moves to data-ru-content so that switching back to Russian restores it.
    """
    match = re.search(r'<meta\s+name="description"\s+content="([^"]*)"(?:\s+data-en-content="([^"]*)")?\s*>', head)
    if not match:
        raise BuildError(f'{SOURCE_PAGE}: <meta name="description" content="…" data-en-content="…"> is missing')
    ru = html.unescape(match.group(1))
    en = html.unescape(match.group(2) or match.group(1))
    if lang == "en":
        replacement = (
            f'<meta name="description" content="{html.escape(en)}" data-en-content="{html.escape(en)}" '
            f'data-ru-content="{html.escape(ru)}">'
        )
        head = head[: match.start()] + replacement + head[match.end():]
    return head, ru, en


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
        src = re.search(r'\bsrc="img/([^"]+)"', tag)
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


# ----------------------------------------------------------------------------------------------------------------
# Document


def social_tags(base_url: str | None, description: str, lang: str, social: Picture | None) -> str:
    """Canonical link, Open Graph and Twitter tags (absolute URLs only with a base URL)."""
    esc = functools.partial(html.escape, quote=True)
    tags = [
        '<meta property="og:type" content="website">',
        '<meta property="og:site_name" content="Candela">',
        '<meta property="og:title" content="Candela">',
        f'<meta property="og:description" content="{esc(description)}">',
        f'<meta property="og:locale" content="{"ru_RU" if lang == "ru" else "en_US"}">',
        f'<meta property="og:locale:alternate" content="{"en_US" if lang == "ru" else "ru_RU"}">',
        '<meta name="twitter:title" content="Candela">',
        f'<meta name="twitter:description" content="{esc(description)}">',
    ]
    if base_url:
        tags.insert(0, f'<link rel="canonical" href="{esc(base_url)}">')
        tags.append(f'<meta property="og:url" content="{esc(base_url)}">')
        if social:
            image_url = base_url + "img/" + social.file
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


def render_document(title: str, head: str, body: str, lang: str, seo: str) -> str:
    """Wraps the page into a complete HTML document."""
    favicon = "data:image/svg+xml," + urllib.parse.quote(FAVICON_SVG, safe="/:=' ")
    return (
        "<!doctype html>\n"
        f'<html lang="{lang}" data-default-lang="{lang}">\n'
        "<head>\n"
        '<meta charset="utf-8">\n'
        '<meta name="viewport" content="width=device-width, initial-scale=1, viewport-fit=cover">\n'
        f"{title}\n"
        f"{seo}\n"
        f'<link rel="icon" href="{favicon}">\n'
        '<meta name="theme-color" content="#05070c">\n'
        f"<style>{RESET_CSS}</style>\n"
        f"{head}\n"
        "</head>\n"
        "<body>\n"
        f"{body}\n"
        "</body>\n"
        "</html>\n"
    )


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


def normalise_url(value: str, option: str, require_https: bool) -> str:
    """Checks an http(s) URL option; returns it unchanged apart from surrounding blanks."""
    value = value.strip()
    parsed = urllib.parse.urlparse(value)
    schemes = ("https",) if require_https else ("http", "https")
    if parsed.scheme not in schemes or not parsed.netloc:
        raise BuildError(f"{option}: '{value}' is not an {' or '.join(schemes)} URL")
    return value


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
    base_url = normalise_url(args.base_url, "--base-url", require_https=False) if args.base_url else None
    if base_url and not base_url.endswith("/"):
        base_url += "/"
    if args.download_url:
        download_url = normalise_url(args.download_url, "--download-url", require_https=True)
    else:
        download_url = release.download_url or default_download_url(repo_url, release)

    try:
        source = SOURCE_PAGE.read_text(encoding="utf-8-sig")
    except OSError as exc:
        raise BuildError(f"cannot read {SOURCE_PAGE}: {exc}") from exc
    title, head, body = split_head(source)
    head, description_ru, description_en = localise_meta_description(head, args.lang)

    values = release_values(release)
    keep = set()
    library = library_values(SPECS_INDEX, log)
    if library is None:
        keep = {"fixtures-", "cat-"}
    else:
        values.update(library)
        # Categories the page lists but the index does not have (yet) count zero.
        for key in set(re.findall(r'data-fill="(cat-[A-Z-]+)"', body)) - set(values):
            values[key] = "0"
    if repo_url != DEFAULT_REPO_URL:
        body = body.replace(DEFAULT_REPO_URL, repo_url)
    body = fill_text(body, values, keep, log)
    body = fill_hrefs(body, {"download": download_url}, log)

    prepare_out_dir(out)
    manifest, defaults, social_entry = load_manifest(IMAGES_JSON)
    pictures = build_pictures(body, out / "img", manifest, defaults, log)
    social = build_social_image(out / "img", social_entry, log) if base_url else None
    body = update_picture_refs(body, pictures)
    body = set_image_sizes(body, pictures, log)
    if log.errors:
        raise BuildError(f"{len(log.errors)} problem(s); the site in {out} is incomplete")

    description = description_ru if args.lang == "ru" else description_en
    document = render_document(title, head, body, args.lang, social_tags(base_url, description, args.lang, social))
    (out / "index.html").write_text(document, encoding="utf-8")
    (out / ".nojekyll").write_text("", encoding="utf-8")
    if base_url:
        (out / "sitemap.xml").write_text(
            '<?xml version="1.0" encoding="UTF-8"?>\n'
            '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n'
            f"  <url><loc>{html.escape(base_url)}</loc></url>\n"
            "</urlset>\n",
            encoding="utf-8",
        )
        robots = f"User-agent: *\nAllow: /\n\nSitemap: {base_url}sitemap.xml\n"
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
        "lang": args.lang,
        "pictures": {
            name: {"file": p.file, "width": p.width, "height": p.height} for name, p in sorted(pictures.items())
        },
    }
    (out / "build-info.json").write_text(json.dumps(info, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")

    total = sum(f.stat().st_size for f in out.rglob("*") if f.is_file())
    log.info(
        f"Built {out} — Candela {release.version}, {len(pictures)} pictures ({picture_format()}), "
        f"{total / (1024 * 1024):.2f} MB, download → {download_url}"
    )
    return out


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


def parse_args(argv: list[str]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        prog="build.py",
        description="Builds the Candela website (website/src/index.html → website/dist).",
        epilog=(
            "Examples:\n"
            "  python3 website/build.py\n"
            f"  python3 website/build.py --base-url {DEFAULT_SITE_URL}\n"
            "  python3 website/build.py --installer artifacts/windows/Candela-Setup-0.1.0-preview.3-win-x64.exe "
            "--write-release\n"
            "  python3 website/build.py --serve 8080\n"
            "Then check the result: python3 website/check.py"
        ),
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument("--out", default=str(DEFAULT_OUT), help="output folder (default: website/dist; emptied first)")
    parser.add_argument("--base-url", help=f"public address of the site, e.g. {DEFAULT_SITE_URL}: adds canonical and "
                        "og:url/og:image tags, sitemap.xml and robots.txt")
    parser.add_argument("--installer", help="take version, size and SHA-256 from this installer file instead of "
                        "website/release.json")
    parser.add_argument("--write-release", action="store_true",
                        help="with --installer: also write its data into website/release.json")
    parser.add_argument("--download-url", help="where the download buttons point (default: the version's release "
                        "page on GitHub, /releases/latest for a non-preview version)")
    parser.add_argument("--repo-url", default=DEFAULT_REPO_URL, help=f"GitHub repository (default: {DEFAULT_REPO_URL})")
    parser.add_argument("--lang", choices=("ru", "en"), default="ru",
                        help="language a first-time visitor sees (default: ru; the page switches RU/EN)")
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
        ("--download-url", args.download_url, True),
    ):
        if value is not None:
            try:
                normalise_url(value, option, require_https=https_only)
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

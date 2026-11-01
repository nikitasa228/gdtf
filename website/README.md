# Сайт Candela · The Candela website

[Русский](#русский) · [English](#english)

![Сайт на компьютере, тёмная тема](screenshots/desktop-dark-ru.jpg)

Ещё снимки · More screenshots: [телефон, светлая тема](screenshots/phone-light-ru.jpg) ·
[phone, dark, console section](screenshots/phone-dark-en-console.jpg) ·
[desktop, light, download section](screenshots/desktop-light-en-install.jpg)

---

## Русский

Одностраничный сайт программы: что умеет Candela (на настоящих рендерах и скриншотах), скачивание и установка
предварительной версии для Windows, статус и частые вопросы. Русский и английский переключаются на странице.
Адрес на GitHub Pages: <https://nikitasa228.github.io/gdtf/>.

### Что где

| Файл | Что это |
|---|---|
| `src/index.html` | Страница: разметка, стили и скрипт в одном файле. Формат «страницы артефакта» — без `<html>`, `<head>` и `<body>`, поэтому тот же файл можно опубликовать как артефакт Claude для просмотра. |
| `build.py` | Сборка: `src/index.html` + данные из репозитория → `dist/` (полный HTML-документ, картинки WebP, `sitemap.xml`, `robots.txt`). |
| `check.py` | Проверка собранного сайта: картинки и ссылки на месте, оба языка полные, SHA-256 совпадает с `release.json`, внешние адреса только разрешённые, размер меньше 6 МБ. |
| `tests/test_site.py` | Тесты `build.py` и `check.py` (неверные параметры и данные, нет Pillow или WebP, сломанный сайт) и правил страницы; около минуты. |
| `release.json` | Данные установщика, который предлагает сайт: версия, имя файла, размер, SHA-256. |
| `images.json` | Откуда берётся картинка, если не из `docs/images/<имя>.png` (кадрирование, качество), и картинка для соцсетей. |
| `screenshots/` | Снимки собранного сайта (компьютер и телефон). |
| `dist/` | Результат сборки (в git не попадает). |

### Собрать и посмотреть

Нужен Python 3.9+ и, для картинок WebP, Pillow (`pip install Pillow`). Без Pillow скриншоты копируются как PNG —
для просмотра этого хватит, но сайт выходит больше 6 МБ, и `check.py` его не пропустит.

```bash
python3 website/build.py              # → website/dist
python3 website/check.py              # проверка; код возврата 0 — всё в порядке
python3 website/tests/test_site.py    # тесты скриптов (после правок build.py / check.py)
python3 website/build.py --serve      # собрать и открыть на http://127.0.0.1:8000/ (Ctrl+C — стоп)
```

`dist/index.html` можно открыть и просто двойным щелчком. `python3 website/build.py --help` — все параметры:
`--base-url` (публичный адрес: canonical, Open Graph с картинкой, `sitemap.xml`, `robots.txt`), `--download-url`,
`--repo-url`, `--lang ru|en` (язык при первом визите), `--out`, `--installer`, `--write-release`.

### Новая версия

1. Поднимите версию в `Directory.Build.props` и соберите установщик (`packaging/windows/build-installer.sh` или
   `.ps1`, см. [docs/install.md](../docs/install.md#building-the-installer)).
2. Запишите его данные в `release.json`:
   ```bash
   python3 website/build.py --installer artifacts/windows/Candela-Setup-0.1.0-preview.3-win-x64.exe --write-release
   ```
   Поле `download_url` в `release.json`, если оно есть, сохраняется. Без `--installer` версия, размер и SHA-256
   берутся из `release.json`. Если версия в нём не совпадает с
   `Directory.Build.props`, сборка останавливается с подсказкой — так сайт не покажет чужую контрольную сумму
   (`--allow-stale-release` собирает со старым установщиком, если новый ещё не опубликован).
3. Закоммитьте `release.json` — сайт пересоберётся сам (см. «Публикация»).

Кнопка «Скачать» ведёт на страницу релиза этой версии на GitHub: для предварительной версии —
`releases/tag/v<версия>` (GitHub не считает пре-релизы «последними», поэтому `releases/latest` их пропускает), для
обычной — `releases/latest`. Другой адрес: `--download-url https://…` или поле `"download_url"` в `release.json`.

### Где лежит установщик

На странице релиза GitHub. Его выкладывает workflow
[`windows-installer.yml`](../.github/workflows/windows-installer.yml): отправьте тег версии —
```bash
git tag v0.1.0-preview.2 && git push origin v0.1.0-preview.2
```
— и он соберёт установщик на Windows и приложит `Candela-Setup-<версия>-win-x64.exe` и `.sha256` к релизу (для версии
с суффиксом — как пре-релиз). Можно и вручную: *Releases → Draft a new release*, тег `v<версия>`, приложить оба файла.
Скачать установщик посетители смогут, только если репозиторий публичный; иначе выложите файл в другое место и
соберите сайт с `--download-url`.

**SHA-256 на сайте должна быть у того самого файла, что лежит в релизе.** Установщик, который workflow собирает по
тегу, — это другой файл, чем собранный у вас (другая контрольная сумма). Поэтому после публикации релиза скачайте
`.exe` со страницы релиза и запишите его данные: `python3 website/build.py --installer <скачанный .exe>
--write-release`; или выкладывайте в релиз вручную тот файл, чьи данные уже в `release.json`.

### Публикация

**GitHub Pages.** Один раз: *Settings → Pages → Build and deployment → Source: GitHub Actions*. Дальше workflow
[`pages.yml`](../.github/workflows/pages.yml) собирает, проверяет и публикует сайт при каждом push в `main`/`master`,
который меняет `website/`, `docs/images/`, `_specs/fixtures_index.json` или `Directory.Build.props`, а также вручную
(*Actions → Website → Run workflow*). Адрес по умолчанию — `https://nikitasa228.github.io/gdtf/`; другой (свой домен)
задаётся переменной репозитория `CANDELA_SITE_URL` или полем `base_url` при ручном запуске.

**Любой хостинг.** `dist/` — обычные статические файлы: соберите с `--base-url https://ваш.адрес/` и скопируйте папку
на любой веб-сервер.

### Как устроена страница

* Каждый текст записан парой: `<span lang="ru">…</span><span lang="en">…</span>` (или блоки `<p lang="ru">` /
  `<p lang="en">`), стиль показывает только выбранный язык. Атрибуты переводятся двойником `data-en-…`
  (`data-en-alt`, `data-en-aria-label`; `data-en-src` / `data-en-href` — английский вариант скриншота). Выбор языка
  запоминается в `localStorage`; `?lang=en` в адресе открывает английскую версию.
* Картинки — `img/<имя>.webp`: `build.py` делает их из `docs/images/<имя>.png` (не шире 1600 px, WebP, качество 82)
  или по описанию в `images.json`, и сам проставляет `width`/`height`.
* Элементы с `data-fill="…"` заполняет `build.py`: версия, имя установщика, размер, SHA-256 — из `release.json`;
  число приборов и категорий — из `_specs/fixtures_index.json`. Ссылка с `data-fill-href="download"` — кнопка
  скачивания.
* Шрифты — Google Fonts (Unbounded, Golos Text, JetBrains Mono, с кириллицей), остальное — в самом файле.
* Перед коммитом: `python3 website/build.py && python3 website/check.py`.

---

## English

A one-page site for the program: what Candela does (shown with real renders and screenshots), downloading and
installing the Windows preview, the project status and common questions. The page switches between Russian and
English. On GitHub Pages: <https://nikitasa228.github.io/gdtf/>.

### What is where

| File | What it is |
|---|---|
| `src/index.html` | The page: markup, styles and script in one file. Written in the artifact page format (no `<html>`, `<head>` or `<body>`), so the same file can be published as a Claude artifact for a preview. |
| `build.py` | The build: `src/index.html` + data from the repository → `dist/` (a complete HTML document, WebP pictures, `sitemap.xml`, `robots.txt`). |
| `check.py` | Checks the built site: pictures and links exist, both languages are complete, the SHA-256 matches `release.json`, only the allowed external hosts, under 6 MB. |
| `tests/test_site.py` | Tests of `build.py` and `check.py` (bad options and data, no Pillow or no WebP, a broken site) and of the page's rules; about a minute. |
| `release.json` | The installer the site offers: version, file name, size, SHA-256. |
| `images.json` | Where a picture comes from when it is not `docs/images/<name>.png` (crop, quality), and the social-media picture. |
| `screenshots/` | Screenshots of the built site (desktop and phone). |
| `dist/` | The build output (not in git). |

### Build and preview

Needs Python 3.9+ and, for WebP pictures, Pillow (`pip install Pillow`). Without Pillow the screenshots are copied as
PNG: fine for a preview, but the site then exceeds 6 MB and `check.py` rejects it.

```bash
python3 website/build.py              # → website/dist
python3 website/check.py              # checks; exit code 0 means all is well
python3 website/tests/test_site.py    # tests of the scripts (after changing build.py / check.py)
python3 website/build.py --serve      # build and serve on http://127.0.0.1:8000/ (Ctrl+C stops)
```

`dist/index.html` also opens with a double click. `python3 website/build.py --help` lists every option:
`--base-url` (the public address: canonical link, Open Graph with a picture, `sitemap.xml`, `robots.txt`),
`--download-url`, `--repo-url`, `--lang ru|en` (the language of a first visit), `--out`, `--installer`,
`--write-release`.

### A new version

1. Raise the version in `Directory.Build.props` and build the installer (`packaging/windows/build-installer.sh` or
   `.ps1`, see [docs/install.md](../docs/install.md#building-the-installer)).
2. Record its data in `release.json`:
   ```bash
   python3 website/build.py --installer artifacts/windows/Candela-Setup-0.1.0-preview.3-win-x64.exe --write-release
   ```
   A `download_url` field in `release.json` is kept. Without `--installer` the version, size and SHA-256 come from
   `release.json`. When its version differs from
   `Directory.Build.props` the build stops and says so, so the site never shows a checksum of another file
   (`--allow-stale-release` builds with the older installer while the new one is not published yet).
3. Commit `release.json`; the site is rebuilt by itself (see Publishing).

The Download button goes to the version's GitHub release page: `releases/tag/v<version>` for a preview (GitHub
does not count pre-releases as "latest", so `releases/latest` skips them) and `releases/latest` for a release. Use
`--download-url https://…` or a `"download_url"` field in `release.json` for another address.

### Where the installer lives

On the GitHub release page. The [`windows-installer.yml`](../.github/workflows/windows-installer.yml) workflow puts it
there: push the version's tag —
```bash
git tag v0.1.0-preview.2 && git push origin v0.1.0-preview.2
```
— and it builds the installer on Windows and attaches `Candela-Setup-<version>-win-x64.exe` and its `.sha256` to the
release (a pre-release for a version with a suffix). By hand: *Releases → Draft a new release*, tag `v<version>`,
attach both files. Visitors can download it only from a public repository; otherwise host the file elsewhere and
build the site with `--download-url`.

**The SHA-256 on the site must be the one of the very file on the release page.** The installer the workflow builds
for a tag is a different file from the one built on your machine (another checksum). So once the release is out,
download its `.exe` and record it: `python3 website/build.py --installer <downloaded .exe> --write-release`; or
attach to the release by hand the file whose data is already in `release.json`.

### Publishing

**GitHub Pages.** Once: *Settings → Pages → Build and deployment → Source: GitHub Actions*. From then on the
[`pages.yml`](../.github/workflows/pages.yml) workflow builds, checks and publishes the site on every push to
`main`/`master` that changes `website/`, `docs/images/`, `_specs/fixtures_index.json` or `Directory.Build.props`, and
on demand (*Actions → Website → Run workflow*). The address defaults to `https://nikitasa228.github.io/gdtf/`; set the
repository variable `CANDELA_SITE_URL` (or the `base_url` input of a manual run) for another one, e.g. a custom domain.

**Anywhere else.** `dist/` is plain static files: build with `--base-url https://your.address/` and copy the folder to
any web server.

### How the page works

* Every text is a pair, `<span lang="ru">…</span><span lang="en">…</span>` (or `<p lang="ru">` / `<p lang="en">`
  blocks); the stylesheet shows the chosen language only. Attributes have a `data-en-…` twin (`data-en-alt`,
  `data-en-aria-label`; `data-en-src` / `data-en-href` point to the English screenshot). The choice is remembered in
  `localStorage`; `?lang=en` in the address opens the English version.
* Pictures are `img/<name>.webp`: `build.py` makes them from `docs/images/<name>.png` (at most 1600 px wide, WebP,
  quality 82) or as `images.json` says, and sets their `width`/`height`.
* `build.py` fills the elements marked `data-fill="…"`: version, installer name, size and SHA-256 from
  `release.json`; fixture and category counts from `_specs/fixtures_index.json`. The link marked
  `data-fill-href="download"` is the download button.
* Fonts come from Google Fonts (Unbounded, Golos Text, JetBrains Mono, all with Cyrillic); everything else is in the
  file.
* Before committing: `python3 website/build.py && python3 website/check.py`.

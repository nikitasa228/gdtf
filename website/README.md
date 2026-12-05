# Сайт Candela · The Candela website

[Русский](#русский) · [English](#english)

![Главная страница на компьютере](screenshots/home-desktop-ru.jpg)

Ещё снимки · More screenshots: [тарифы](screenshots/pricing-desktop-ru.jpg) ·
[pricing on a phone](screenshots/pricing-phone-en.jpg) · [регистрация на телефоне, тёмная тема](screenshots/signup-phone-dark-ru.jpg) ·
[account dashboard](screenshots/dashboard-desktop-en.jpg)

С настоящим сервером аккаунтов · Served by the real accounts server (`tests/e2e/test_accounts_e2e.py --screenshots`):

| | |
|---|---|
| ![Главная, 1440 px](../docs/images/site-home-desktop-ru.png) | ![Тарифы за год, 1440 px](../docs/images/site-pricing-yearly-desktop-ru.png) |
| ![Регистрация с выбранным Pro за год, 1440 px](../docs/images/site-signup-desktop-ru.png) | ![Личный кабинет: Free и очередь на Pro, 1440 px](../docs/images/site-dashboard-desktop-ru.png) |

Телефон, 390 px · Phone, 390 px: [тарифы](../docs/images/site-pricing-monthly-phone-ru.png) ·
[кабинет](../docs/images/site-dashboard-phone-ru.png)

---

## Русский

Сайт программы из нескольких страниц: главная (что умеет Candela — на настоящих рендерах и скриншотах), тарифы с
переключателем «помесячно / за год», скачивание, аккаунт (регистрация, вход, восстановление пароля, личный кабинет) и
правовые страницы (конфиденциальность, условия, выходные данные). Русский и английский переключаются на каждой
странице; светлая и тёмная тема следуют настройке системы. Адрес на GitHub Pages: <https://nikitasa228.github.io/gdtf/>.

### Что где

| Файл | Что это |
|---|---|
| `src/pages/*.html` | Страницы. Каждая начинается с заголовка `<!--page {…}-->` (куда писать, заголовок и описание на двух языках, пункт меню) и содержит только `<main>` и то, что вокруг него. |
| `src/partials/header.html`, `footer.html` | Общие меню и подвал. |
| `src/assets/site.css` | Единственная таблица стилей. |
| `src/assets/boot.js`, `site.js` | `boot.js` выбирает язык до отрисовки страницы; `site.js` (ES-модуль) — всё остальное: меню, переключатели, тарифы, формы аккаунта. |
| `plans.json` | **Тарифы — единственный источник:** цены, скидка за год, функции, ограничения, таблица сравнения. |
| `legal.json` | Данные владельца сайта для правовых страниц (пустые — на странице подсвечены). |
| `build.py` | Сборка: страницы + данные → `dist/`. |
| `check.py` | Проверка собранного сайта. |
| `release.json`, `images.json` | Данные установщика; откуда берутся картинки. |
| `tests/test_site.py` | Тесты сборки, проверки, правил исходников и mock-API (около минуты). |
| `tests/test_browser.py` | Тесты в браузере (Playwright): весь путь аккаунта, ошибки, языки, ширина телефона. Без Playwright пропускаются. |
| `tests/mock_api.py` | Сервер-заглушка аккаунтов в памяти — по тому же контракту, что настоящий. |
| `tests/screenshots.py` | Снимки всех страниц (1440 и 390 px, RU/EN, светлая/тёмная тема). |
| `tests/e2e/test_accounts_e2e.py` | Сквозной тест: сайт и **настоящий** сервер аккаунтов (`src/Candela.Accounts`) в Chromium — от тарифов до удаления аккаунта, письма из outbox, CSP и ошибки консоли на каждой странице. Нужен .NET 8 SDK. |
| `screenshots/` | Несколько снимков для этого файла. |

### Собрать и посмотреть

Нужен Python 3.9+ и Pillow (`pip install Pillow`) для картинок WebP.

```bash
python3 website/build.py                    # → website/dist, без аккаунтов
python3 website/check.py                    # проверка; 0 — всё в порядке
python3 website/build.py --serve            # собрать и открыть на http://127.0.0.1:8000/
python3 website/tests/test_site.py          # тесты скриптов
```

Параметры `build.py` (`--help` — все):

| Параметр | Что делает |
|---|---|
| `--api [ПУТЬ]` | Сборка **с аккаунтами**: страницы обращаются к API по этому пути на том же домене (по умолчанию `/api`). Такую сборку раздаёт сервер аккаунтов. |
| `--no-accounts` | Сборка **без аккаунтов** (по умолчанию): вместо форм — вежливое сообщение «аккаунты — на основном сайте». Ни одна форма не притворяется работающей. |
| `--site-url URL` | Адрес основного сайта (где работают аккаунты). В сборке без аккаунтов кнопки «Войти», «Регистрация» и выбора тарифа ведут туда. |
| `--base-url URL` | Публичный адрес этой сборки: canonical, Open Graph, `sitemap.xml`, `robots.txt`. |
| `--download-url`, `--repo-url`, `--lang ru\|en`, `--out`, `--installer`, `--write-release`, `--allow-stale-release`, `--serve [ПОРТ]`, `--quiet` | Как раньше. |

`check.py` проверяет каждую страницу: пары языков, правила строгой CSP (нет встроенных скриптов, кроме JSON-данных,
нет `<style>` и `style=`), ссылки и якоря между страницами, достижимость всех страниц с главной, картинки и их
размеры, версию и SHA-256 установщика, что встроенные тарифы совпадают с `plans.json`, что в сборке без аккаунтов
нет форм, бюджет 6 МБ. Незаполненные поля `legal.json` выводятся как заметки; `--require-legal` превращает их в ошибки
(используйте перед запуском аккаунтов).

### Тарифы: `plans.json`

Цены и тексты тарифов есть только в этом файле; карточки, таблица сравнения, цены в вопросах и встроенный JSON для
скрипта собираются из него. Поля: `currency` (`EUR`), `yearlyDiscountPercent` (20), `paymentsEnabled` (пока `false`
— платные тарифы ставят в очередь), `plans` — ровно `free`, `pro`, `studio` в этом порядке, у каждого `name`,
`monthly` (евро в месяц; у Free — 0), `tagline` и `features` (`{ru, en}`), `limits` (`liveUniverses` — число или
`null` = без ограничений, `finalRender`, `seats`), необязательный `highlight` (один тариф); `comparison` — группы
строк таблицы, значения которых `true`/`false`/текст/`{ru, en}` для каждого тарифа. Годовая цена = месячная × 12 ×
(1 − скидка). `build.py` проверяет файл и останавливается с понятной ошибкой. Сервер аккаунтов отдаёт тот же файл
по `GET /api/plans`; страница тарифов, если API есть, берёт цены оттуда.

### Аккаунты: контракт API

Аккаунты есть только на сайте; их обслуживает отдельный сервер на C#. Он раздаёт сборку `--api` и отвечает на
`/api/…` на том же домене. Все тела — JSON; ошибки — `{"error": "<код>"}`.

* **Cookie.** `candela_session` — HttpOnly, Secure, SameSite=Lax; `candela_csrf` — читается скриптом. Каждый запрос,
  кроме GET, несёт заголовок `X-CSRF-Token` со значением `candela_csrf`; без него — `403 {"error":"csrf"}` (скрипт
  тогда берёт новую cookie через `GET /api/csrf` и повторяет запрос один раз).
* **Эндпоинты.**

| Запрос | Тело | Ответ |
|---|---|---|
| `GET /api/csrf` | — | ставит `candela_csrf`, `204` |
| `POST /api/auth/register` | `email, password, name, lang, acceptTerms, plan?, billing?` | `202 {"status":"verification_sent"}` (и для уже известного адреса) |
| `POST /api/auth/verify` | `token` | `200 {"status":"verified"}` |
| `POST /api/auth/resend` | `email` | `202` |
| `POST /api/auth/login` | `email, password, remember` | `200 {"user":…}` |
| `POST /api/auth/logout` | — | `204` |
| `POST /api/auth/forgot` | `email` | `202` (всегда) |
| `POST /api/auth/reset` | `token, password` | `200 {"status":"password_changed"}`, все сеансы завершены |
| `GET /api/me` / `PATCH /api/me` | — / `name?, lang?` | `200 {"user":…}`; без входа `401 {"error":"unauthenticated"}` |
| `POST /api/me/password` | `current, password` | `204` |
| `POST /api/me/plan` | `plan, billing` | `200 {"user":…}`; платный тариф — запись в очередь (`waitlist`), тариф остаётся Free |
| `GET /api/me/export` | — | JSON со всеми данными аккаунта (скачивается файлом) |
| `DELETE /api/me` | `password` | `204` |
| `GET /api/plans`, `GET /api/health` | — | `plans.json`; `{"status":"ok","version":…}` |

* **`user`:** `id, email, name, lang, emailVerified, createdAt, plan {id, billing}, waitlist [{plan, billing, createdAt}]`.
* **Коды ошибок,** которые сайт показывает на двух языках: `invalid_email`, `weak_password` (меньше 10 символов,
  совпадает с почтой или из списка частых), `name_required`, `terms_required`, `invalid_credentials`,
  `email_not_verified`, `invalid_token`, `expired_token`, `rate_limited` (`429` с `Retry-After`), `csrf`,
  `unauthenticated`; сбой сети и 5xx — общее сообщение.
* **Ссылки в письмах** сервер строит так: `<сайт>/account/verify/#token=<токен>` (подтверждение почты, 48 часов) и
  `<сайт>/account/reset/#token=<токен>` (сброс пароля, 1 час); токен во фрагменте не попадает ни в журналы сервера,
  ни в Referer (страница понимает и `?token=`). Страница убирает токен из адресной строки сразу после
  чтения; страницы аккаунта не индексируются и отдают `Referrer-Policy: no-referrer` через meta.
* Страницы аккаунта: `/account/` (кабинет; без входа — форма входа), `/account/signin/` (`?next=` — куда вернуть,
  только локальный путь; `?plan=pro|studio&billing=…` — после входа записать в очередь), `/account/signup/`
  (`?plan=…&billing=…` выбирает тариф), `/account/forgot/`, `/account/reset/`, `/account/verify/`.

**Mock-сервер для разработки.** `tests/mock_api.py` реализует этот контракт в памяти и раздаёт сборку:

```bash
python3 website/build.py --api
python3 website/tests/mock_api.py --dist website/dist --port 8765    # http://127.0.0.1:8765/
```

Письма не отправляются, а копятся в `GET /__mock/outbox` (со ссылками); `POST /__mock/fail` заставляет следующий
вызов ошибиться, `POST /__mock/reset` всё забывает.

### Правовые страницы: `legal.json`

Тексты конфиденциальности, условий и выходных данных — шаблон; поля, которые знает только владелец (имя, адрес,
почта, страна, надзорный орган, хостинг, почтовый сервис, сроки хранения, даты), берутся из `legal.json`. Значение —
одна строка для обоих языков или `{"ru": …, "en": …}`. Пока поле пустое, на странице оно подсвечено. **Перед запуском
аккаунтов заполните все поля и покажите тексты юристу**; `python3 website/check.py --require-legal` проверит, что
ничего не осталось.

### Снимки и тесты в браузере

```bash
pip install playwright && python3 -m playwright install chromium
python3 website/tests/test_browser.py
python3 website/tests/screenshots.py --out /tmp/shots              # все страницы, 1440/390, RU/EN
python3 website/tests/screenshots.py --out /tmp/shots --dark --only pricing signup
```

Свой Chromium — переменная `CANDELA_CHROMIUM` или `PLAYWRIGHT_BROWSERS_PATH`.

### Новая версия и установщик

1. Поднимите версию в `Directory.Build.props` и соберите установщик (см. [docs/install.md](../docs/install.md#building-the-installer)).
2. `python3 website/build.py --installer artifacts/windows/Candela-Setup-<версия>-win-x64.exe --write-release` — данные
   попадут в `release.json` (поле `download_url` сохраняется). Если версия в `release.json` не совпадает с
   `Directory.Build.props`, сборка останавливается (`--allow-stale-release` — собрать со старым установщиком).
3. Установщик выкладывает на страницу релиза workflow [`windows-installer.yml`](../.github/workflows/windows-installer.yml)
   по тегу `v<версия>`. **SHA-256 на сайте должна быть у того самого файла, что в релизе:** после публикации скачайте
   `.exe` из релиза и запишите его данные командой из шага 2.

Кнопка «Скачать» ведёт на `releases/tag/v<версия>` (пре-релиз) или `releases/latest`; другой адрес — `--download-url`
или `"download_url"` в `release.json`.

### Публикация

**GitHub Pages** (копия без аккаунтов). Один раз: *Settings → Pages → Source: GitHub Actions*. Workflow
[`pages.yml`](../.github/workflows/pages.yml) прогоняет тесты (включая браузерные), собирает с `--no-accounts`,
проверяет и публикует при каждом push в `main`/`master`, который меняет сайт. Переменные репозитория:
`CANDELA_SITE_URL` — адрес этой копии; `CANDELA_MAIN_SITE_URL` — адрес основного сайта с аккаунтами (тогда «Войти» и
кнопки тарифов ведут туда).

**Основной сайт с аккаунтами** — сервер `candela-accounts` ([docs/accounts.md](../docs/accounts.md)): его
Docker-образ сам собирает сайт (`build.py --api --base-url https://ваш.адрес/`), раздаёт `dist/` (чистые адреса:
папка → `index.html`, `/pricing` → `pricing/index.html`; чего нет — `404.html` с кодом 404) и отвечает на `/api/…`.
Страницам он отдаёт строгую CSP: `default-src 'self'; script-src 'self' 'sha256-…'; style-src 'self'; font-src
'self'; img-src 'self' data:; connect-src 'self'; object-src 'none'; base-uri 'self'; form-action 'self';
frame-ancestors 'none'`. Сквозной тест проверяет, что ни одна страница её не нарушает:

```bash
PLAYWRIGHT_BROWSERS_PATH=/opt/pw-browsers python3 website/tests/e2e/test_accounts_e2e.py     # ~1 мин с dotnet build
python3 website/tests/e2e/test_accounts_e2e.py --screenshots docs/images                    # снимки site-*.png
```

Страница 404 ставит `<base href>` на корень сайта (путь из `--base-url`, в сборке `--api` без него — `/`), чтобы её
ссылки работали на любой глубине; `check.py` разрешает `<base>` только ей.

### Как устроены страницы

* Тексты — парами `<span lang="ru">…</span><span lang="en">…</span>` (или блоки `<div lang="…">`); атрибуты — с
  двойником `data-en-…`, заголовок окна — `data-en-text`. Язык: `?lang=` → сохранённый выбор (`localStorage`,
  `candela-lang`) → язык браузера → `--lang`.
* Подстановки `{{…}}` в исходниках заполняет `build.py`: `{{root}}` (путь к корню), `{{plans:cards|table|json|pick}}`,
  `{{price:pro:yearly:ru}}`, `{{discount}}`, `{{seats:studio}}`, `{{icon:…}}` и другие; блоки
  `<!--if:accounts-->…<!--/if:accounts-->` и `<!--if:!accounts-->` попадают только в сборку с аккаунтами / без них.
  Неизвестная подстановка — ошибка сборки.
* Никаких встроенных скриптов и стилей (сайт работает под строгой CSP), внешних шрифтов и счётчиков: системный шрифт,
  один CSS, один JS-модуль. Движение отключается при `prefers-reduced-motion`.
* Перед коммитом: `python3 website/build.py && python3 website/check.py && python3 website/tests/test_site.py`.

---

## English

A multi-page site for the program: the home page (what Candela does, with real renders and screenshots), pricing with
a monthly/yearly switch, download, the account (sign up, sign in, password recovery, dashboard) and the legal pages
(privacy, terms, imprint). Every page switches between Russian and English; light and dark follow the system setting.
On GitHub Pages: <https://nikitasa228.github.io/gdtf/>.

### What is where

| File | What it is |
|---|---|
| `src/pages/*.html` | The pages. Each starts with a `<!--page {…}-->` header (output path, title and description in both languages, menu item) and holds only `<main>` and what surrounds it. |
| `src/partials/header.html`, `footer.html` | The shared menu and footer. |
| `src/assets/site.css` | The only stylesheet. |
| `src/assets/boot.js`, `site.js` | `boot.js` picks the language before the page is drawn; `site.js` (an ES module) does the rest: menu, switches, pricing, account forms. |
| `plans.json` | **The single source of the plans:** prices, yearly discount, features, limits, comparison table. |
| `legal.json` | The site owner's details for the legal pages (empty ones are highlighted on the page). |
| `build.py` | The build: pages + data → `dist/`. |
| `check.py` | Checks the built site. |
| `release.json`, `images.json` | The installer's data; where pictures come from. |
| `tests/test_site.py` | Tests of the build, the check, the source rules and the mock API (about a minute). |
| `tests/test_browser.py` | Browser tests (Playwright): the whole account journey, errors, languages, phone width. Skipped without Playwright. |
| `tests/mock_api.py` | An in-memory stand-in for the accounts server, with the same contract as the real one. |
| `tests/screenshots.py` | Screenshots of every page (1440 and 390 px, RU/EN, light/dark). |
| `tests/e2e/test_accounts_e2e.py` | End to end: the site with the **real** accounts server (`src/Candela.Accounts`) in Chromium, from pricing to account deletion, emails read from the outbox, CSP and console errors checked on every page. Needs the .NET 8 SDK. |
| `screenshots/` | A few screenshots for this file. |

### Build and preview

Needs Python 3.9+ and Pillow (`pip install Pillow`) for WebP pictures.

```bash
python3 website/build.py                    # → website/dist, without accounts
python3 website/check.py                    # checks; 0 means all is well
python3 website/build.py --serve            # build and serve on http://127.0.0.1:8000/
python3 website/tests/test_site.py          # tests of the scripts
```

`build.py` options (`--help` lists them all):

| Option | What it does |
|---|---|
| `--api [PATH]` | Build **with accounts**: the pages call the API at this same-origin path (default `/api`). The accounts server serves this build. |
| `--no-accounts` | Build **without accounts** (the default): a polite "accounts live on the main site" notice instead of forms. No form pretends to work. |
| `--site-url URL` | The main site, where accounts work. A build without accounts sends Sign in, Sign up and the plan buttons there. |
| `--base-url URL` | The public address of this build: canonical, Open Graph, `sitemap.xml`, `robots.txt`. |
| `--download-url`, `--repo-url`, `--lang ru\|en`, `--out`, `--installer`, `--write-release`, `--allow-stale-release`, `--serve [PORT]`, `--quiet` | As before. |

`check.py` checks every page: language pairs, strict-CSP rules (no inline scripts other than JSON data, no `<style>`
or `style=`), links and anchors across pages, every page reachable from the home page, pictures and their sizes, the
installer's version and SHA-256, the embedded plans equal to `plans.json`, no forms in a build without accounts, the
6 MB budget. Empty `legal.json` fields are listed as notes; `--require-legal` makes them errors (use it before
accounts go live).

### Plans: `plans.json`

Prices and plan texts live in this file only; the cards, the comparison table, the prices in the FAQ and the JSON
embedded for the script are made from it. Fields: `currency` (`EUR`), `yearlyDiscountPercent` (20),
`paymentsEnabled` (`false` for now: paid plans put you on the waiting list), `plans` with exactly `free`, `pro`,
`studio` in that order, each with `name`, `monthly` (euros a month; 0 for Free), `tagline` and `features` (`{ru,
en}`), `limits` (`liveUniverses` a number or `null` for no limit, `finalRender`, `seats`), an optional `highlight` (one
plan); `comparison` is groups of table rows whose values are `true`/`false`/text/`{ru, en}` per plan. Yearly price =
monthly × 12 × (1 − discount). `build.py` validates the file and stops with a clear error. The accounts server serves
the same file at `GET /api/plans`; with an API the pricing page takes its prices from there.

### Accounts: the API contract

Accounts exist on the website only, run by a separate C# server. It serves the `--api` build and answers `/api/…` on
the same origin. Bodies are JSON; errors are `{"error": "<code>"}`.

* **Cookies.** `candela_session`: HttpOnly, Secure, SameSite=Lax; `candela_csrf`: readable by the script. Every
  non-GET request carries an `X-CSRF-Token` header with the `candela_csrf` value; without it, `403 {"error":"csrf"}`
  (the script then fetches a fresh cookie with `GET /api/csrf` and retries once).
* **Endpoints.**

| Request | Body | Response |
|---|---|---|
| `GET /api/csrf` | — | sets `candela_csrf`, `204` |
| `POST /api/auth/register` | `email, password, name, lang, acceptTerms, plan?, billing?` | `202 {"status":"verification_sent"}` (also for a known address) |
| `POST /api/auth/verify` | `token` | `200 {"status":"verified"}` |
| `POST /api/auth/resend` | `email` | `202` |
| `POST /api/auth/login` | `email, password, remember` | `200 {"user":…}` |
| `POST /api/auth/logout` | — | `204` |
| `POST /api/auth/forgot` | `email` | `202` (always) |
| `POST /api/auth/reset` | `token, password` | `200 {"status":"password_changed"}`, every session ended |
| `GET /api/me` / `PATCH /api/me` | — / `name?, lang?` | `200 {"user":…}`; signed out `401 {"error":"unauthenticated"}` |
| `POST /api/me/password` | `current, password` | `204` |
| `POST /api/me/plan` | `plan, billing` | `200 {"user":…}`; a paid plan adds a `waitlist` entry, the plan stays Free |
| `GET /api/me/export` | — | JSON with all the account's data (downloaded as a file) |
| `DELETE /api/me` | `password` | `204` |
| `GET /api/plans`, `GET /api/health` | — | `plans.json`; `{"status":"ok","version":…}` |

* **`user`:** `id, email, name, lang, emailVerified, createdAt, plan {id, billing}, waitlist [{plan, billing, createdAt}]`.
* **Error codes** the site explains in both languages: `invalid_email`, `weak_password` (under 10 characters, equal
  to the email or a common one), `name_required`, `terms_required`, `invalid_credentials`, `email_not_verified`,
  `invalid_token`, `expired_token`, `rate_limited` (`429` with `Retry-After`), `csrf`, `unauthenticated`; network
  failures and 5xx get a general message.
* **Email links** the server builds: `<site>/account/verify/#token=<token>` (email confirmation, 48 hours) and
  `<site>/account/reset/#token=<token>` (password reset, 1 hour); a token in the fragment reaches neither server logs
  nor the Referer header (the page also accepts `?token=`). The page removes the token from the address bar as
  soon as it reads it; account pages are not indexed and set `no-referrer` through a meta tag.
* Account pages: `/account/` (dashboard; signed out it shows sign-in), `/account/signin/` (`?next=` where to return,
  local paths only; `?plan=pro|studio&billing=…` joins the waiting list after sign-in), `/account/signup/`
  (`?plan=…&billing=…` preselects the plan), `/account/forgot/`, `/account/reset/`, `/account/verify/`.

**Mock server for development.** `tests/mock_api.py` implements this contract in memory and serves the build:

```bash
python3 website/build.py --api
python3 website/tests/mock_api.py --dist website/dist --port 8765    # http://127.0.0.1:8765/
```

No email is sent; messages pile up at `GET /__mock/outbox` (with their links); `POST /__mock/fail` makes the next call
fail, `POST /__mock/reset` forgets everything.

### Legal pages: `legal.json`

The privacy, terms and imprint texts are a template; the fields only the owner knows (name, address, email, country,
authority, hosting, email provider, retention periods, dates) come from `legal.json`. A value is one string for both
languages or `{"ru": …, "en": …}`. While a field is empty, it is highlighted on the page. **Fill in every field and
have a lawyer review the texts before accounts go live**; `python3 website/check.py --require-legal` confirms nothing
is left.

### Screenshots and browser tests

```bash
pip install playwright && python3 -m playwright install chromium
python3 website/tests/test_browser.py
python3 website/tests/screenshots.py --out /tmp/shots              # every page, 1440/390, RU/EN
python3 website/tests/screenshots.py --out /tmp/shots --dark --only pricing signup
```

Use your own Chromium with `CANDELA_CHROMIUM` or `PLAYWRIGHT_BROWSERS_PATH`.

### A new version and the installer

1. Raise the version in `Directory.Build.props` and build the installer (see [docs/install.md](../docs/install.md#building-the-installer)).
2. `python3 website/build.py --installer artifacts/windows/Candela-Setup-<version>-win-x64.exe --write-release` records
   its data in `release.json` (a `download_url` field is kept). When the version in `release.json` differs from
   `Directory.Build.props` the build stops (`--allow-stale-release` builds with the older installer).
3. The [`windows-installer.yml`](../.github/workflows/windows-installer.yml) workflow attaches the installer to the
   release for a `v<version>` tag. **The SHA-256 on the site must be the one of the very file on the release page:**
   once it is out, download the `.exe` from the release and record it with the command of step 2.

The Download button goes to `releases/tag/v<version>` (a pre-release) or `releases/latest`; use `--download-url` or a
`"download_url"` field in `release.json` for another address.

### Publishing

**GitHub Pages** (a copy without accounts). Once: *Settings → Pages → Source: GitHub Actions*. The
[`pages.yml`](../.github/workflows/pages.yml) workflow runs the tests (browser tests included), builds with
`--no-accounts`, checks and publishes on every push to `main`/`master` that changes the site. Repository variables:
`CANDELA_SITE_URL`, this copy's address; `CANDELA_MAIN_SITE_URL`, the main site with accounts (Sign in and the plan
buttons then lead there).

**The main site with accounts** is the `candela-accounts` server ([docs/accounts.md](../docs/accounts.md)). Its
Docker image builds the site itself (`build.py --api --base-url https://your.address/`), serves `dist/` (clean URLs:
a folder → its `index.html`, `/pricing` → `pricing/index.html`; anything missing → `404.html` with status 404) and
answers `/api/…`. Pages get a strict CSP: `default-src 'self'; script-src 'self' 'sha256-…'; style-src 'self';
font-src 'self'; img-src 'self' data:; connect-src 'self'; object-src 'none'; base-uri 'self'; form-action 'self';
frame-ancestors 'none'`. The end-to-end test confirms no page breaks it:

```bash
PLAYWRIGHT_BROWSERS_PATH=/opt/pw-browsers python3 website/tests/e2e/test_accounts_e2e.py     # ~1 min with dotnet build
python3 website/tests/e2e/test_accounts_e2e.py --screenshots docs/images                    # site-*.png screenshots
```

The 404 page sets a `<base href>` of the site root (the path of `--base-url`; `/` in an `--api` build without it) so
its links work at any depth; `check.py` allows `<base>` on that page only.

### How the pages work

* Texts are pairs, `<span lang="ru">…</span><span lang="en">…</span>` (or `<div lang="…">` blocks); attributes have a
  `data-en-…` twin, the window title `data-en-text`. Language: `?lang=` → the remembered choice (`localStorage`,
  `candela-lang`) → the browser's language → `--lang`.
* `build.py` fills the `{{…}}` placeholders of the sources: `{{root}}` (path to the site root),
  `{{plans:cards|table|json|pick}}`, `{{price:pro:yearly:ru}}`, `{{discount}}`, `{{seats:studio}}`, `{{icon:…}}` and
  more; `<!--if:accounts-->…<!--/if:accounts-->` and `<!--if:!accounts-->` blocks go only into a build with / without
  accounts. An unknown placeholder fails the build.
* No inline scripts or styles (the site runs under a strict CSP), no external fonts or trackers: the system font, one
  CSS file, one JS module. Motion is switched off under `prefers-reduced-motion`.
* Before committing: `python3 website/build.py && python3 website/check.py && python3 website/tests/test_site.py`.

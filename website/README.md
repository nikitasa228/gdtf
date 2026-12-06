# Сайт Candela · The Candela website

[Русский](#русский) · [English](#english)

![Главная страница, 1440 px](screenshots/home-desktop-ru.jpg)

| | |
|---|---|
| ![Мега-меню «Возможности»](screenshots/mega-menu.jpg) | ![Хаб «Возможности»](screenshots/features-desktop-ru.jpg) |
| ![Страница документации с полосой раздела и хлебными крошками](screenshots/docs-cli-desktop-ru.jpg) | ![Телефон: меню на весь экран](screenshots/phone-menu.jpg) |

Телефон, тёмная тема, английский · Phone, dark, English: [features/light](screenshots/features-light-phone-en-dark.jpg)

---

## Русский

Сайт программы Candela — **чистая статика**: HTML, CSS, JavaScript и картинки WebP. Сервер не нужен, нет аккаунтов,
форм и запросов к API. Все ссылки относительные и указывают на файл (`../pricing/index.html`), поэтому сайт работает
в корне домена, в любой подпапке (`example.com/candela/`), на GitHub Pages, на обычном хостинге и просто открытым с
диска (`file://`). Русский и английский — на каждой странице; светлая и тёмная тема следуют системе; ширина от 390
до 1920 px без горизонтальной прокрутки; всё доступно с клавиатуры, текст виден и без JavaScript.

Отдельная сборка **с аккаунтами** (`--api`) по-прежнему есть — её раздаёт сервер `candela-accounts`
(`src/Candela.Accounts`, [docs/accounts.md](../docs/accounts.md)). Программа аккаунтами не пользуется.

### Карта сайта

Все 31 страница написаны полностью, черновиков нет. Новую страницу можно начать черновиком (`"draft": true`) —
бриф для авторов в [CONTENT.md](CONTENT.md).

| Адрес | Исходник | Что на странице | Состояние |
|---|---|---|---|
| `index.html` | `home.html` | Главная: свет, лучи, рендер, библиотека, MVR, пульты, кабели, дым, редактор, «дальше» | **готова** |
| `features/` | `features.html` | Хаб возможностей: восемь областей, утверждение, редактор | **готова** |
| `features/light/` | `features-light.html` | Фотометрия: канделы, люксы, цвет | **готова** |
| `features/beams/` | `features-beams.html` | Объёмные лучи: гобо, призмы, ирис, шторки, фрост, зум | **готова** |
| `features/rendering/` | `features-rendering.html` | Реалтайм и трассировка путей, PNG/EXR, таймкод | **готова** |
| `features/library/` | `features-library.html` | Библиотека GDTF **в программе** (без каталога на сайте) | **готова** |
| `features/mvr/` | `features-mvr.html` | MVR, проект, ассеты | **готова** |
| `features/control/` | `features-control.html` | Пульты: Art-Net, sACN, OSC, PSN, EntTec | **готова** |
| `features/cabling/` | `features-cabling.html` | DMX и силовые кабели | **готова** |
| `features/atmosphere/` | `features-atmosphere.html` | Дым, хейз, огонь | **готова** |
| `gallery/` | `gallery.html` | Рендеры и снимки редактора с просмотрщиком | **готова** |
| `use-cases/` | `use-cases.html` | Театр, концерты, ТВ, мероприятия, обучение | **готова** |
| `specs/` | `specs.html` | Требования, форматы, протоколы, порты | **готова** |
| `pricing/` | `pricing.html` | Тарифы из `plans.json`: Free — скачать, Pro/Studio — «скоро» | **готова** |
| `download/` | `download.html` | Установщик: версия, размер, SHA-256 | **готова** |
| `docs/` | `docs.html` | Хаб документации | **готова** |
| `docs/install/` … `docs/protocols/` | `docs-*.html` | Установка, первая сцена, редактор, клавиши, командная строка, пульты и протоколы | **готова** |
| `releases/` | `releases.html` | Что нового в предварительных версиях | **готова** |
| `roadmap/` | `roadmap.html` | Что запланировано | **готова** |
| `faq/` | `faq.html` | Вопросы и ответы | **готова** |
| `about/`, `contact/` | `about.html`, `contact.html` | О проекте; почта (из `legal.json`) | **готова** |
| `privacy/`, `terms/` | `privacy.html`, `terms.html` | Правовые тексты статического сайта | **готова** |
| `imprint/` | `imprint.html` | Выходные данные | **готова** |
| `404.html` | `404.html` | Страница «не найдено» | **готова** |

Только в сборке `--api`: `account/…` (`account.html`), `pricing-accounts.html`, `privacy-accounts.html`,
`terms-accounts.html` (в заголовке у них `"modes": ["api"]`). **Каталога приборов на сайте нет и не будет** — так
решил владелец; о библиотеке рассказывает страница `features/library/`.

### Что где

| Файл | Что это |
|---|---|
| `src/pages/*.html` | Страницы. Каждая начинается с заголовка `<!--page {…}-->` и содержит `<main>`. |
| `nav.json` | Навигация: верхнее меню и его панели, полосы разделов, порядок «назад / дальше», подвал. |
| `src/partials/header.html`, `footer.html` | Рамка каждой страницы: меню, полоса раздела, подвал. |
| `src/assets/site.css` | Единственная таблица стилей; раздел «Components» — компоненты ниже. |
| `src/assets/boot.js` | Выбирает язык до отрисовки страницы и ставит класс `js` (по нему стили отличают страницу без скриптов). |
| `src/assets/site.js` | Обычный отложенный скрипт (не модуль — модули не грузятся с `file://`): меню, панели, полоса раздела, появление при прокрутке, сравнение, копирование, вкладки, просмотрщик, переключатель тарифов. |
| `src/assets/account.js` | Формы аккаунта — только в сборке `--api`. |
| `plans.json`, `legal.json`, `release.json`, `images.json` | Тарифы; данные владельца; установщик; откуда берутся картинки. |
| `build.py`, `check.py` | Сборка в `dist/` и проверка результата. |
| `CONTENT.md` | Бриф для авторов страниц. |
| `tests/` | `test_site.py` (сборка, проверка, правила исходников, mock-API), `test_content.py` (русский и английский называют одни и те же числа; порты, размер библиотеки и настройки рендера совпадают с docs и кодом; нет утверждений без источника), `test_browser.py` (Playwright: статика из подпапки и с диска, клавиатура, аккаунты), `screenshots.py`, `mock_api.py`, `e2e/` (настоящий сервер аккаунтов). |
| `screenshots/` | Снимки для этого файла. |

### Собрать и посмотреть

Нужен Python 3.9+ и Pillow (`pip install Pillow`) для WebP.

```bash
python3 website/build.py                        # статический сайт → website/dist
python3 website/check.py                        # проверка (черновики не пропускает)
python3 website/build.py --serve                # собрать и открыть http://127.0.0.1:8000/
python3 website/build.py --zip                  # … и artifacts/candela-website.zip для загрузки
python3 website/tests/test_site.py              # тесты (около минуты)
```

Можно и без сервера: откройте `website/dist/index.html` в браузере.

| Параметр `build.py` | Что делает |
|---|---|
| `--static` | Статический сайт (по умолчанию). `--no-accounts` — то же самое (для старых скриптов). |
| `--api [ПУТЬ]` | Сборка с аккаунтами для сервера `candela-accounts` (API на том же домене, по умолчанию `/api`). |
| `--zip [ФАЙЛ]` | Ещё и упаковать сайт в zip (по умолчанию `artifacts/candela-website.zip`; без `build-info.json`). |
| `--base-url URL` | Публичный адрес: canonical, Open Graph, `sitemap.xml`, `robots.txt`, `<base>` страницы 404. Необязателен. |
| `--site-url URL` | Только с `--api`; статическая сборка его игнорирует с предупреждением. |
| `--out`, `--lang ru\|en`, `--download-url`, `--repo-url`, `--installer`, `--write-release`, `--allow-stale-release`, `--serve [ПОРТ]`, `--quiet` | См. `--help`. |

### Как добавить страницу

1. Создайте `src/pages/<имя>.html` с заголовком:

   ```html
   <!--page
   {
     "out": "features/example/index.html",
     "nav": "features",
     "section": "features",
     "draft": true,
     "label": {"ru": "Пример", "en": "Example"},
     "blurb": {"ru": "Одна строка для меню и карточек.", "en": "One line for menus and cards."},
     "title": {"ru": "Пример — Candela", "en": "Example — Candela"},
     "description": {"ru": "Описание для поисковиков.", "en": "Description for search engines."}
   }
   -->
   <main id="main">
   <section class="page-head" aria-labelledby="page-title">
     <div class="wrap">
       {{crumbs}}
       <h1 class="display" id="page-title"><span lang="ru">Заголовок.</span><span lang="en">Heading.</span></h1>
     </div>
   </section>
   …
   <div class="wrap">{{prevnext}}</div>
   </main>
   ```

   Поля: `out` — путь в `dist` (всегда `…/index.html`); `nav` — пункт меню, который подсвечивается; `section` —
   полоса раздела из `nav.json` (`features`, `docs`); `label` — короткое имя в меню, крошках, полосе и подвале;
   `blurb` — строка в панелях меню; `title`, `description`; `draft` — каркас (страница получает `noindex`, а
   `check.py` без `--allow-drafts` её не пропустит); `modes` — `["static"]`, `["api"]` или оба (по умолчанию
   только статика); `scripts`/`styles` — дополнительные файлы из `src/assets`; `nav_class` — классы меню
   (`" dark"`).
2. Внесите страницу в `nav.json`: в панель меню (`menu[].panel`), в раздел (`sections.<раздел>.pages` — этот
   порядок задаёт «назад / дальше») и/или в группу подвала (`footer[].items`). Страница, на которую ничего не
   ссылается, — ошибка `check.py` (она недостижима с главной).
3. Ссылки на другие страницы — только `{{link:features/light}}` (путь без `index.html`; сборка проверит, что страница
   есть, и в статике напишет `../light/index.html`). Картинки — `{{root}}img/<имя>.webp`: файл берётся из
   `docs/images/<имя>.png` (или как скажет `images.json`), ширина и высота ставятся сами. Абсолютных адресов `/…`
   и ссылок на папку (`pricing/`) в статике быть не должно.
4. Каждый текст — парой `<span lang="ru">…</span><span lang="en">…</span>` (или блоками `<div lang="…">`);
   атрибуты — с двойником `data-en-…` (`alt` + `data-en-alt`, `aria-label` + `data-en-aria-label`).
5. Когда страница написана, уберите `"draft": true`.
6. `python3 website/build.py && python3 website/check.py && python3 website/tests/test_site.py`.

Подстановки: `{{root}}`, `{{link:…}}`, `{{crumbs}}`, `{{prevnext}}`, `{{related:a,b,c}}` (полоса «Смотрите также»
из карточек этих страниц — их `label` и `blurb`), `{{contact}}` (почта из `legal.json` или
подсвеченная заглушка), `{{plans:cards|table|json}}`, `{{price:pro:yearly:ru}}`, `{{discount}}`, `{{seats:studio}}`,
`{{icon:info|alert|check|mail|person}}`, `{{mark:<id>}}` (знак Candela), `{{repo_url}}`, `{{year}}`. Элементы с
`data-fill="version|installer|size-ru|size-en|bytes-ru|bytes-en|fixtures-ru|fixtures-en"` сборка заполняет данными
установщика и числом приборов из `_specs/fixtures_index.json`. Блоки `<!--if:static-->…<!--/if:static-->`,
`<!--if:accounts-->`, `<!--if:site_url-->` (и `<!--if:!…-->`) попадают только в свою сборку. Неизвестная подстановка
— ошибка сборки.

### Компоненты

Стили — в разделе «Components» `site.css`, поведение — в `site.js`. Без JavaScript всё содержимое видно.

**Каркас страницы.**

* `section.section` с тоном `tone-light | tone-gray | tone-white | tone-dark | tone-ink` (`tight` — меньше отступы);
  внутри `div.wrap` (текстовая колонка), `div.wrap-wide` (широкая), `center` — по центру.
* `section.page-head` — шапка внутренней страницы: `{{crumbs}}`, `p.eyebrow.accent`, `h1.display`, `p.lede`.
  `section.hero` — большой первый экран (главная, хабы).
* `h2.headline` — заголовок раздела; `p.eyebrow` — надзаголовок; `p.lede` — вводный абзац; `p.caption` — подпись.
* `.reveal` — плавное появление при прокрутке (отключено при `prefers-reduced-motion` и без JS).

**Навигация** (сама из `nav.json`, руками не пишется): мега-меню с панелями (наведение, клик, клавиатура; Esc
закрывает), меню на весь экран на телефоне, липкая полоса раздела `.sn` с текущей страницей, крошки
`{{crumbs}}`, «назад / дальше» `{{prevnext}}`, подвал с картой сайта.

**Карточки и сетки.**

```html
<div class="bento">                                   <!-- плитки: w2, w3, w4 — ширина в шестых; dark; img-bottom -->
  <article class="tile w2 reveal"><span class="k">Подпись</span><h3>…</h3><p>…</p></article>
</div>
<ul class="area-grid">                                <!-- карточки областей с картинкой (хаб) -->
  <li class="area"><a href="{{link:features/light}}"><img src="{{root}}img/editor-overlay-lux.webp" alt="…" data-en-alt="…">
    <span class="area-k">Свет</span><span class="area-t">…</span><span class="more">Подробнее</span></a></li>
</ul>
<ul class="cards">                                    <!-- простые карточки-ссылки -->
  <li class="card"><a href="{{link:faq}}"><span class="card-k">Вопросы</span><span class="card-t">…</span></a></li>
</ul>
<ul class="feature-list"><li>{{icon:check}}<h3>…</h3><p>…</p></li></ul>
```

**Текстовые блоки.**

* `h2.statement-text` в `section.statement` — одно большое утверждение; `<em>` — главные слова.
* `figure.band` — картинка во всю ширину с `figcaption`.
* `.callout` (+ `.warn` — осторожно, `.planned` — ещё не сделано, `.ok`) — врезка; `span.badge.planned` — метка «в
  планах».
* `ol.steps` — нумерованные шаги; `.toc` — оглавление; `div.doc` — колонка документации (`h2`, `h3`, списки).
* `table.spec-table` (в `div.table-scroll`, если широкая) — таблица фактов; `<kbd>Ctrl</kbd>+<kbd>S</kbd>` — клавиши;
  `code` — код в строке.
* `ol.timeline` (`li.planned`, `span.when`) — версии и планы.

**Интерактивные.**

```html
<div class="accordion"><details><summary>Вопрос</summary><div class="answer"><p>Ответ</p></div></details></div>

<div class="tabs" data-tabs>                          <!-- без JS: все панели подряд, каждая под своим .tab-title -->
  <div class="tab-list" role="tablist" aria-label="…" data-en-aria-label="…">
    <button type="button" role="tab" id="t-a" aria-controls="p-a" aria-selected="true">А</button>
    <button type="button" role="tab" id="t-b" aria-controls="p-b" aria-selected="false">Б</button>
  </div>
  <div class="tab-panel" role="tabpanel" id="p-a" aria-labelledby="t-a"><h3 class="tab-title">А</h3>…</div>
  <div class="tab-panel" role="tabpanel" id="p-b" aria-labelledby="t-b"><h3 class="tab-title">Б</h3>…</div>
</div>

<div class="codeblock"><pre><code id="cli-render">candela render stages/scene.mvr --out frame.png</code></pre>
  <button class="copy" type="button" data-copy="#cli-render"><span lang="ru">Копировать</span><span lang="en">Copy</span></button>
  <span class="copy-state" role="status" aria-live="polite" data-copy-state></span></div>

<ul class="gallery">                                  <!-- просмотрщик: data-lightbox="группа"; без JS ссылка открывает файл -->
  <li class="wide"><figure><a href="{{root}}img/render-final-stage.webp" data-lightbox="renders">
    <img src="{{root}}img/render-final-stage.webp" alt="…" data-en-alt="…" loading="lazy"></a>
    <figcaption>…</figcaption></figure></li>
</ul>
```

Сравнение «реалтайм / трассировка» — `div.compare[data-compare]` с двумя картинками и кнопками
`data-compare-show` (пример — главная, раздел `#render`). Тарифы — `{{plans:cards}}` и `{{plans:table}}`.

### Что проверяет `check.py`

Каждую страницу: пары языков и хотя бы один английский текст, правила строгой CSP (нет встроенных скриптов, кроме
JSON-данных, нет `<style>` и `style=`), ссылки и якоря между страницами, достижимость всех страниц с главной,
картинки и их размеры, версию и SHA-256 установщика, тарифы против `plans.json`. В **статической** сборке ещё:
ссылки только относительные и указывают на файл, нет папки `account/`, форм, модульных скриптов, `fetch`/
`XMLHttpRequest` в `assets/*.js` и следов аккаунтов/API. Черновики — ошибка, пока не задан `--allow-drafts`.
Бюджет — 25 МБ (`--max-mb`). Незаполненный `legal.json` — заметки; `--require-legal` делает их ошибками.

### Снимки и тесты в браузере

```bash
pip install playwright && python3 -m playwright install chromium
python3 website/tests/test_browser.py                                        # статика из подпапки и с диска, аккаунты
python3 website/tests/screenshots.py --out /tmp/shots                        # все страницы, 1440/390, RU/EN
python3 website/tests/screenshots.py --out /tmp/shots --only index docs-cli --dark --viewport-only
python3 website/tests/screenshots.py --out /tmp/shots --file                 # открыть с диска (file://)
python3 website/tests/screenshots.py --out /tmp/shots --api                  # сборка с аккаунтами (mock-API)
```

Свой Chromium — `CANDELA_CHROMIUM` или `PLAYWRIGHT_BROWSERS_PATH`.

### Загрузить на хостинг

1. `python3 website/build.py --zip --base-url https://ваш.адрес/папка/` (адрес необязателен — без него нет
   canonical, `sitemap.xml` и `robots.txt`, а страница 404 оформлена только для адресов в корневой папке сайта:
   на ненайденном адресе глубже, например `…/features/опечатка/`, она откроется без стилей).
2. `python3 website/check.py` — без `--allow-drafts`: черновики не публикуются.
3. Распакуйте `artifacts/candela-website.zip` у себя и загрузите **содержимое** архива (`index.html`, `assets/`,
   `img/`, папки страниц) в публичную папку хостинга — обычно `public_html`, `www` или `htdocs` — через FTP или
   файловый менеджер панели; на Netlify можно просто перетащить папку в Netlify Drop. Можно и в подпапку
   (`public_html/candela/`). Сервер, база данных, PHP и регистрация не нужны. Чтобы на неизвестный адрес
   показывалась своя страница, укажите хостингу `404.html` (в Apache — `ErrorDocument 404 /404.html`).
4. Откройте адрес в браузере и переключите RU/EN. Готовый сайт работает и с диска: двойной щелчок по `index.html`.

**GitHub Pages.** Один раз: *Settings → Pages → Source: GitHub Actions*; переменная репозитория `CANDELA_SITE_URL` —
адрес сайта. Workflow [`pages.yml`](../.github/workflows/pages.yml) при каждом push в `main`/`master`, меняющем сайт,
прогоняет тесты, собирает `--static --base-url … --zip`, проверяет (черновики не пропустит), публикует и прикладывает
zip как артефакт сборки.

**Сайт с аккаунтами** — сервер `candela-accounts` ([docs/accounts.md](../docs/accounts.md)): его Docker-образ сам
собирает `build.py --api --base-url https://ваш.адрес/`, раздаёт `dist/` (папка → `index.html`; чего нет —
`404.html`) со строгой CSP и отвечает на `/api/…`. Сквозной тест:

```bash
PLAYWRIGHT_BROWSERS_PATH=/opt/pw-browsers python3 website/tests/e2e/test_accounts_e2e.py     # ~1 мин с dotnet build
python3 website/tests/e2e/test_accounts_e2e.py --screenshots docs/images                    # снимки site-*.png
```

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


---

## English

The Candela website is **purely static**: HTML, CSS, JavaScript and WebP pictures. It needs no server and has no
accounts, forms or API calls. Every link is relative and names its file (`../pricing/index.html`), so the site works
at the root of a domain, in any sub-folder (`example.com/candela/`), on GitHub Pages, on ordinary shared hosting and
opened straight from disk (`file://`). Every page is in Russian and English; light and dark follow the system; 390 to
1920 px wide with no horizontal scroll; everything works from the keyboard, and the text shows without JavaScript.

A separate build **with accounts** (`--api`) is still there. The `candela-accounts` server
(`src/Candela.Accounts`, [docs/accounts.md](../docs/accounts.md)) serves it. The desktop program does not use
accounts.

### Site map

All 31 pages are fully written; there are no drafts. A new page can start as a draft (`"draft": true`); the
writers' brief is [CONTENT.md](CONTENT.md).

| Address | Source | What the page holds | State |
|---|---|---|---|
| `index.html` | `home.html` | Home: light, beams, rendering, library, MVR, consoles, cabling, smoke, the editor, "explore" | **done** |
| `features/` | `features.html` | The features hub: eight areas, a statement, the editor | **done** |
| `features/light/` | `features-light.html` | Photometry: candela, lux, colour | **done** |
| `features/beams/` | `features-beams.html` | Volumetric beams: gobos, prisms, iris, shutters, frost, zoom | **done** |
| `features/rendering/` | `features-rendering.html` | Real time and path tracing, PNG/EXR, timecode | **done** |
| `features/library/` | `features-library.html` | The GDTF library **in the program** (no catalogue on the site) | **done** |
| `features/mvr/` | `features-mvr.html` | MVR, the project, assets | **done** |
| `features/control/` | `features-control.html` | Consoles: Art-Net, sACN, OSC, PSN, EntTec | **done** |
| `features/cabling/` | `features-cabling.html` | DMX and power cabling | **done** |
| `features/atmosphere/` | `features-atmosphere.html` | Smoke, haze, fire | **done** |
| `gallery/` | `gallery.html` | Renders and editor screenshots with a viewer | **done** |
| `use-cases/` | `use-cases.html` | Theatre, concerts, TV, events, education | **done** |
| `specs/` | `specs.html` | Requirements, formats, protocols, ports | **done** |
| `pricing/` | `pricing.html` | Plans from `plans.json`: Free downloads, Pro/Studio are "coming soon" | **done** |
| `download/` | `download.html` | The installer: version, size, SHA-256 | **done** |
| `docs/` | `docs.html` | The docs hub | **done** |
| `docs/install/` … `docs/protocols/` | `docs-*.html` | Installation, first scene, the editor, shortcuts, command line, consoles and protocols | **done** |
| `releases/` | `releases.html` | What is new in the previews | **done** |
| `roadmap/` | `roadmap.html` | What is planned | **done** |
| `faq/` | `faq.html` | Questions and answers | **done** |
| `about/`, `contact/` | `about.html`, `contact.html` | About the project; the email address (from `legal.json`) | **done** |
| `privacy/`, `terms/` | `privacy.html`, `terms.html` | The static site's legal texts | **done** |
| `imprint/` | `imprint.html` | Imprint | **done** |
| `404.html` | `404.html` | The "not found" page | **done** |

Only in the `--api` build: `account/…` (`account.html`), `pricing-accounts.html`, `privacy-accounts.html`,
`terms-accounts.html` (their headers say `"modes": ["api"]`). **The site has no fixture catalogue and will not get
one.** That is the owner's decision; the `features/library/` page describes the library.

### What is where

| File | What it is |
|---|---|
| `src/pages/*.html` | The pages. Each starts with a `<!--page {…}-->` header and holds `<main>`. |
| `nav.json` | Navigation: the top menu and its panels, the section bars, the previous / next order, the footer. |
| `src/partials/header.html`, `footer.html` | The frame of every page: menu, section bar, footer. |
| `src/assets/site.css` | The only stylesheet; its "Components" part holds the components below. |
| `src/assets/boot.js` | Picks the language before the page is drawn and sets the `js` class (styles use it to tell a page without scripts). |
| `src/assets/site.js` | A classic deferred script (not a module, because modules do not load from `file://`). It runs the menu, panels, section bar, reveal on scroll, the comparison, copy buttons, tabs, the picture viewer and the pricing switch. |
| `src/assets/account.js` | The account forms, in the `--api` build only. |
| `plans.json`, `legal.json`, `release.json`, `images.json` | The plans; the owner's details; the installer; where pictures come from. |
| `build.py`, `check.py` | Builds into `dist/` and checks the result. |
| `CONTENT.md` | The brief for the page writers. |
| `tests/` | `test_site.py` (build, check, source rules, mock API), `test_content.py` (Russian and English quote the same numbers; ports, library size and render defaults match docs and code; no unsourced claims), `test_browser.py` (Playwright: the static site from a sub-folder and from disk, keyboard, accounts), `screenshots.py`, `mock_api.py`, `e2e/` (the real accounts server). |
| `screenshots/` | Screenshots for this file. |

### Build and preview

Needs Python 3.9+ and Pillow (`pip install Pillow`) for WebP.

```bash
python3 website/build.py                        # the static site → website/dist
python3 website/check.py         # checks (refuses drafts)
python3 website/build.py --serve                # build and open http://127.0.0.1:8000/
python3 website/build.py --zip                  # … plus artifacts/candela-website.zip to upload
python3 website/tests/test_site.py              # tests (about a minute)
```

You can skip the server too: open `website/dist/index.html` in a browser.

| `build.py` option | What it does |
|---|---|
| `--static` | The static site (the default). `--no-accounts` means the same (kept for old scripts). |
| `--api [PATH]` | The build with accounts for the `candela-accounts` server (same-origin API, `/api` by default). |
| `--zip [FILE]` | Also pack the site into a zip (default `artifacts/candela-website.zip`; without `build-info.json`). |
| `--base-url URL` | The public address: canonical, Open Graph, `sitemap.xml`, `robots.txt`, the 404 page's `<base>`. Optional. |
| `--site-url URL` | With `--api` only; the static build ignores it with a warning. |
| `--out`, `--lang ru\|en`, `--download-url`, `--repo-url`, `--installer`, `--write-release`, `--allow-stale-release`, `--serve [PORT]`, `--quiet` | See `--help`. |

### Adding a page

1. Create `src/pages/<name>.html` with a header (the example in the Russian part above). The fields are:

   | Field | Meaning |
   |---|---|
   | `out` | The path in `dist`, always `…/index.html`. |
   | `nav` | The menu item to highlight. |
   | `section` | The section bar from `nav.json` (`features`, `docs`). |
   | `label` | The short name in menus, breadcrumbs, the bar and the footer. |
   | `blurb` | The line shown in menu panels. |
   | `title`, `description` | The page title and its description. |
   | `draft` | A skeleton: the page gets `noindex`, and `check.py` refuses it without `--allow-drafts`. |
   | `modes` | `["static"]`, `["api"]` or both; static only by default. |
   | `scripts` / `styles` | Extra files from `src/assets`. |
   | `nav_class` | Menu classes (`" dark"`). |
2. Add the page to `nav.json`: a menu panel (`menu[].panel`), a section (`sections.<section>.pages`, whose order
   drives previous / next), and/or a footer group (`footer[].items`). If nothing links to the page, `check.py`
   reports it as unreachable from the home page.
3. Link to other pages only with `{{link:features/light}}` (the path without `index.html`). The build checks that
   the page exists and writes `../light/index.html` in the static site. Pictures are `{{root}}img/<name>.webp`: the
   file comes from `docs/images/<name>.png` (or wherever `images.json` says), and width and height are filled in.
   The static site must have no `/…` absolute addresses and no folder links (`pricing/`).
4. Every text is a pair, `<span lang="ru">…</span><span lang="en">…</span>` (or `<div lang="…">` blocks). Attributes
   have a `data-en-…` twin (`alt` + `data-en-alt`, `aria-label` + `data-en-aria-label`).
5. When the page is written, remove `"draft": true`.
6. `python3 website/build.py && python3 website/check.py && python3 website/tests/test_site.py`.

**Placeholders.** The build fills these in. An unknown placeholder fails the build.

| Placeholder | What it gives |
|---|---|
| `{{root}}`, `{{link:…}}` | The path to the site root; a checked link to another page. |
| `{{crumbs}}`, `{{prevnext}}` | Breadcrumbs; previous / next. |
| `{{related:a,b,c}}` | A "See also" band of cards for those pages (their `label` and `blurb`). |
| `{{contact}}` | The email address from `legal.json`, or a highlighted placeholder while it is empty. |
| `{{plans:cards\|table\|json}}`, `{{price:pro:yearly:ru}}`, `{{discount}}`, `{{seats:studio}}` | Plan cards, the comparison table and prices from `plans.json`. |
| `{{icon:info\|alert\|check\|mail\|person}}` | A small line icon. |
| `{{mark:<id>}}` | The Candela mark. |
| `{{repo_url}}`, `{{year}}` | The repository address; the current year. |

**Filled elements.** Elements marked `data-fill="…"` get their content from the build:

* `version`, `installer`, `size-ru`, `size-en`, `bytes-ru`, `bytes-en`: the installer's data.
* `fixtures-ru`, `fixtures-en`: the number of fixtures in `_specs/fixtures_index.json`.

**Conditional blocks.** `<!--if:static-->…<!--/if:static-->`, `<!--if:accounts-->` and `<!--if:site_url-->` go
only into their own build. `<!--if:!…-->` is the opposite.

### Components

The styles are in the "Components" part of `site.css`; the behaviour is in `site.js`. Every piece of content shows
without JavaScript. The markup examples are in the Russian part above; the class names are the same.

**Page frame.**

* `section.section` with a tone: `tone-light | tone-gray | tone-white | tone-dark | tone-ink`. Add `tight` for
  smaller margins.
* Inside a section: `div.wrap` for the text column, `div.wrap-wide` for wide content, `center` to centre it.
* `section.page-head` is the head of an inner page: `{{crumbs}}`, `p.eyebrow.accent`, `h1.display`, `p.lede`.
* `section.hero` is the large first screen of the home page and the hubs.
* Headings and text:
  * `h2.headline`: a section heading.
  * `p.eyebrow`: the line above a heading.
  * `p.lede`: an opening paragraph.
  * `p.caption`: a caption.
* `.reveal` fades the element in on scroll. It is off under `prefers-reduced-motion` and without JS.

**Navigation.** The build makes it from `nav.json`, so nobody writes it by hand.

* The mega menu with panels opens on hover, click or keyboard; Esc closes it.
* On a phone the menu fills the screen.
* The sticky section bar `.sn` marks the current page.
* `{{crumbs}}` gives breadcrumbs and `{{prevnext}}` gives previous / next.
* The footer holds the site map.

**Cards and grids.**

* `.bento` holds `.tile` tiles. `w2`, `w3`, `w4` and `w6` set the width in sixths; `dark` gives a dark tile;
  `img-bottom` puts the picture at the bottom.
* `.area-grid` / `.area` are the hub's cards with a picture.
* `.cards` / `.card` are plain link cards, made of `.card-k` and `.card-t`.
* `.feature-list` is a list of short items.

**Text blocks.**

* `h2.statement-text` in `section.statement` is one big statement; `<em>` marks the key words.
* `figure.band` is a full-width picture.
* `.callout` is a note box. Variants: `.warn` for a caution, `.planned` for something not built yet, `.ok`.
* `span.badge.planned` is a "planned" label.
* `ol.steps` gives numbered steps, `.toc` a table of contents, and `div.doc` the docs text column.
* `table.spec-table` is a table of facts. Wrap it in `div.table-scroll` when it is wide.
* `<kbd>` shows keys and `code` shows inline code.
* `ol.timeline` (with `li.planned` and `span.when`) lists versions and plans.

**Interactive.**

* `.accordion` holds `<details>` items.
* `.tabs[data-tabs]` holds tabs. Without JS every panel shows under its own `.tab-title`.
* `.codeblock` is code with a `button.copy[data-copy]` copy button.
* `.gallery` holds `a[data-lightbox="group"]` links that open the picture viewer. Without JS the link opens the file.
* `div.compare[data-compare]` compares real time with path tracing; the home page's `#render` section is the example.
* `{{plans:cards}}` and `{{plans:table}}` give the pricing cards and the comparison table.

### What `check.py` checks

On every page:

* language pairs, and at least one English text;
* strict-CSP rules: no inline scripts except JSON data, no `<style>` and no `style=`;
* links and anchors across pages, and that every page can be reached from the home page;
* pictures and their sizes;
* the installer's version and SHA-256;
* the plans against `plans.json`.

The **static** build must also have:

* only relative links that name a file;
* no `account/` folder;
* no forms and no module scripts;
* no `fetch`/`XMLHttpRequest` in `assets/*.js`;
* no account or API leftovers.

Drafts are errors unless you pass `--allow-drafts`. The size budget is 25 MB (`--max-mb`). An unfilled `legal.json`
gives notes; `--require-legal` makes them errors.

### Screenshots and browser tests

```bash
pip install playwright && python3 -m playwright install chromium
python3 website/tests/test_browser.py                                        # static site from a sub-folder and disk, accounts
python3 website/tests/screenshots.py --out /tmp/shots                        # every page, 1440/390, RU/EN
python3 website/tests/screenshots.py --out /tmp/shots --only index docs-cli --dark --viewport-only
python3 website/tests/screenshots.py --out /tmp/shots --file                 # opened from disk (file://)
python3 website/tests/screenshots.py --out /tmp/shots --api                  # the build with accounts (mock API)
```

Use your own Chromium with `CANDELA_CHROMIUM` or `PLAYWRIGHT_BROWSERS_PATH`.

### Uploading to a host

1. Build with `python3 website/build.py --zip --base-url https://your.address/folder/`. The address is optional;
   without it the site lacks canonical, `sitemap.xml` and `robots.txt`, and the 404 page is styled only for missing
   addresses in the site's top folder (deeper, e.g. `…/features/typo/`, it shows unstyled).
2. Run `python3 website/check.py` without `--allow-drafts`, so that no draft gets published.
3. Unpack `artifacts/candela-website.zip` on your computer and upload the **contents** of the archive (`index.html`,
   `assets/`, `img/`, the page folders) into the host's public folder, usually `public_html`, `www` or `htdocs`, by
   FTP or the hosting panel's file manager; on Netlify, drag the folder onto Netlify Drop. A sub-folder
   (`public_html/candela/`) works too. No server, database, PHP or sign-up is needed. To show the site's own page
   for unknown addresses, point the host at `404.html` (Apache: `ErrorDocument 404 /404.html`).
4. Open the address in a browser and switch RU/EN. The built site also works from disk: double-click `index.html`.

**GitHub Pages.** One-time setup:

* *Settings → Pages → Source: GitHub Actions*.
* The repository variable `CANDELA_SITE_URL` holds the site's address.

The [`pages.yml`](../.github/workflows/pages.yml) workflow runs on every push to `main`/`master` that changes the
site. It:

1. runs the tests;
2. builds with `--static --base-url … --zip`;
3. runs the checks, which refuse drafts;
4. publishes the site and keeps the zip as a run artifact.

**The site with accounts** is the `candela-accounts` server ([docs/accounts.md](../docs/accounts.md)). Its Docker
image:

* builds the site itself with `build.py --api --base-url https://your.address/`;
* serves `dist/` with a strict CSP (a folder gives its `index.html`; anything missing gives `404.html`);
* answers `/api/…`.

End-to-end test:

```bash
PLAYWRIGHT_BROWSERS_PATH=/opt/pw-browsers python3 website/tests/e2e/test_accounts_e2e.py     # ~1 min with dotnet build
python3 website/tests/e2e/test_accounts_e2e.py --screenshots docs/images                    # site-*.png screenshots
```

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


# Бриф для авторов страниц · Brief for the page writers

Этот файл — для тех, кто наполняет страницы-черновики сайта (`"draft": true` в заголовке страницы). Как устроены
файлы, подстановки и компоненты — в [README.md](README.md); здесь — что и как писать. Пишет ли страницу человек или
агент, правила одни.

*This file is for whoever fills in the site's draft pages (`"draft": true` in a page header). How files,
placeholders and components work is in [README.md](README.md); this file says what to write and how. An English
summary is at the end.*

---

## 1. Главное правило: только факты

* **Ничего не выдумывать.** Каждый факт о программе берётся из `docs/*.md` (и только числа библиотеки — из
  `_specs/fixtures_index.json`, через `data-fill`). Если в документации этого нет — на сайте этого нет. Сомневаетесь
  — не пишите.
* Программа — **бесплатная предварительная версия 0.1.0-preview.2 для Windows 10/11 x64**. Не обещать дат, не писать
  «лучший», «первый», «единственный», не сравнивать с конкурентами по именам.
* **Чего нет, того нет.** Примеры: файлы IES/LDT программа **не читает** (фотометрия берётся из данных GDTF);
  Windows на ARM не поддерживается; финальному рендеру нужна видеокарта с аппаратной трассировкой лучей. Всё, что в
  `docs/ROADMAP.md`, `docs/AUDIT-PLAN.md` или в разделах «Known gaps / Known limitations / Not implemented yet»,
  — это **не сделано**: либо не упоминать, либо явно пометить как планы (`.callout.planned`, `.badge.planned`,
  `li.planned` в `.timeline`).
* Числа — как в документации, с единицами СИ: кд, лк, м, мм, °, %. Названия протоколов и форматов — как у
  производителей: Art-Net, sACN, OSC, PSN, EntTec, GDTF, MVR, OpenEXR.
* **Никакого каталога приборов** на сайте — так решил владелец. О библиотеке говорит только `features/library/`:
  что она есть, сколько в ней приборов (`data-fill="fixtures-ru|en"`), как в ней искать и как импортировать свои
  файлы — внутри программы.
* Аккаунты, регистрация, вход, личный кабинет — только в сборке `--api`. На статическом сайте их нет: не писать «войдите»,
  «зарегистрируйтесь», не ставить формы. Платные тарифы — «скоро».

## 2. Тон

* Спокойный, уверенный, «премиальный»: короткие предложения, одна мысль на абзац, глаголы вместо отглагольных
  существительных. Заголовок — утверждение с точкой («Свет, посчитанный по-настоящему.»), подзаголовок (`p.lede`) —
  одно-два предложения, что это даёт художнику по свету.
* Пишем для художника по свету, а не для программиста: «прибор», «пульт», «юниверс», «гобо», «шторки», «фрост»,
  «дымка», «люксметр». Имена классов и файлов из `docs/` (`BeamDistribution`, `StageEngine`) на сайт не переносим;
  в документации на сайте допустимы команды и параметры командной строки.
* Без восклицательных знаков, без «уникальный», «революционный», «мощный». Ни имён, ни фраз, ни узнаваемых формул
  чужих брендов (в том числе Apple) — только своя подача.
* Русский — первым; английский — полноценный перевод, не подстрочник, той же длины по смыслу. Неразрывные пробелы
  (`&nbsp;`) — между числом и единицей и после коротких предлогов в заголовках.

## 3. Структура по типу страницы

Каркас каждого черновика уже содержит разделы (`<section>` с `h2.headline`) — их порядок и есть план страницы.
Разделы можно переименовать, объединить или добавить, если этого требуют факты; пустой раздел удалить.

**Страница возможности** (`features/*`). `page-head` (крошки, надзаголовок, `h1.display`, `p.lede`) → 3–6 разделов,
каждый: `h2.headline` + 1–3 абзаца или `feature-list` + картинка (`figure.band`, `.shot`) или таблица фактов
(`.spec-table`) → при необходимости `.callout.planned` для ограничений → `{{prevnext}}`. Одна большая картинка в
начале, дальше — по одной на раздел, не больше. Ссылки «подробнее» — на страницу документации.

**Страница документации** (`docs/*`). `page-head` → по желанию `.toc` → разделы в `div.doc`: шаги (`ol.steps`),
команды в `.codeblock` с кнопкой копирования, клавиши в `<kbd>`, таблицы параметров в `.spec-table` (в
`.table-scroll`), предупреждения в `.callout.warn`, советы в `.callout` → `{{prevnext}}`. Текст подробнее, чем на
страницах возможностей, но без внутреннего устройства программы.

**Хаб** (`docs/` — `features/` уже готов как образец). `hero` или `page-head` → сетка `.cards` или `.area-grid` со
ссылками на страницы раздела (`{{link:…}}`) → одна короткая врезка «с чего начать».

**Справочные страницы** (`specs/`, `faq/`, `releases/`, `roadmap/`). `specs/` — `.spec-table` по группам
(требования, форматы, протоколы и порты); `faq/` — `.accordion-group` с `h2` и `.accordion`, ответы короткие, со
ссылками на документацию; `releases/` и `roadmap/` — `ol.timeline`, у пунктов планов `li.planned`.

**Галерея** (`gallery/`). `.gallery` с `a[data-lightbox="…"]`, у каждой картинки — подпись, что на ней (сцена,
режим, что видно); `li.wide` — для широких рендеров.

**О проекте, применение, контакты** (`about/`, `use-cases/`, `contact/`). Короткие разделы, `feature-list` или
`.cards`; почта — только через `{{contact}}` (берётся из `legal.json`).

**Тарифы и правовые страницы** (`pricing/`, `privacy/`, `terms/`). Цены — только из `plans.json` через
подстановки, ничего не писать руками. Правовые тексты статического сайта: сайт не собирает данных и не ставит
счётчиков, язык запоминается в `localStorage` браузера; поля владельца — из `legal.json`. Перед публикацией —
показать юристу.

## 4. Откуда брать факты

| Страница | Источник в `docs/` |
|---|---|
| `features/light/` | `photometry.md` (единицы, цвет, смешение, фильтры, распределение луча, люксметр); `rendering.md` «Photometric model», «Analysis overlays» |
| `features/beams/` | `rendering.md` «Volumetrics», «Cookies», «Shadows» |
| `features/rendering/` | `rendering.md` «Post-processing», «Stage 3: the path tracer», «Indirect light»; `editor.md` (панель рендера); `engine.md` «DMX recording and playback» |
| `features/library/` | `gdtf.md` «What is read», «Fixture library»; `editor.md` «Library»; `install.md` (первый запуск, библиотека); `_specs/fixtures_index.json` только через `data-fill` |
| `features/mvr/` | `mvr.md`; `project-format.md` (архив, сохранение, автосохранение); `assets.md` (импорт моделей и картинок, материалы) |
| `features/control/` | `protocols.md` «What works», «Connecting a console», «Network setup»; `dmx.md` |
| `features/cabling/` | `electrical.md` (кабели, разъёмы, порты, сети данных и питания); `editor.md` «Cabling» |
| `features/atmosphere/` | `simulation.md` (дым и дымка, огонь, звуковое давление); `rendering.md` «Volumetrics» |
| `docs/install/` | `install.md` (требования, установка, первый запуск, неполадки) |
| `docs/first-scene/` | `editor.md` «Running», «Workspace», «Documents», «Library»; `install.md` (первый запуск) |
| `docs/editor/` | `editor.md` «Workspace», «Viewports», «Selection and editing», «Walls and floors», «Menus», «Settings» |
| `docs/shortcuts/` | `editor.md` «Keyboard shortcuts» |
| `docs/cli/` | `engine.md` «Command-line tool»; список команд в `CLAUDE.md` (render, render-test, artnet-test, info, validate) |
| `docs/protocols/` | `protocols.md` целиком (без «Using it from code»), «Not implemented yet» — как планы |
| `specs/` | `install.md` (требования); `ARCHITECTURE.md` (единицы, цветовое пространство); `protocols.md`; `mvr.md`, `gdtf.md` (форматы) |
| `releases/` | `HANDOFF.md` «First user test (preview.1 → preview.2)»; версия — `data-fill="version"` |
| `roadmap/` | `ROADMAP.md` (M0–M7, «Known limitations»); `AUDIT-PLAN.md` — всё как планы, без дат |
| `about/`, `use-cases/` | `REQUIREMENTS.ru.md` (зачем программа и для кого); `ARCHITECTURE.md` (одним абзацем, без кода) |
| `faq/` | ответы — короткие пересказы страниц выше со ссылками на них |
| `gallery/` | подписи — из `docs/*.md`, где эта картинка описана |

## 5. Картинки

Картинки лежат в `docs/images/*.png`; на странице пишется `{{root}}img/<имя>.webp`, сборка сама делает WebP и
ставит размеры (обрезка и качество — в `images.json`). У каждой картинки — `alt` и `data-en-alt`: что именно видно,
а не «скриншот». Декоративных картинок нет. Одна и та же картинка — на одной-двух страницах, не больше.

| Префикс в `docs/images` | Для каких страниц |
|---|---|
| `render-final-*`, `render-stage2-*`, `render-test-full` | `features/rendering/`, `gallery/`, `features/atmosphere/` (`render-stage2-haze`), `features/light/` (`render-stage2-lux`) |
| `beams-*` (пары `-before` / `-after`) | `features/beams/` (сравнение `data-compare` или две картинки рядом), `gallery/` |
| `editor-overlay-lux`, `editor-work-light`, `editor-properties-type*` | `features/light/` |
| `editor-library-*`, `editor-properties-provenance`, `install-first-run*` | `features/library/`, `docs/install/`, `docs/first-scene/` |
| `editor-file-browser`, `editor-unsaved-ru`, `editor-walls-floors`, `editor-properties-floor` | `features/mvr/`, `docs/first-scene/` |
| `editor-external-*`, `editor-artnet-test` | `features/control/`, `docs/protocols/` |
| `editor-cable-*`, `editor-port-picker*`, `editor-devices*`, `editor-overlay-cables*` | `features/cabling/` |
| `editor-overlay-smoke*` | `features/atmosphere/` |
| `editor-render-panel`, `editor-render-result`, `editor-preview-render` | `features/rendering/`, `docs/cli/` (если нужна картинка) |
| `editor-default-layout`, `editor-four-viewports-ru`, `editor-view-cube`, `editor-undocked`, `editor-tab-styles`, `editor-placement-ru`, `editor-properties*`, `editor-settings-*`, `editor-safe-text`, `editor-fokina` | `docs/editor/`, `docs/shortcuts/` (`editor-settings-keyboard`), `gallery/` |
| `site-*` | **не использовать** — это снимки самого сайта для README |

Снимки с суффиксом `-ru` — русский интерфейс; на английской версии страницы лучше та же картинка без суффикса, если
она есть (одна картинка на оба языка — нормально).

## 6. Проверка перед сдачей

1. Каждый текст — пара `lang="ru"` / `lang="en"`; у картинок — `alt` и `data-en-alt`; у кнопок без текста —
   `aria-label` и `data-en-aria-label`.
2. Ссылки на страницы — только `{{link:…}}`; картинки — только `{{root}}img/…`; ничего с `/` в начале, никаких
   внешних шрифтов, скриптов, счётчиков, `style=` и `<style>`.
3. Только компоненты из README; новый компонент — сначала в `site.css` (раздел «Components») и в README.
4. Уберите `"draft": true` из заголовка, обновите `description` (одно предложение с фактами) и `blurb`.
5. `python3 website/build.py && python3 website/check.py --allow-drafts && python3 website/tests/test_site.py`;
   посмотрите страницу на 1440 и 390 px, в светлой и тёмной теме, на обоих языках
   (`tests/screenshots.py --only <имя>`).
6. Для каждого факта на странице вы можете назвать файл и раздел в `docs/`, откуда он взят.

---

## English summary

The goal is the same as above, in short:

* **Facts only.** Every claim comes from `docs/*.md`. The library counts come from `_specs/fixtures_index.json`
  through `data-fill`.
* The program is a **free preview, 0.1.0-preview.2, for Windows 10/11 x64**.
* Do not write what the program cannot do: it does **not** read IES/LDT files (photometry comes from the GDTF data),
  and Windows on ARM is not supported.
* Anything in the roadmap, the audit plan or a "known gaps / limitations / not implemented" section is **not
  built**. Leave it out, or mark it as planned with `.callout.planned`, `.badge.planned` or `li.planned`.
* **No fixture catalogue on the site**: that is the owner's decision. Only `features/library/` describes the library
  inside the program.
* The static site has no accounts, sign-in or forms. Paid plans are "coming soon".

**Tone.**

* Calm, confident, premium: short sentences, one idea per paragraph.
* Headings are statements ending with a full stop. The lede says what the page gives a lighting designer.
* Use the lighting designer's words, not class names.
* No exclamation marks, no superlatives, no other brands' names or phrasing (Apple included).
* Russian comes first; English is a proper translation.

**Structure.** The section headings of each draft are its plan:

* Feature pages: page head, then 3–6 sections of text plus one picture or fact table each, then previous / next.
* Docs pages: steps, code blocks with copy buttons, `<kbd>` keys, parameter tables and callouts in `div.doc`.
* Reference pages: `specs` uses spec tables, `faq` an accordion, `releases` and `roadmap` a timeline.
* `gallery` is a lightbox gallery with captions.
* Prices only through the `plans.json` placeholders; the contact address only through `{{contact}}`.

**Sources.** Section 4 maps each page to its docs:

* `photometry.md` feeds light.
* `rendering.md` feeds beams and rendering.
* `gdtf.md`, `editor.md` (Library) and `install.md` feed the library page.
* `mvr.md`, `project-format.md` and `assets.md` feed MVR.
* `protocols.md` feeds control and docs/protocols.
* `electrical.md` and `editor.md` (Cabling) feed cabling.
* `simulation.md` feeds atmosphere.
* `editor.md` feeds the editor, shortcuts and first-scene docs.
* `install.md` feeds docs/install.
* `engine.md` (Command-line tool) feeds docs/cli.
* `HANDOFF.md` (First user test) feeds releases.
* `ROADMAP.md` and `AUDIT-PLAN.md` feed the roadmap.
* `REQUIREMENTS.ru.md` feeds about and use cases.

**Pictures.**

* Write `{{root}}img/<name>.webp` from `docs/images/<name>.png`. Every picture needs `alt` and `data-en-alt` that say
  what is shown.
* Section 5 maps the picture prefixes to pages. Never use `site-*`.
* Use each picture on one or two pages at most.

**Before handing in a page.**

* Every text has both languages.
* Use `{{link:…}}` for links and `{{root}}img/…` for pictures.
* Use only the components in the README.
* Remove `"draft": true`.
* Build, check and test.
* Look at the page at 1440 and 390 px, light and dark, in both languages.
* Be able to name the docs file and section behind every fact.

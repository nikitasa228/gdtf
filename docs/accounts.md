# Сайт и учётные записи · Website and accounts (`Candela.Accounts`)

[Русский](#русский) · [English](#english)

`src/Candela.Accounts` (`candela-accounts`) — небольшой сервер на ASP.NET Core 8: он отдаёт собранный сайт
(`website/dist`) и API учётных записей `/api` с одного адреса. Регистрация, подтверждение почты, вход, смена и сброс
пароля, выбор плана (пока оплата не открыта — запись в лист ожидания), выгрузка и удаление данных. Программа Candela
лицензии не проверяет: учётные записи есть только на сайте, скачивание бесплатной версии не требует входа.

`src/Candela.Accounts` (`candela-accounts`) is a small ASP.NET Core 8 server: it serves the built site
(`website/dist`) and the accounts API under `/api` from one origin. Sign-up, email confirmation, sign-in, password
change and reset, plan choice (a waiting list until payments open), data export and deletion. The desktop program does
not check licences: accounts exist on the website only, and downloading the free version needs no account.

---

## Русский

### Как устроено

```
браузер ──https──▶ Caddy (сертификат Let's Encrypt) ──http──▶ candela-accounts :8080
                                                               ├─ /           сайт из website/dist (чистые адреса, 404.html)
                                                               ├─ /api/...    API учётных записей (JSON)
                                                               └─ /data       SQLite: accounts.db (+ outbox/ в режиме разработки)
```

* **Хранилище** — EF Core + SQLite, файл `accounts.db` в папке данных; миграции лежат в `Data/Migrations` и
  применяются при запуске. Таблицы: `users`, `sessions`, `email_tokens`, `waitlist_entries`, `audit_log`.
* **Пароли** — PBKDF2-HMAC-SHA512 (`PasswordHasher` из ASP.NET Core Identity), 210 000 итераций; старые хэши
  пересчитываются при входе. Правила: не короче 10 символов, не длиннее 256, не из списка 10 000 самых частых паролей
  (SecLists, MIT, см. `src/Candela.Accounts/NOTICE`) — в том числе с цифрами и знаками по краям («Password123!»),
  не из одного-трёх повторяющихся символов и не подряд идущий ряд («abcdefghij»), не равен адресу почты.
* **Сессии** — cookie `candela_session` (HttpOnly, Secure, SameSite=Lax, путь `/`) с 256-битным случайным
  идентификатором; в базе — только его SHA-256. «Запомнить меня» — постоянная cookie на 30 дней со скользящим сроком;
  без неё — cookie до закрытия браузера и 12 часов без активности. При входе сессия заменяется новой; смена пароля
  завершает все остальные сессии, сброс пароля — все.
* **CSRF** — двойная отправка: `GET /api/csrf` ставит cookie `candela_csrf` (читается скриптом, SameSite=Strict),
  каждый POST/PATCH/DELETE повторяет её в заголовке `X-CSRF-Token`.
* **Письма** — очередь в памяти и фоновая отправка (ответ не зависит от того, отправлено ли письмо — так по времени
  ответа нельзя узнать, есть ли учётная запись). SMTP через MailKit или, в разработке, файлы `.eml` в `data/outbox`.
  Шаблоны на русском и английском, на языке пользователя: подтверждение адреса, «у вас уже есть учётная запись»,
  сброс пароля, пароль изменён, учётная запись удалена. Ссылки строятся от `PublicBaseUrl`, токен идёт во фрагменте
  адреса (`#token=…`) — он не попадает в журналы сервера и в Referer. Письма на ещё не подтверждённый адрес не
  содержат имени: его вводил тот, кто регистрировался, а это может быть не владелец адреса. Одному адресу уходит не
  больше 5 таких писем в час (`EmailsPerHourPerAddress`); лишние запросы получают обычный ответ, но письма не будет.
* **Повторная регистрация** неподтверждённого адреса заменяет пароль, имя, язык и выбранный план данными последней
  регистрации, а старые ссылки перестают работать. Иначе тот, кто первым зарегистрировал чужой адрес, знал бы пароль
  учётной записи, которую владелец потом подтвердит. Подтверждённую учётную запись регистрация не меняет.
* **Защита** — ограничение частоты по IP (30 запросов в минуту к входу/регистрации/сбросу; адреса IPv6 считаются
  по сети /64) и по адресу почты
  (10 за 15 минут, для существующих и несуществующих адресов одинаково), блокировка входа на 15 минут после 5
  неудачных попыток; ответы не выдают, зарегистрирован ли адрес; лимит размера запроса; строгие заголовки (CSP,
  HSTS по https, `nosniff`, `Referrer-Policy`, `frame-ancestors 'none'`); поддержка `X-Forwarded-For/-Proto` только
  от доверенных прокси; журнал событий безопасности без паролей, токенов и идентификаторов сессий.
* **Сайт** — статические файлы из `SiteRoot`: `/pricing` → `pricing/index.html` (или `pricing.html`), HTML с
  `Cache-Control: no-cache`, файлы с хэшем в имени (`app.0123abcd.js`) — на год (`immutable`), прочие — на час,
  чего нет — `404.html` с кодом 404. CSP страницы разрешает только этот сайт (системный шрифт, без внешних ресурсов и встроенных стилей); встроенные `<script>`
  разрешены по их SHA-256, которые сервер считает по самой странице, поэтому обработчики в атрибутах (`onclick=`)
  не работают — скрипт должен вешать их сам.

### API

Ошибки: `{"error": "<код>", "message"?: "<текст по-английски>"}`. Полный договор — в [английском
разделе](#api-1); коды ошибок: `invalid_request` (не JSON или не та форма), `payload_too_large` (413), `csrf` (403),
`invalid_email`, `weak_password`, `name_required`, `terms_required`, `invalid_plan`, `invalid_token`,
`expired_token`, `invalid_credentials` (401), `email_not_verified` (403), `unauthenticated` (401), `rate_limited`
(429, с `Retry-After`), `not_found` (404).

### Запуск на своём компьютере

```bash
python3 website/build.py --api                    # сайт с формами аккаунта → website/dist (нужен Pillow)
dotnet run --project src/Candela.Accounts         # http://localhost:5080
dotnet test tests/Candela.Accounts.Tests          # ~10 с
python3 website/tests/e2e/test_accounts_e2e.py    # сайт + этот сервер в Chromium (Playwright), ~1 мин
```

Без `--api` сайт собирается без аккаунтов (как копия на GitHub Pages): вместо форм — сообщение «аккаунты — на
основном сайте». Сквозной тест сам собирает сайт и сервер, запускает его в режиме разработки с SQLite во временной
папке и проходит в браузере весь путь: тарифы → Pro за год → регистрация → письмо из outbox → подтверждение → вход →
кабинет (Free и очередь на Pro) → имя и язык → пароль → выход → сброс пароля по ссылке из письма → вход → выгрузка →
удаление; на каждой странице проверяет ошибки консоли и нарушения CSP.

В режиме разработки писем никто не отправляет: они ложатся в `data/outbox/*.eml` (в корне репозитория), а ссылки из
них сервер пишет в журнал — по ним можно закончить регистрацию. Относительные пути считаются от корня репозитория
(ближайшая папка с `Candela.sln`), поэтому `website/dist` и `website/plans.json` находятся сами.

Команды владельца (с теми же настройками, что и сервер):

```bash
dotnet run --project src/Candela.Accounts -- admin users             # учётные записи
dotnet run --project src/Candela.Accounts -- admin waitlist --csv    # листы ожидания (CSV для таблицы)
dotnet run --project src/Candela.Accounts -- admin delete-user a@b.c # удалить учётную запись со всеми данными
dotnet run --project src/Candela.Accounts -- admin backup backup.db  # согласованная копия базы
```

### Развёртывание на VPS

Нужен сервер с Docker (и плагином compose), открытые порты 80 и 443, DNS-запись A/AAAA домена на этот сервер.

```bash
git clone <репозиторий> candela && cd candela/deploy/accounts
cp .env.example .env && nano .env      # CANDELA_DOMAIN, SMTP_HOST/PORT/TLS/USER/PASSWORD, MAIL_FROM
docker compose up -d --build
docker compose logs -f accounts
```

Образ (`src/Candela.Accounts/Dockerfile`) собирает сайт (`website/build.py --api --base-url https://<домен>/` и
проверкой `check.py`) и сервер, запускается не от root, данные — в томе `accounts-data` (`/data`), проверка
здоровья — `candela-accounts healthcheck`. Caddy сам получает и продлевает сертификат. Команды владельца:
`docker compose exec accounts candela-accounts admin waitlist --csv`. Обновление: `git pull && docker compose up -d
--build`.

Почта: подойдёт любой SMTP-сервис (Яндекс 360, Mailgun, Postmark, Amazon SES…). Настройте для домена SPF и DKIM,
иначе письма уйдут в спам. Без `SMTP_HOST` письма копятся в `/data/outbox`, и сервер пишет об этом предупреждение.

### Резервные копии

Вся информация — в одном файле SQLite. Копия без остановки сервера:

```bash
docker compose exec accounts candela-accounts admin backup /data/backup-$(date +%F).db
docker compose cp accounts:/data/backup-$(date +%F).db ./
```

(или `sqlite3 accounts.db ".backup копия.db"`; просто копировать `accounts.db` при работающем сервере нельзя — рядом
лежит журнал `accounts.db-wal`). Восстановление: остановить `accounts`, положить копию в том как `accounts.db`
(удалив `-wal` и `-shm`), запустить. Храните копии вне сервера и шифруйте их: в них адреса почты.

### Персональные данные (GDPR)

* **Что хранится:** адрес почты, имя, язык, хэш пароля, даты создания и подтверждения, план и лист ожидания;
  сессии (даты, «запомнить меня», User-Agent браузера, хэш идентификатора); ссылки из писем (только хэши и даты);
  журнал безопасности (событие, время, IP-адрес). Платёжных данных нет.
* **Срок хранения:** просроченные сессии удаляются раз в час, ссылки — через 7 дней после истечения, журнал —
  через 180 дней (`AuditRetentionDays`).
* **Выгрузка:** `GET /api/me/export` — всё перечисленное о пользователе в JSON (без хэшей).
* **Удаление:** `DELETE /api/me` с паролем (или `admin delete-user`) — удаляет учётную запись, сессии, ссылки, лист
  ожидания и записи журнала о ней; остаётся только обезличенная запись «учётная запись удалена».
* Cookie только необходимые (сессия и CSRF), без аналитики и сторонних трекеров; на сайте нужно опубликовать
  условия и политику конфиденциальности (регистрация требует `acceptTerms: true`).

### Как подключить оплату

1. Реализовать `Candela.Accounts.Plans.IPaymentProvider` (Paddle, Stripe, ЮKassa…): `BeginCheckoutAsync` создаёт
   оплату и возвращает адрес страницы оплаты, `HandleWebhookAsync` проверяет подпись уведомления и возвращает
   `PlanChange`.
2. Зарегистрировать его: `services.AddSingleton<IPaymentProvider, PaddleProvider>()` в `AccountsApplication.AddServices`,
   ключи — из переменных окружения.
3. Добавить конечную точку вебхука (например, `POST /api/payments/webhook`, без CSRF — у провайдера своя подпись),
   которая применяет `PlanChange` к `users.PlanId/Billing` и пишет событие в журнал.
4. Поставить `"paymentsEnabled": true` в `website/plans.json`. Тогда `POST /api/me/plan` для платного плана вернёт
   `{"user", "checkoutUrl"}`, и сайт отправит браузер на оплату; пока флаг `false` или провайдера нет, выбор
   платного плана записывает в лист ожидания (`admin waitlist --csv` — кому написать, когда оплата откроется).

---

## English

### Architecture

```
browser ──https──▶ Caddy (Let's Encrypt certificate) ──http──▶ candela-accounts :8080
                                                                ├─ /          the site from website/dist (clean URLs, 404.html)
                                                                ├─ /api/...   the accounts API (JSON)
                                                                └─ /data      SQLite: accounts.db (+ outbox/ in development)
```

| Folder | What it holds |
|---|---|
| `Api/` | endpoints (`AuthEndpoints`, `MeEndpoints`), request/response types, input validation |
| `Security/` | `PasswordService`, `SessionManager`, `TokenIssuer`, `AccountThrottle` (per-address limit and lockout), CSRF and security-header middleware |
| `Data/` | `AccountsDbContext`, entities, migrations, start-up migration and hourly cleanup |
| `Email/` | `IEmailSender` (`SmtpEmailSender`, `OutboxEmailSender`), the queue and its background dispatcher, RU/EN templates |
| `Plans/` | `PlanCatalog` (reads and validates `website/plans.json`), the `IPaymentProvider` seam |
| `Site/` | static site serving and its Content-Security-Policy |
| `Admin/` | `admin …` commands and `healthcheck` |

* **Storage:** EF Core on SQLite (`accounts.db` in the data folder, WAL mode), migrations in `Data/Migrations`, applied
  at start-up. Tables `users`, `sessions`, `email_tokens`, `waitlist_entries`, `audit_log`. Only SQLite is bundled;
  `DatabaseProvider` is the place where PostgreSQL (Npgsql) would be added, with its own migrations.
* **Passwords:** PBKDF2-HMAC-SHA512 via ASP.NET Core Identity's `PasswordHasher` (v3 format), 210 000 iterations,
  fixed-time comparison; hashes with fewer iterations are upgraded at sign-in. Rules: 10–256 characters; not one of
  the 10 000 most common passwords (SecLists, MIT licence, see `src/Candela.Accounts/NOTICE`), also after stripping
  digits and symbols around it ("Password123!") when the listed word is at least half the password; at least four
  different characters; not a plain run ("abcdefghij", "9876543210"); not the email address.
* **Sessions:** cookie `candela_session` (HttpOnly, Secure except Development over http, SameSite=Lax, path `/`)
  carrying a 256-bit random id; the database stores its SHA-256 only. "Remember me": a persistent cookie, 30 days,
  sliding. Without it: a browser-session cookie and 12 hours of inactivity. A new session replaces the old one at
  sign-in (rotation); a password change ends every other session and rotates the current one; a reset ends all.
* **CSRF:** double submit (see the API).
* **Email:** requests only enqueue; a background service sends (retrying 3 times). Answers therefore take the same time
  whether or not an email goes out. Templates in Russian and English, in the user's language. Links are
  `PublicBaseUrl` + `VerifyPath`/`ResetPath`, the token in the fragment (`#token=…`) so it never reaches server logs
  or the Referer header. Emails to an address that is not confirmed yet carry no name (whoever registered typed it,
  and that may not be the owner of the address). One address gets at most `EmailsPerHourPerAddress` (5) such emails
  (verification, reset, "already registered") per hour; further requests get the usual answer and no email.
* **Registering an unconfirmed address again** replaces the password, name, language and chosen plan with the newest
  registration's and makes the older links invalid. Otherwise whoever registered someone else's address first would
  know the password of the account the owner later confirms (pre-registration takeover). A confirmed account is never
  changed by a registration.
* **Enumeration safety:** register, resend and forgot answer the same for any well-formed request; register hashes the
  password even for an existing address; sign-in verifies against a dummy hash for unknown addresses; per-address
  limits and lockouts apply to addresses with and without an account alike. The per-IP limit counts an IPv6 client by
  its /64 network.
* **Static site:** files from `SiteRoot`. `/pricing` → `pricing/index.html` (or `pricing.html`); HTML is
  `no-cache`; text files are served as UTF-8; names with a content hash (8+ hex digits before the extension,
  `app.0123abcd.js`) are `public, max-age=31536000, immutable`; other files `public, max-age=3600`; anything else gets `404.html` with
  status 404; dot-files are never served; only GET/HEAD (405 otherwise).
* **Security headers:** API responses: `Content-Security-Policy: default-src 'none'; frame-ancestors 'none'…`,
  `Cache-Control: no-store`. Pages: `default-src 'self'; script-src 'self' 'sha256-…'; style-src 'self';
  font-src 'self'; img-src 'self' data:;
  connect-src 'self'; object-src 'none'; base-uri 'self'; form-action 'self'; frame-ancestors 'none'`. The script
  hashes are computed from the served page, so inline `<script>` blocks work but inline event-handler attributes
  (`onclick=`) do not. Everywhere: `X-Content-Type-Options: nosniff`, `Referrer-Policy:
  strict-origin-when-cross-origin`, `X-Frame-Options: DENY`, `Cross-Origin-Opener-Policy: same-origin`,
  `Permissions-Policy`, and `Strict-Transport-Security: max-age=31536000; includeSubDomains` on https.

### API

Same origin, JSON UTF-8. Errors are `{"error": "<code>", "message"?: "<English text>"}`. Every POST/PATCH/DELETE under
`/api` must carry `X-CSRF-Token` equal to the `candela_csrf` cookie, else **403 `csrf`**. A body that is not JSON of
the expected shape is **400 `invalid_request`**; one larger than `MaxRequestBodyBytes` is **413
`payload_too_large`**. Endpoints marked *limited* share the per-IP limit (**429 `rate_limited`** with
`Retry-After`).

| Request | Success | Errors |
|---|---|---|
| `GET /api/csrf` | 204, sets `candela_csrf` (not HttpOnly, SameSite=Strict, path `/`; an existing valid cookie is kept) | |
| `GET /api/health` | 200 `{"status":"ok","version"}` | 503 when the database is unreachable |
| `GET /api/plans` | 200, `website/plans.json` unchanged | |
| `POST /api/auth/register` *limited* `{email, password, name, lang?:"ru"\|"en" (default en), plan?:"free"\|"pro"\|"studio", billing?:"monthly"\|"yearly", acceptTerms:true}` | 202 `{"status":"verification_sent"}` for every well-formed request. New address: account (plan free, a waiting-list entry when a paid plan was chosen) + verification email. Existing verified address: "you already have an account" email. Existing unverified: takes the new password, name, language and plan, and gets a new verification link (older links stop working). | 400 `invalid_email`, `weak_password`, `name_required`, `terms_required`, `invalid_plan`, `invalid_request` (bad lang/billing, name over 100 characters); 429 |
| `POST /api/auth/verify` *limited* `{token}` | 200 `{"status":"verified"}` | 400 `invalid_token` (unknown, used, superseded, other purpose), `expired_token` (48 h) |
| `POST /api/auth/resend` *limited* `{email}` | 202 `{"status":"accepted"}` always; mails a new link to an unverified account only | |
| `POST /api/auth/login` *limited* `{email, password, remember?}` | 200 `{"user": User}`, new session cookie | 401 `invalid_credentials`; 403 `email_not_verified` (only with the right password); 429 (per IP, per address, or lockout: 5 failures → 15 min) |
| `POST /api/auth/logout` | 204, session ended and cookie cleared | |
| `POST /api/auth/forgot` *limited* `{email}` | 202 `{"status":"accepted"}` always; mails a reset link (1 h) to an existing account | |
| `POST /api/auth/reset` *limited* `{token, password}` | 200 `{"status":"password_changed"}`; all sessions ended; the address counts as verified | 400 `invalid_token`, `expired_token`, `weak_password` (the token stays usable) |
| `GET /api/me` | 200 `{"user": User}` | 401 `unauthenticated` |
| `PATCH /api/me` `{name?, lang?}` | 200 `{"user": User}` | 400 `name_required`, `invalid_request`; 401 |
| `POST /api/me/password` *limited* `{current, password}` | 204; other sessions ended, this one rotated, notice email | 400 `weak_password`; 401 `invalid_credentials`; 429 lockout |
| `POST /api/me/plan` `{plan, billing?}` | 200 `{"user": User}`. `free`: active at once (billing null). Paid: adds or updates the waiting-list entry for that plan (billing default monthly); the active plan stays. With `paymentsEnabled` and a payment provider: 200 `{"user", "checkoutUrl"}` | 400 `invalid_plan`, `invalid_request`; 401 |
| `DELETE /api/me` *limited* `{password}` | 204; account, sessions, tokens, waiting list and its audit entries deleted; cookie cleared; confirmation email | 401 `invalid_credentials`; 429 |
| `GET /api/me/export` | 200 JSON attachment: profile, waiting list, sessions, email links, security log | 401 |

`User = {"id", "email", "name", "lang", "emailVerified": bool, "createdAt": "2026-12-05T10:00:00Z", "plan": {"id",
"billing": "monthly"|"yearly"|null}, "waitlist": [{"plan", "billing", "createdAt"}]}`.

Pages the emails link to (the site provides them; paths configurable): `/account/verify/#token=…` (POSTs the token to
`/api/auth/verify`), `/account/reset/#token=…` (asks for a new password, POSTs to `/api/auth/reset`),
`/account/signin/`, `/account/forgot/`.

### Configuration

`src/Candela.Accounts/appsettings.json`, overridden by environment variables (`:` becomes `__`, e.g.
`Accounts__Email__SmtpHost`). Relative paths start at `BaseDirectory`.

| Key | Default | Meaning |
|---|---|---|
| `Accounts:BaseDirectory` | *(empty)* | where relative paths start; empty: the repository root when run from inside it (a folder above with `Candela.sln`), else the content root |
| `Accounts:DataDirectory` | `data` | SQLite database and the development outbox |
| `Accounts:SiteRoot` | `website/dist` | the built site |
| `Accounts:PlansFile` | `website/plans.json` | plans, prices, features; validated at start-up |
| `Accounts:PublicBaseUrl` | `http://localhost:5080` | public address; email links start with it |
| `ConnectionStrings:Accounts` | *(empty)* | SQLite connection string; empty: `<DataDirectory>/accounts.db` |
| `Accounts:DatabaseProvider` | `sqlite` | the only provider bundled |
| `Accounts:SecureCookies` | *(empty)* | force the cookies' Secure flag on/off; empty: on, except Development over http |
| `Accounts:SessionLifetimeDays` | `30` | sliding lifetime with "remember me" |
| `Accounts:ShortSessionLifetimeHours` | `12` | sliding lifetime without it |
| `Accounts:VerificationTokenHours` | `48` | verification link lifetime |
| `Accounts:ResetTokenHours` | `1` | reset link lifetime |
| `Accounts:PasswordHashIterations` | `210000` | PBKDF2 iterations (minimum 10 000) |
| `Accounts:AuthRequestsPerMinutePerIp` | `30` | per-IP limit of the *limited* endpoints |
| `Accounts:AuthRequestsPer15MinutesPerAccount` | `10` | per-address limit (register, login, resend, forgot) |
| `Accounts:EmailsPerHourPerAddress` | `5` | most verification/reset/"already registered" emails to one address per hour |
| `Accounts:MaxFailedLogins` | `5` | failures that start a lockout |
| `Accounts:LockoutWindowMinutes` | `15` | failure-counting window and lockout length |
| `Accounts:MaxRequestBodyBytes` | `16384` | largest API body (1 KiB … 1 MiB) |
| `Accounts:TrustedProxies` | `[]` | proxies (IP or CIDR) whose `X-Forwarded-For`/`-Proto` are used |
| `Accounts:Hsts` | `true` | send HSTS on https |
| `Accounts:AuditRetentionDays` | `180` | how long security events are kept |
| `Accounts:VerifyPath` / `ResetPath` | `/account/verify/#token={token}` / `/account/reset/#token={token}` | email link targets |
| `Accounts:LoginPath` / `ForgotPath` | `/account/signin/` / `/account/forgot/` | links in the "already registered" and "password changed" emails |
| `Accounts:Email:Mode` | *(empty)* | `smtp` or `outbox`; empty: smtp when `SmtpHost` is set |
| `Accounts:Email:From` | `Candela <no-reply@localhost>` | sender |
| `Accounts:Email:SmtpHost` / `SmtpPort` | *(empty)* / `587` | SMTP server |
| `Accounts:Email:SmtpTls` | `starttls` | `starttls`, `tls` (implicit, 465), `auto`, `none` |
| `Accounts:Email:SmtpUser` / `SmtpPassword` | *(empty)* | SMTP credentials (environment variables or a secret, never a committed file) |
| `ASPNETCORE_ENVIRONMENT` | `Production` | `Development` enables the outbox log links and non-Secure cookies over http |
| `ASPNETCORE_HTTP_PORTS` / `--urls` | `8080` in the image, `5080` with `dotnet run` | listening port |

### Running locally

```bash
python3 website/build.py --api                    # the site with account forms → website/dist (needs Pillow)
dotnet run --project src/Candela.Accounts         # http://localhost:5080, Development
dotnet test tests/Candela.Accounts.Tests          # ~10 s
python3 website/tests/e2e/test_accounts_e2e.py    # the site + this server in Chromium (Playwright), ~1 min
```

Without `--api` the site is built without accounts (like the GitHub Pages copy): an "accounts live on the main site"
notice instead of forms. The end-to-end test builds the site and the server itself, runs the server in Development
with SQLite in a temporary folder and walks the whole journey in a browser: pricing → Pro yearly → sign-up → email
from the outbox → confirmation → sign-in → dashboard (Free, Pro on the waiting list) → name and language → password →
sign-out → reset by the emailed link → sign-in → export → deletion; every page is checked for console errors and CSP
violations.

Development sends no email: messages land in `data/outbox/*.eml` (repository root) and the server logs their links,
so a sign-up can be finished by following the link from the log. Admin commands use the same configuration:

```bash
dotnet run --project src/Candela.Accounts -- admin users [--csv]
dotnet run --project src/Candela.Accounts -- admin waitlist [--csv]     # names starting with = + - @ are defused for spreadsheets
dotnet run --project src/Candela.Accounts -- admin delete-user <email>
dotnet run --project src/Candela.Accounts -- admin backup <file>
```

### Deploying on a VPS (docker compose)

Requirements: Docker with the compose plugin, ports 80 and 443 open, the domain's A/AAAA record pointing at the server.

```bash
git clone <repository> candela && cd candela/deploy/accounts
cp .env.example .env && nano .env      # CANDELA_DOMAIN, MAIL_FROM, SMTP_*
docker compose up -d --build
docker compose logs -f accounts
```

`src/Candela.Accounts/Dockerfile` is multi-stage: it builds the site (`website/build.py --api --base-url
https://<domain>/`, then `check.py`), publishes the server, and runs it on the ASP.NET Core runtime image as the
non-root `app` user with the data volume at `/data` and `HEALTHCHECK candela-accounts healthcheck`. Caddy
(`deploy/accounts/Caddyfile`) obtains and renews the certificate and proxies to the server; the server trusts
forwarded headers only from the compose network (`172.31.250.0/24`). Owner commands:
`docker compose exec accounts candela-accounts admin waitlist --csv`. Update: `git pull && docker compose up -d --build`.

Use any SMTP service and set SPF and DKIM for the domain. Without `SMTP_HOST` the server keeps emails in
`/data/outbox` and logs a warning (without the links).

### Backups

Everything is one SQLite file. Make a consistent copy while the server runs:

```bash
docker compose exec accounts candela-accounts admin backup /data/backup-$(date +%F).db
docker compose cp accounts:/data/backup-$(date +%F).db ./
```

(or `sqlite3 accounts.db ".backup copy.db"`; do not copy `accounts.db` itself while the server runs — the WAL file
`accounts.db-wal` holds recent writes). Restore: stop `accounts`, put the copy into the volume as `accounts.db`
(removing `-wal` and `-shm`), start it. Keep copies off the server, encrypted: they contain email addresses.

### GDPR notes

* **Stored:** email, name, language, password hash, creation and confirmation dates, plan and waiting list; sessions
  (dates, "remember me", the browser's User-Agent, the id's hash); email links (hashes and dates only); the security
  log (event, time, IP address). No payment data.
* **Retention:** expired sessions are removed hourly, email links 7 days after they expire, log entries after 180 days.
* **Export:** `GET /api/me/export` returns everything above about the user as JSON (no hashes).
* **Deletion:** `DELETE /api/me` with the password (or `admin delete-user`) deletes the account, its sessions, links,
  waiting-list entries and its log entries; an anonymous "account deleted" event remains.
* Only strictly necessary cookies (session, CSRF); no analytics or third-party trackers. Publish terms and a privacy
  policy on the site (registration requires `acceptTerms: true`).

### Enabling payments later

1. Implement `Candela.Accounts.Plans.IPaymentProvider` for Paddle, Stripe or ЮKassa: `BeginCheckoutAsync` creates the
   checkout and returns the provider's page; `HandleWebhookAsync` verifies the provider's signature and returns a
   `PlanChange`.
2. Register it in `AccountsApplication.AddServices` (`services.AddSingleton<IPaymentProvider, …>()`), keys from
   environment variables.
3. Add a webhook endpoint (e.g. `POST /api/payments/webhook`, exempt from CSRF — the provider signs it) that applies the
   `PlanChange` to `users.PlanId`/`Billing` and writes an audit event.
4. Set `"paymentsEnabled": true` in `website/plans.json`. `POST /api/me/plan` for a paid plan then answers
   `{"user", "checkoutUrl"}` and the site sends the browser there. While the flag is false or no provider is
   registered, choosing a paid plan joins its waiting list; `admin waitlist --csv` lists whom to tell when payments
   open.

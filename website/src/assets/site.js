/* Candela website: the one script module of every page.
 *
 * - Language: every text is written twice (lang="ru" / lang="en") and the stylesheet shows the root element's
 *   language; this module switches it, swaps attributes that have a data-en-… twin and remembers the choice.
 * - Marketing pages: the mobile menu, a restrained reveal on scroll, the real-time / path-traced comparison, copy
 *   buttons.
 * - Pricing: the monthly / yearly switch, prices refreshed from GET /api/plans, joining the waiting list.
 * - Account: sign up, sign in, password reset, email confirmation and the dashboard, all over the accounts API
 *   (same origin, JSON, session cookie + CSRF header). The API base comes from <meta name="candela:api">; a site
 *   built without accounts has no such meta, and then nothing here talks to a server.
 */

const doc = document.documentElement;
const meta = (name) => document.querySelector(`meta[name="${name}"]`)?.getAttribute("content") ?? null;
const ROOT = meta("candela:root") ?? "";
const API = meta("candela:api");
const LANG_KEY = "candela-lang";

/* ---------------------------------------------------------------------------------------------------------------
 * Language
 */

/** The page language, "ru" or "en". */
const lang = () => (doc.lang === "en" ? "en" : "ru");

/** Swaps every attribute that has a data-en-… twin; the Russian original is kept in data-ru-…. */
function applyAttributes(scope = document) {
  const en = lang() === "en";
  for (const element of scope.querySelectorAll("*")) {
    for (const attr of Array.from(element.attributes)) {
      if (!attr.name.startsWith("data-en-")) continue;
      const name = attr.name.slice(8);
      if (name === "text") {
        if (!element.hasAttribute("data-ru-text")) element.setAttribute("data-ru-text", element.textContent ?? "");
        element.textContent = en ? attr.value : element.getAttribute("data-ru-text");
        continue;
      }
      if (!element.hasAttribute(`data-ru-${name}`)) element.setAttribute(`data-ru-${name}`, element.getAttribute(name) ?? "");
      element.setAttribute(name, en ? attr.value : element.getAttribute(`data-ru-${name}`) ?? "");
    }
  }
}

/** Switches the page to `next` ("ru" | "en"), remembers it and tells the page modules. */
function setLang(next, remember = true) {
  if (next !== "ru" && next !== "en") return;
  doc.lang = next;
  if (remember) {
    try {
      localStorage.setItem(LANG_KEY, next);
    } catch {
      /* storage blocked: the choice lasts for this page only */
    }
  }
  for (const button of document.querySelectorAll("[data-set-lang]")) {
    button.setAttribute("aria-pressed", String(button.dataset.setLang === next));
  }
  applyAttributes();
  document.dispatchEvent(new CustomEvent("candela:lang", { detail: next }));
}

/** A fragment with both language variants of a text: <span lang="ru">…</span><span lang="en">…</span>. */
function bi(ru, en) {
  const fragment = document.createDocumentFragment();
  for (const [code, text] of [["ru", ru], ["en", en]]) {
    const span = document.createElement("span");
    span.lang = code;
    span.textContent = text;
    fragment.append(span);
  }
  return fragment;
}

/** Replaces the children of `element` with both variants of a message ([ru, en]). */
function say(element, message) {
  if (!element) return;
  element.replaceChildren(bi(message[0], message[1]));
}

/* ---------------------------------------------------------------------------------------------------------------
 * Messages (one place for every text the script writes)
 */

const MESSAGES = {
  invalid_email: ["Проверьте адрес почты — похоже, в нём опечатка.", "Check the email address; it looks mistyped."],
  email_missing: ["Укажите адрес почты.", "Enter your email address."],
  weak_password: [
    "Пароль слишком простой: нужно не меньше 10 символов, не из списка распространённых и не совпадающий с почтой.",
    "This password is too weak: use at least 10 characters, not a common password and not your email address.",
  ],
  password_missing: ["Введите пароль.", "Enter your password."],
  name_required: ["Укажите имя.", "Enter your name."],
  terms_required: [
    "Чтобы создать аккаунт, примите условия использования и политику конфиденциальности.",
    "To create an account, accept the terms of use and the privacy policy.",
  ],
  invalid_token: [
    "Ссылка недействительна: её уже использовали или скопировали не полностью.",
    "This link is not valid: it was used already or not copied in full.",
  ],
  expired_token: ["Срок действия ссылки истёк.", "This link has expired."],
  missing_token: [
    "В ссылке нет кода. Откройте ссылку из письма целиком или запросите новую.",
    "The link has no code. Open the whole link from the email or ask for a new one.",
  ],
  invalid_credentials: ["Неверная почта или пароль.", "Wrong email or password."],
  wrong_password: ["Неверный пароль.", "Wrong password."],
  wrong_current_password: ["Текущий пароль неверен.", "The current password is wrong."],
  email_not_verified: [
    "Сначала подтвердите почту: откройте ссылку из письма, которое мы отправили при регистрации.",
    "Confirm your email first: open the link in the message we sent when you signed up.",
  ],
  unauthenticated: ["Сеанс завершился. Войдите снова.", "Your session has ended. Please sign in again."],
  csrf: [
    "Страница устарела. Обновите её и попробуйте снова.",
    "This page is out of date. Reload it and try again.",
  ],
  network: [
    "Нет связи с сервером. Проверьте интернет и попробуйте снова.",
    "Cannot reach the server. Check your connection and try again.",
  ],
  server: [
    "Сервер не смог выполнить запрос. Попробуйте чуть позже.",
    "The server could not handle the request. Please try again a little later.",
  ],
  unknown: ["Что-то пошло не так. Попробуйте снова.", "Something went wrong. Please try again."],
  resent: ["Письмо отправлено ещё раз.", "The email is sent again."],
  saved: ["Сохранено.", "Saved."],
  password_changed: [
    "Пароль изменён. Остальные сеансы завершены.",
    "Password changed. Your other sessions have ended.",
  ],
  export_busy: ["Готовим файл…", "Preparing the file…"],
  export_done: ["Файл сохранён в загрузки.", "The file is saved to your downloads."],
  copied: ["Скопировано.", "Copied."],
  copy_select: ["Выделено — нажмите Ctrl+C.", "Selected; press Ctrl+C."],
  joined: ["Вы в очереди. Когда откроется оплата, мы напишем.", "You are on the waiting list. We will email you when payments open."],
  join_failed: [
    "Не удалось встать в очередь. Выберите тариф ещё раз на странице тарифов.",
    "Joining the waiting list did not work. Choose the plan again on the pricing page.",
  ],
  your_plan: ["Ваш тариф", "Your plan"],
  on_list: ["В очереди", "On the list"],
};

/** The error codes of the API contract (and of this client) that have their own message. */
const ERROR_CODES = new Set([
  "invalid_email",
  "weak_password",
  "name_required",
  "terms_required",
  "invalid_token",
  "expired_token",
  "invalid_credentials",
  "email_not_verified",
  "unauthenticated",
  "csrf",
  "network",
]);

/** The message for an API error, with the wait time of a rate limit. */
function errorMessage(error, overrides = {}) {
  const code = error?.code ?? "unknown";
  if (overrides[code]) return MESSAGES[overrides[code]] ?? overrides[code];
  if (code === "rate_limited") {
    const minutes = Math.max(1, Math.ceil((error.retryAfter ?? 60) / 60));
    return [
      `Слишком много попыток. Подождите ${minutes} мин и попробуйте снова.`,
      `Too many attempts. Wait ${minutes} min and try again.`,
    ];
  }
  if (ERROR_CODES.has(code)) return MESSAGES[code];
  // An error code this page does not know (or none): say what the HTTP status means.
  return error?.status >= 500 ? MESSAGES.server : MESSAGES.unknown;
}

/* ---------------------------------------------------------------------------------------------------------------
 * Accounts API client
 */

/** An API failure: `code` is the API's error code, "network" or "http_error"; `status` the HTTP status (0 offline). */
class ApiError extends Error {
  constructor(code, status, retryAfter = null) {
    super(code);
    this.code = code;
    this.status = status;
    this.retryAfter = retryAfter;
  }
}

const readCookie = (name) => {
  const match = document.cookie.split(/;\s*/).find((part) => part.startsWith(`${name}=`));
  return match ? decodeURIComponent(match.slice(name.length + 1)) : null;
};

async function ensureCsrf(force = false) {
  if (!force && readCookie("candela_csrf")) return;
  try {
    await fetch(`${API}/csrf`, { credentials: "same-origin", cache: "no-store" });
  } catch {
    throw new ApiError("network", 0);
  }
}

/**
 * Calls the accounts API. Resolves with the parsed JSON body (null for 204), or with the Response itself when
 * `raw` is set; rejects with an ApiError. A POST/PATCH/DELETE carries the CSRF header and is retried once when the
 * server says the token is stale.
 */
async function api(method, path, body = undefined, { raw = false, retried = false } = {}) {
  if (!API) throw new ApiError("network", 0);
  const unsafe = method !== "GET";
  if (unsafe) await ensureCsrf();
  const headers = { Accept: "application/json" };
  if (unsafe) headers["X-CSRF-Token"] = readCookie("candela_csrf") ?? "";
  if (body !== undefined) headers["Content-Type"] = "application/json";
  let response;
  try {
    response = await fetch(`${API}${path}`, {
      method,
      headers,
      credentials: "same-origin",
      cache: "no-store",
      body: body === undefined ? undefined : JSON.stringify(body),
    });
  } catch {
    throw new ApiError("network", 0);
  }
  if (response.ok && raw) return response;
  let data = null;
  if (response.status !== 204) {
    const text = await response.text().catch(() => "");
    try {
      data = text ? JSON.parse(text) : null;
    } catch {
      data = null;
    }
  }
  if (response.ok) return data;
  const code = data && typeof data.error === "string" ? data.error : "http_error";
  if (code === "csrf" && unsafe && !retried) {
    await ensureCsrf(true);
    return api(method, path, body, { raw, retried: true });
  }
  const retryAfter = Number.parseInt(response.headers.get("Retry-After") ?? "", 10);
  throw new ApiError(code, response.status, Number.isFinite(retryAfter) ? retryAfter : null);
}

let mePromise = null;
/** The signed-in user, or null; fetched once per page. Rejects only when the server cannot be reached. */
function currentUser(refresh = false) {
  if (!API) return Promise.resolve(null);
  if (!mePromise || refresh) {
    mePromise = api("GET", "/me")
      .then((data) => (data && data.user ? data.user : null))
      .catch((error) => {
        if (error.status === 401) return null;
        throw error;
      });
  }
  return mePromise;
}

/** Shows the signed-in user's name in the global navigation. */
function showAccountInNav(user) {
  for (const link of document.querySelectorAll("[data-account-link]")) {
    const name = link.querySelector("[data-account-name]");
    const signin = link.querySelector("[data-account-signin]");
    if (!name || !signin) continue;
    if (user) {
      const first = String(user.name || user.email || "").trim().split(/\s+/)[0] || "—";
      const avatar = document.createElement("span");
      avatar.className = "avatar";
      avatar.setAttribute("aria-hidden", "true");
      avatar.textContent = first.charAt(0).toUpperCase();
      name.replaceChildren(avatar, document.createTextNode(first));
      name.hidden = false;
      signin.hidden = true;
      link.setAttribute("href", `${ROOT}account/`);
    } else {
      name.hidden = true;
      signin.hidden = false;
    }
  }
}

/* ---------------------------------------------------------------------------------------------------------------
 * Small helpers
 */

let toastTimer = 0;
function toast(message) {
  const element = document.querySelector("[data-toast]");
  if (!element) return;
  say(element, message);
  element.dataset.show = "true";
  clearTimeout(toastTimer);
  toastTimer = window.setTimeout(() => {
    element.dataset.show = "false";
  }, 5200);
}

const EMAIL = /^[^\s@]+@[^\s@]+\.[^\s@]+$/;
const query = new URLSearchParams(window.location.search);
const PLAN_IDS = ["free", "pro", "studio"];
const BILLINGS = ["monthly", "yearly"];

/** Reads the embedded plans (<script type="application/json" id="plans-data">). */
function embeddedPlans() {
  const element = document.getElementById("plans-data");
  if (!element) return null;
  try {
    return validPlans(JSON.parse(element.textContent ?? ""));
  } catch {
    return null;
  }
}

/** The plans document if it has the expected shape, else null (a malformed /api/plans never breaks the page). */
function validPlans(data) {
  if (!data || typeof data !== "object" || !Array.isArray(data.plans)) return null;
  const discount = Number(data.yearlyDiscountPercent);
  if (!Number.isFinite(discount) || discount < 0 || discount >= 100) return null;
  for (const plan of data.plans) {
    if (!plan || !PLAN_IDS.includes(plan.id) || !Number.isFinite(Number(plan.monthly)) || Number(plan.monthly) < 0) return null;
    if (!plan.name || typeof plan.name.ru !== "string" || typeof plan.name.en !== "string") return null;
  }
  return data;
}

function planName(plans, id) {
  const plan = plans?.plans.find((p) => p.id === id);
  return plan ? [plan.name.ru, plan.name.en] : [id, id];
}

const BILLING_TEXT = { monthly: ["помесячно", "monthly"], yearly: ["за год", "yearly"] };

/** Money in both languages: "23,20 €" / "€23.20" (no decimals for whole euros). */
function money(value, currency = "EUR") {
  const whole = Math.abs(value - Math.round(value)) < 0.005;
  const options = { style: "currency", currency, minimumFractionDigits: whole ? 0 : 2, maximumFractionDigits: 2 };
  return [new Intl.NumberFormat("ru-RU", options).format(value), new Intl.NumberFormat("en-IE", options).format(value)];
}

function formatDate(iso) {
  const date = new Date(iso);
  if (Number.isNaN(date.getTime())) return ["—", "—"];
  const options = { day: "numeric", month: "long", year: "numeric" };
  return [new Intl.DateTimeFormat("ru-RU", options).format(date), new Intl.DateTimeFormat("en-GB", options).format(date)];
}

/**
 * After signing in (or when a signed-in visitor opens a sign-in or sign-up link that names a paid plan): puts the
 * account on the waiting list of the plan in ?plan=pro|studio&billing=… and opens the dashboard, which says whether
 * that worked. Resolves to false when the address names no paid plan (nothing was done).
 */
async function joinRequestedPlan() {
  const plan = query.get("plan");
  if (plan !== "pro" && plan !== "studio") return false;
  const billing = BILLINGS.includes(query.get("billing")) ? query.get("billing") : "monthly";
  const joined = await api("POST", "/me/plan", { plan, billing }).then(
    () => true,
    () => false,
  );
  window.location.assign(`${ROOT}account/?${joined ? "joined" : "join_failed"}=${plan}`);
  return true;
}

/** A link inside the site for a `next` parameter; anything else (another site, a scheme) falls back to the account. */
function safeNext(value) {
  const allowed = { account: "account/", pricing: "pricing/", download: "download/" };
  return `${ROOT}${allowed[value] ?? "account/"}`;
}

/* ---------------------------------------------------------------------------------------------------------------
 * Marketing pages
 */

function initNavigation() {
  const bar = document.querySelector("[data-gn]");
  const toggle = document.querySelector("[data-gn-toggle]");
  if (!bar || !toggle) return;
  const close = () => {
    bar.dataset.open = "false";
    toggle.setAttribute("aria-expanded", "false");
  };
  toggle.addEventListener("click", () => {
    const open = bar.dataset.open !== "true";
    bar.dataset.open = String(open);
    toggle.setAttribute("aria-expanded", String(open));
  });
  document.addEventListener("keydown", (event) => {
    if (event.key === "Escape" && bar.dataset.open === "true") {
      close();
      toggle.focus();
    }
  });
  for (const link of bar.querySelectorAll(".gn-links a")) link.addEventListener("click", close);
  window.matchMedia("(min-width: 834px)").addEventListener("change", close);
}

/** Fades sections in as they scroll into view; content is visible without the script and with reduced motion. */
function initReveal() {
  const items = document.querySelectorAll(".reveal");
  if (!items.length || !("IntersectionObserver" in window)) return;
  if (window.matchMedia("(prefers-reduced-motion: reduce)").matches) return;
  const viewport = window.innerHeight;
  // Whatever is already on screen stays put; only what is below the fold waits for the scroll.
  for (const item of items) {
    if (item.getBoundingClientRect().top < viewport * 0.92) item.classList.add("in");
  }
  doc.classList.add("motion");
  const observer = new IntersectionObserver(
    (entries) => {
      for (const entry of entries) {
        if (entry.isIntersecting) {
          entry.target.classList.add("in");
          observer.unobserve(entry.target);
        }
      }
    },
    { rootMargin: "0px 0px -8% 0px", threshold: 0.08 },
  );
  for (const item of items) if (!item.classList.contains("in")) observer.observe(item);
  // Printing, or a jump to an anchor far below: show everything.
  window.addEventListener("beforeprint", () => items.forEach((item) => item.classList.add("in")));
}

function initCompare() {
  for (const block of document.querySelectorAll("[data-compare]")) {
    const stage = block.querySelector(".compare-stage");
    const buttons = block.querySelectorAll("[data-compare-show]");
    for (const button of buttons) {
      button.addEventListener("click", () => {
        stage.dataset.show = button.dataset.compareShow;
        for (const other of buttons) other.setAttribute("aria-pressed", String(other === button));
      });
    }
  }
}

function initCopy() {
  for (const button of document.querySelectorAll("[data-copy]")) {
    button.addEventListener("click", async () => {
      const source = document.querySelector(button.dataset.copy);
      const state = button.closest(".sha")?.querySelector("[data-copy-state]");
      if (!source) return;
      const text = source.textContent.trim();
      try {
        await navigator.clipboard.writeText(text);
        say(state, MESSAGES.copied);
      } catch {
        const range = document.createRange();
        range.selectNodeContents(source);
        const selection = window.getSelection();
        selection.removeAllRanges();
        selection.addRange(range);
        say(state, MESSAGES.copy_select);
      }
    });
  }
}

/* ---------------------------------------------------------------------------------------------------------------
 * Billing switches (pricing page and sign-up form)
 */

function initBillingSwitch(group, onChange) {
  const buttons = Array.from(group.querySelectorAll("[data-billing]"));
  const select = (billing, focus = false) => {
    for (const button of buttons) {
      const on = button.dataset.billing === billing;
      button.setAttribute("aria-checked", String(on));
      button.tabIndex = on ? 0 : -1;
      if (on && focus) button.focus();
    }
    onChange(billing);
  };
  for (const button of buttons) {
    button.addEventListener("click", () => select(button.dataset.billing));
    button.addEventListener("keydown", (event) => {
      if (!["ArrowLeft", "ArrowRight", "ArrowUp", "ArrowDown"].includes(event.key)) return;
      event.preventDefault();
      const index = buttons.indexOf(button);
      const step = event.key === "ArrowLeft" || event.key === "ArrowUp" ? -1 : 1;
      select(buttons[(index + step + buttons.length) % buttons.length].dataset.billing, true);
    });
  }
  return select;
}

/* ---------------------------------------------------------------------------------------------------------------
 * Pricing page
 */

const CHECK_SVG =
  '<svg viewBox="0 0 20 20" aria-hidden="true" focusable="false"><path d="M4.5 10.5l3.5 3.5 7.5-8" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round"/></svg>';

/** Builds one plan's price block (both billing periods) — the same markup build.py writes. */
function priceBlock(plan, plans) {
  const discount = Number(plans.yearlyDiscountPercent) / 100;
  const monthly = Number(plan.monthly);
  const yearlyMonth = Math.round(monthly * (1 - discount) * 100) / 100;
  const yearly = Math.round(monthly * 12 * (1 - discount) * 100) / 100;
  const saving = Math.round((monthly * 12 - yearly) * 100) / 100;
  const wrap = document.createDocumentFragment();
  for (const billing of BILLINGS) {
    const price = document.createElement("div");
    price.className = "price";
    price.dataset.when = billing;
    const value = document.createElement("span");
    value.className = "price-value";
    value.append(bi(...money(billing === "monthly" ? monthly : yearlyMonth, plans.currency)));
    const unit = document.createElement("span");
    unit.className = "price-unit";
    unit.append(bi("/мес.", "/mo"));
    price.append(value, unit);
    const note = document.createElement("p");
    note.className = "price-note";
    note.dataset.when = billing;
    if (monthly === 0) {
      note.append(bi("Скачайте и работайте — аккаунт не обязателен.", "Download and work; no account required."));
    } else if (billing === "monthly") {
      note.append(bi("при помесячной оплате", "billed monthly"));
    } else {
      const [ruY, enY] = money(yearly, plans.currency);
      const [ruS, enS] = money(saving, plans.currency);
      note.append(bi(`${ruY} в год — экономия ${ruS}`, `${enY} a year — you save ${enS}`));
    }
    wrap.append(price, note);
  }
  return wrap;
}

/** Re-renders the plan cards and the comparison table from a plans document (from /api/plans). */
function renderPricing(plans) {
  const cards = document.querySelector("[data-plans]");
  if (cards) {
    for (const plan of plans.plans) {
      const card = cards.querySelector(`[data-plan="${plan.id}"]`);
      if (!card) continue;
      card.querySelector("h2")?.replaceChildren(bi(plan.name.ru, plan.name.en));
      if (plan.tagline) card.querySelector(".plan-tagline")?.replaceChildren(bi(plan.tagline.ru, plan.tagline.en));
      for (const old of card.querySelectorAll(".price, .price-note")) old.remove();
      card.querySelector(".plan-tagline")?.after(priceBlock(plan, plans));
      const list = card.querySelector(".plan-features");
      if (list && Array.isArray(plan.features)) {
        list.replaceChildren(
          ...plan.features
            .filter((f) => f && typeof f.ru === "string" && typeof f.en === "string")
            .map((feature) => {
              const item = document.createElement("li");
              item.innerHTML = CHECK_SVG;
              const text = document.createElement("span");
              text.append(bi(feature.ru, feature.en));
              item.append(text);
              return item;
            }),
        );
      }
    }
  }
}

function initPricing() {
  const cards = document.querySelector("[data-plans]");
  if (!cards) return;
  let plans = embeddedPlans();
  let billing = BILLINGS.includes(query.get("billing")) ? query.get("billing") : "monthly";
  let user = null;

  const actions = Array.from(cards.querySelectorAll("[data-plan-action]"));
  const updateButtons = () => {
    for (const action of actions) {
      const id = action.dataset.planAction;
      const status = action.parentElement.querySelector("[data-plan-status]");
      if (action.tagName === "A") {
        try {
          const url = new URL(action.getAttribute("href"), window.location.href);
          url.searchParams.set("plan", id);
          if (id === "free") url.searchParams.delete("billing");
          else url.searchParams.set("billing", billing);
          action.setAttribute("href", url.origin === window.location.origin ? url.pathname + url.search : url.href);
        } catch {
          /* an unparsable href stays as built */
        }
      }
      if (!user) continue;
      const entry = (user.waitlist ?? []).find((w) => w.plan === id);
      const label = action.querySelector("[data-label]");
      if (id === "free") {
        if (user.plan?.id === "free") {
          say(label, MESSAGES.your_plan);
          action.setAttribute("aria-disabled", "true");
        }
      } else if (entry && entry.billing === billing) {
        say(label, MESSAGES.on_list);
        action.setAttribute("aria-disabled", "true");
      } else {
        action.removeAttribute("aria-disabled");
        label?.replaceChildren(bi(label.dataset.ru ?? "", label.dataset.en ?? ""));
      }
      // The waiting-list line under the button follows the entry and the chosen period (an error stays put).
      if (id !== "free" && status && !status.classList.contains("err")) {
        const other = entry && BILLING_TEXT[entry.billing] ? BILLING_TEXT[entry.billing] : null;
        if (!entry) status.replaceChildren();
        else if (entry.billing === billing) say(status, [`Вы в очереди: ${other[0]}.`, `On the list: ${other[1]}.`]);
        else if (other) {
          say(status, [
            `Вы в очереди: ${other[0]}. Кнопка выше переключит на «${BILLING_TEXT[billing][0]}».`,
            `On the list: ${other[1]}. The button above switches it to ${BILLING_TEXT[billing][1]}.`,
          ]);
        }
      }
    }
  };

  const switchGroup = document.querySelector("[data-billing-switch]");
  if (switchGroup) {
    const select = initBillingSwitch(switchGroup, (value) => {
      billing = value;
      cards.dataset.billing = value;
      updateButtons();
    });
    select(billing);
  }

  for (const action of actions) {
    const label = action.querySelector("[data-label]");
    if (label) {
      label.dataset.ru = label.querySelector('[lang="ru"]')?.textContent ?? "";
      label.dataset.en = label.querySelector('[lang="en"]')?.textContent ?? "";
    }
    action.addEventListener("click", async (event) => {
      if (action.getAttribute("aria-disabled") === "true") {
        event.preventDefault();
        return;
      }
      if (!user || action.dataset.planAction === "free") return; // a plain link: sign up with the plan preselected
      event.preventDefault();
      const status = action.parentElement.querySelector("[data-plan-status]");
      status.classList.remove("err");
      action.setAttribute("aria-busy", "true");
      try {
        const data = await api("POST", "/me/plan", { plan: action.dataset.planAction, billing });
        if (data?.user) user = data.user;
        say(status, MESSAGES.joined);
        toast(MESSAGES.joined);
      } catch (error) {
        if (error.status === 401) {
          window.location.assign(`${ROOT}account/signin/?next=pricing&plan=${action.dataset.planAction}&billing=${billing}`);
          return;
        }
        status.classList.add("err");
        say(status, errorMessage(error));
      } finally {
        action.removeAttribute("aria-busy");
        updateButtons();
      }
    });
  }

  if (API) {
    api("GET", "/plans")
      .then((fresh) => {
        const valid = validPlans(fresh);
        if (valid && JSON.stringify(valid.plans) !== JSON.stringify(plans?.plans)) {
          plans = valid;
          renderPricing(valid);
          applyAttributes(cards);
        }
      })
      .catch(() => {
        /* the built-in prices stay */
      });
    currentUser()
      .then((found) => {
        user = found;
        updateButtons();
      })
      .catch(() => {
        /* offline: the buttons stay plain sign-up links */
      });
  }
}

/* ---------------------------------------------------------------------------------------------------------------
 * Account pages
 */

/** Live password rules under a new-password field. */
function initPasswordRules(input) {
  const list = document.getElementById(input.dataset.passwordRules);
  if (!list) return () => true;
  const emailField = input.dataset.emailField ? document.getElementById(input.dataset.emailField) : null;
  const common = new Set(
    ("1234567890 12345678910 0123456789 qwertyuiop qwertyuiop1 1q2w3e4r5t 1qaz2wsx3edc password12 password123 " +
      "password1234 passw0rd123 iloveyou12 qwerty1234 qwerty12345 123qweasdzxc aaaaaaaaaa 1111111111 0987654321 " +
      "йцукенгшщз пароль1234 пароль12345")
      .split(" "),
  );
  const check = (touched) => {
    const value = input.value;
    const email = (emailField?.value || input.form?.querySelector("[data-user-email-field]")?.value || "").trim().toLowerCase();
    const results = {
      length: value.length >= 10,
      email: value.length > 0 && (!email || value.trim().toLowerCase() !== email),
      common: value.length > 0 && !common.has(value.toLowerCase()),
    };
    for (const item of list.querySelectorAll("[data-rule]")) {
      const ok = results[item.dataset.rule];
      if (ok) item.dataset.ok = "true";
      else if (touched && value.length > 0) item.dataset.ok = "false";
      else item.removeAttribute("data-ok");
    }
    return results.length && results.email && results.common;
  };
  input.addEventListener("input", () => check(false));
  input.addEventListener("blur", () => check(true));
  emailField?.addEventListener("input", () => check(false));
  return () => check(true);
}

function initRevealButtons(scope) {
  for (const button of scope.querySelectorAll("[data-reveal]")) {
    const input = document.getElementById(button.dataset.reveal);
    if (!input) continue;
    button.addEventListener("click", () => {
      const show = input.type === "password";
      input.type = show ? "text" : "password";
      button.setAttribute("aria-pressed", String(show));
      button.replaceChildren(show ? bi("Скрыть", "Hide") : bi("Показать", "Show"));
    });
  }
}

/** Form plumbing: field values, errors, busy state. */
class Form {
  constructor(form) {
    this.form = form;
    this.fieldset = form.querySelector("[data-ready]");
    this.errorBox = form.querySelector("[data-form-error]");
    this.submit = form.querySelector('[type="submit"]');
    this.fieldset?.removeAttribute("disabled");
  }

  value(name) {
    const field = this.form.elements.namedItem(name);
    if (!field) return "";
    if (field.type === "checkbox") return field.checked;
    return field.value;
  }

  field(name) {
    return this.form.elements.namedItem(name);
  }

  clear() {
    if (this.errorBox) this.errorBox.hidden = true;
    for (const element of this.form.querySelectorAll("[data-field-error]")) {
      element.hidden = true;
      element.replaceChildren();
    }
    for (const element of this.form.querySelectorAll('[aria-invalid="true"]')) element.removeAttribute("aria-invalid");
  }

  fieldError(name, message) {
    const slot = this.form.querySelector(`[data-field-error="${name}"]`);
    const field = this.field(name);
    if (!slot) return this.error(message);
    say(slot, message);
    slot.hidden = false;
    if (field && field.setAttribute) {
      field.setAttribute("aria-invalid", "true");
      if (!slot.id) slot.id = `${this.form.dataset.form}-${name}-error`;
      field.setAttribute("aria-errormessage", slot.id);
      field.focus();
    }
    return undefined;
  }

  error(message, extra = null) {
    if (!this.errorBox) return;
    const box = this.errorBox.querySelector("[data-msg]");
    const text = document.createElement("p");
    text.append(bi(message[0], message[1]));
    box.replaceChildren(text);
    if (extra) box.append(extra);
    this.errorBox.hidden = false;
    this.errorBox.focus();
  }

  busy(on) {
    if (!this.submit) return;
    this.submit.disabled = on;
    this.submit.setAttribute("aria-busy", String(on));
    const spinner = this.submit.querySelector(".spinner");
    if (on && !spinner) {
      const element = document.createElement("span");
      element.className = "spinner";
      element.setAttribute("aria-hidden", "true");
      this.submit.prepend(element);
    } else if (!on && spinner) {
      spinner.remove();
    }
  }
}

/** Shows one step (data-step) of a view and moves the focus to its heading. */
function showStep(view, step) {
  for (const element of view.querySelectorAll("[data-step]")) element.hidden = element.dataset.step !== step;
  const focus = view.querySelector(`[data-step="${step}"] [data-focus]`);
  focus?.focus();
}

/** Reads the one-time token of an email link (?token= or #token=) and removes it from the address bar. */
function takeToken() {
  const hash = new URLSearchParams(window.location.hash.slice(1));
  const token = query.get("token") || hash.get("token") || "";
  if (token) {
    try {
      window.history.replaceState(null, "", window.location.pathname);
    } catch {
      /* the address keeps the token; harmless */
    }
  }
  return token.trim();
}

const remembered = {
  get() {
    try {
      return sessionStorage.getItem("candela-email") ?? "";
    } catch {
      return "";
    }
  },
  set(value) {
    try {
      sessionStorage.setItem("candela-email", value);
    } catch {
      /* storage blocked */
    }
  },
};

function resendButton(email) {
  const button = document.createElement("button");
  button.type = "button";
  button.className = "linklike";
  button.append(bi("Отправить письмо ещё раз", "Send the email again"));
  button.addEventListener("click", async () => {
    button.disabled = true;
    try {
      await api("POST", "/auth/resend", { email });
      button.replaceChildren(bi(MESSAGES.resent[0], MESSAGES.resent[1]));
    } catch (error) {
      button.disabled = false;
      toast(errorMessage(error));
    }
  });
  return button;
}

function initSignin(view) {
  const element = view.querySelector('[data-form="signin"]');
  const form = new Form(element);
  if (remembered.get()) form.field("email").value = remembered.get();
  element.addEventListener("submit", async (event) => {
    event.preventDefault();
    form.clear();
    const email = String(form.value("email")).trim();
    const password = String(form.value("password"));
    if (!email) return form.error(MESSAGES.email_missing);
    if (!password) return form.error(MESSAGES.password_missing);
    remembered.set(email);
    form.busy(true);
    try {
      await api("POST", "/auth/login", { email, password, remember: Boolean(form.value("remember")) });
      if (await joinRequestedPlan()) return;
      window.location.assign(safeNext(query.get("next")));
    } catch (error) {
      form.busy(false);
      if (error.code === "invalid_credentials") {
        form.field("password").value = "";
        form.error(MESSAGES.invalid_credentials);
      } else if (error.code === "email_not_verified") {
        form.error(MESSAGES.email_not_verified, resendButton(email));
      } else {
        form.error(errorMessage(error));
      }
    }
  });
}

function initSignup(view) {
  const element = view.querySelector('[data-form="signup"]');
  const form = new Form(element);
  const rules = initPasswordRules(form.field("password"));
  const plans = embeddedPlans();
  const hint = view.querySelector("[data-plan-hint]");
  const billingGroup = view.querySelector("[data-signup-billing]");
  let plan = PLAN_IDS.includes(query.get("plan")) ? query.get("plan") : "free";
  let billing = BILLINGS.includes(query.get("billing")) ? query.get("billing") : "monthly";

  const describe = () => {
    billingGroup.hidden = plan === "free";
    if (plan === "free") {
      say(hint, [
        "Free: редактор и реалтайм-рендер. Тариф можно сменить в любой момент.",
        "Free: the editor and the real-time renderer. You can change the plan at any time.",
      ]);
    } else {
      const [ru, en] = planName(plans, plan);
      say(hint, [
        `Вы встанете в очередь на ${ru} (${BILLING_TEXT[billing][0]}). Оплата откроется позже; до тех пор действует Free, а в превью доступны все функции.`,
        `You will join the waiting list for ${en} (${BILLING_TEXT[billing][1]}). Payments open later; until then Free applies, and the preview has every feature.`,
      ]);
    }
  };
  for (const radio of view.querySelectorAll('input[name="plan"]')) {
    radio.checked = radio.value === plan;
    radio.addEventListener("change", () => {
      plan = radio.value;
      describe();
    });
  }
  const pick = view.querySelector("[data-plan-pick]");
  const selectBilling = initBillingSwitch(billingGroup, (value) => {
    billing = value;
    if (pick) pick.dataset.billing = value; // the picker shows the price per month of the chosen period
    describe();
  });
  selectBilling(billing);

  let sentTo = "";
  element.addEventListener("submit", async (event) => {
    event.preventDefault();
    form.clear();
    const name = String(form.value("name")).trim();
    const email = String(form.value("email")).trim();
    const password = String(form.value("password"));
    if (!name) return form.fieldError("name", MESSAGES.name_required);
    if (!email) return form.fieldError("email", MESSAGES.email_missing);
    if (!EMAIL.test(email)) return form.fieldError("email", MESSAGES.invalid_email);
    if (!rules()) return form.fieldError("password", MESSAGES.weak_password);
    if (!form.value("acceptTerms")) return form.fieldError("acceptTerms", MESSAGES.terms_required);
    const body = { email, password, name, lang: lang(), plan, acceptTerms: true };
    if (plan !== "free") body.billing = billing;
    form.busy(true);
    try {
      await api("POST", "/auth/register", body);
      sentTo = email;
      remembered.set(email);
      for (const slot of view.querySelectorAll("[data-sent-email]")) slot.textContent = email;
      showStep(view, "sent");
    } catch (error) {
      const fieldOf = { invalid_email: "email", weak_password: "password", name_required: "name", terms_required: "acceptTerms" };
      if (fieldOf[error.code]) form.fieldError(fieldOf[error.code], errorMessage(error));
      else form.error(errorMessage(error));
    } finally {
      form.busy(false);
    }
  });

  const resend = view.querySelector('[data-action="resend"]');
  const state = view.querySelector("[data-step=sent] [data-resend-state]");
  resend?.addEventListener("click", async () => {
    resend.disabled = true;
    try {
      await api("POST", "/auth/resend", { email: sentTo });
      say(state, MESSAGES.resent);
    } catch (error) {
      say(state, errorMessage(error));
    }
    window.setTimeout(() => {
      resend.disabled = false;
    }, 30000);
  });
}

function initForgot(view) {
  const element = view.querySelector('[data-form="forgot"]');
  const form = new Form(element);
  if (remembered.get()) form.field("email").value = remembered.get();
  element.addEventListener("submit", async (event) => {
    event.preventDefault();
    form.clear();
    const email = String(form.value("email")).trim();
    if (!email) return form.fieldError("email", MESSAGES.email_missing);
    if (!EMAIL.test(email)) return form.fieldError("email", MESSAGES.invalid_email);
    form.busy(true);
    try {
      await api("POST", "/auth/forgot", { email });
      remembered.set(email);
      for (const slot of view.querySelectorAll("[data-sent-email]")) slot.textContent = email;
      showStep(view, "sent");
    } catch (error) {
      form.error(errorMessage(error));
    } finally {
      form.busy(false);
    }
  });
}

function badLink(view, message) {
  say(view.querySelector("[data-step=bad-link] [data-bad-link-msg]"), message);
  showStep(view, "bad-link");
}

function initReset(view) {
  const token = takeToken();
  if (!token) {
    badLink(view, MESSAGES.missing_token);
    return;
  }
  const element = view.querySelector('[data-form="reset"]');
  const form = new Form(element);
  const rules = initPasswordRules(form.field("password"));
  element.addEventListener("submit", async (event) => {
    event.preventDefault();
    form.clear();
    if (!rules()) return form.fieldError("password", MESSAGES.weak_password);
    form.busy(true);
    try {
      await api("POST", "/auth/reset", { token, password: String(form.value("password")) });
      mePromise = null;
      showAccountInNav(null);
      showStep(view, "done");
    } catch (error) {
      if (error.code === "invalid_token" || error.code === "expired_token") badLink(view, errorMessage(error));
      else if (error.code === "weak_password") form.fieldError("password", errorMessage(error));
      else form.error(errorMessage(error));
    } finally {
      form.busy(false);
    }
  });
}

function initVerify(view) {
  const element = view.querySelector('[data-form="resend"]');
  const form = new Form(element);
  if (remembered.get()) form.field("email").value = remembered.get();
  element.addEventListener("submit", async (event) => {
    event.preventDefault();
    form.clear();
    const email = String(form.value("email")).trim();
    if (!EMAIL.test(email)) return form.fieldError("email", email ? MESSAGES.invalid_email : MESSAGES.email_missing);
    form.busy(true);
    try {
      await api("POST", "/auth/resend", { email });
      say(element.querySelector("[data-resend-state]"), [
        `Если ${email} ждёт подтверждения, новая ссылка уже в пути.`,
        `If ${email} is waiting for confirmation, a new link is on its way.`,
      ]);
    } catch (error) {
      form.error(errorMessage(error));
    } finally {
      form.busy(false);
    }
  });

  const token = takeToken();
  if (!token) {
    badLink(view, MESSAGES.missing_token);
    return;
  }
  const confirm = () => {
    showStep(view, "loading");
    api("POST", "/auth/verify", { token })
      .then(() => showStep(view, "done"))
      .catch((error) => {
        if (error.code === "invalid_token" || error.code === "expired_token") {
          badLink(view, errorMessage(error));
          return;
        }
        // Offline, rate limited or a server fault: the link itself may be fine, so offer to try it again.
        say(view.querySelector("[data-step=retry] [data-retry-msg]"), errorMessage(error));
        showStep(view, "retry");
      });
  };
  view.querySelector('[data-step=retry] [data-action="retry"]')?.addEventListener("click", confirm);
  confirm();
}

function initDashboard(view) {
  const states = view.querySelectorAll("[data-dash-state]");
  const setState = (name) => {
    for (const element of states) element.hidden = element.dataset.dashState !== name;
  };
  const plans = embeddedPlans();
  let user = null;

  const render = () => {
    if (!user) return;
    const put = (key, value) => {
      for (const slot of view.querySelectorAll(`[data-user="${key}"]`)) {
        if (Array.isArray(value)) say(slot, value);
        else slot.textContent = value;
      }
    };
    put("name", user.name || user.email);
    put("email", user.email);
    put("createdAt", formatDate(user.createdAt));
    put("plan", planName(plans, user.plan?.id ?? "free"));
    put("billing", user.plan?.billing ? BILLING_TEXT[user.plan.billing] ?? ["", ""] : ["", ""]);
    const verified = view.querySelector("[data-user-verified]");
    if (verified) {
      verified.className = user.emailVerified ? "badge ok" : "badge warn";
      say(verified, user.emailVerified ? ["подтверждена", "confirmed"] : ["не подтверждена", "not confirmed"]);
    }
    const list = view.querySelector("[data-waitlist]");
    const entries = Array.isArray(user.waitlist) ? user.waitlist : [];
    list.replaceChildren(
      ...entries.map((entry) => {
        const item = document.createElement("li");
        const left = document.createElement("span");
        const [ruName, enName] = planName(plans, entry.plan);
        const [ruBilling, enBilling] = BILLING_TEXT[entry.billing] ?? ["", ""];
        const [ruDate, enDate] = formatDate(entry.createdAt);
        left.append(bi(`${ruName} · ${ruBilling}`, `${enName} · ${enBilling}`));
        const right = document.createElement("span");
        right.className = "small";
        right.append(bi(`с ${ruDate} · ждёт оплаты`, `since ${enDate} · awaiting payments`));
        item.append(left, right);
        return item;
      }),
    );
    view.querySelector("[data-waitlist-empty]").hidden = entries.length > 0;
    const profile = view.querySelector('[data-form="profile"]');
    profile.elements.namedItem("name").value = user.name ?? "";
    profile.elements.namedItem("lang").value = user.lang === "en" ? "en" : "ru";
    const hidden = view.querySelector("[data-user-email-field]");
    if (hidden) hidden.value = user.email ?? "";
    showAccountInNav(user);
  };

  const load = async () => {
    setState("loading");
    try {
      user = await currentUser(true);
    } catch (error) {
      say(view.querySelector("[data-dash-error]"), errorMessage(error));
      setState("error");
      return;
    }
    if (!user) {
      window.location.replace(`${ROOT}account/signin/?next=account`);
      return;
    }
    render();
    setState("ready");
    const joined = query.get("joined");
    if (joined === "pro" || joined === "studio") toast(MESSAGES.joined);
    const failed = query.get("join_failed");
    if (failed === "pro" || failed === "studio") toast(MESSAGES.join_failed);
    if (joined || failed) {
      try {
        window.history.replaceState(null, "", window.location.pathname); // a reload does not repeat the message
      } catch {
        /* the address keeps the parameter */
      }
    }
  };
  view.querySelector('[data-action="reload"]')?.addEventListener("click", load);
  document.addEventListener("candela:lang", render);

  // Profile.
  const profileElement = view.querySelector('[data-form="profile"]');
  const profile = new Form(profileElement);
  profileElement.addEventListener("submit", async (event) => {
    event.preventDefault();
    profile.clear();
    const name = String(profile.value("name")).trim();
    if (!name) return profile.fieldError("name", MESSAGES.name_required);
    profile.busy(true);
    try {
      const data = await api("PATCH", "/me", { name, lang: profile.value("lang") });
      if (data?.user) user = data.user;
      if (user.lang && user.lang !== lang()) setLang(user.lang);
      render();
      toast(MESSAGES.saved);
    } catch (error) {
      if (error.status === 401) return load();
      if (error.code === "name_required") profile.fieldError("name", errorMessage(error));
      else profile.error(errorMessage(error));
    } finally {
      profile.busy(false);
    }
  });

  // Password.
  const passwordElement = view.querySelector('[data-form="password"]');
  const password = new Form(passwordElement);
  const rules = initPasswordRules(password.field("password"));
  passwordElement.addEventListener("submit", async (event) => {
    event.preventDefault();
    password.clear();
    if (!password.value("current")) return password.fieldError("current", MESSAGES.password_missing);
    if (!rules()) return password.fieldError("password", MESSAGES.weak_password);
    password.busy(true);
    try {
      await api("POST", "/me/password", { current: password.value("current"), password: password.value("password") });
      passwordElement.reset();
      for (const item of passwordElement.querySelectorAll("[data-rule]")) item.removeAttribute("data-ok");
      toast(MESSAGES.password_changed);
    } catch (error) {
      if (error.code === "invalid_credentials") password.fieldError("current", MESSAGES.wrong_current_password);
      else if (error.code === "weak_password") password.fieldError("password", errorMessage(error));
      else if (error.status === 401) load();
      else password.error(errorMessage(error));
    } finally {
      password.busy(false);
    }
  });

  // Export.
  const exportButton = view.querySelector('[data-action="export"]');
  const exportState = view.querySelector("[data-export-state]");
  exportButton.addEventListener("click", async () => {
    exportButton.disabled = true;
    say(exportState, MESSAGES.export_busy);
    try {
      const response = await api("GET", "/me/export", undefined, { raw: true });
      const blob = await response.blob();
      const url = URL.createObjectURL(blob);
      const link = document.createElement("a");
      link.href = url;
      link.download = `candela-account-${new Date().toISOString().slice(0, 10)}.json`;
      document.body.append(link);
      link.click();
      link.remove();
      window.setTimeout(() => URL.revokeObjectURL(url), 10000);
      say(exportState, MESSAGES.export_done);
    } catch (error) {
      say(exportState, errorMessage(error));
    } finally {
      exportButton.disabled = false;
    }
  });

  // Delete.
  const dialog = view.querySelector("[data-delete-dialog]");
  const deleteElement = view.querySelector('[data-form="delete"]');
  const remove = new Form(deleteElement);
  view.querySelector('[data-action="delete"]').addEventListener("click", () => {
    remove.clear();
    deleteElement.reset();
    if (typeof dialog.showModal === "function") dialog.showModal();
    else dialog.setAttribute("open", "");
    remove.field("password").focus();
  });
  view.querySelector('[data-action="close-dialog"]').addEventListener("click", () => dialog.close());
  deleteElement.addEventListener("submit", async (event) => {
    event.preventDefault();
    remove.clear();
    if (!remove.value("password")) return remove.fieldError("password", MESSAGES.password_missing);
    remove.busy(true);
    try {
      await api("DELETE", "/me", { password: remove.value("password") });
      dialog.close();
      mePromise = null;
      showAccountInNav(null);
      showView("deleted");
    } catch (error) {
      if (error.code === "invalid_credentials") remove.fieldError("password", MESSAGES.wrong_password);
      else remove.error(errorMessage(error));
    } finally {
      remove.busy(false);
    }
  });

  // Sign out.
  view.querySelector('[data-action="logout"]').addEventListener("click", async (event) => {
    const button = event.currentTarget;
    button.disabled = true;
    try {
      await api("POST", "/auth/logout");
      window.location.assign(ROOT || "./");
    } catch (error) {
      button.disabled = false;
      toast(errorMessage(error));
    }
  });

  load();
}

function showView(name) {
  for (const view of document.querySelectorAll("[data-view]")) view.hidden = view.dataset.view !== name;
  document.querySelector(`[data-view="${name}"] [data-focus]`)?.focus();
}

function initAccount() {
  const main = document.querySelector("main.account");
  if (!main || !API) return;
  const name = main.dataset.initialView;
  const view = document.querySelector(`[data-view="${name}"]`);
  if (!view) return;
  initRevealButtons(main);
  showView(name);
  const init = { signin: initSignin, signup: initSignup, forgot: initForgot, reset: initReset, verify: initVerify, dashboard: initDashboard };
  init[name]?.(view);
  // A visitor who is signed in already has no business on the sign-in and sign-up forms.
  if (name === "signin" || name === "signup") {
    currentUser()
      .then(async (user) => {
        if (!user) return;
        if (!(await joinRequestedPlan())) window.location.replace(`${ROOT}account/`);
      })
      .catch(() => {
        /* offline: the form shows the error when it is sent */
      });
  }
}

/* ---------------------------------------------------------------------------------------------------------------
 * Start
 */

for (const button of document.querySelectorAll("[data-set-lang]")) {
  button.addEventListener("click", () => setLang(button.dataset.setLang));
}
setLang(lang(), false);
initNavigation();
initReveal();
initCompare();
initCopy();
initPricing();
initAccount();
if (API) {
  currentUser()
    .then(showAccountInNav)
    .catch(() => {
      /* offline: the navigation keeps "Sign in" */
    });
}

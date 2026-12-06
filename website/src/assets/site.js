/* Candela website: the script of every page.
 *
 * A classic deferred script, not a module: browsers refuse module scripts on pages opened straight from disk
 * (file://), and the static site must work there too. It never talks to a server; data a page script needs is
 * shipped as a script that sets a global (browsers block reading local files over the network API on file://). Everything works without it: texts in both languages are
 * in the page, menus are links, panels and tabs are shown open, pictures open as plain links.
 *
 * - Language: every text is written twice (lang="ru" / lang="en") and the stylesheet shows the root element's
 *   language; this script switches it, swaps attributes that have a data-en-… twin and remembers the choice
 *   (localStorage "candela-lang", the only thing the site stores).
 * - Navigation: the phone menu (full screen), the menu panels, the section bar.
 * - Components: reveal on scroll, the real-time / path-traced comparison, copy buttons, the monthly / yearly
 *   switch of the pricing page, tabs, the picture viewer (lightbox).
 *
 * Helpers for page scripts (and account.js) are published as window.Candela.
 */
(function () {
  "use strict";

  const doc = document.documentElement;
  const meta = (name) => document.querySelector(`meta[name="${name}"]`)?.getAttribute("content") ?? null;
  const ROOT = meta("candela:root") ?? "";
  /** A build with accounts (account.js runs the pricing page there); the static build has no such attribute. */
  const HAS_ACCOUNTS = doc.dataset.accounts === "on";
  const LANG_KEY = "candela-lang";
  const reducedMotion = () => window.matchMedia("(prefers-reduced-motion: reduce)").matches;

  /* -------------------------------------------------------------------------------------------------------------
   * Language
   */

  /** The page language, "ru" or "en". */
  const lang = () => (doc.lang === "en" ? "en" : "ru");

  /** Swaps every attribute that has a data-en-… twin; the Russian original is kept in data-ru-…. */
  function applyAttributes(scope = document) {
    const en = lang() === "en";
    const elements = scope === document ? document.querySelectorAll("*") : [scope, ...scope.querySelectorAll("*")];
    for (const element of elements) {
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

  /** Switches the page to `next` ("ru" | "en"), remembers it and tells the page scripts ("candela:lang" event). */
  function setLang(next, remember = true) {
    if (next !== "ru" && next !== "en") return;
    doc.lang = next;
    if (remember) {
      try {
        localStorage.setItem(LANG_KEY, next);
      } catch {
        /* storage blocked (private mode, file:// in some browsers): the choice lasts for this page only */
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

  const MESSAGES = {
    copied: ["Скопировано.", "Copied."],
    copy_select: ["Выделено — нажмите Ctrl+C.", "Selected; press Ctrl+C."],
    close: ["Закрыть", "Close"],
    prev: ["Предыдущая картинка", "Previous picture"],
    next: ["Следующая картинка", "Next picture"],
    of: ["из", "of"],
  };

  let toastTimer = 0;
  /** A short message at the bottom of the screen (the page's [data-toast] live region). */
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

  /* -------------------------------------------------------------------------------------------------------------
   * Navigation
   */

  function initNavigation() {
    const bar = document.querySelector("[data-gn]");
    const toggle = document.querySelector("[data-gn-toggle]");
    if (!bar) return;
    const items = Array.from(bar.querySelectorAll("[data-panel-item]"));
    const wide = window.matchMedia("(min-width: 1024px)");

    const closePanels = (except = null) => {
      for (const item of items) {
        if (item === except) continue;
        item.dataset.open = "false";
        item.querySelector("[data-panel-toggle]")?.setAttribute("aria-expanded", "false");
      }
    };
    const closeMenu = () => {
      bar.dataset.open = "false";
      toggle?.setAttribute("aria-expanded", "false");
      doc.classList.remove("menu-open");
    };

    toggle?.addEventListener("click", () => {
      const open = bar.dataset.open !== "true";
      // The sheet starts at the bar's lower edge, wherever the page is scrolled (CSSOM, not a style attribute).
      bar.style.setProperty("--sheet-top", `${Math.max(0, bar.getBoundingClientRect().bottom)}px`);
      bar.dataset.open = String(open);
      toggle.setAttribute("aria-expanded", String(open));
      doc.classList.toggle("menu-open", open);
      if (!open) closePanels();
    });

    for (const item of items) {
      const button = item.querySelector("[data-panel-toggle]");
      button?.addEventListener("click", (event) => {
        event.stopPropagation();
        const open = item.dataset.open !== "true";
        closePanels(item);
        item.dataset.open = String(open);
        button.setAttribute("aria-expanded", String(open));
        if (open && wide.matches) item.querySelector(".gn-panel a")?.focus();
      });
      // A pointer resting on a wide screen's item opens its panel through CSS (:hover); leaving it closes the one
      // opened with the button too, so two panels never overlap.
      item.addEventListener("mouseleave", () => {
        if (wide.matches && item.dataset.open === "true" && !item.contains(document.activeElement)) closePanels();
      });
      item.addEventListener("focusout", (event) => {
        if (wide.matches && !item.contains(event.relatedTarget)) closePanels();
      });
    }

    document.addEventListener("click", (event) => {
      if (!bar.contains(event.target)) closePanels();
    });
    document.addEventListener("keydown", (event) => {
      if (event.key !== "Escape") return;
      const openItem = items.find((item) => item.dataset.open === "true");
      if (openItem) {
        closePanels();
        openItem.querySelector("[data-panel-toggle]")?.focus();
      } else if (bar.dataset.open === "true") {
        closeMenu();
        toggle?.focus();
      }
    });
    for (const link of bar.querySelectorAll(".gn-links a")) {
      link.addEventListener("click", () => {
        closeMenu();
        closePanels();
      });
    }
    wide.addEventListener("change", () => {
      closeMenu();
      closePanels();
    });
  }

  /** Keeps the current page's link of a section bar in view when the bar scrolls sideways (phones). */
  function initSectionBar() {
    for (const list of document.querySelectorAll("[data-sn] .sn-links")) {
      const current = list.querySelector('[aria-current="page"]');
      if (!current || list.scrollWidth <= list.clientWidth) continue;
      const item = current.parentElement;
      list.scrollLeft = Math.max(0, item.offsetLeft - (list.clientWidth - item.offsetWidth) / 2);
    }
  }

  /* -------------------------------------------------------------------------------------------------------------
   * Components
   */

  /** Fades sections in as they scroll into view; content is visible without the script and with reduced motion. */
  function initReveal() {
    const items = document.querySelectorAll(".reveal");
    if (!items.length || !("IntersectionObserver" in window) || reducedMotion()) return;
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

  /** Two pictures of the same frame with a switch ([data-compare]). */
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

  /** Copy buttons: data-copy="#id" copies the text of that element; the nearest [data-copy-state] says so. */
  function initCopy() {
    for (const button of document.querySelectorAll("[data-copy]")) {
      button.addEventListener("click", async () => {
        const source = document.querySelector(button.dataset.copy);
        const scope = button.closest("[data-copy-scope], .sha, .codeblock") ?? button.parentElement;
        const state = scope?.querySelector("[data-copy-state]");
        if (!source) return;
        const text = source.textContent.replace(/\s+$/, "");
        try {
          await navigator.clipboard.writeText(text);
          say(state, MESSAGES.copied);
          button.dataset.done = "true";
          window.setTimeout(() => delete button.dataset.done, 1800);
        } catch {
          // No clipboard (file://, an old browser): select the text so Ctrl+C copies it.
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

  /** A radio group of buttons ([data-billing] inside `group`); arrow keys move the choice. Returns select(value). */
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

  /** The static pricing page: the monthly / yearly switch shows one price of each card (account.js does more). */
  function initStaticPricing() {
    if (HAS_ACCOUNTS) return;
    const cards = document.querySelector("[data-plans]");
    const group = document.querySelector("[data-billing-switch]");
    if (!cards || !group) return;
    const asked = new URLSearchParams(window.location.search).get("billing");
    const select = initBillingSwitch(group, (value) => {
      cards.dataset.billing = value;
    });
    select(asked === "yearly" ? "yearly" : "monthly");
  }

  /** Tabs ([data-tabs]): without the script every panel is shown under its own heading. */
  function initTabs() {
    for (const block of document.querySelectorAll("[data-tabs]")) {
      const tabs = Array.from(block.querySelectorAll('[role="tab"]'));
      if (!tabs.length) continue;
      const show = (tab, focus = false) => {
        for (const other of tabs) {
          const on = other === tab;
          other.setAttribute("aria-selected", String(on));
          other.tabIndex = on ? 0 : -1;
          const panel = document.getElementById(other.getAttribute("aria-controls"));
          if (panel) panel.hidden = !on;
        }
        if (focus) tab.focus();
      };
      for (const tab of tabs) {
        tab.addEventListener("click", () => show(tab));
        tab.addEventListener("keydown", (event) => {
          const index = tabs.indexOf(tab);
          let next = null;
          if (event.key === "ArrowRight" || event.key === "ArrowDown") next = tabs[(index + 1) % tabs.length];
          else if (event.key === "ArrowLeft" || event.key === "ArrowUp") next = tabs[(index - 1 + tabs.length) % tabs.length];
          else if (event.key === "Home") next = tabs[0];
          else if (event.key === "End") next = tabs[tabs.length - 1];
          if (!next) return;
          event.preventDefault();
          show(next, true);
        });
      }
      show(tabs.find((tab) => tab.getAttribute("aria-selected") === "true") ?? tabs[0]);
      block.dataset.ready = "true";
    }
  }

  /** The picture viewer: links marked data-lightbox="group" open their picture in a dialog with previous / next.
   * Without the script (or without <dialog>) the link simply opens the picture. */
  function initLightbox() {
    const links = Array.from(document.querySelectorAll("a[data-lightbox]"));
    if (!links.length || typeof HTMLDialogElement !== "function") return;
    const dialog = document.createElement("dialog");
    dialog.className = "lightbox";
    const figure = document.createElement("figure");
    const image = document.createElement("img");
    image.alt = "";
    const caption = document.createElement("figcaption");
    const counter = document.createElement("span");
    counter.className = "lb-count";
    const button = (cls, text, label) => {
      const element = document.createElement("button");
      element.type = "button";
      element.className = `lb-btn ${cls}`;
      element.textContent = text;
      element.dataset.label = label;
      return element;
    };
    const close = button("lb-close", "×", "close");
    const prev = button("lb-prev", "‹", "prev");
    const next = button("lb-next", "›", "next");
    figure.append(image, caption);
    dialog.append(figure, prev, next, close, counter);
    document.body.append(dialog);

    let group = [];
    let index = 0;
    let opener = null;
    const labels = () => {
      const en = lang() === "en" ? 1 : 0;
      for (const element of [close, prev, next]) element.setAttribute("aria-label", MESSAGES[element.dataset.label][en]);
      dialog.setAttribute("aria-label", caption.textContent || MESSAGES.close[en]);
    };
    const show = (i) => {
      index = (i + group.length) % group.length;
      const link = group[index];
      const thumb = link.querySelector("img");
      const en = lang() === "en";
      const alt = thumb?.alt ?? ""; // already in the page language (applyAttributes swaps data-en-alt)
      const figcaption = link.closest("figure")?.querySelector("figcaption");
      const text = figcaption
        ? (figcaption.querySelector(`[lang="${lang()}"]`)?.textContent ?? figcaption.textContent).trim()
        : alt;
      image.src = link.getAttribute("href");
      image.alt = alt;
      caption.textContent = text;
      counter.textContent = group.length > 1 ? `${index + 1} ${MESSAGES.of[en ? 1 : 0]} ${group.length}` : "";
      prev.hidden = next.hidden = group.length < 2;
      labels();
    };
    for (const link of links) {
      link.addEventListener("click", (event) => {
        if (event.metaKey || event.ctrlKey || event.shiftKey || event.button !== 0) return;
        event.preventDefault();
        group = links.filter((other) => other.dataset.lightbox === link.dataset.lightbox);
        opener = link;
        show(group.indexOf(link));
        dialog.showModal();
        close.focus();
      });
    }
    prev.addEventListener("click", () => show(index - 1));
    next.addEventListener("click", () => show(index + 1));
    close.addEventListener("click", () => dialog.close());
    dialog.addEventListener("click", (event) => {
      if (event.target === dialog) dialog.close();
    });
    dialog.addEventListener("keydown", (event) => {
      if (event.key === "ArrowLeft") show(index - 1);
      else if (event.key === "ArrowRight") show(index + 1);
    });
    dialog.addEventListener("close", () => {
      image.removeAttribute("src");
      opener?.focus();
    });
    document.addEventListener("candela:lang", () => {
      if (dialog.open) show(index);
    });
  }

  /* -------------------------------------------------------------------------------------------------------------
   * Start
   */

  window.Candela = { doc, ROOT, lang, setLang, applyAttributes, bi, say, toast, initBillingSwitch, reducedMotion };

  for (const button of document.querySelectorAll("[data-set-lang]")) {
    button.addEventListener("click", () => setLang(button.dataset.setLang));
  }
  setLang(lang(), false);
  initNavigation();
  initSectionBar();
  initReveal();
  initCompare();
  initCopy();
  initStaticPricing();
  initTabs();
  initLightbox();
})();

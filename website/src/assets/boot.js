/* Candela website: picks the page language before the page is drawn, so a returning visitor never sees the other
   language flash first. Order: ?lang= in the address, the choice remembered in localStorage ("candela-lang"), the
   browser's preferred language, the build's default (data-default-lang). The full switch (buttons, attributes,
   title) is done by site.js. Loaded as a classic script in <head>, so no inline script is needed. */
(function () {
  var root = document.documentElement;
  var lang = null;
  try {
    var asked = new URLSearchParams(window.location.search).get("lang");
    if (asked === "ru" || asked === "en") {
      lang = asked;
      window.localStorage.setItem("candela-lang", asked);
    } else {
      lang = window.localStorage.getItem("candela-lang");
    }
  } catch (e) {
    lang = null; // storage blocked (private mode, sandbox): fall through to the browser's language
  }
  if (lang !== "ru" && lang !== "en") {
    var preferred = (navigator.languages && navigator.languages[0]) || navigator.language || "";
    preferred = String(preferred).toLowerCase();
    if (/^(ru|be|uk|kk)\b/.test(preferred)) {
      lang = "ru";
    } else if (preferred) {
      lang = "en"; // a browser in any other language: English is the wider-read of the two
    } else {
      lang = root.getAttribute("data-default-lang") === "en" ? "en" : "ru";
    }
  }
  root.setAttribute("lang", lang);
  root.className += " js";
})();

/* GA4 com consentimento (LGPD). O Google Analytics só é carregado depois que o visitante aceita. */
(function () {
  var ID = window.GA_ID;
  if (!ID) return;
  var KEY = "cookie_consent_v1";

  function read() { try { return localStorage.getItem(KEY); } catch (e) { return null; } }
  function write(v) { try { localStorage.setItem(KEY, v); } catch (e) {} }

  function track() {
    document.addEventListener("click", function (e) {
      var a = e.target.closest && e.target.closest("a[rel~='sponsored']");
      if (!a) return;
      window.gtag("event", "affiliate_click", {
        product: a.getAttribute("data-product") || "",
        destination: a.getAttribute("data-dest") || "",
        link_url: a.getAttribute("href") || "",
        page_path: location.pathname
      });
    });
    document.addEventListener("click", function (e) {
      var s = e.target.closest && e.target.closest("a[data-source]");
      if (!s) return;
      window.gtag("event", "news_source_click", { source: s.getAttribute("data-source"), page_path: location.pathname });
    });
    document.addEventListener("submit", function (e) {
      if (e.target.classList && e.target.classList.contains("optin")) {
        window.gtag("event", "generate_lead", { page_path: location.pathname });
      }
    });
  }

  function load() {
    if (window.__gaLoaded) return;
    window.__gaLoaded = true;
    window.dataLayer = window.dataLayer || [];
    window.gtag = function () { window.dataLayer.push(arguments); };
    window.gtag("js", new Date());
    window.gtag("config", ID);
    var s = document.createElement("script");
    s.async = true;
    s.src = "https://www.googletagmanager.com/gtag/js?id=" + encodeURIComponent(ID);
    document.head.appendChild(s);
    track();
  }

  function banner() {
    var box = document.createElement("div");
    box.className = "cookie-banner";
    box.setAttribute("role", "dialog");
    box.setAttribute("aria-label", "Aviso de cookies");
    box.innerHTML =
      "<p>Usamos cookies de análise (Google Analytics) para entender como o site é usado. " +
      "Você pode aceitar ou recusar. Veja a <a href='/privacidade/'>política de privacidade</a>.</p>" +
      "<div class='cookie-actions'>" +
      "<button type='button' data-v='denied' class='cookie-no'>Recusar</button>" +
      "<button type='button' data-v='granted' class='cookie-yes'>Aceitar</button></div>";
    box.addEventListener("click", function (e) {
      var v = e.target && e.target.getAttribute && e.target.getAttribute("data-v");
      if (!v) return;
      write(v);
      box.remove();
      if (v === "granted") load();
    });
    document.body.appendChild(box);
  }

  function footerLink() {
    var f = document.querySelector(".site-footer p:last-child");
    if (!f) return;
    var a = document.createElement("a");
    a.href = "#";
    a.textContent = "Preferências de cookies";
    a.addEventListener("click", function (e) {
      e.preventDefault();
      try { localStorage.removeItem(KEY); } catch (x) {}
      location.reload();
    });
    f.appendChild(document.createTextNode(" · "));
    f.appendChild(a);
  }

  var c = read();
  footerLink();
  if (c === "granted") load();
  else if (c !== "denied") banner();
})();

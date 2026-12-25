// The Kickerliga as an app: register the service worker and offer the installation.
(() => {
  const root = document.documentElement;
  const sw = root.dataset.serviceWorker, scope = root.dataset.scope;
  if ("serviceWorker" in navigator && sw) {
    navigator.serviceWorker.register(sw, { scope }).catch(() => {});
  }
  const standalone = window.matchMedia("(display-mode: standalone)").matches || navigator.standalone === true;
  const box = document.querySelector("[data-install]");
  if (!box || standalone) return;
  const button = box.querySelector("[data-install-button]");
  const ios = box.querySelector("[data-install-ios]");
  const dismissed = () => localStorage.getItem("kicker-install-dismissed") === "1";
  box.querySelector("[data-install-dismiss]")?.addEventListener("click", () => {
    localStorage.setItem("kicker-install-dismissed", "1");
    box.hidden = true;
  });
  // Android / Chrome / Edge: the browser offers the installation, we show the button.
  let prompt = null;
  window.addEventListener("beforeinstallprompt", (event) => {
    event.preventDefault();
    prompt = event;
    if (dismissed()) return;
    box.hidden = false;
    button.hidden = false;
  });
  button?.addEventListener("click", async () => {
    if (!prompt) return;
    prompt.prompt();
    await prompt.userChoice;
    prompt = null;
    box.hidden = true;
  });
  window.addEventListener("appinstalled", () => { box.hidden = true; });
  // iPhone / iPad (Safari): no installation dialog, so a short hint.
  if (/iphone|ipad|ipod/i.test(navigator.userAgent) && !dismissed()) {
    box.hidden = false;
    ios.hidden = false;
  }
})();

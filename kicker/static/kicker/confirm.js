/* Confirmation dialogs as a modal instead of the browser's confirm().
 *
 * Declarative: put data-confirm="Frage?" on a <form> or on a submit button.
 * Optional: data-confirm-title, data-confirm-ok (button label) and
 * data-confirm-danger (red confirm button). The submit only happens after
 * "OK"; the clicked button's name/value are kept.
 *
 * From JavaScript: `if (await kickerConfirm({ text: "…" })) …` (returns a Promise<boolean>).
 */
(function () {
  "use strict";

  let modal, bsModal, resolveOpen;

  function build() {
    modal = document.createElement("div");
    modal.className = "modal fade k-modal";
    modal.tabIndex = -1;
    modal.setAttribute("aria-hidden", "true");
    modal.setAttribute("aria-labelledby", "k-confirm-title");
    modal.innerHTML =
      '<div class="modal-dialog modal-dialog-centered"><div class="modal-content">' +
      '<div class="modal-header"><h2 class="modal-title" id="k-confirm-title"></h2>' +
      '<button type="button" class="btn-close btn-close-white" data-bs-dismiss="modal" aria-label="Schließen"></button></div>' +
      '<div class="modal-body"><p class="k-confirm-text mb-0"></p></div>' +
      '<div class="modal-footer">' +
      '<button type="button" class="k-btn-secondary k-confirm-cancel" data-bs-dismiss="modal"></button>' +
      '<button type="button" class="k-btn-big k-confirm-ok"></button>' +
      "</div></div></div>";
    (document.querySelector(".kicker") || document.body).appendChild(modal); // inside .kicker for the colour variables
    modal.querySelector(".k-confirm-ok").addEventListener("click", () => finish(true));
    modal.addEventListener("hidden.bs.modal", () => finish(false));
    modal.addEventListener("shown.bs.modal", () => modal.querySelector(".k-confirm-ok").focus());
    bsModal = new window.bootstrap.Modal(modal);
  }

  function finish(value) {
    if (!resolveOpen) return;
    const resolve = resolveOpen;
    resolveOpen = null;
    if (value) bsModal.hide();
    resolve(value);
  }

  function kickerConfirm(options) {
    const opts = typeof options === "string" ? { text: options } : options || {};
    if (!window.bootstrap || !window.bootstrap.Modal) {
      return Promise.resolve(window.confirm(opts.text || "Sicher?")); // fallback
    }
    if (!modal) build();
    if (resolveOpen) finish(false); // a dialog that is still open counts as cancelled
    modal.querySelector(".modal-title").textContent = opts.title || "Bitte bestätigen";
    modal.querySelector(".k-confirm-text").textContent = opts.text || "Sicher?";
    const ok = modal.querySelector(".k-confirm-ok");
    ok.textContent = opts.ok || "OK";
    ok.classList.toggle("is-danger", Boolean(opts.danger));
    modal.querySelector(".k-confirm-cancel").textContent = opts.cancel || "Abbrechen";
    return new Promise((resolve) => {
      resolveOpen = resolve;
      bsModal.show();
    });
  }

  window.kickerConfirm = kickerConfirm;

  // Forms: ask before submitting when the form or the clicked button has data-confirm.
  document.addEventListener(
    "submit",
    (ev) => {
      const form = ev.target;
      const source = [ev.submitter, form].find((el) => el && el.dataset && el.dataset.confirm);
      if (!source) return;
      if (form.dataset.kConfirmed === "1") {
        delete form.dataset.kConfirmed;
        return;
      }
      ev.preventDefault();
      kickerConfirm({
        text: source.dataset.confirm,
        title: source.dataset.confirmTitle,
        ok: source.dataset.confirmOk,
        danger: "confirmDanger" in source.dataset,
      }).then((yes) => {
        if (!yes) return;
        form.dataset.kConfirmed = "1";
        if (form.requestSubmit) form.requestSubmit(ev.submitter || undefined);
        else form.submit();
      });
    },
    true
  );
})();

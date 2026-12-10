// Avatar editor: live preview from the server and a random button.
(function () {
  const form = document.querySelector(".k-avatar-editor");
  if (!form) return;
  const preview = form.querySelector("[data-avatar-preview]");
  let pending = 0;

  async function update() {
    const params = new URLSearchParams();
    form.querySelectorAll("input[type=radio]:checked").forEach((r) => params.set(r.name, r.value));
    const ticket = ++pending;
    try {
      const res = await fetch(form.dataset.preview + "?" + params.toString(), { credentials: "same-origin" });
      if (!res.ok || ticket !== pending) return;
      preview.innerHTML = await res.text();
    } catch (e) {
      /* keep the last preview */
    }
  }

  form.addEventListener("change", (ev) => {
    if (ev.target.matches("input[type=radio]")) update();
  });

  form.querySelector("[data-avatar-random]").addEventListener("click", () => {
    const groups = {};
    form.querySelectorAll("input[type=radio]").forEach((r) => (groups[r.name] = groups[r.name] || []).push(r));
    Object.values(groups).forEach((radios) => {
      radios[Math.floor(Math.random() * radios.length)].checked = true;
    });
    update();
  });
})();

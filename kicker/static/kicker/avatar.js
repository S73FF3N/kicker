// Avatar editor: live preview from the server and a random button.
(function () {
  const form = document.querySelector(".k-avatar-editor");
  if (!form) return;
  const preview = form.querySelector("[data-avatar-preview]");
  const figure = form.querySelector("[data-avatar-figure]");
  let pending = 0;

  async function update() {
    const params = new URLSearchParams();
    form.querySelectorAll("input[type=radio]:checked, input[type=checkbox]:checked").forEach((r) => params.append(r.name, r.value));
    const ticket = ++pending;
    try {
      const get = (url) => fetch(url, { credentials: "same-origin" }).then((r) => (r.ok ? r.text() : null));
      const url = form.dataset.preview + "?" + params.toString();
      const [head, body] = await Promise.all([get(url), get(url + "&view=full")]);
      if (ticket !== pending) return;
      if (head) preview.innerHTML = head;
      if (body && figure) figure.innerHTML = body;
    } catch (e) {
      /* keep the last preview */
    }
  }

  form.addEventListener("change", (ev) => {
    if (ev.target.matches("input[type=radio], input[type=checkbox]")) update();
  });

  form.querySelector("[data-avatar-random]").addEventListener("click", () => {
    const groups = {};
    form.querySelectorAll("input[type=radio]").forEach((r) => (groups[r.name] = groups[r.name] || []).push(r));
    Object.values(groups).forEach((radios) => {
      radios[Math.floor(Math.random() * radios.length)].checked = true;
    });
    // multiple choice ("Gesicht"): each item with a small chance, so most results stay plain
    form.querySelectorAll("input[type=checkbox]").forEach((box) => (box.checked = Math.random() < 0.12));
    update();
  });
})();

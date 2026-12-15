// Avatar editor: live preview from the server and a random button.
(function () {
  const form = document.querySelector(".k-avatar-editor");
  if (!form) return;
  const preview = form.querySelector("[data-avatar-preview]");
  const figure = form.querySelector("[data-avatar-figure]");
  const buyBox = form.querySelector("[data-avatar-buy]");
  const buyItems = form.querySelector("[data-avatar-buy-items]");
  const save = form.querySelector("[data-avatar-save]");
  const number = form.querySelector("input[name=number]");

  // Outfit pieces not bought yet can be tried on; saving needs a purchase first.
  function refreshBuy() {
    const locked = [...form.querySelectorAll("input[data-price]:checked, input[data-requires]:checked")];
    buyItems.replaceChildren(
      ...locked.map((input) => {
        if (input.dataset.requires) {
          const note = document.createElement("span");
          note.className = "k-avatar-earn";
          note.textContent = "🏅 " + input.dataset.label + ": " + input.dataset.requires;
          return note;
        }
        const btn = document.createElement("button");
        btn.className = "k-shop-btn is-buy";
        btn.name = "buy";
        btn.value = input.name + ":" + input.value;
        btn.textContent = input.dataset.label + " kaufen · " + input.dataset.price + " 🪙";
        btn.dataset.confirm = input.dataset.label + " für " + input.dataset.price + " Kickcoins kaufen? Danach kannst du es jederzeit kostenlos anziehen.";
        btn.dataset.confirmTitle = "Kaufen";
        btn.dataset.confirmOk = "Für " + input.dataset.price + " 🪙 kaufen";
        return btn;
      })
    );
    buyBox.hidden = locked.length === 0;
    save.disabled = locked.length > 0;
    const species = form.querySelector("input[name=species]:checked");
    const animal = species && species.value !== "human";
    ["hair", "hair_color", "skin", "face", "eye_color"].forEach((key) => {
      const group = form.querySelector(`[data-group="${key}"]`);
      if (group) group.classList.toggle("is-muted", animal);
    });
    const top = form.querySelector("input[name=top]:checked");
    const row = form.querySelector("[data-avatar-number]");
    if (row) row.hidden = !(top && top.value === "jersey");
  }
  let pending = 0;

  async function update() {
    const params = new URLSearchParams();
    form.querySelectorAll("input[type=radio]:checked, input[type=checkbox]:checked").forEach((r) => params.append(r.name, r.value));
    if (number && number.value) params.append("number", number.value);
    refreshBuy();
  if (number) number.addEventListener("keydown", (ev) => {
    if (ev.key === "Enter") { ev.preventDefault(); update(); }
  });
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
    if (ev.target.matches("input[type=radio], input[type=checkbox], input[name=number]")) update();
  });
  refreshBuy();

  form.querySelector("[data-avatar-random]").addEventListener("click", () => {
    const groups = {};
    // the dice only picks outfit pieces you own
    form.querySelectorAll("input[type=radio]:not([data-price]):not([data-requires])").forEach((r) => (groups[r.name] = groups[r.name] || []).push(r));
    Object.values(groups).forEach((radios) => {
      radios[Math.floor(Math.random() * radios.length)].checked = true;
    });
    // multiple choice ("Gesicht"): each item with a small chance, so most results stay plain
    form.querySelectorAll("input[type=checkbox]").forEach((box) => (box.checked = Math.random() < 0.12));
    update();
  });
})();

// New-match form: show what a win or a defeat would mean for each player's rating.
(function () {
  const box = document.querySelector("[data-stakes]");
  if (!box) return;
  const form = box.closest("form");
  const body = box.querySelector("[data-stakes-body]");
  const note = box.querySelector("[data-stakes-note]");
  const keys = ["blue_defender", "blue_attacker", "red_defender", "red_attacker"];
  let ticket = 0;

  function value(name) {
    const field = form.elements[name];
    return field ? field.value : "";
  }

  function cell(text, cls) {
    const td = document.createElement("td");
    td.textContent = text;
    td.className = cls;
    return td;
  }

  function signed(n) {
    return (n > 0 ? "+" : "") + n;
  }

  async function update() {
    const ids = keys.map(value);
    const headStart = Number(value("head_start_blue") || 0) + Number(value("head_start_red") || 0);
    if (ids.some((v) => !v) || new Set(ids).size < 4) {
      box.hidden = true;
      return;
    }
    if (headStart > 0) {
      body.textContent = "";
      note.textContent = "Spiel mit Vorgabe – zählt nicht fürs Rating.";
      box.hidden = false;
      return;
    }
    const params = new URLSearchParams();
    keys.forEach((k, i) => params.set(k, ids[i]));
    params.set("target_score", value("target_score") || "10");
    const mine = ++ticket;
    try {
      const res = await fetch(box.dataset.stakes + "?" + params, { credentials: "same-origin" });
      if (!res.ok || mine !== ticket) return;
      const data = await res.json();
      const table = document.createElement("table");
      table.className = "k-table k-stakes-table";
      const head = table.createTHead().insertRow();
      ["Spieler", "Sieg", "Niederlage"].forEach((t, i) => {
        const th = document.createElement("th");
        th.textContent = t;
        if (i) th.className = "text-end";
        head.append(th);
      });
      const tbody = table.createTBody();
      data.players.forEach((p) => {
        const tr = tbody.insertRow();
        tr.className = "k-team-" + p.team;
        const name = cell(p.name, "");
        const dot = document.createElement("span");
        dot.className = "k-team-dot";
        name.prepend(dot);
        if (p.real_name) {
          const real = document.createElement("span");
          real.className = "k-pname-inline";
          real.textContent = " (" + p.real_name + ")";
          name.append(real);
        }
        tr.append(name, cell(signed(p.win), "text-end k-up"), cell(signed(p.loss), "text-end " + (p.loss < 0 ? "k-down" : "k-up")));
      });
      body.replaceChildren(table);
      note.textContent = `Siegchance Weiß ${data.p_blue} %. Werte für einen Sieg bzw. eine Niederlage mit ${data.example}; knappe Ergebnisse zählen weniger, klare mehr.`;
      box.hidden = false;
    } catch (e) {
      box.hidden = true;
    }
  }

  form.addEventListener("change", update);
  update();
})();

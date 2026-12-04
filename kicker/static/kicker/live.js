/* Live match screen: record goals and swaps, poll for changes from other devices. */
(function () {
  "use strict";

  const root = document.getElementById("live");
  if (!root) return;

  const apiBase = root.dataset.api; // .../api/spiel/<id>/
  const csrf = root.querySelector("input[name=csrfmiddlewaretoken]").value;
  const POLL_MS = 2000;
  const SWAP_AFTER = 5;

  let state = JSON.parse(document.getElementById("initial-state").textContent);
  let busy = false;
  let shooter = null; // {id, name, team, position}

  const modalEl = document.getElementById("shot-modal");
  const modal = window.bootstrap ? new bootstrap.Modal(modalEl) : null;

  // ------------------------------------------------------------ helpers
  function el(tag, attrs, children) {
    const node = document.createElement(tag);
    Object.entries(attrs || {}).forEach(([k, v]) => {
      if (k === "class") node.className = v;
      else if (k === "text") node.textContent = v;
      else if (k.startsWith("on")) node.addEventListener(k.slice(2), v);
      else if (v !== false && v != null) node.setAttribute(k, v === true ? "" : v);
    });
    (children || []).forEach((c) => c && node.append(c));
    return node;
  }

  function icon(name) {
    return el("i", { class: "fa-solid " + name, "aria-hidden": "true" });
  }

  let toastTimer = null;
  function toast(message, kind) {
    const t = root.querySelector(".k-toast");
    t.textContent = message;
    t.className = "k-toast" + (kind ? " k-toast-" + kind : "");
    t.hidden = false;
    clearTimeout(toastTimer);
    toastTimer = setTimeout(() => (t.hidden = true), 3500);
  }

  function vibrate() {
    if (navigator.vibrate) navigator.vibrate(40);
  }

  // ------------------------------------------------------------ network
  async function call(path, body) {
    if (busy) return null;
    busy = true;
    root.classList.add("is-busy");
    try {
      const res = await fetch(apiBase + path, {
        method: "POST",
        headers: { "Content-Type": "application/json", "X-CSRFToken": csrf },
        body: JSON.stringify(Object.assign({ seq: state.seq }, body || {})),
        credentials: "same-origin",
      });
      const data = await res.json().catch(() => ({}));
      if (data.redirect) {
        window.location.href = data.redirect;
        return data;
      }
      if (data.teams) setState(data);
      if (!res.ok) toast(data.error || "Das hat nicht geklappt.", "error");
      return res.ok ? data : null;
    } catch (e) {
      toast("Keine Verbindung – bitte erneut versuchen.", "error");
      return null;
    } finally {
      busy = false;
      root.classList.remove("is-busy");
    }
  }

  async function poll() {
    if (document.hidden || busy) return;
    try {
      const res = await fetch(apiBase, { credentials: "same-origin" });
      if (res.status === 404) {
        window.location.href = root.dataset.home || "../../../";
        return;
      }
      const data = await res.json();
      if (data.status && data.status !== "live") {
        // Finished on another device (or by a request still in flight): show the result.
        window.location.href = data.url + "?neu=1";
        return;
      }
      if (data.version !== state.version) setState(data, true);
    } catch (e) {
      /* ignore transient network errors while polling */
    }
  }

  // ------------------------------------------------------------ state & render
  function setState(next, fromPoll) {
    const prev = state;
    state = next;
    const last = next.events[next.events.length - 1];
    if (last && (!prev || last.seq > prev.seq)) {
      if (last.kind === "goal" && last.forced_swap) {
        toast(`🔄 ${last.team_label} wechselt – 5 Tore geschossen!`, "swap");
      } else if (last.kind === "swap") {
        toast(`🔄 ${last.team_label} wechselt vorzeitig.`, "swap");
      } else if (fromPoll && last.kind === "goal") {
        toast(`⚽ ${last.scorer.name} (${last.shot_label}) – ${last.score.blue}:${last.score.red}`);
      }
    }
    render();
  }

  function playerButton(team, player, position) {
    const isDefense = position === "defense";
    return el(
      "button",
      {
        type: "button",
        class: "k-player-btn",
        disabled: state.decided,
        "aria-label": `Tor von ${player.name}`,
        onclick: () => openShots(team, player, position),
      },
      [
        el("span", { class: "k-pos" }, [
          icon(isDefense ? "fa-shield-halved" : "fa-bolt"),
          document.createTextNode(isDefense ? " Hinten" : " Vorne"),
        ]),
        el("span", { class: "k-avatar k-avatar-lg", text: player.initials, "aria-hidden": "true" }),
        el("span", { class: "k-player-name", text: player.name }),
      ]
    );
  }

  function progressDots(count) {
    const wrap = el("div", { class: "k-dots", title: `${Math.min(count, SWAP_AFTER)} von ${SWAP_AFTER} Toren bis zum Wechsel` });
    for (let i = 0; i < SWAP_AFTER; i++) wrap.append(el("span", { class: i < count ? "is-on" : "" }));
    return wrap;
  }

  function renderSide(team) {
    const t = state.teams[team];
    const side = root.querySelector(`.k-side[data-team="${team}"]`);
    // Show the attacker on top (towards the opponent's goal), defender below.
    const swapInfo = t.swapped
      ? el("div", { class: "k-swap-done" }, [icon("fa-check"), document.createTextNode(" gewechselt")])
      : progressDots(t.own_scored);
    const swapBtn = t.swapped
      ? null
      : el(
          "button",
          {
            type: "button",
            class: "k-swap-btn",
            disabled: !t.can_swap,
            title: t.swap_hint || "",
            onclick: () => {
              if (confirm(`${t.label} wechselt jetzt die Positionen?`)) call("wechsel/", { team });
            },
          },
          [icon("fa-arrows-rotate"), document.createTextNode(" Wechseln")]
        );
    side.replaceChildren(
      ...[
        el("h2", { class: "k-side-title", text: t.label }),
        playerButton(team, t.attacker, "attack"),
        playerButton(team, t.defender, "defense"),
        swapInfo,
        swapBtn,
      ].filter(Boolean)
    );
  }

  function renderTimeline() {
    const list = root.querySelector("[data-timeline]");
    const items = state.events
      .slice()
      .reverse()
      .map((e) => {
        if (e.kind === "swap") {
          return el("li", { class: "k-team-" + e.team }, [
            el("span", { class: "k-tl-score" }, [icon("fa-arrows-rotate")]),
            el("span", { class: "k-tl-text", text: `${e.team_label} wechselt vorzeitig` }),
          ]);
        }
        const text = el("span", { class: "k-tl-text" }, [
          el("strong", { text: e.scorer ? e.scorer.name : "?" }),
          document.createTextNode(` · ${e.shot_label}`),
          e.position_label ? el("span", { class: "k-muted", text: ` (${e.position_label})` }) : null,
        ]);
        return el("li", { class: "k-team-" + e.team }, [
          el("span", { class: "k-tl-score", text: `${e.score.blue}:${e.score.red}` }),
          text,
          e.forced_swap ? el("span", { class: "k-tl-swap", title: "Wechsel nach 5 Toren" }, [icon("fa-arrows-rotate")]) : null,
        ]);
      });
    list.replaceChildren(...items);
    root.querySelector("[data-timeline-empty]").hidden = items.length > 0;
  }

  function render() {
    root.querySelector('[data-score="blue"]').textContent = state.score.blue;
    root.querySelector('[data-score="red"]').textContent = state.score.red;
    root.querySelector("[data-target]").textContent = state.target;
    renderSide("blue");
    renderSide("red");
    renderTimeline();

    const decided = root.querySelector(".k-decided");
    decided.hidden = !state.decided;
    if (state.decided) {
      const w = state.teams[state.winner];
      decided.className = "k-decided k-team-" + state.winner;
      decided.querySelector(".k-decided-title").textContent =
        `${w.label} gewinnt ${state.score.blue}:${state.score.red}!`;
    }
    root.querySelector('[data-action="undo"]').disabled = state.events.length === 0;
    root.querySelector('[data-action="finish-early"]').disabled = state.decided || state.events.length === 0;
  }

  // ------------------------------------------------------------ goal entry
  // Each player operates two rods; the rod last used by a player (or the
  // default for the position) is preselected so a goal stays at two taps.
  const lastRod = {};

  function rodsFor(position) {
    return (state.rods || []).filter((r) => r.position === position);
  }

  function openShots(team, player, position) {
    const rods = rodsFor(position);
    const remembered = rods.find((r) => r.key === lastRod[player.id]);
    const preset = remembered || rods.find((r) => r.default) || rods[0];
    shooter = { team, player, position, rod: preset ? preset.key : null };
    modalEl.querySelector("#shot-title").textContent = `Tor von ${player.name}`;
    renderRods(rods);
    renderShotButtons();
    if (modal) modal.show();
    else {
      const key = prompt("Schussart: " + state.shot_types.map((s) => s.key).join(", "), "other");
      if (key) recordGoal(key);
    }
  }

  function renderRods(rods) {
    const wrap = modalEl.querySelector("[data-rods]");
    wrap.replaceChildren(
      ...rods.map((r) =>
        el(
          "button",
          {
            type: "button",
            role: "radio",
            "aria-checked": String(r.key === shooter.rod),
            class: "k-rod-btn" + (r.key === shooter.rod ? " is-active" : ""),
            onclick: () => {
              shooter.rod = r.key;
              renderRods(rods);
              renderShotButtons();
            },
          },
          [el("span", { class: "k-rod-icon k-rod-" + r.key, "aria-hidden": "true" }), document.createTextNode(r.label)]
        )
      )
    );
  }

  function renderShotButtons() {
    const wrap = modalEl.querySelector("[data-shots]");
    const buttons = state.shot_types
      .filter((s) => (s.rods ? s.rods.includes(shooter.rod) : s.positions.includes(shooter.position)))
      .map((s) =>
        el(
          "button",
          {
            type: "button",
            class: "k-shot-btn k-shot-" + s.key + (s.key === "own" ? " is-own" : ""),
            onclick: () => recordGoal(s.key),
          },
          [document.createTextNode(s.key === "own" ? "Eigentor 🙈" : s.label)]
        )
      );
    wrap.replaceChildren(...buttons);
  }

  async function recordGoal(shotType) {
    if (!shooter) return;
    const { player, rod } = shooter;
    shooter = null;
    if (rod) lastRod[player.id] = rod;
    if (modal) modal.hide();
    vibrate();
    await call("tor/", { scorer: player.id, shot_type: shotType, rod });
  }

  // ------------------------------------------------------------ toolbar
  root.addEventListener("click", async (ev) => {
    const btn = ev.target.closest("[data-action]");
    if (!btn || btn.disabled) return;
    const action = btn.dataset.action;
    if (action === "undo") {
      await call("rueckgaengig/");
    } else if (action === "finish") {
      await call("beenden/");
    } else if (action === "finish-early") {
      const tie = state.score.blue === state.score.red;
      const msg = tie
        ? `Spiel beim Stand von ${state.score.blue}:${state.score.red} beenden? Unentschieden werden nicht gewertet.`
        : `Spiel beim Stand von ${state.score.blue}:${state.score.red} vorzeitig beenden? Es zählt wie ein normales Spiel.`;
      if (confirm(msg)) await call("beenden/");
    } else if (action === "abort") {
      if (confirm("Spiel abbrechen und komplett löschen?")) await call("abbrechen/");
    }
  });

  render();
  setInterval(poll, POLL_MS);
  document.addEventListener("visibilitychange", () => !document.hidden && poll());
})();

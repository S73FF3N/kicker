/* Rating history chart on the player profile. */
(function () {
  "use strict";
  const canvas = document.getElementById("rating-chart");
  const dataEl = document.getElementById("rating-data");
  if (!canvas || !dataEl || !window.Chart) return;

  const points = JSON.parse(dataEl.textContent);
  const accent = getComputedStyle(document.documentElement).getPropertyValue("--accent").trim() || "#f4c430";
  const fmt = new Intl.DateTimeFormat("de-DE", { day: "2-digit", month: "2-digit" });

  new Chart(canvas, {
    type: "line",
    data: {
      labels: points.map((p) => fmt.format(new Date(p.date))),
      datasets: [
        {
          data: points.map((p) => p.rating),
          borderColor: accent,
          backgroundColor: accent,
          borderWidth: 2,
          pointRadius: points.length > 40 ? 0 : 3,
          pointHoverRadius: 5,
          tension: 0.25,
        },
      ],
    },
    options: {
      responsive: true,
      maintainAspectRatio: false,
      interaction: { mode: "index", intersect: false },
      plugins: {
        legend: { display: false },
        tooltip: { callbacks: { label: (ctx) => `Rating ${ctx.parsed.y}` } },
      },
      scales: {
        x: { ticks: { color: "#aaa", maxTicksLimit: 6 }, grid: { display: false } },
        y: { ticks: { color: "#aaa", maxTicksLimit: 5 }, grid: { color: "rgba(255,255,255,.08)" } },
      },
    },
  });
})();

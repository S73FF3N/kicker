/* Rating history and skill radar on the player profile. */
(function () {
  "use strict";
  if (!window.Chart) return;
  const accent = getComputedStyle(document.documentElement).getPropertyValue("--accent").trim() || "#f4c430";
  const grid = "rgba(255,255,255,.1)";
  const ticks = "#aaa";

  const ratingCanvas = document.getElementById("rating-chart");
  const ratingData = document.getElementById("rating-data");
  if (ratingCanvas && ratingData) {
    const points = JSON.parse(ratingData.textContent);
    const fmt = new Intl.DateTimeFormat("de-DE", { day: "2-digit", month: "2-digit" });
    new Chart(ratingCanvas, {
      type: "line",
      data: {
        labels: points.map((p) => fmt.format(new Date(p.date))),
        datasets: [{
          label: "Rating",
          data: points.map((p) => p.rating),
          borderColor: accent,
          backgroundColor: accent,
          borderWidth: 2,
          pointRadius: points.length > 40 ? 0 : 3,
          pointHoverRadius: 5,
          tension: 0.25,
        }, {
          // the estimate; the area down to the rating is the safety deduction
          label: "Geschätzte Stärke",
          data: points.map((p) => p.estimate),
          borderColor: "rgba(255,255,255,.45)",
          backgroundColor: "rgba(244,196,48,.12)",
          borderDash: [5, 4],
          borderWidth: 1.5,
          pointRadius: 0,
          tension: 0.25,
          fill: 0,
        }],
      },
      options: {
        responsive: true,
        maintainAspectRatio: false,
        interaction: { mode: "index", intersect: false },
        plugins: {
          legend: { display: true, labels: { color: ticks, boxWidth: 12, boxHeight: 2 } },
          tooltip: { callbacks: { label: (c) => `${c.dataset.label} ${c.parsed.y}` } },
        },
        scales: {
          x: { ticks: { color: ticks, maxTicksLimit: 6 }, grid: { display: false } },
          y: { ticks: { color: ticks, maxTicksLimit: 5 }, grid: { color: grid } },
        },
      },
    });
  }

  const skillCanvas = document.getElementById("skill-chart");
  const skillData = document.getElementById("skill-data");
  if (skillCanvas && skillData) {
    const radar = JSON.parse(skillData.textContent);
    const tiers = ["", "Bronze", "Silber", "Gold", "Meister"];
    new Chart(skillCanvas, {
      type: "radar",
      data: {
        labels: radar.labels,
        datasets: [{
          data: radar.values,
          borderColor: accent,
          backgroundColor: "rgba(244,196,48,.25)",
          pointBackgroundColor: accent,
          borderWidth: 2,
        }],
      },
      options: {
        responsive: true,
        maintainAspectRatio: false,
        plugins: {
          legend: { display: false },
          tooltip: { callbacks: { label: (c) => tiers[Math.floor(c.parsed.r)] || "noch keine Stufe" } },
        },
        scales: {
          r: {
            min: 0,
            max: 4,
            ticks: { display: false, stepSize: 1 },
            grid: { color: grid },
            angleLines: { color: grid },
            pointLabels: { color: "#ddd", font: { size: 12, weight: "600" } },
          },
        },
      },
    });
  }
})();

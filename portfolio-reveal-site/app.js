function escapeAttr(s) {
  return String(s)
    .replace(/&/g, "&amp;")
    .replace(/"/g, "&quot;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;");
}

const STRATEGY_COLORS = [
  "#31d47a",
  "#66b9ff",
  "#ffb347",
  "#c792ea",
  "#f78fb3",
  "#6ad3c0",
  "#ff9ff3",
  "#54a0ff",
];

/**
 * Benchmark assumption used for "alpha vs S&P 500" math across the deck.
 * Matches the core ETF expected-return assumption (8%/yr) so alpha is
 * consistent with the rest of the projection model — not a live index feed.
 */
const SP500_BENCHMARK_RETURN = 0.08;

const portfolioOptions = [
  {
    id: "dca_70_20_10",
    hint: "Your personal plan. Expected ≈ 70%×8% core + 20%×20% satellites + 10%×15% opportunistic ≈ 11%/yr — illustrative weights, not a forecast. Alpha goal: beat the S&P 500 benchmark (8% assumption).",
    name: "My DCA 70/20/10 (Personal Plan)",
    description: "70% VWCE/VUAA core · 20% IONQ + quantum satellites · 10% opportunistic. Goal: alpha above the S&P 500.",
    annualReturn: 0.11,
    upsideReturn: 0.18,
    downsideReturn: 0.0,
    allocation: [
      { label: "VWCE.DE (core)", weight: 40 },
      { label: "VUAA.L (core)", weight: 30 },
      { label: "IONQ (satellite)", weight: 10 },
      { label: "Quantum satellite (e.g. QBTS/QUBT)", weight: 10 },
      { label: "Opportunistic sleeve", weight: 10, sleeve: "quick_wins" },
    ],
  },
  {
    id: "core_etf",
    hint: "Projection only: ~8% / 11% / 4% annual bands for the chart math — not live Yahoo scores.",
    name: "Core ETF (Low Risk)",
    description: "CSPX + VWCE with global diversified exposure.",
    annualReturn: 0.08,
    upsideReturn: 0.11,
    downsideReturn: 0.04,
    allocation: [
      { label: "CSPX.L", weight: 60 },
      { label: "VWCE.DE", weight: 40 },
    ],
  },
  {
    id: "ai_quantum",
    hint: "Illustrative medium-risk curve; allocation mix is a template, not a broker order.",
    name: "AI + Quantum (Medium Risk)",
    description: "Tech ETF with selective AI and quantum upside.",
    annualReturn: 0.12,
    upsideReturn: 0.18,
    downsideReturn: 0.02,
    allocation: [
      { label: "XDWT.L", weight: 45 },
      { label: "NVDA", weight: 25 },
      { label: "MSFT", weight: 20 },
      { label: "IONQ", weight: 10 },
    ],
  },
  {
    id: "news_alpha",
    hint: "Stress case can go negative in the model to show tail risk — not a forecast of loss.",
    name: "News Alpha (Active)",
    description: "Rotational sleeve based on weekly catalysts.",
    annualReturn: 0.14,
    upsideReturn: 0.22,
    downsideReturn: -0.03,
    allocation: [
      { label: "CSPX.L", weight: 40 },
      { label: "XDWT.L", weight: 25 },
      { label: "NVDA", weight: 20 },
      { label: "Cash / Tactical", weight: 15 },
    ],
  },
  {
    id: "balanced_mix",
    hint: "Recommended here means balanced assumptions in this toy model, not a fiduciary recommendation.",
    name: "Balanced Mix (Recommended)",
    description: "Stable ETF core + AI/Quantum satellites.",
    annualReturn: 0.105,
    upsideReturn: 0.155,
    downsideReturn: 0.01,
    allocation: [
      { label: "CSPX.L", weight: 40 },
      { label: "VWCE.DE", weight: 20 },
      { label: "XDWT.L", weight: 15 },
      { label: "MSFT", weight: 10 },
      { label: "NVDA", weight: 10 },
      { label: "IONQ", weight: 5 },
    ],
  },
  {
    id: "quick_wins",
    hint: "High volatility sleeve in the chart. Real ticker picks come from the scorecard table + watchlist, not this %.",
    name: "Quick Wins (Short-Term)",
    description: "Momentum & catalyst plays; 4–12 week focus, higher volatility.",
    annualReturn: 0.18,
    upsideReturn: 0.35,
    downsideReturn: -0.08,
    shortTerm: true,
    allocation: [
      { label: "EQQQ.L / XDWT.L", weight: 35 },
      { label: "NVDA", weight: 25 },
      { label: "Momentum leaders", weight: 25 },
      { label: "Cash / Stops", weight: 15 },
    ],
  },
  {
    id: "cushioned_quick_wins",
    hint: "Hybrid model: keep a defensive DCA core while running a smaller tactical sleeve for short-term setups.",
    name: "Cushioned Quick Wins",
    description: "Quick-wins sleeve + steady blue-chip/ETF cost-averaging cushion.",
    annualReturn: 0.145,
    upsideReturn: 0.24,
    downsideReturn: 0.01,
    allocation: [
      { label: "CSPX.L", weight: 35 },
      { label: "VWCE.DE", weight: 20 },
      { label: "MSFT", weight: 15 },
      { label: "NVDA", weight: 10 },
      { label: "Quick-wins sleeve", weight: 15, sleeve: "quick_wins" },
      { label: "Cash buffer", weight: 5 },
    ],
  },
];

let selected = portfolioOptions.find((p) => p.id === "dca_70_20_10");
let growthChart;
let compareChart;
let allocationChart;
let arEquityChart;
let arExcessChart;
let arDrawdownChart;
let muRet30Chart;
let muAgentChart;
let muThemeChart;
let compareAll = false;

/** Comma-separated tickers from data/quick-wins.json (watchlist); drives Quick Wins sleeve wording in the mix legend. */
let cachedQuickWinsWatchlist = "";

const executionPlaybooks = {
  dca_70_20_10: {
    objective:
      "DCA every month into a 70/20/10 split and generate alpha above the S&P 500 through the satellite and opportunistic sleeves.",
    why: "The 70% VWCE/VUAA core roughly tracks the market, so it can't beat the S&P 500 on its own — any alpha has to come from the 20% quantum satellites (IONQ + peers) and the 10% opportunistic sleeve compounding faster than the index.",
    steps: [
      "On a fixed day each month, split the contribution: 70% to VWCE/VUAA, 20% to IONQ + quantum satellite, 10% to the opportunistic sleeve.",
      "Core (70%): buy and hold, no timing — this is the ballast, benchmarked to the S&P 500.",
      "Satellites (20%): DCA into IONQ and one other quantum name; cap each at ~10% of portfolio and trim back on big run-ups.",
      "Opportunistic (10%): only deploy on scorecard signals or clear catalysts; if nothing qualifies, let it sit as cash — it rolls over.",
      "Quarterly, compare total portfolio return vs the S&P 500 (CSPX/VUAA as proxy). If satellites lag the index over 12+ months, shrink them toward the core.",
    ],
  },
  core_etf: {
    objective: "Build wealth steadily with broad diversification and lower churn.",
    why: "CSPX + VWCE give wide market exposure, reducing single-stock blowups while compounding over time.",
    steps: [
      "Invest monthly on a fixed day (DCA), regardless of headlines.",
      "Rebalance quarterly back to target weights.",
      "Only trim if one sleeve drifts materially above target weight.",
    ],
  },
  ai_quantum: {
    objective: "Keep growth exposure while avoiding full concentration in one name.",
    why: "AI/quantum names can outperform in strong cycles, but ETF + mega-cap anchors reduce single-event risk.",
    steps: [
      "Open positions in 2-3 entries instead of all at once.",
      "Use smaller sizes for high-volatility tickers (for example IONQ).",
      "Review monthly and rotate into the strongest trend leaders.",
    ],
  },
  news_alpha: {
    objective: "Capture upside from fresh catalysts with defined risk.",
    why: "Catalysts can move prices quickly, but they fade; rules keep churn disciplined.",
    steps: [
      "Only take setups with a clear catalyst and defined invalidation.",
      "Take partial profits into sharp moves; do not let winners round-trip.",
      "Exit quickly if thesis catalyst fails or loses momentum.",
    ],
  },
  balanced_mix: {
    objective: "Blend compounding stability with selective upside.",
    why: "ETF core smooths drawdowns while targeted growth sleeves add return potential.",
    steps: [
      "Keep at least 60% in the core allocation (ETF + quality large caps).",
      "Use satellites for upside, but cap any single high-beta name.",
      "Rebalance monthly to maintain risk profile.",
    ],
  },
  quick_wins: {
    objective: "Pursue short-term momentum while limiting downside per trade.",
    why: "Short-horizon setups can pay fast, but without stop discipline volatility can erase gains.",
    steps: [
      "Enter near the scorecard entry zone; avoid chasing extended prices.",
      "If price closes below the scorecard stop/invalidation, sell and move to cash.",
      "Take partial profits around +8% to +12%, then trail stop on the rest.",
      "Re-scan every cadence window and replace weak names with stronger scores.",
    ],
  },
  cushioned_quick_wins: {
    objective: "Keep quick-win upside, but cushion volatility with steady core accumulation.",
    why: "A blue-chip/ETF base can keep compounding even when tactical trades get stopped out.",
    steps: [
      "Split monthly flow: 70% to ETF/blue-chip DCA, 30% to quick-wins sleeve.",
      "Apply the same stop rule on tactical names: close below stop means exit.",
      "After a stopped trade, recycle only part back to tactical sleeve; keep core DCA untouched.",
      "Rebalance monthly so quick-wins sleeve does not overgrow the cushion.",
    ],
  },
};

function money(value) {
  return new Intl.NumberFormat("en-IE", {
    style: "currency",
    currency: "EUR",
    maximumFractionDigits: 0,
  }).format(value);
}

/** Example total-capital band for legend € amounts (user-facing “€100–€200” sizing). */
const ALLOCATION_TOTAL_MIN = 100;
const ALLOCATION_TOTAL_MAX = 200;

function futureValue(initial, monthly, annualRate, years) {
  const r = annualRate / 12;
  const n = years * 12;
  if (r === 0) return initial + monthly * n;
  return initial * (1 + r) ** n + monthly * (((1 + r) ** n - 1) / r);
}

function buildSeries(initial, monthly, annualRate, years) {
  const points = [];
  for (let y = 0; y <= years; y += 1) {
    points.push(Number(futureValue(initial, monthly, annualRate, y).toFixed(0)));
  }
  return points;
}

function getInputs() {
  return {
    initial: Number(document.getElementById("initialCapital").value),
    monthly: Number(document.getElementById("monthlyContribution").value),
    years: Number(document.getElementById("years").value),
  };
}

function setLabel(id, value) {
  document.getElementById(id).textContent = value;
}

function animateNumber(id, target) {
  const node = document.getElementById(id);
  const obj = { val: 0 };
  const currentText = node.textContent.replace(/[^\d.-]/g, "");
  obj.val = Number(currentText || 0);
  gsap.to(obj, {
    val: target,
    duration: 1.1,
    ease: "power2.out",
    onUpdate: () => {
      node.textContent = money(obj.val);
    },
  });
}

function goToPortfolioMixSlide() {
  const target = document.getElementById("portfolioMixSlide");
  if (!target || typeof Reveal === "undefined" || typeof Reveal.slide !== "function") return;
  const sections = document.querySelectorAll(".reveal .slides > section");
  let h = -1;
  sections.forEach((sec, i) => {
    if (sec === target) h = i;
  });
  if (h < 0) return;
  Reveal.slide(h, 0);
  setTimeout(() => allocationChart?.resize(), 320);
}

function renderPortfolioCards() {
  const container = document.getElementById("portfolioGrid");
  container.innerHTML = "";
  let clickTimer = null;
  portfolioOptions.forEach((p) => {
    const card = document.createElement("div");
    card.className = `portfolio-card ${selected.id === p.id ? "active" : ""}`;
    card.title = "Click to select · double-click to open Portfolio Mix";
    const hintBtn = p.hint
      ? `<button type="button" class="hint-q" title="${escapeAttr(p.hint)}" aria-label="Assumptions for this strategy">?</button>`
      : "";
    card.innerHTML = `<h4><span>${p.name}</span>${hintBtn}</h4><p>${p.description}</p>`;
    const hq = card.querySelector(".hint-q");
    if (hq) {
      hq.addEventListener("click", (e) => e.stopPropagation());
    }
    card.addEventListener("click", (e) => {
      if (e.detail === 1) {
        clickTimer = setTimeout(() => {
          selected = p;
          renderPortfolioCards();
          updateAll(true);
        }, 220);
        return;
      }
      if (e.detail === 2) {
        if (clickTimer) clearTimeout(clickTimer);
        selected = p;
        renderPortfolioCards();
        updateAll(true);
        goToPortfolioMixSlide();
      }
    });
    container.appendChild(card);
  });
}

function updateAllocationLegend() {
  const legend = document.getElementById("allocationLegend");
  legend.innerHTML = "";
  const bg = allocationChart.data.datasets[0].backgroundColor;
  selected.allocation.forEach((item, idx) => {
    const div = document.createElement("div");
    div.className = "legend-item";
    const color = bg[idx % bg.length];
    const frac = item.weight / 100;
    const low = frac * ALLOCATION_TOTAL_MIN;
    const high = frac * ALLOCATION_TOTAL_MAX;
    const sleeveLine =
      item.sleeve === "quick_wins"
        ? `<span class="legend-sleeve">Tickers: use your Quick Wins watchlist — ${
            cachedQuickWinsWatchlist
              ? escapeAttr(cachedQuickWinsWatchlist)
              : "generate data/quick-wins.json (watchlist you pass to the generator)"
          }.</span>`
        : "";
    div.innerHTML = `<span class="legend-color" style="background:${color}"></span><span class="legend-text"><span class="legend-main">${item.label}: ${item.weight}%</span><span class="legend-range">${money(low)} – ${money(high)}</span>${sleeveLine}</span>`;
    legend.appendChild(div);
  });
}

function updatePortfolioMixNotes() {
  const el = document.getElementById("mixQuickWinsNote");
  if (!el) return;
  const hasQuickWinsSleeve = selected.allocation.some((a) => a.sleeve === "quick_wins");
  if (hasQuickWinsSleeve) {
    el.hidden = false;
    el.innerHTML =
      "<strong>Quick-wins sleeve:</strong> this slice is money you deploy on the <strong>same tickers as the Quick Wins scorecard</strong> (symbols come from <em>your</em> watchlist in <code>data/quick-wins.json</code>, not from the donut labels). Open the <strong>Quick Wins (Short-Term)</strong> slide for live rows, entry, and stops.";
    return;
  }
  if (selected.id === "quick_wins") {
    el.hidden = false;
    el.innerHTML =
      "<strong>Which stocks?</strong> The engine does not guess symbols — it only scores tickers <strong>you</strong> put on the watchlist. The donut split here is an <strong>illustrative mix</strong>; actual trades follow the <strong>Quick Wins scorecard</strong> (same watchlist). Names like EQQQ/NVDA in the chart are examples unless you included them when generating JSON.";
    return;
  }
  el.hidden = true;
  el.textContent = "";
}

function benchmarkDataset(initial, monthly, years) {
  return {
    label: "S&P 500 benchmark (8%)",
    data: buildSeries(initial, monthly, SP500_BENCHMARK_RETURN, years),
    borderColor: "#f5d76e",
    borderDash: [7, 5],
    borderWidth: 2,
    pointRadius: 0,
    tension: 0.25,
  };
}

function updateGrowthChart() {
  const { initial, monthly, years } = getInputs();
  const labels = Array.from({ length: years + 1 }, (_, i) => `Year ${i}`);
  growthChart.data.labels = labels;
  if (compareAll) {
    growthChart.data.datasets = portfolioOptions.map((p, idx) => ({
      label: p.name,
      data: buildSeries(initial, monthly, p.annualReturn, years),
      borderColor: STRATEGY_COLORS[idx % STRATEGY_COLORS.length],
      tension: 0.25,
    }));
  } else {
    growthChart.data.datasets = [
      {
        label: "Stress Case",
        data: buildSeries(initial, monthly, selected.downsideReturn, years),
        borderColor: "#ff7a7a",
        tension: 0.25,
      },
      {
        label: "Expected",
        data: buildSeries(initial, monthly, selected.annualReturn, years),
        borderColor: "#31d47a",
        tension: 0.25,
      },
      {
        label: "Best Case",
        data: buildSeries(initial, monthly, selected.upsideReturn, years),
        borderColor: "#66b9ff",
        tension: 0.25,
      },
    ];
  }
  growthChart.data.datasets.push(benchmarkDataset(initial, monthly, years));
  growthChart.update("none");
}

function updateComparePanel() {
  const { initial, monthly, years } = getInputs();
  const labels = Array.from({ length: years + 1 }, (_, i) => `Year ${i}`);
  compareChart.data.labels = labels;
  compareChart.data.datasets = portfolioOptions.map((p, idx) => ({
    label: p.name,
    data: buildSeries(initial, monthly, p.annualReturn, years),
    borderColor: STRATEGY_COLORS[idx % STRATEGY_COLORS.length],
    tension: 0.25,
  }));
  compareChart.data.datasets.push(benchmarkDataset(initial, monthly, years));
  compareChart.update("none");

  const wrap = document.getElementById("compareTableWrap");
  const benchmarkFinal = futureValue(initial, monthly, SP500_BENCHMARK_RETURN, years);
  const rows = portfolioOptions
    .map((p) => {
      const exp = futureValue(initial, monthly, p.annualReturn, years);
      const stress = futureValue(initial, monthly, p.downsideReturn, years);
      const best = futureValue(initial, monthly, p.upsideReturn, years);
      const alphaPct = (p.annualReturn - SP500_BENCHMARK_RETURN) * 100;
      const alphaEur = exp - benchmarkFinal;
      const alphaClass = alphaPct > 0 ? "alpha-pos" : alphaPct < 0 ? "alpha-neg" : "";
      const alphaCell = `<td class="${alphaClass}">${alphaPct >= 0 ? "+" : ""}${alphaPct.toFixed(1)}%/yr (${alphaEur >= 0 ? "+" : ""}${money(alphaEur)})</td>`;
      return `<tr><td>${p.name}</td><td>${money(exp)}</td><td>${money(stress)}</td><td>${money(best)}</td>${alphaCell}</tr>`;
    })
    .join("");
  wrap.innerHTML = `<table class="compare-table"><thead><tr><th>Strategy</th><th>Expected @ ${years}y</th><th>Stress @ ${years}y</th><th>Upside @ ${years}y</th><th>Alpha vs S&amp;P 500 (8%)</th></tr></thead><tbody>${rows}</tbody></table>`;
}

function updateQuickWinsProjection() {
  const el = document.getElementById("quickWinsProjection");
  if (!el) return;
  const q = portfolioOptions.find((p) => p.id === "quick_wins");
  if (!q) return;
  const { initial, monthly } = getInputs();
  const sixMo = futureValue(initial, monthly, q.annualReturn, 0.5);
  const oneY = futureValue(initial, monthly, q.annualReturn, 1);
  el.textContent = `Quick Wins illustrative expected balance: ~${money(sixMo)} at 6 months, ~${money(oneY)} at 1 year (same monthly contribution; high volatility — actual path varies widely).`;
}

function pct(value, digits = 1) {
  return `${value >= 0 ? "+" : ""}${(value * 100).toFixed(digits)}%`;
}

function num(value, digits = 3) {
  return Number(value).toFixed(digits);
}

function renderStrategyDefinition(def, latestExample) {
  const el = document.getElementById("arStrategyDef");
  if (!el || !def) return;

  const agents = (def.agents || [])
    .map(
      (a) => `<div class="ar-agent-chip">
        <strong>${a.name} (${a.weight_pct}%)</strong>
        <ul>${(a.rules || []).map((r) => `<li>${r}</li>`).join("")}</ul>
      </div>`,
    )
    .join("");

  const steps = (def.how_one_cycle_works || [])
    .map((s, i) => `<li><strong>Step ${i + 1}.</strong> ${s}</li>`)
    .join("");

  const rules = def.portfolio_rules || {};
  const cadence = def.cadence || {};
  const universe = (def.universe || []).join(", ");
  const exampleBlock = latestExample
    ? `<div class="ar-example-pick">
        <strong>Latest backtest cycle with picks</strong>
        <p>${latestExample.start} → ${latestExample.end}: 
        <span class="ar-ticker-picks">${(latestExample.tickers || []).join(", ")}</span>
        · strategy ${pct(latestExample.strategy_return)} vs benchmark ${pct(latestExample.benchmark_return)}</p>
        <p class="ar-example-note">These tickers change every ~week when conviction ranks shift — not a fixed “one stock forever.”</p>
      </div>`
    : `<div class="ar-example-pick"><p class="ar-example-note">No picks in the latest cycles (all below conviction threshold → cash).</p></div>`;

  el.innerHTML = `
    <div class="ar-strategy-mission">
      <h3>${def.name || "Tactical sleeve"}</h3>
      <p><strong>Role in 70/20/10:</strong> ${def.portfolio_role || ""}</p>
      <p><strong>Hypothesis:</strong> ${def.hypothesis || ""}</p>
      <p><strong>Goal:</strong> ${def.goal || ""}</p>
    </div>
    ${exampleBlock}
    <div class="ar-strategy-card ar-strategy-card--steps">
      <h4>Which stock? How long?</h4>
      <ol class="ar-steps">${steps}</ol>
    </div>
    <div class="ar-strategy-grid">
      <div class="ar-strategy-card">
        <h4>Universe</h4>
        <p>${universe || "—"}</p>
      </div>
      <div class="ar-strategy-card">
        <h4>Cadence</h4>
        <p>${cadence.summary || "—"}</p>
        <p style="margin-top:0.3rem;">Cost: ${cadence.transaction_cost_bps ?? "—"} bps per position change</p>
      </div>
      <div class="ar-strategy-card">
        <h4>Conviction score</h4>
        <div class="ar-formula">${(def.conviction && def.conviction.formula) || "—"}</div>
        <p style="margin-top:0.35rem;">Each agent scores 0–100; blend → single conviction integer.</p>
      </div>
      <div class="ar-strategy-card ar-strategy-card--agents">
        <h4>Three agents (editable in ${def.source_file || "strategy.py"})</h4>
        <div class="ar-agent-row">${agents}</div>
      </div>
      <div class="ar-strategy-card">
        <h4>Entry</h4>
        <ul>
          <li>${rules.entry || "—"}</li>
          <li>${rules.selection || "—"}</li>
          <li>${rules.sizing || "—"}</li>
        </ul>
      </div>
      <div class="ar-strategy-card">
        <h4>Exit &amp; cash</h4>
        <ul>
          <li>${rules.stop || "—"}</li>
          <li>Hold ${cadence.hold_days ?? "—"} trading days per signal</li>
          <li>${rules.no_signal || "—"}</li>
        </ul>
      </div>
      <div class="ar-strategy-card">
        <h4>Backtest integrity</h4>
        <ul>
          <li>${rules.lookahead || "No lookahead"}</li>
          <li>${def.primary_metric_explain || ""}</li>
        </ul>
      </div>
    </div>
  `;
}

async function loadAutoresearchLab() {
  const meta = document.getElementById("arMeta");
  const metricsEl = document.getElementById("arMetrics");
  const periodTable = document.getElementById("arPeriodTable");
  const expLog = document.getElementById("arExperimentLog");
  const benchLabel = document.getElementById("arBenchmarkLabel");
  if (!meta || !metricsEl) return;

  try {
    const r = await fetch("data/autoresearch.json", { cache: "no-store" });
    if (!r.ok) throw new Error("not found");
    const data = await r.json();
    const m = data.metrics || {};
    const prefix = data.demo ? "[DEMO — run swing-ibkr-gen-autoresearch] " : "";
    if (benchLabel) benchLabel.textContent = data.benchmark_label || "CSPX.L";
    renderStrategyDefinition(data.strategy_definition, data.latest_example);
    meta.textContent =
      `${prefix}Backtest ${data.generated_on || "—"} · ${m.n_periods ?? 0} periods · ` +
      `rebalance ${data.config?.rebalance_days ?? "—"}d · hold ${data.config?.hold_days ?? "—"}d` +
      (data.demo_note ? ` — ${data.demo_note}` : "");

    const primaryClass = m.primary_metric >= 0 ? "" : "neg";
    const alphaClass = m.alpha_annualized >= 0 ? "" : "neg";
    const targetClass = m.meets_alpha_target ? "" : "neg";
    const targetLabel = m.meets_alpha_target ? "✓ above target" : "✗ below target";
    metricsEl.innerHTML = `
      <div class="ar-metric-card"><h5>Alpha vs benchmark</h5><p class="${alphaClass}">${pct(m.alpha_annualized || 0)}/yr</p></div>
      <div class="ar-metric-card"><h5>Alpha target (≥3%)</h5><p class="${targetClass}">${pct(m.alpha_target_annual ?? 0.03)}/yr ${targetLabel}</p></div>
      <div class="ar-metric-card"><h5>Primary metric</h5><p class="${primaryClass}">${num(m.primary_metric || 0)}</p></div>
      <div class="ar-metric-card"><h5>Strategy CAGR</h5><p>${pct(m.annualized_return || 0)}/yr</p></div>
      <div class="ar-metric-card"><h5>Benchmark CAGR</h5><p class="gold">${pct(m.benchmark_annualized_return || 0)}/yr</p></div>
      <div class="ar-metric-card"><h5>Sharpe</h5><p>${num(m.sharpe || 0, 2)}</p></div>
      <div class="ar-metric-card"><h5>Hit rate</h5><p>${((m.hit_rate || 0) * 100).toFixed(0)}%</p></div>
      <div class="ar-metric-card"><h5>Max drawdown</h5><p class="neg">${pct(m.max_drawdown || 0)}</p></div>
    `;

    renderAutoresearchCharts(data);

    const recent = (data.recent_periods || []).slice().reverse();
    const periodRows = recent
      .map(
        (p) => `<tr>
          <td>${p.start} → ${p.end}</td>
          <td>${(p.tickers || []).join(", ") || "— (cash)"}</td>
          <td class="${p.strategy_return >= p.benchmark_return ? "alpha-pos" : "alpha-neg"}">${pct(p.strategy_return)}</td>
          <td>${pct(p.benchmark_return)}</td>
          <td class="${p.strategy_return - p.benchmark_return >= 0 ? "alpha-pos" : "alpha-neg"}">${pct(p.strategy_return - p.benchmark_return)}</td>
        </tr>`,
      )
      .join("");
    periodTable.innerHTML = periodRows
      ? `<h4 style="font-size:0.78rem;color:#b8c7f5;margin:0 0 0.4rem;text-align:left;">Recent rebalance windows</h4>
         <table class="compare-table"><thead><tr><th>Window</th><th>Picks</th><th>Strategy</th><th>Benchmark</th><th>Excess</th></tr></thead><tbody>${periodRows}</tbody></table>`
      : "";

    const exps = (data.experiments || []).slice().reverse();
    const expRows = exps
      .map(
        (e) => `<tr>
          <td>${(e.timestamp_utc || "").replace("T", " ").replace("Z", "")}</td>
          <td class="${e.verdict === "KEEP" ? "alpha-pos" : "alpha-neg"}">${e.verdict}</td>
          <td>${num(e.metrics?.primary_metric ?? 0)}</td>
          <td>${pct(e.metrics?.alpha_annualized ?? 0)}/yr</td>
        </tr>`,
      )
      .join("");
    expLog.innerHTML = expRows
      ? `<h4 style="font-size:0.78rem;color:#b8c7f5;margin:0 0 0.4rem;text-align:left;">Experiment log</h4>
         <table class="compare-table"><thead><tr><th>When (UTC)</th><th>Verdict</th><th>Primary</th><th>Alpha</th></tr></thead><tbody>${expRows}</tbody></table>`
      : "";
  } catch {
    const defEl = document.getElementById("arStrategyDef");
    if (defEl) {
      defEl.innerHTML =
        '<p class="quick-wins-empty">Strategy spec loads from <code>data/autoresearch.json</code>. Run <code>swing-ibkr-gen-autoresearch</code>.</p>';
    }
    meta.textContent = "";
    metricsEl.innerHTML = "";
    if (periodTable) periodTable.innerHTML = "";
    if (expLog) {
      expLog.innerHTML =
        '<p class="quick-wins-empty">No <code>data/autoresearch.json</code> yet. Run <code>swing-ibkr-gen-autoresearch</code> then redeploy.</p>';
    }
  }
}

function renderAutoresearchCharts(data) {
  const curve = data.equity_curve || [];
  const bars = (data.period_bars || []).slice(-24);
  if (!arEquityChart || !curve.length) return;

  const labels = curve.map((p) => p.date);
  arEquityChart.data.labels = labels;
  arEquityChart.data.datasets = [
    {
      label: "Strategy",
      data: curve.map((p) => p.strategy),
      borderColor: "#31d47a",
      tension: 0.2,
      pointRadius: 0,
    },
    {
      label: data.benchmark_label || "Benchmark",
      data: curve.map((p) => p.benchmark),
      borderColor: "#f5d76e",
      borderDash: [6, 4],
      tension: 0.2,
      pointRadius: 0,
    },
  ];
  arEquityChart.update("none");

  if (arExcessChart && bars.length) {
    arExcessChart.data.labels = bars.map((b) => b.date);
    arExcessChart.data.datasets = [
      {
        label: "Excess vs benchmark",
        data: bars.map((b) => b.excess),
        backgroundColor: bars.map((b) => (b.excess >= 0 ? "rgba(49,212,122,0.65)" : "rgba(255,122,122,0.65)")),
      },
    ];
    arExcessChart.update("none");
  }

  if (arDrawdownChart && curve.length) {
    arDrawdownChart.data.labels = labels;
    arDrawdownChart.data.datasets = [
      {
        label: "Drawdown",
        data: curve.map((p) => p.drawdown),
        borderColor: "#ff7a7a",
        backgroundColor: "rgba(255,122,122,0.15)",
        fill: true,
        tension: 0.2,
        pointRadius: 0,
      },
    ];
    arDrawdownChart.update("none");
  }
}

async function loadMomentumUniverse() {
  const meta = document.getElementById("muMeta");
  const explainer = document.getElementById("muExplainer");
  const health = document.getElementById("muHealth");
  const table = document.getElementById("muTickerTable");
  const tips = document.getElementById("muTips");
  if (!meta) return;

  try {
    const r = await fetch("data/momentum-universe.json", { cache: "no-store" });
    if (!r.ok) throw new Error("not found");
    const data = await r.json();
    const h = data.universe_health || {};
    const bt = data.backtest || {};
    const w = data.agent_weights || {};

    meta.textContent =
      `Universe ${data.generated_on || "—"} · ${h.ticker_count ?? 0} tickers · ` +
      `${h.eligible_count ?? 0} above threshold ${data.rules?.score_threshold ?? 72} · ` +
      `benchmark 30d ${pct(data.benchmark_ret30 || 0)}`;

    if (explainer) {
      const ex = data.momentum_explainer || {};
      explainer.innerHTML = `
        <div class="mu-explainer-grid">
          <div class="mu-explainer-card"><h5>Momentum</h5><p>${ex.what || ""}</p></div>
          <div class="mu-explainer-card"><h5>Sharpe &amp; risk</h5><p>${ex.sharpe || ""}</p></div>
          <div class="mu-explainer-card"><h5>Universe</h5><p>${ex.universe || ""}</p></div>
        </div>`;
    }

    if (health) {
      const sharpe = bt.sharpe != null ? bt.sharpe.toFixed(2) : "—";
      const alpha = bt.alpha_annualized != null ? pct(bt.alpha_annualized) + "/yr" : "—";
      health.innerHTML = `
        <div class="ar-metric-card"><h5>Avg 30d momentum</h5><p>${pct(h.avg_ret30 || 0)}</p></div>
        <div class="ar-metric-card"><h5>Avg volatility</h5><p>${((h.avg_vol20 || 0) * 100).toFixed(0)}%</p></div>
        <div class="ar-metric-card"><h5>Eligible picks</h5><p>${h.eligible_count ?? 0} / ${h.ticker_count ?? 0}</p></div>
        <div class="ar-metric-card"><h5>Backtest Sharpe</h5><p>${sharpe}</p></div>
        <div class="ar-metric-card"><h5>Backtest alpha</h5><p class="gold">${alpha}</p></div>
        <div class="ar-metric-card"><h5>MOM weight</h5><p>${((w.momentum || 0.35) * 100).toFixed(0)}%</p></div>
      `;
    }

    const tickers = data.tickers || [];
    if (muRet30Chart && tickers.length) {
      muRet30Chart.data.labels = tickers.map((t) => t.ticker);
      muRet30Chart.data.datasets = [
        {
          label: "30d return",
          data: tickers.map((t) => (t.ret30 || 0) * 100),
          backgroundColor: tickers.map((t) =>
            t.selected ? "rgba(49,212,122,0.85)" : t.eligible ? "rgba(102,185,255,0.7)" : "rgba(255,122,122,0.45)",
          ),
        },
        {
          label: "Benchmark 30d",
          data: tickers.map(() => (data.benchmark_ret30 || 0) * 100),
          type: "line",
          borderColor: "#f5d76e",
          borderDash: [6, 4],
          borderWidth: 2,
          pointRadius: 0,
          fill: false,
        },
      ];
      muRet30Chart.update("none");
    }

    if (muAgentChart && tickers.length) {
      muAgentChart.data.labels = tickers.map((t) => t.ticker);
      muAgentChart.data.datasets = [
        { label: "Technical", data: tickers.map((t) => t.technical), backgroundColor: "rgba(102,185,255,0.75)" },
        { label: "Momentum", data: tickers.map((t) => t.momentum), backgroundColor: "rgba(49,212,122,0.75)" },
        { label: "Risk", data: tickers.map((t) => t.risk), backgroundColor: "rgba(255,179,71,0.75)" },
      ];
      muAgentChart.update("none");
    }

    const themes = data.themes || [];
    if (muThemeChart && themes.length) {
      muThemeChart.data.labels = themes.map((t) => t.label);
      muThemeChart.data.datasets = [
        {
          label: "Headlines (top 3 tickers)",
          data: themes.map((t) => t.headline_count || 0),
          backgroundColor: "rgba(199,146,234,0.7)",
        },
      ];
      muThemeChart.update("none");
    }

    if (table) {
      const rows = tickers
        .map(
          (t) => `<tr>
            <td>${t.ticker}</td>
            <td>${t.conviction}</td>
            <td class="${t.ret30 >= 0 ? "alpha-pos" : "alpha-neg"}">${pct(t.ret30 || 0)}</td>
            <td class="${t.rel_mom30 >= 0 ? "alpha-pos" : "alpha-neg"}">${pct(t.rel_mom30 || 0)}</td>
            <td>${t.momentum}</td>
            <td>${((t.vol20 || 0) * 100).toFixed(0)}%</td>
            <td>${t.theme || "—"}</td>
            <td>${t.selected ? "✓ pick" : t.eligible ? "eligible" : "—"}</td>
          </tr>`,
        )
        .join("");
      table.innerHTML = `<table class="compare-table"><thead><tr>
        <th>Ticker</th><th>Conv.</th><th>30d</th><th>vs bench</th><th>Mom score</th><th>Vol</th><th>Theme</th><th>Status</th>
      </tr></thead><tbody>${rows}</tbody></table>`;
    }

    if (tips) {
      const items = (data.improvement_tips || [])
        .map(
          (tip) => `<div class="mu-tip mu-tip--${tip.priority || "info"}">
            <strong>${tip.title}</strong><p>${tip.body}</p></div>`,
        )
        .join("");
      tips.innerHTML = `<h4 class="pt-section-title">How to improve the universe &amp; momentum edge</h4>${items}`;
    }
  } catch {
    if (meta) meta.textContent = "";
    if (explainer) {
      explainer.innerHTML =
        '<p class="quick-wins-empty">Run <code>swing-ibkr-gen-momentum-universe</code> then redeploy.</p>';
    }
  }
}

async function loadPaperTrialJournal() {
  const meta = document.getElementById("ptMeta");
  const metricsEl = document.getElementById("ptMetrics");
  const openEl = document.getElementById("ptOpenPositions");
  const execEl = document.getElementById("ptExecutions");
  const closedEl = document.getElementById("ptClosedTrades");
  if (!meta || !metricsEl) return;

  function agentBlock(agents) {
    if (!agents) return "";
    return Object.entries(agents)
      .map(
        ([name, block]) =>
          `<div class="pt-agent"><strong>${name}</strong> (${block.score})<ul>${(block.notes || [])
            .map((n) => `<li>${n}</li>`)
            .join("")}</ul></div>`,
      )
      .join("");
  }

  function newsBlock(news) {
    if (!news) return "";
    const heads = (news.sample_headlines || []).map((h) => `<li>${h}</li>`).join("");
    return `<div class="pt-news"><strong>${news.theme || "News"}</strong> · ${news.headline_count ?? "—"} headlines · sentiment ${news.sentiment_score ?? "—"}${heads ? `<ul>${heads}</ul>` : ""}</div>`;
  }

  function plainLanguageBlock(item) {
    const plain = item.plain_language || item.pick_note?.plain_language;
    const company = item.company_context || item.pick_note?.company_context;
    if (!plain && !company) return "";
    return `${plain ? `<div class="pt-plain"><h5>In plain English</h5><p>${plain}</p></div>` : ""}${
      company ? `<div class="pt-company"><h5>What's going on &amp; why it's moving</h5><p>${company}</p></div>` : ""
    }`;
  }

  function pickCard(ex) {
    const agents = agentBlock(ex.agents);
    const news = newsBlock(ex.news);
    const plain = plainLanguageBlock(ex);
    const why = ex.why ? `<p class="pt-why">${ex.why}</p>` : "";
    const detail =
      ex.action === "BUY"
        ? `<p class="pt-trade-detail">€${ex.notional_eur ?? "—"} @ ${ex.entry_price ?? "—"} · stop ${ex.stop_price ?? "—"} · hold until ${ex.hold_until ?? "—"}</p>`
        : ex.return_pct != null
          ? `<p class="pt-trade-detail">${ex.return_pct >= 0 ? "+" : ""}${ex.return_pct}% · ${ex.pnl_eur != null ? ex.pnl_eur + " EUR" : ""}</p>`
          : "";
    return `<article class="pt-exec-card pt-exec-card--${(ex.action || "").toLowerCase()}">
      <header><span class="pt-exec-date">${ex.date || "—"}</span>
        <span class="pt-exec-action">${ex.action || "—"}</span>
        <strong class="pt-exec-ticker">${ex.ticker || ""}</strong>
        ${ex.conviction != null ? `<span class="pt-conviction">conv ${ex.conviction}</span>` : ""}
      </header>
      <p class="pt-exec-summary">${ex.summary || ""}</p>
      ${plain}${why}${detail}${agents}${news}
    </article>`;
  }

  try {
    const r = await fetch("data/paper-trial.json", { cache: "no-store" });
    if (!r.ok) throw new Error("not found");
    const data = await r.json();
    const t = data.trial || {};
    const perf = data.performance || {};
    const prefix = data.demo ? "[DEMO — run swing-ibkr paper-trial init] " : "";

    meta.textContent =
      `${prefix}Trial ${t.trial_id || "—"} · ${t.started_on || "—"} → ${t.ends_on || "—"} · ` +
      `budget €${t.budget_eur ?? "—"} vs ${t.benchmark || "—"} · cash €${t.cash_eur ?? "—"}`;

    if (data.demo || !perf.sleeve_value_eur) {
      metricsEl.innerHTML =
        '<p class="quick-wins-empty">Start a trial: <code>swing-ibkr paper-trial init --days 20 --budget 20</code></p>';
    } else {
      const alphaClass = (perf.alpha_pct || 0) >= 0 ? "" : "neg";
      const targetClass = perf.meets_alpha_target ? "" : "neg";
      metricsEl.innerHTML = `
        <div class="ar-metric-card"><h5>Sleeve value</h5><p>€${perf.sleeve_value_eur}</p></div>
        <div class="ar-metric-card"><h5>Sleeve return</h5><p class="${alphaClass}">${perf.sleeve_return_pct >= 0 ? "+" : ""}${perf.sleeve_return_pct}%</p></div>
        <div class="ar-metric-card"><h5>Benchmark</h5><p class="gold">${perf.benchmark_return_pct >= 0 ? "+" : ""}${perf.benchmark_return_pct}%</p></div>
        <div class="ar-metric-card"><h5>Alpha</h5><p class="${alphaClass}">${perf.alpha_pct >= 0 ? "+" : ""}${perf.alpha_pct}%</p></div>
        <div class="ar-metric-card"><h5>Alpha target</h5><p class="${targetClass}">${perf.alpha_target_pct}% ${perf.meets_alpha_target ? "✓" : "✗"}</p></div>
      `;
    }

    const open = data.open_positions || [];
    openEl.innerHTML = open.length
      ? `<h4 class="pt-section-title">Open positions</h4>${open
          .map(
            (p) => `<div class="pt-position-card">
              <header><strong>${p.ticker}</strong> · entered ${p.entry_date} · €${p.notional_eur}
              ${p.return_pct != null ? `<span class="pt-mtm ${p.return_pct >= 0 ? "alpha-pos" : "alpha-neg"}">${p.return_pct >= 0 ? "+" : ""}${p.return_pct}% MTM</span>` : ""}
              </header>
              <p class="pt-rationale">${p.rationale || ""}</p>
              ${plainLanguageBlock(p)}
              ${agentBlock(p.pick_note?.agents)}${newsBlock(p.pick_note?.news)}
            </div>`,
          )
          .join("")}`
      : "";

    const executions = (data.executions || []).slice().reverse();
    execEl.innerHTML = executions.length
      ? `<h4 class="pt-section-title">Executions &amp; rationale</h4><div class="pt-exec-feed">${executions.map(pickCard).join("")}</div>`
      : data.demo
        ? ""
        : `<p class="quick-wins-empty">No journal entries yet — run <code>swing-ibkr paper-trial run</code>.</p>`;

    const closed = data.closed_trades || [];
    closedEl.innerHTML = closed.length
      ? `<h4 class="pt-section-title">Closed trades</h4>
         <table class="compare-table"><thead><tr><th>Ticker</th><th>Entry</th><th>Exit</th><th>Return</th><th>P&amp;L</th><th>Reason</th></tr></thead>
         <tbody>${closed
           .map(
             (c) => `<tr>
               <td>${c.ticker}</td><td>${c.entry_date}</td><td>${c.exit_date}</td>
               <td class="${c.return_pct >= 0 ? "alpha-pos" : "alpha-neg"}">${c.return_pct >= 0 ? "+" : ""}${c.return_pct}%</td>
               <td>${c.pnl_eur >= 0 ? "+" : ""}${c.pnl_eur} EUR</td><td>${c.reason}</td></tr>`,
           )
           .join("")}</tbody></table>`
      : "";
  } catch {
    meta.textContent = "";
    metricsEl.innerHTML = "";
    if (openEl) openEl.innerHTML = "";
    if (execEl) {
      execEl.innerHTML =
        '<p class="quick-wins-empty">No <code>data/paper-trial.json</code>. Run <code>swing-ibkr-gen-paper-trial</code> then redeploy.</p>';
    }
    if (closedEl) closedEl.innerHTML = "";
  }
}

async function loadQuickWinsScorecard() {
  const meta = document.getElementById("quickWinsMeta");
  const box = document.getElementById("quickWinsScorecard");
  if (!meta || !box) return;
  try {
    const r = await fetch("data/quick-wins.json", { cache: "no-store" });
    if (!r.ok) throw new Error("not found");
    const data = await r.json();
    cachedQuickWinsWatchlist = (data.watchlist || []).join(", ");
    const s = data.settings || {};
    const wl = (data.watchlist || []).join(", ");
    const prefix = data.demo ? "[DEMO DATA — run swing-ibkr-gen-quick-wins for live] " : "";
    meta.textContent = `${prefix}Scorecard ${data.generated_on || "—"} · cadence ${s.cadence_days ?? "—"}d · min hold ${s.min_hold_days ?? "—"}d · threshold ${s.score_threshold ?? "—"} · ${wl}`;
    if (data.demo_note) {
      meta.textContent += ` — ${data.demo_note}`;
    }

    const rows = (data.score_rows || [])
      .map(
        (row) => `<tr>
        <td>${row.ticker}</td>
        <td>${row.last_close}</td>
        <td>${row.conviction}</td>
        <td>${row.action}</td>
        <td>${row.entry_zone}</td>
        <td>${row.invalidation}</td>
        <td>${row.size_pct}%</td>
        <td class="notes-cell">${row.notes}</td>
      </tr>`,
      )
      .join("");

    box.innerHTML = rows
      ? `<table class="compare-table"><thead><tr><th>Ticker</th><th>Last</th><th>Conv.</th><th>Action</th><th>Entry</th><th>Stop</th><th>Size</th><th>Notes</th></tr></thead><tbody>${rows}</tbody></table>`
      : `<p class="quick-wins-empty">No score rows (tickers may lack history on Yahoo Finance).</p>`;
    updateAllocationLegend();
    updatePortfolioMixNotes();
  } catch {
    cachedQuickWinsWatchlist = "";
    meta.textContent = "";
    box.innerHTML =
      '<p class="quick-wins-empty">No <code>data/quick-wins.json</code> yet. From repo: <code>swing-ibkr-gen-quick-wins</code> then redeploy with <code>./deploy.sh</code>.</p>';
    updateAllocationLegend();
    updatePortfolioMixNotes();
  }
}

function updateCharts() {
  updateGrowthChart();
  updateComparePanel();
  allocationChart.data.labels = selected.allocation.map((a) => a.label);
  allocationChart.data.datasets[0].data = selected.allocation.map((a) => a.weight);
  allocationChart.update("none");
  updateAllocationLegend();
}

function updateMetrics(animated = false) {
  if (compareAll) {
    document.getElementById("expectedValue").textContent = "Overlay mode";
    document.getElementById("bestValue").textContent = "See Compare";
    document.getElementById("stressValue").textContent = "slide →";
    return;
  }
  const { initial, monthly, years } = getInputs();
  const expected = futureValue(initial, monthly, selected.annualReturn, years);
  const best = futureValue(initial, monthly, selected.upsideReturn, years);
  const stress = futureValue(initial, monthly, selected.downsideReturn, years);
  if (animated) {
    animateNumber("expectedValue", expected);
    animateNumber("bestValue", best);
    animateNumber("stressValue", stress);
  } else {
    setLabel("expectedValue", money(expected));
    setLabel("bestValue", money(best));
    setLabel("stressValue", money(stress));
  }
}

function getBestBet(inputs) {
  const ranked = portfolioOptions
    .map((p) => {
      const expected = futureValue(inputs.initial, inputs.monthly, p.annualReturn, inputs.years);
      const stress = futureValue(inputs.initial, inputs.monthly, p.downsideReturn, inputs.years);
      const spread = expected - stress;
      const score = expected - spread * 0.35;
      return { portfolio: p, expected, stress, spread, score };
    })
    .sort((a, b) => b.score - a.score);
  return ranked[0];
}

function updateRecommendation() {
  const inputs = getInputs();
  const best = getBestBet(inputs);
  const title = document.getElementById("recommendationTitle");
  const body = document.getElementById("recommendationBody");
  const details = document.getElementById("recommendationDetails");
  if (!best) return;

  title.textContent = `Best Bet: ${best.portfolio.name}`;
  body.textContent = `${best.portfolio.description} This profile currently leads on the risk-adjusted score used here (expected vs stress gap).`;
  details.textContent = `Projected value: ${money(best.expected)} | Stress-case: ${money(best.stress)} | Horizon: ${inputs.years}y | Monthly: ${money(inputs.monthly)}`;
}

function updateExecutionPlan() {
  const selectedEl = document.getElementById("executionSelected");
  const objectiveEl = document.getElementById("executionObjective");
  const whyEl = document.getElementById("executionWhy");
  const stepsEl = document.getElementById("executionSteps");
  if (!selectedEl || !objectiveEl || !whyEl || !stepsEl) return;

  const plan = executionPlaybooks[selected.id];
  if (!plan) return;
  selectedEl.textContent = selected.name;
  objectiveEl.textContent = plan.objective;
  whyEl.textContent = plan.why;
  stepsEl.innerHTML = plan.steps.map((s) => `<li>${s}</li>`).join("");
}

function updateDcaPlanSlide() {
  const coreEl = document.getElementById("dcaCoreAmount");
  const satEl = document.getElementById("dcaSatelliteAmount");
  const oppEl = document.getElementById("dcaOpportunisticAmount");
  const projEl = document.getElementById("dcaAlphaProjection");
  if (!coreEl || !satEl || !oppEl) return;

  const { initial, monthly, years } = getInputs();
  coreEl.textContent = `${money(monthly * 0.7)} / month`;
  satEl.textContent = `${money(monthly * 0.2)} / month`;
  oppEl.textContent = `${money(monthly * 0.1)} / month`;

  if (projEl) {
    const dca = portfolioOptions.find((p) => p.id === "dca_70_20_10");
    const planValue = futureValue(initial, monthly, dca.annualReturn, years);
    const benchValue = futureValue(initial, monthly, SP500_BENCHMARK_RETURN, years);
    const diff = planValue - benchValue;
    projEl.textContent =
      `At ${money(monthly)}/month for ${years} years: plan ≈ ${money(planValue)} vs S&P 500 benchmark ≈ ${money(benchValue)} — ` +
      `${diff >= 0 ? "+" : ""}${money(diff)} of cumulative alpha if the assumptions hold.`;
  }
}

function updateAll(animated = false) {
  const { initial, monthly, years } = getInputs();
  setLabel("initialCapitalValue", initial);
  setLabel("monthlyValue", monthly);
  setLabel("yearsValue", years);
  updateCharts();
  updateMetrics(animated);
  updateRecommendation();
  updateQuickWinsProjection();
  updateExecutionPlan();
  updatePortfolioMixNotes();
  updateDcaPlanSlide();
}

function createCharts() {
  const growthCtx = document.getElementById("growthChart");
  growthChart = new Chart(growthCtx, {
    type: "line",
    data: { labels: [], datasets: [] },
    options: {
      responsive: true,
      animation: { duration: 750 },
      plugins: { legend: { labels: { color: "#d6e2ff" } } },
      scales: {
        x: { ticks: { color: "#9db0e7" }, grid: { color: "rgba(255,255,255,0.08)" } },
        y: { ticks: { color: "#9db0e7" }, grid: { color: "rgba(255,255,255,0.08)" } },
      },
    },
  });

  const compareCtx = document.getElementById("compareChart");
  compareChart = new Chart(compareCtx, {
    type: "line",
    data: { labels: [], datasets: [] },
    options: {
      responsive: true,
      animation: { duration: 750 },
      plugins: { legend: { labels: { color: "#d6e2ff" }, position: "bottom" } },
      scales: {
        x: { ticks: { color: "#9db0e7" }, grid: { color: "rgba(255,255,255,0.08)" } },
        y: { ticks: { color: "#9db0e7" }, grid: { color: "rgba(255,255,255,0.08)" } },
      },
    },
  });

  const allocCtx = document.getElementById("allocationChart");
  allocationChart = new Chart(allocCtx, {
    type: "doughnut",
    data: {
      labels: [],
      datasets: [
        {
          data: [],
          backgroundColor: STRATEGY_COLORS,
          borderWidth: 0,
        },
      ],
    },
    options: {
      responsive: true,
      maintainAspectRatio: true,
      aspectRatio: 1,
      layout: {
        padding: 8,
      },
      plugins: {
        legend: { display: false },
        tooltip: {
          callbacks: {
            afterLabel(ctx) {
              const w = Number(ctx.raw) || 0;
              const frac = w / 100;
              const low = frac * ALLOCATION_TOTAL_MIN;
              const high = frac * ALLOCATION_TOTAL_MAX;
              return `At €${ALLOCATION_TOTAL_MIN}–€${ALLOCATION_TOTAL_MAX} total: ${money(low)} – ${money(high)}`;
            },
          },
        },
      },
    },
  });
}

function createAutoresearchCharts() {
  const baseScale = {
    x: { ticks: { color: "#9db0e7", maxTicksLimit: 8 }, grid: { color: "rgba(255,255,255,0.06)" } },
    y: { ticks: { color: "#9db0e7" }, grid: { color: "rgba(255,255,255,0.06)" } },
  };
  const eqCtx = document.getElementById("arEquityChart");
  if (eqCtx) {
    arEquityChart = new Chart(eqCtx, {
      type: "line",
      data: { labels: [], datasets: [] },
      options: {
        responsive: true,
        animation: { duration: 600 },
        plugins: { legend: { labels: { color: "#d6e2ff", boxWidth: 12 } } },
        scales: baseScale,
      },
    });
  }
  const exCtx = document.getElementById("arExcessChart");
  if (exCtx) {
    arExcessChart = new Chart(exCtx, {
      type: "bar",
      data: { labels: [], datasets: [] },
      options: {
        responsive: true,
        animation: { duration: 600 },
        plugins: { legend: { display: false } },
        scales: baseScale,
      },
    });
  }
  const ddCtx = document.getElementById("arDrawdownChart");
  if (ddCtx) {
    arDrawdownChart = new Chart(ddCtx, {
      type: "line",
      data: { labels: [], datasets: [] },
      options: {
        responsive: true,
        animation: { duration: 600 },
        plugins: { legend: { display: false } },
        scales: baseScale,
      },
    });
  }
}

function createMomentumCharts() {
  const retCtx = document.getElementById("muRet30Chart");
  if (retCtx) {
    muRet30Chart = new Chart(retCtx, {
      type: "bar",
      data: { labels: [], datasets: [] },
      options: {
        responsive: true,
        plugins: { legend: { labels: { color: "#d6e2ff", boxWidth: 12 } } },
        scales: {
          x: { ticks: { color: "#9db0e7" }, grid: { color: "rgba(255,255,255,0.06)" } },
          y: {
            ticks: { color: "#9db0e7", callback: (v) => `${v}%` },
            grid: { color: "rgba(255,255,255,0.06)" },
            title: { display: true, text: "% return", color: "#9db0e7" },
          },
        },
      },
    });
  }
  const agentCtx = document.getElementById("muAgentChart");
  if (agentCtx) {
    muAgentChart = new Chart(agentCtx, {
      type: "bar",
      data: { labels: [], datasets: [] },
      options: {
        responsive: true,
        plugins: { legend: { labels: { color: "#d6e2ff", boxWidth: 12 } } },
        scales: {
          x: { stacked: false, ticks: { color: "#9db0e7" }, grid: { color: "rgba(255,255,255,0.06)" } },
          y: {
            max: 100,
            ticks: { color: "#9db0e7" },
            grid: { color: "rgba(255,255,255,0.06)" },
            title: { display: true, text: "Agent score", color: "#9db0e7" },
          },
        },
      },
    });
  }
  const themeCtx = document.getElementById("muThemeChart");
  if (themeCtx) {
    muThemeChart = new Chart(themeCtx, {
      type: "bar",
      data: { labels: [], datasets: [] },
      options: {
        responsive: true,
        indexAxis: "y",
        plugins: { legend: { display: false } },
        scales: {
          x: { ticks: { color: "#9db0e7" }, grid: { color: "rgba(255,255,255,0.06)" } },
          y: { ticks: { color: "#9db0e7" }, grid: { color: "rgba(255,255,255,0.06)" } },
        },
      },
    });
  }
}

function init() {
  Reveal.initialize({
    hash: true,
    transition: "slide",
    backgroundTransition: "fade",
  });

  createCharts();
  createAutoresearchCharts();
  createMomentumCharts();
  renderPortfolioCards();
  updateAll(false);
  loadQuickWinsScorecard();
  loadAutoresearchLab();
  loadMomentumUniverse();
  loadPaperTrialJournal();

  ["initialCapital", "monthlyContribution", "years"].forEach((id) => {
    document.getElementById(id).addEventListener("input", () => updateAll(true));
  });
  document.getElementById("compareAll").addEventListener("change", (e) => {
    compareAll = e.target.checked;
    updateAll(true);
  });

  Reveal.on("slidechanged", () => {
    setTimeout(() => {
      growthChart?.resize();
      compareChart?.resize();
      allocationChart?.resize();
      arEquityChart?.resize();
      arExcessChart?.resize();
      arDrawdownChart?.resize();
      muRet30Chart?.resize();
      muAgentChart?.resize();
      muThemeChart?.resize();
    }, 280);
  });

  document.querySelectorAll(".book-scroll .hint-q, .compare-intro .hint-q").forEach((btn) => {
    btn.addEventListener("click", (e) => e.stopPropagation());
  });

  gsap.from(".hero-title", { y: 18, opacity: 0, duration: 1.1, ease: "power3.out" });
  gsap.from(".chip", { y: 8, opacity: 0, duration: 0.8, stagger: 0.07, delay: 0.25 });
}

init();

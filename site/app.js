"use strict";

const SCHEMA_VERSION = 1;
const STALE_AFTER_MS = 10 * 24 * 60 * 60 * 1000;
const METRIC_LABELS = {
  close: "Close (TRI)",
  pe: "P/E",
  pb: "P/B",
  div_yield: "Div yield %",
  roe: "ROE %",
};
const METRIC_COLORS = {
  close: "#2563eb",
  pe: "#0e9594",
  pb: "#7c3aed",
  div_yield: "#b45309",
  roe: "#b3261e",
};

let screener = null;
let manifest = null;
let currentDetail = null;
let detailRequest = 0;
let sortState = { key: null, direction: 1 };

function el(id) {
  return document.getElementById(id);
}

function fmt(value, digits) {
  if (value === null || value === undefined || Number.isNaN(value)) return "—";
  return Number(value).toLocaleString("en-IN", {
    minimumFractionDigits: digits === undefined ? 2 : digits,
    maximumFractionDigits: digits === undefined ? 2 : digits,
  });
}

function showError(message) {
  const banner = el("error-banner");
  banner.textContent = message;
  banner.hidden = false;
}

function plotlyReady() {
  if (typeof Plotly === "undefined") {
    showError("Plotly failed to load from CDN; charts unavailable.");
    return false;
  }
  return true;
}

async function fetchJson(path) {
  let response;
  try {
    response = await fetch(path, { cache: "no-cache" });
  } catch (err) {
    throw new Error(`Could not fetch ${path} (${err.message}). Has the data export been generated?`);
  }
  if (!response.ok) {
    throw new Error(`Could not fetch ${path} (HTTP ${response.status}). Has the data export been generated?`);
  }
  const payload = await response.json();
  if (payload.schema_version !== SCHEMA_VERSION) {
    throw new Error(`Unsupported schema_version in ${path}: ${payload.schema_version}`);
  }
  return payload;
}

function quantile(sorted, q) {
  if (!sorted.length) return null;
  const pos = (sorted.length - 1) * q;
  const base = Math.floor(pos);
  const rest = pos - base;
  if (sorted[base + 1] !== undefined) {
    return sorted[base] + rest * (sorted[base + 1] - sorted[base]);
  }
  return sorted[base];
}

function rowsFor(detail, metric) {
  return detail.rows.filter((row) => row[metric] !== null && row[metric] !== undefined);
}

function renderLatestCards(detail) {
  const wrap = el("latest-cards");
  wrap.textContent = "";
  for (const metric of Object.keys(METRIC_LABELS)) {
    const stats = detail.stats[metric] || {};
    const card = document.createElement("div");
    card.className = "card";

    const label = document.createElement("div");
    label.className = "card-label";
    label.textContent = METRIC_LABELS[metric];

    const value = document.createElement("div");
    value.className = "card-value";
    value.textContent = fmt(stats.latest);

    const sub = document.createElement("div");
    sub.className = "card-sub";
    const zone = stats.zone ? ` · ${stats.zone}` : "";
    const pct = stats.percentile === null || stats.percentile === undefined
      ? ""
      : ` · ${fmt(stats.percentile, 0)}th pct`;
    sub.textContent = `median ${fmt(stats.median)}${pct}${zone}`;

    card.append(label, value, sub);
    wrap.appendChild(card);
  }
}

function renderStatsTable(detail) {
  const tbody = el("stats-table").querySelector("tbody");
  tbody.textContent = "";
  for (const metric of Object.keys(METRIC_LABELS)) {
    const stats = detail.stats[metric] || {};
    const tr = document.createElement("tr");
    const cells = [
      METRIC_LABELS[metric],
      fmt(stats.latest),
      detail.latest ? detail.latest.date : "—",
      fmt(stats.median),
      fmt(stats.mean),
      fmt(stats.std),
      fmt(stats.mad),
      stats.percentile === null || stats.percentile === undefined ? "—" : `${fmt(stats.percentile, 0)}`,
      stats.zone || "—",
      fmt(stats.z_score),
      fmt(stats.robust_z_score),
      stats.count === null || stats.count === undefined ? "—" : String(stats.count),
    ];
    cells.forEach((text, index) => {
      const td = document.createElement("td");
      td.textContent = text;
      if (index === 8 && stats.zone) {
        td.className = `zone-${stats.zone.toLowerCase().replace(/\s+/g, "-")}`;
      }
      tr.appendChild(td);
    });
    tbody.appendChild(tr);
  }
}

function renderPriceChart(detail) {
  if (!plotlyReady()) return;
  const dates = detail.rows.map((row) => row.date);
  const traces = [];
  const layout = {
    title: `${detail.name} — price & valuation history`,
    xaxis: { title: "Date" },
    yaxis: { title: "Close (TRI)", side: "left" },
    legend: { orientation: "h", y: 1.12 },
    hovermode: "x unified",
    margin: { t: 60, r: 30, b: 50, l: 60 },
  };

  let axisNumber = 1;
  for (const metric of Object.keys(METRIC_LABELS)) {
    const toggle = el(`toggle-${metric}`);
    if (!toggle || !toggle.checked) continue;
    const subset = rowsFor(detail, metric);
    if (!subset.length) continue;
    const axisName = axisNumber === 1 ? "y" : `y${axisNumber}`;
    traces.push({
      x: subset.map((row) => row.date),
      y: subset.map((row) => row[metric]),
      mode: "lines",
      name: METRIC_LABELS[metric],
      line: { color: METRIC_COLORS[metric], width: metric === "close" ? 2 : 1.4 },
      yaxis: axisName,
    });
    if (axisNumber > 1) {
      layout[axisName] = {
        title: METRIC_LABELS[metric],
        overlaying: "y",
        side: "right",
        showgrid: false,
        position: 1 - (axisNumber - 2) * 0.09,
      };
    }
    axisNumber += 1;
  }
  if (!traces.length) {
    traces.push({ x: dates, y: dates.map(() => null), mode: "lines", name: "no metric selected" });
  }
  Plotly.newPlot("price-chart", traces, layout, { responsive: true });
}

function renderPeChart(detail) {
  if (!plotlyReady()) return;
  const subset = rowsFor(detail, "pe");
  const traces = [{
    x: subset.map((row) => row.date),
    y: subset.map((row) => row.pe),
    mode: "lines",
    name: "P/E",
    line: { color: METRIC_COLORS.pe, width: 1.6 },
  }];
  const layout = {
    title: `${detail.name} — P/E with percentile valuation bands`,
    xaxis: { title: "Date" },
    yaxis: { title: "P/E" },
    margin: { t: 60, r: 30, b: 50, l: 60 },
    shapes: [],
    annotations: [],
  };

  if (el("toggle-bands").checked && subset.length) {
    const values = subset.map((row) => row.pe).sort((a, b) => a - b);
    const bands = [
      { from: null, to: quantile(values, 0.2), fill: "rgba(19,122,63,0.18)", label: "Undervalued (<20th pct)" },
      { from: quantile(values, 0.2), to: quantile(values, 0.8), fill: "rgba(37,99,235,0.10)", label: "Fairly valued" },
      { from: quantile(values, 0.8), to: null, fill: "rgba(179,38,30,0.18)", label: "Overvalued (>80th pct)" },
    ];
    const yMax = values[values.length - 1];
    for (const band of bands) {
      const y0 = band.from === null ? 0 : band.from;
      const y1 = band.to === null ? yMax : band.to;
      layout.shapes.push({
        type: "rect", xref: "paper", yref: "y",
        x0: 0, x1: 1, y0, y1,
        fillcolor: band.fill, line: { width: 0 }, layer: "below",
      });
      layout.annotations.push({
        xref: "paper", yref: "y", x: 0.01, y: y1,
        text: band.label, showarrow: false, yanchor: "bottom",
        font: { size: 11, color: "#16202a" },
      });
    }
  }
  Plotly.newPlot("pe-chart", traces, layout, { responsive: true });
}

function renderZoneDistribution() {
  const wrap = el("zone-distribution");
  wrap.textContent = "";
  const counts = {};
  for (const row of screener.indices) {
    counts[row.pe_zone || "Unknown"] = (counts[row.pe_zone || "Unknown"] || 0) + 1;
  }
  for (const zone of ["Undervalued", "Fairly valued", "Overvalued"]) {
    const card = document.createElement("div");
    card.className = "card";
    const label = document.createElement("div");
    label.className = "card-label";
    label.textContent = `PE ${zone.toLowerCase()}`;
    const value = document.createElement("div");
    value.className = "card-value";
    value.textContent = String(counts[zone] || 0);
    card.append(label, value);
    wrap.appendChild(card);
  }
}

function renderScatter() {
  if (!plotlyReady()) return;
  const points = screener.indices.filter(
    (row) => row.pe_latest !== null && row.roe_latest !== null,
  );
  const bySegment = {};
  for (const row of points) {
    if (!bySegment[row.segment]) bySegment[row.segment] = [];
    bySegment[row.segment].push(row);
  }
  const traces = Object.entries(bySegment).map(([segment, rows]) => ({
    x: rows.map((row) => row.roe_latest),
    y: rows.map((row) => row.pe_latest),
    mode: "markers",
    name: segment,
    text: rows.map((row) => `${row.name} (div yield ${fmt(row.div_yield_latest)}%)`),
    hovertemplate: "%{text}<br>ROE %{x:.2f}% · PE %{y:.2f}<extra>%{fullData.name}</extra>",
    marker: {
      size: rows.map((row) => {
        const dy = row.div_yield_latest;
        return dy === null || dy === undefined ? 8 : Math.min(30, Math.max(6, 6 + dy * 4));
      }),
      sizemode: "diameter",
      opacity: 0.75,
    },
  }));
  Plotly.newPlot("scatter-chart", traces, {
    title: "PE vs ROE (bubble size = dividend yield)",
    xaxis: { title: "ROE % (profitability)" },
    yaxis: { title: "PE (valuation)" },
    legend: { orientation: "h", y: 1.12 },
    margin: { t: 60, r: 30, b: 50, l: 60 },
  }, { responsive: true });
}

function compareRows(a, b, key) {
  const av = a[key];
  const bv = b[key];
  if (av === null || av === undefined) return 1;
  if (bv === null || bv === undefined) return -1;
  if (typeof av === "number" && typeof bv === "number") return av - bv;
  return String(av).localeCompare(String(bv));
}

function renderScreenerTable() {
  const rows = [...screener.indices];
  if (sortState.key) {
    rows.sort((a, b) => {
      const av = a[sortState.key];
      const bv = b[sortState.key];
      if (av === null || av === undefined) return bv === null || bv === undefined ? 0 : 1;
      if (bv === null || bv === undefined) return -1;
      return sortState.direction * compareRows(a, b, sortState.key);
    });
  }
  const tbody = el("screener-table").querySelector("tbody");
  tbody.textContent = "";
  for (const row of rows) {
    const tr = document.createElement("tr");
    const zoneTd = document.createElement("td");
    zoneTd.textContent = row.pe_zone || "—";
    if (row.pe_zone) {
      zoneTd.className = `zone-${row.pe_zone.toLowerCase().replace(/\s+/g, "-")}`;
    }
    const cells = [
      row.name,
      row.segment,
      fmt(row.pe_latest),
      row.pe_percentile === null || row.pe_percentile === undefined ? "—" : fmt(row.pe_percentile, 0),
      null,
      fmt(row.pb_latest),
      fmt(row.div_yield_latest),
      fmt(row.roe_latest),
      row.latest_date || "—",
    ];
    cells.forEach((text) => {
      const td = document.createElement("td");
      td.textContent = text === null ? "" : text;
      tr.appendChild(td);
    });
    tr.children[4].replaceWith(zoneTd);
    tr.addEventListener("click", () => {
      el("index-select").value = row.slug;
      el("index-select").dispatchEvent(new Event("change"));
      window.scrollTo({ top: 0, behavior: "smooth" });
    });
    tbody.appendChild(tr);
  }
}

function downloadCsv() {
  const headers = [
    "name", "slug", "segment", "latest_date", "close_latest",
    "pe_latest", "pe_median", "pe_percentile", "pe_zone", "pe_z_score",
    "pb_latest", "pb_median", "pb_percentile", "pb_zone", "pb_z_score",
    "div_yield_latest", "div_yield_median", "div_yield_percentile", "div_yield_zone",
    "roe_latest", "roe_median", "roe_percentile", "roe_zone",
  ];
  const escapeCell = (value) => {
    if (value === null || value === undefined) return "";
    const text = String(value);
    return /[",\n]/.test(text) ? `"${text.replace(/"/g, '""')}"` : text;
  };
  const lines = [headers.join(",")];
  for (const row of screener.indices) {
    lines.push(headers.map((key) => escapeCell(row[key])).join(","));
  }
  const blob = new Blob([lines.join("\n") + "\n"], { type: "text/csv;charset=utf-8" });
  const url = URL.createObjectURL(blob);
  const link = document.createElement("a");
  link.href = url;
  link.download = "market-cycle-screener.csv";
  link.click();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}

async function loadDetail(slug) {
  const request = ++detailRequest;
  const detail = await fetchJson(`./data/indices/${slug}.json`);
  if (request !== detailRequest) return;
  currentDetail = detail;
  renderLatestCards(currentDetail);
  renderStatsTable(currentDetail);
  renderPriceChart(currentDetail);
  renderPeChart(currentDetail);
}

function bindControls() {
  el("index-select").addEventListener("change", (event) => {
    loadDetail(event.target.value).catch((err) => showError(err.message));
  });
  for (const metric of Object.keys(METRIC_LABELS)) {
    el(`toggle-${metric}`).addEventListener("change", () => {
      if (currentDetail) renderPriceChart(currentDetail);
    });
  }
  el("toggle-bands").addEventListener("change", () => {
    if (currentDetail) renderPeChart(currentDetail);
  });
  el("csv-download").addEventListener("click", downloadCsv);
  el("screener-table").querySelectorAll("th[data-sort]").forEach((th) => {
    th.addEventListener("click", () => {
      const key = th.dataset.sort;
      if (sortState.key === key) {
        sortState.direction *= -1;
      } else {
        sortState = { key, direction: 1 };
      }
      renderScreenerTable();
    });
  });
}

async function init() {
  try {
    manifest = await fetchJson("./data/indices_manifest.json");
    screener = await fetchJson("./data/screener.json");
  } catch (err) {
    showError(err.message);
    el("last-refreshed").textContent = "Last refreshed: unavailable";
    return;
  }

  const generated = new Date(manifest.generated_at);
  el("last-refreshed").textContent = `Last refreshed: ${generated.toLocaleString("en-IN")} (${manifest.generated_at})`;
  if (Number.isNaN(generated.getTime()) || Date.now() - generated.getTime() > STALE_AFTER_MS) {
    const stale = el("stale-banner");
    stale.textContent = `Data may be stale: last generated at ${manifest.generated_at}. The weekly refresh may have failed.`;
    stale.hidden = false;
  }

  const select = el("index-select");
  for (const row of screener.indices) {
    const option = document.createElement("option");
    option.value = row.slug;
    option.textContent = `${row.name} (${row.segment})`;
    select.appendChild(option);
  }

  renderZoneDistribution();
  renderScatter();
  renderScreenerTable();
  bindControls();

  const first = screener.indices[0];
  if (first) {
    select.value = first.slug;
    await loadDetail(first.slug);
  }
}

document.addEventListener("DOMContentLoaded", () => {
  init().catch((err) => showError(err.message));
});

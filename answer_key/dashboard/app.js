/* Jabee dashboard — client-side cross-filtering & drilldown over row-level data.
   Loads web/data/dashboard.json (integer-encoded rows + dimension lists) and
   re-aggregates in the browser on every filter change. */

const PALETTE = [
  "#6c8cff", "#46d2b6", "#ffb454", "#ff6b8b", "#9b8cff",
  "#4fc3f7", "#a3e635", "#f472b6", "#fbbf24", "#34d399",
  "#60a5fa", "#f87171", "#c084fc", "#22d3ee", "#facc15",
];
const MUTED = "#3a4166";

Chart.defaults.color = "#9aa3c4";
Chart.defaults.borderColor = "#2c3358";
Chart.defaults.font.family = "Segoe UI, system-ui, sans-serif";

const $ = (id) => document.getElementById(id);
let CUR = "$";  // currency symbol, set from data.meta.currency
const fmtUSD = (n) => (n == null ? "—" : CUR + Math.round(n).toLocaleString());
const fmtUSDk = (n) => (n == null ? "—" : CUR + Math.round(n / 1000) + "k");
const fmtNum = (n) => (n == null ? "—" : Number(n).toLocaleString());
const median = (a) => {
  if (!a.length) return null;
  const s = [...a].sort((x, y) => x - y), m = s.length >> 1;
  return s.length % 2 ? s[m] : (s[m - 1] + s[m]) / 2;
};

// Postings row: [roleIx, workIx, monthIx, salary|null, companyIx, [skillIx...]]
const P_ROLE = 0, P_WORK = 1, P_MONTH = 2, P_SAL = 3, P_CO = 4, P_SK = 5;
// Application row: [roleIx, workIx, monthIx, genderIx, ageIx, eduIx, stageIx, hired]
const A_ROLE = 0, A_WORK = 1, A_MONTH = 2, A_GEN = 3, A_AGE = 4, A_EDU = 5, A_STAGE = 6, A_HIRE = 7;

let D = null;          // raw data
let dims = null;       // dimension lists
const charts = {};     // canvasId -> Chart
let fp = [], fa = [];  // current filtered postings / applications
let current = "overview";
const dirty = new Set();

// Which dimension a chart's bars cross-filter on (for click + highlight).
const CHART_DIM = {
  c_role: "role", c_remote: "work", c_companies: "company", c_skills: "skill",
  c_salrole: "role", c_salskill: "skill", c_funnel: "stageMin",
  c_fair_gender: "gender", c_fair_age: "ageBand", c_fair_edu: "education",
};
const DIM_LABEL = {
  role: "Role", work: "Work", skill: "Skill", company: "Company",
  gender: "Gender", ageBand: "Age", education: "Education", stageMin: "Reached",
};
let DIM_VALUES = {};   // dim -> label list (filled after load)

const filters = {
  role: new Set(), work: new Set(), skill: new Set(), company: new Set(),
  gender: new Set(), ageBand: new Set(), education: new Set(),
  stageMin: null, monthFrom: null, monthTo: null, salaried: false,
};

/* ---------------- filtering ---------------- */
function matchPosting(p) {
  if (filters.role.size && !filters.role.has(p[P_ROLE])) return false;
  if (filters.work.size && !filters.work.has(p[P_WORK])) return false;
  if (filters.company.size && !filters.company.has(p[P_CO])) return false;
  if (filters.salaried && p[P_SAL] == null) return false;
  if (filters.monthFrom != null && (p[P_MONTH] < 0 || p[P_MONTH] < filters.monthFrom)) return false;
  if (filters.monthTo != null && (p[P_MONTH] < 0 || p[P_MONTH] > filters.monthTo)) return false;
  if (filters.skill.size) {
    let hit = false;
    for (const s of p[P_SK]) if (filters.skill.has(s)) { hit = true; break; }
    if (!hit) return false;
  }
  return true;
}
function matchApp(a) {
  if (filters.role.size && !filters.role.has(a[A_ROLE])) return false;
  if (filters.work.size && !filters.work.has(a[A_WORK])) return false;
  if (filters.gender.size && !filters.gender.has(a[A_GEN])) return false;
  if (filters.ageBand.size && !filters.ageBand.has(a[A_AGE])) return false;
  if (filters.education.size && !filters.education.has(a[A_EDU])) return false;
  if (filters.stageMin != null && a[A_STAGE] < filters.stageMin) return false;
  if (filters.monthFrom != null && (a[A_MONTH] < 0 || a[A_MONTH] < filters.monthFrom)) return false;
  if (filters.monthTo != null && (a[A_MONTH] < 0 || a[A_MONTH] > filters.monthTo)) return false;
  return true;
}

/* ---------------- chart upsert ---------------- */
function colorsFor(dim, idxList) {
  const sel = dim && filters[dim] instanceof Set ? filters[dim] : null;
  return idxList.map((idx, i) => {
    const base = PALETTE[i % PALETTE.length];
    if (sel && sel.size) return sel.has(idx) ? base : MUTED;
    return base;
  });
}

function clickHandler(canvasId) {
  const dim = CHART_DIM[canvasId];
  return (evt, els, chart) => {
    if (!els.length || !dim) return;
    const label = chart.data.labels[els[0].index];
    const idx = (DIM_VALUES[dim] || dims.stages).indexOf(label);
    if (idx < 0) return;
    if (dim === "stageMin") filters.stageMin = filters.stageMin === idx ? null : idx;
    else filters[dim].has(idx) ? filters[dim].delete(idx) : filters[dim].add(idx);
    onFilterChange();
  };
}

function upsertBar(id, labels, values, idxList, { horizontal, money, single } = {}) {
  const dim = CHART_DIM[id];
  const colors = single ? labels.map((_, i) => single) : colorsFor(dim, idxList || labels.map((_, i) => i));
  if (charts[id]) {
    const c = charts[id];
    c.data.labels = labels;
    c.data.datasets[0].data = values;
    c.data.datasets[0].backgroundColor = colors;
    c._idxList = idxList;
    c.update();
    return;
  }
  charts[id] = new Chart($(id), {
    type: "bar",
    data: { labels, datasets: [{ data: values, backgroundColor: colors, borderRadius: 6, maxBarThickness: 42 }] },
    options: {
      indexAxis: horizontal ? "y" : "x",
      responsive: true, maintainAspectRatio: false,
      onClick: clickHandler(id),
      onHover: (e, els) => (e.native.target.style.cursor = els.length && CHART_DIM[id] ? "pointer" : "default"),
      scales: {
        x: horizontal ? { ticks: { callback: (v) => (money ? fmtUSDk(v) : v) }, grid: { display: false } } : { grid: { display: false } },
        y: horizontal ? { grid: { display: false } } : { ticks: { callback: (v) => (money ? fmtUSDk(v) : v) } },
      },
      plugins: {
        legend: { display: false },
        tooltip: { callbacks: { label: (c) => (money ? fmtUSD(c.raw) : fmtNum(c.raw)) } },
      },
    },
  });
}

function upsertDoughnut(id, labels, values) {
  if (charts[id]) {
    charts[id].data.labels = labels;
    charts[id].data.datasets[0].data = values;
    charts[id].update();
    return;
  }
  charts[id] = new Chart($(id), {
    type: "doughnut",
    data: { labels, datasets: [{ data: values, backgroundColor: PALETTE, borderColor: "#1c2138", borderWidth: 2 }] },
    options: { responsive: true, maintainAspectRatio: false, cutout: "58%", plugins: { legend: { position: "right", labels: { boxWidth: 12, padding: 12 } } } },
  });
}

function upsertLine(id, labels, values) {
  if (charts[id]) {
    charts[id].data.labels = labels;
    charts[id].data.datasets[0].data = values;
    charts[id].update();
    return;
  }
  charts[id] = new Chart($(id), {
    type: "line",
    data: { labels, datasets: [{ data: values, borderColor: PALETTE[0], backgroundColor: "rgba(108,140,255,0.18)", fill: true, tension: 0.3, pointRadius: 2, borderWidth: 2 }] },
    options: { responsive: true, maintainAspectRatio: false, scales: { x: { grid: { display: false } } }, plugins: { legend: { display: false }, tooltip: { callbacks: { label: (c) => fmtNum(c.raw) + " postings" } } } },
  });
}

/* ---------------- aggregation ---------------- */
function countByIndex(rows, col, size) {
  const out = new Array(size).fill(0);
  for (const r of rows) { const v = r[col]; if (v >= 0) out[v]++; }
  return out;
}
function topN(counts, labels, n) {
  return counts.map((c, i) => ({ i, c, label: labels[i] }))
    .filter((d) => d.c > 0).sort((a, b) => b.c - a.c).slice(0, n);
}

/* ---------------- per-tab renderers ---------------- */
const RENDER = {
  overview() {
    // role
    const rc = countByIndex(fp, P_ROLE, dims.roles.length);
    const rr = topN(rc, dims.roles, 20);
    upsertBar("c_role", rr.map((d) => d.label), rr.map((d) => d.c), rr.map((d) => d.i), { horizontal: true });
    // work
    const wc = countByIndex(fp, P_WORK, dims.works.length);
    upsertDoughnut("c_remote", dims.works, wc);
    // trend
    const mc = countByIndex(fp, P_MONTH, dims.months.length);
    upsertLine("c_trend", dims.months, mc);
    // companies (exclude -1 "Other")
    const cc = countByIndex(fp, P_CO, dims.companies.length);
    const ct = topN(cc, dims.companies, 12);
    upsertBar("c_companies", ct.map((d) => d.label), ct.map((d) => d.c), ct.map((d) => d.i), { horizontal: true, single: PALETTE[1] });
  },
  skills() {
    const sc = new Array(dims.skills.length).fill(0);
    for (const p of fp) for (const s of p[P_SK]) sc[s]++;
    const st = topN(sc, dims.skills, 15);
    upsertBar("c_skills", st.map((d) => d.label), st.map((d) => d.c), st.map((d) => d.i), { horizontal: true, single: PALETTE[0] });
    // by category
    const cat = {};
    sc.forEach((c, i) => { if (c) { const k = dims.skillCats[i]; cat[k] = (cat[k] || 0) + c; } });
    const cats = Object.entries(cat).sort((a, b) => b[1] - a[1]);
    upsertDoughnut("c_skillcat", cats.map((c) => c[0]), cats.map((c) => c[1]));
    // co-occurrence
    const pair = new Map();
    for (const p of fp) {
      const s = [...p[P_SK]].sort((a, b) => a - b);
      for (let i = 0; i < s.length; i++) for (let j = i + 1; j < s.length; j++) {
        const k = s[i] * 1000 + s[j];
        pair.set(k, (pair.get(k) || 0) + 1);
      }
    }
    const pt = [...pair.entries()].sort((a, b) => b[1] - a[1]).slice(0, 12);
    upsertBar("c_cooc", pt.map(([k]) => `${dims.skills[Math.floor(k / 1000)]} + ${dims.skills[k % 1000]}`), pt.map(([, c]) => c), null, { horizontal: true, single: PALETTE[3] });
  },
  salary() {
    // median salary by role
    const buckets = dims.roles.map(() => []);
    for (const p of fp) if (p[P_SAL] != null && p[P_ROLE] >= 0) buckets[p[P_ROLE]].push(p[P_SAL]);
    const rows = buckets.map((arr, i) => ({ i, label: dims.roles[i], med: median(arr), n: arr.length }))
      .filter((d) => d.n >= 3).sort((a, b) => b.med - a.med);
    upsertBar("c_salrole", rows.map((d) => d.label), rows.map((d) => d.med), rows.map((d) => d.i), { money: true, single: PALETTE[2] });
    // median salary by skill
    const sb = dims.skills.map(() => []);
    for (const p of fp) if (p[P_SAL] != null) for (const s of p[P_SK]) sb[s].push(p[P_SAL]);
    const srows = sb.map((arr, i) => ({ i, label: dims.skills[i], med: median(arr), n: arr.length }))
      .filter((d) => d.n >= 8).sort((a, b) => b.med - a.med).slice(0, 12);
    upsertBar("c_salskill", srows.map((d) => d.label), srows.map((d) => d.med), srows.map((d) => d.i), { horizontal: true, money: true, single: PALETTE[1] });
  },
  funnel() {
    const reach = new Array(dims.stages.length).fill(0);
    for (const a of fa) for (let s = 0; s <= a[A_STAGE]; s++) reach[s]++;
    upsertBar("c_funnel", dims.stages, reach, dims.stages.map((_, i) => i), { horizontal: true, single: PALETTE[0] });
    const hires = fa.reduce((n, a) => n + a[A_HIRE], 0);
    $("funnel_kpis").innerHTML = [
      kpi(fmtNum(fa.length), "Applicants (synthetic)"),
      kpi(fmtNum(hires), "Hires", true),
      kpi(fa.length ? (100 * hires / fa.length).toFixed(1) + "%" : "—", "Hire rate"),
    ].join("");
  },
  fairness() {
    const rate = (col, size, labels, id) => {
      const tot = new Array(size).fill(0), hir = new Array(size).fill(0);
      for (const a of fa) { const v = a[col]; if (v >= 0) { tot[v]++; hir[v] += a[A_HIRE]; } }
      const vals = labels.map((_, i) => (tot[i] ? +(100 * hir[i] / tot[i]).toFixed(2) : 0));
      upsertBar(id, labels, vals, labels.map((_, i) => i), { single: PALETTE[4] });
    };
    rate(A_GEN, dims.genders.length, dims.genders, "c_fair_gender");
    rate(A_AGE, dims.ageBands.length, dims.ageBands, "c_fair_age");
    rate(A_EDU, dims.educations.length, dims.educations, "c_fair_edu");
  },
};

/* ---------------- KPIs / chips ---------------- */
function kpi(value, label, accent) {
  return `<div class="kpi"><div class="value ${accent ? "accent" : ""}">${value}</div><div class="label">${label}</div></div>`;
}
function updateKPIs() {
  const sal = fp.map((p) => p[P_SAL]).filter((v) => v != null);
  const remoteIx = dims.works.indexOf("Remote");
  const remote = fp.length ? 100 * fp.filter((p) => p[P_WORK] === remoteIx).length / fp.length : 0;
  const hires = fa.reduce((n, a) => n + a[A_HIRE], 0);
  $("kpis").innerHTML = [
    kpi(fmtNum(fp.length), "Job postings"),
    kpi(fmtUSD(median(sal)), "Median salary", true),
    kpi(remote.toFixed(1) + "%", "Remote roles"),
    kpi(fmtUSD(sal.length ? sal.reduce((a, b) => a + b, 0) / sal.length : null), "Avg salary"),
    kpi(fa.length ? (100 * hires / fa.length).toFixed(1) + "%" : "—", "Hire rate"),
  ].join("");
}

function chip(text, onRemove) {
  const el = document.createElement("span");
  el.className = "chip";
  el.innerHTML = `${text} <b>✕</b>`;
  el.onclick = onRemove;
  return el;
}
function updateChips() {
  const box = $("chips");
  box.innerHTML = "";
  let any = false;
  for (const dim of ["role", "work", "skill", "company", "gender", "ageBand", "education"]) {
    for (const idx of filters[dim]) {
      any = true;
      box.appendChild(chip(`${DIM_LABEL[dim]}: ${DIM_VALUES[dim][idx]}`, () => { filters[dim].delete(idx); onFilterChange(); }));
    }
  }
  if (filters.stageMin != null) { any = true; box.appendChild(chip(`Reached: ${dims.stages[filters.stageMin]}+`, () => { filters.stageMin = null; onFilterChange(); })); }
  if (filters.monthFrom != null || filters.monthTo != null) {
    any = true;
    const f = filters.monthFrom != null ? dims.months[filters.monthFrom] : "start";
    const t = filters.monthTo != null ? dims.months[filters.monthTo] : "end";
    box.appendChild(chip(`Date: ${f} → ${t}`, () => { filters.monthFrom = filters.monthTo = null; $("f_from").value = ""; $("f_to").value = ""; onFilterChange(); }));
  }
  if (filters.salaried) { any = true; box.appendChild(chip("Salaried only", () => { filters.salaried = false; $("f_salaried").checked = false; onFilterChange(); })); }
  $("chips_label").hidden = !any;
  $("clearbtn").hidden = !any;
  // keep dropdowns in sync with single-select dims
  $("f_role").value = filters.role.size === 1 ? [...filters.role][0] : "";
  $("f_work").value = filters.work.size === 1 ? [...filters.work][0] : "";
}

/* ---------------- orchestration ---------------- */
function recompute() {
  fp = D.postings.filter(matchPosting);
  fa = D.applications.filter(matchApp);
}
function onFilterChange() {
  recompute();
  updateKPIs();
  updateChips();
  RENDER[current]();
  for (const t of Object.keys(RENDER)) if (t !== current) dirty.add(t);
}
function activate(tab) {
  current = tab;
  document.querySelectorAll(".tab").forEach((t) => t.classList.toggle("active", t.dataset.tab === tab));
  document.querySelectorAll(".panel").forEach((p) => p.classList.toggle("active", p.id === tab));
  if (dirty.has(tab) || !chartsBuiltFor(tab)) { RENDER[tab](); dirty.delete(tab); }
  requestAnimationFrame(() => Object.values(charts).forEach((c) => c.resize()));
}
function chartsBuiltFor(tab) {
  const ids = { overview: ["c_remote"], skills: ["c_skills"], salary: ["c_salrole"], funnel: ["c_funnel"], fairness: ["c_fair_gender"] }[tab];
  return ids.every((id) => charts[id]);
}

function fillSelect(sel, items, allLabel) {
  sel.innerHTML = `<option value="">${allLabel}</option>` + items.map((v, i) => `<option value="${i}">${v}</option>`).join("");
}

async function init() {
  try {
    const res = await fetch("data/dashboard.json", { cache: "no-store" });
    if (!res.ok) throw new Error(res.status);
    D = await res.json();
  } catch (e) {
    $("meta").textContent = "Could not load data/dashboard.json — run: python -m src.build_dashboard_data";
    return;
  }
  dims = D.dims;
  DIM_VALUES = {
    role: dims.roles, work: dims.works, skill: dims.skills, company: dims.companies,
    gender: dims.genders, ageBand: dims.ageBands, education: dims.educations,
  };

  const m = D.meta || {};
  CUR = { PHP: "₱", USD: "$", EUR: "€", GBP: "£" }[m.currency] || "$";
  const SRC = {
    raw_dataset: "cleaned from raw_dataset", csv: "real postings (Kaggle CSV)",
    jobspy: "live PH scrape (Indeed/LinkedIn)", synthetic: "synthetic data",
    adzuna: "Adzuna API",
  };
  const src = SRC[m.source] || m.source;
  let metaHtml = `Source: <b>${src}</b><br>${fmtNum(m.n_postings)} postings · ${fmtNum(m.n_applications)} applications`;
  if (m.salary_estimated_pct) metaHtml += `<br><span class="est">${m.salary_estimated_pct}% of salaries are modeled estimates</span>`;
  $("meta").innerHTML = metaHtml;
  $("foot_source").textContent = "Data source: " + src;

  // slicers
  fillSelect($("f_role"), dims.roles, "All roles");
  fillSelect($("f_work"), dims.works, "All work types");
  fillSelect($("f_from"), dims.months, "earliest");
  fillSelect($("f_to"), dims.months, "latest");
  $("f_role").onchange = (e) => { filters.role = new Set(e.target.value === "" ? [] : [+e.target.value]); onFilterChange(); };
  $("f_work").onchange = (e) => { filters.work = new Set(e.target.value === "" ? [] : [+e.target.value]); onFilterChange(); };
  $("f_from").onchange = (e) => { filters.monthFrom = e.target.value === "" ? null : +e.target.value; onFilterChange(); };
  $("f_to").onchange = (e) => { filters.monthTo = e.target.value === "" ? null : +e.target.value; onFilterChange(); };
  $("f_salaried").onchange = (e) => { filters.salaried = e.target.checked; onFilterChange(); };
  $("clearbtn").onclick = () => {
    for (const k of ["role", "work", "skill", "company", "gender", "ageBand", "education"]) filters[k].clear();
    filters.stageMin = filters.monthFrom = filters.monthTo = null; filters.salaried = false;
    ["f_role", "f_work", "f_from", "f_to"].forEach((id) => ($(id).value = ""));
    $("f_salaried").checked = false;
    onFilterChange();
  };

  document.querySelectorAll(".tab").forEach((t) => t.addEventListener("click", () => activate(t.dataset.tab)));

  recompute();
  updateKPIs();
  updateChips();
  activate("overview");
}

init();

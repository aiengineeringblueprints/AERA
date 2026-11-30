"""Static HTML/CSS/JS template for the aera-html dashboard. No external resources."""

TEMPLATE = r"""<title>__TITLE__</title>
<style>
:root{--surface:#fcfcfb;--panel:#f3f2ee;--line:#e2e1db;--ink:#0b0b0b;--ink-2:#52514e;--ink-3:#8a8984;
 --s1:#2a78d6;--s2:#eb6834;--s3:#1baf7a;--s4:#7c4ddb;--good:#0ca30c;--bad:#d03b3b;--warn:#fab219;color-scheme:light}
@media (prefers-color-scheme:dark){:root:not([data-theme="light"]){--surface:#1a1a19;--panel:#232321;--line:#33332f;--ink:#fff;--ink-2:#c3c2b7;--ink-3:#8f8e87;--s1:#3987e5;--s2:#d95926;--s3:#199e70;--s4:#9a76ec;color-scheme:dark}}
:root[data-theme="dark"]{--surface:#1a1a19;--panel:#232321;--line:#33332f;--ink:#fff;--ink-2:#c3c2b7;--ink-3:#8f8e87;--s1:#3987e5;--s2:#d95926;--s3:#199e70;--s4:#9a76ec;color-scheme:dark}
body{background:var(--surface);color:var(--ink);font:15px/1.5 "IBM Plex Sans",system-ui,sans-serif;padding-block:28px 60px;padding-inline:clamp(16px,4vw,48px);max-width:1180px;margin-inline:auto}
h1{font-size:1.7rem;margin:0 0 4px;letter-spacing:-.01em;text-wrap:balance}
h2{font-size:1.1rem;margin:40px 0 12px;text-wrap:balance}
.sub{color:var(--ink-2);margin:0 0 8px}
.eyebrow{font-size:.72rem;letter-spacing:.08em;text-transform:uppercase;color:var(--ink-3)}
.mono,td.num,th.num{font-family:"IBM Plex Mono",ui-monospace,Menlo,monospace;font-variant-numeric:tabular-nums}
.grid{display:grid;gap:14px;grid-template-columns:repeat(auto-fit,minmax(260px,1fr))}
.tile{background:var(--panel);border-radius:6px;padding:14px 16px}
.tile .big{font-size:1.9rem;line-height:1.1;margin:2px 0}
.tile .cond{display:inline-flex;align-items:center;gap:8px;font-weight:600}
.dot{width:10px;height:10px;border-radius:50%;display:inline-block}
.chips{display:flex;flex-wrap:wrap;gap:6px;margin-top:8px}
.chip{font-size:.72rem;padding:2px 8px;border-radius:999px;border:1px solid var(--line);color:var(--ink-2)}
.chip.ok{border-color:var(--good);color:var(--good)}.chip.fail{border-color:var(--bad);color:var(--bad)}
.tablewrap{overflow-x:auto;border:1px solid var(--line);border-radius:6px}
table{border-collapse:collapse;width:100%;font-size:.86rem}
th,td{padding:7px 10px;border-bottom:1px solid var(--line);text-align:left;white-space:nowrap}
th{color:var(--ink-3);font-weight:500;font-size:.74rem;letter-spacing:.05em;text-transform:uppercase}
td.num,th.num{text-align:right}
tr:last-child td{border-bottom:0}
.legend{display:flex;flex-wrap:wrap;gap:16px;font-size:.82rem;color:var(--ink-2);margin:6px 0 10px}
.legend span{display:inline-flex;align-items:center;gap:6px}
svg{max-width:100%;height:auto;display:block}
svg text{fill:var(--ink-2);font-family:"IBM Plex Sans",system-ui,sans-serif;font-size:11px}
svg .grid line{stroke:var(--line);stroke-width:1}
svg .axis{stroke:var(--line)}
.bars{display:grid;gap:10px 24px;grid-template-columns:repeat(auto-fit,minmax(300px,1fr))}
.metric{background:var(--panel);border-radius:6px;padding:10px 12px}
.metric .name{display:flex;justify-content:space-between;font-size:.82rem;color:var(--ink-2);margin-bottom:4px}
.run{border:1px solid var(--line);border-radius:6px;padding:10px 14px;margin-bottom:10px}
.run summary{cursor:pointer;display:flex;flex-wrap:wrap;gap:10px 18px;align-items:center;font-size:.9rem}
.run summary::-webkit-details-marker{display:none}
.strip{display:flex;gap:2px;align-items:flex-end;height:34px;margin:10px 0 4px;overflow-x:auto}
.ev{width:8px;flex:0 0 8px;background:var(--ink-3);border-radius:2px 2px 0 0;position:relative}
.ev.Bash{height:100%}.ev.Read{height:45%}.ev.Glob,.ev.Grep{height:45%}.ev.Write,.ev.Edit{height:70%}.ev.Skill{height:100%;background:var(--s2)}
.ev.err{outline:2px solid var(--bad);outline-offset:-2px}
.tip{position:fixed;pointer-events:none;background:var(--ink);color:var(--surface);padding:6px 9px;border-radius:4px;font-size:.78rem;max-width:min(520px,90vw);white-space:pre-wrap;word-break:break-all;display:none;z-index:9}
.ev-list{font-size:.78rem;max-height:220px;overflow:auto;border-top:1px solid var(--line);margin-top:8px;padding-top:6px}
.ev-list div{display:grid;grid-template-columns:2.6em 5em 1fr;gap:8px;padding:1px 0}
.ev-list .e{color:var(--bad)}
.note{font-size:.86rem;color:var(--ink-2);max-width:70ch}
@media (prefers-reduced-motion:reduce){*{transition:none!important}}
</style>
<h1>__TITLE__</h1>
<p class="sub" id="subtitle"></p>
<div id="tiles" class="grid"></div>

<h2>Cost against success</h2>
<p class="note">One mark per model and condition, connected in condition order. Error bars are Wilson 95% intervals of the success rate; with few runs per cell they are wide by design.</p>
<div class="legend" id="legend1"></div>
<div id="scatter"></div>

<h2>Metrics by model</h2>
<p class="note">Median per cell. For turns, tokens, cost, time and failed commands, less is better; for latency less is better and for throughput more is better.</p>
<div id="bars"></div>

<h2>Cells</h2>
<div class="tablewrap"><table id="cells"></table></div>

<h2>Pairwise tests</h2>
<p class="note">Fisher's exact test on success, Mann-Whitney U on turns, tokens, cost and wall clock. Descriptive below 10 runs per cell.</p>
<div class="tablewrap"><table id="tests"></table></div>

<div id="reqsection" style="display:none">
<h2>Requirements</h2>
<p class="note" id="reqnote"></p>
<div class="tablewrap"><table id="reqs"></table></div>
<h2>Hidden checks</h2>
<p class="note">Share of runs that passed each hidden check, same layout as above.</p>
<div class="tablewrap"><table id="checks"></table></div>
</div>

<h2>Runs</h2>
<div id="runs"></div>
<div class="tip" id="tip"></div>

<script>
const DATA = __PAYLOAD__;
const ORDER = ["A-baseline","B-full","C-generic"];
const COLORS = {"A-baseline":"var(--s1)","B-full":"var(--s4)","C-generic":"var(--s3)"};
const SHAPES = ["circle","square","triangle","diamond"];
const $ = (id) => document.getElementById(id);
const esc = (s) => String(s ?? "").replace(/[&<>"]/g, c => ({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;"}[c]));
const fmt = (v, d=1) => (v === null || v === undefined || Number.isNaN(v)) ? "–" : Number(v).toLocaleString("en-US",{maximumFractionDigits:d});
const fmtTok = (v) => v == null ? "–" : (v >= 1e6 ? (v/1e6).toFixed(2)+" M" : v >= 1e3 ? (v/1e3).toFixed(0)+" k" : String(v));
const color = (c) => COLORS[c] || "var(--ink-3)";
const condRank = (c) => { const i = ORDER.indexOf(c); return i < 0 ? 99 : i; };
const models = [...new Set(DATA.cells.map(c => c.model))];
const conds = [...new Set(DATA.cells.map(c => c.condition))].sort((a,b)=>condRank(a)-condRank(b));

// Subtitle and tiles
{
  const tasks = [...new Set(DATA.runs.map(r => r.task))].join(", ");
  const harness = [...new Set(DATA.runs.map(r => r.harness))].join(", ");
  const dates = DATA.runs.map(r => (r.started_at||"").slice(0,10)).filter(Boolean).sort();
  $("subtitle").textContent = `${DATA.n_runs} runs · task ${tasks} · harness ${harness} · ${models.join(", ")} · ${dates[0]||""}${dates.length>1 && dates[0]!==dates[dates.length-1] ? " to "+dates[dates.length-1] : ""}`;
  $("tiles").innerHTML = DATA.cells.map(c => `
    <div class="tile">
      <div class="eyebrow">${esc(c.model)}</div>
      <div class="cond"><span class="dot" style="background:${color(c.condition)}"></span>${esc(c.condition)}</div>
      <div class="big mono">${fmt(c.success_rate*100,0)}%</div>
      <div class="note">${c.successes} of ${c.n} runs successful · CI ${fmt(c.ci_low*100,0)}–${fmt(c.ci_high*100,0)}%</div>
      <div class="chips">
        <span class="chip">median ${fmt(c.median_turns,0)} turns</span>
        <span class="chip">${fmtTok(c.median_total_tokens)} tokens</span>
        <span class="chip">$${fmt(c.mean_cost_usd,3)} mean</span>
        <span class="chip">${fmt(c.median_wall_clock_seconds,0)} s</span>
        ${c.mean_requirement_score != null ? `<span class="chip">requirements ${fmt(c.mean_requirement_score*100,0)}%</span>` : ""}
        ${c.n_excluded > 0 ? `<span class="chip">${c.n_excluded} excluded</span>` : ""}
        ${c.blueprint_read_rate > 0 ? `<span class="chip ok">blueprint read ${fmt(c.blueprint_read_rate*100,0)}%</span>` : ""}
        ${c.blueprint_use_rate != null && c.blueprint_read_rate > 0 ? `<span class="chip ${c.blueprint_use_rate > 0 ? "ok" : "fail"}">blueprint code used ${fmt(c.blueprint_use_rate*100,0)}%</span>` : ""}
        ${c.interaction_rate > 0 ? `<span class="chip fail">interaction ${fmt(c.interaction_rate*100,0)}%</span>` : ""}
        ${c.timed_out_rate > 0 ? `<span class="chip fail">timeouts ${fmt(c.timed_out_rate*100,0)}%</span>` : ""}
      </div>
    </div>`).join("");
}

// Scatter: cost vs success
function marker(shape, x, y, fill, r=6) {
  if (shape === "square") return `<rect x="${x-r}" y="${y-r}" width="${2*r}" height="${2*r}" fill="${fill}" stroke="var(--surface)" stroke-width="2"/>`;
  if (shape === "triangle") return `<polygon points="${x},${y-r-1} ${x+r+1},${y+r} ${x-r-1},${y+r}" fill="${fill}" stroke="var(--surface)" stroke-width="2"/>`;
  if (shape === "diamond") return `<polygon points="${x},${y-r-1} ${x+r+1},${y} ${x},${y+r+1} ${x-r-1},${y}" fill="${fill}" stroke="var(--surface)" stroke-width="2"/>`;
  return `<circle cx="${x}" cy="${y}" r="${r}" fill="${fill}" stroke="var(--surface)" stroke-width="2"/>`;
}
{
  const W = 720, H = 340, L = 52, R = 20, T = 16, B = 44;
  const pts = DATA.cells.filter(c => c.mean_cost_usd != null);
  const maxX = Math.max(0.05, ...pts.map(p => p.mean_cost_usd)) * 1.15;
  const sx = v => L + (v / maxX) * (W - L - R);
  const sy = v => T + (1 - v) * (H - T - B);
  let g = `<g class="grid">` + [0,0.25,0.5,0.75,1].map(v => `<line x1="${L}" x2="${W-R}" y1="${sy(v)}" y2="${sy(v)}"/><text x="${L-8}" y="${sy(v)+4}" text-anchor="end">${v*100}%</text>`).join("") + `</g>`;
  const xt = 5; for (let i=0;i<=xt;i++){ const v = maxX*i/xt; g += `<text x="${sx(v)}" y="${H-B+18}" text-anchor="middle">$${v.toFixed(2)}</text>`; }
  g += `<text x="${(L+W-R)/2}" y="${H-6}" text-anchor="middle">Mean cost per run (USD, API list price)</text>`;
  g += `<text transform="translate(14,${(T+H-B)/2}) rotate(-90)" text-anchor="middle">Success rate</text>`;
  models.forEach((m, mi) => {
    const series = pts.filter(p => p.model === m).sort((a,b)=>condRank(a.condition)-condRank(b.condition));
    if (series.length > 1) g += `<polyline fill="none" stroke="var(--ink-3)" stroke-width="1.5" points="${series.map(p => `${sx(p.mean_cost_usd)},${sy(p.success_rate)}`).join(" ")}"/>`;
    series.forEach(p => {
      const x = sx(p.mean_cost_usd), y = sy(p.success_rate);
      g += `<line x1="${x}" x2="${x}" y1="${sy(p.ci_low)}" y2="${sy(p.ci_high)}" stroke="${color(p.condition)}" stroke-width="2" opacity=".6"/>`;
      g += `<g class="pt" data-tip="${esc(p.model)} · ${esc(p.condition)}\nsuccess ${fmt(p.success_rate*100,0)}% (n=${p.n}), CI ${fmt(p.ci_low*100,0)}–${fmt(p.ci_high*100,0)}%\nmean cost $${fmt(p.mean_cost_usd,3)}">${marker(SHAPES[mi % SHAPES.length], x, y, color(p.condition))}<circle cx="${x}" cy="${y}" r="14" fill="transparent"/></g>`;
      g += `<text x="${x+10}" y="${y-10}">${esc(p.condition.split("-")[0])}</text>`;
    });
  });
  $("scatter").innerHTML = `<svg viewBox="0 0 ${W} ${H}" role="img" aria-label="Cost against success rate per model and condition"><line class="axis" x1="${L}" x2="${L}" y1="${T}" y2="${H-B}"/><line class="axis" x1="${L}" x2="${W-R}" y1="${H-B}" y2="${H-B}"/>${g}</svg>`;
  $("legend1").innerHTML = conds.map(c => `<span><span class="dot" style="background:${color(c)}"></span>${esc(c)}</span>`).join("") +
    models.map((m, mi) => `<span><svg width="14" height="14" viewBox="-8 -8 16 16">${marker(SHAPES[mi % SHAPES.length],0,0,"var(--ink-2)",5)}</svg>${esc(m)}</span>`).join("");
}

// Paired bars per metric and model
{
  const METRICS = [
    ["median_turns","Turns (median)",0], ["median_total_tokens","Tokens (median)",-1], ["mean_cost_usd","Cost USD (mean)",3],
    ["median_wall_clock_seconds","Wall clock s (median)",0], ["bash_failed","Failed commands (median)",0],
    ["p95","Latency p95 ms (median)",1], ["rps","Throughput req/s (median)",0],
  ];
  const median = (arr) => { const a = arr.filter(v => v != null && !Number.isNaN(v)).sort((x,y)=>x-y); if (!a.length) return null; const m = a.length>>1; return a.length%2 ? a[m] : (a[m-1]+a[m])/2; };
  const runsOf = (m, c) => DATA.runs.filter(r => r.model === m && r.condition === c);
  const value = (key, m, c) => {
    const cell = DATA.cells.find(x => x.model === m && x.condition === c);
    if (key === "bash_failed") return median(runsOf(m,c).map(r => r.metrics.bash_calls_failed));
    if (key === "p95") return median(runsOf(m,c).map(r => r.bench && r.bench.p95_latency_ms));
    if (key === "rps") return median(runsOf(m,c).map(r => r.bench && r.bench.throughput_rps));
    return cell ? cell[key] : null;
  };
  let html = "";
  models.forEach(m => {
    html += `<div class="eyebrow" style="margin:14px 0 8px">${esc(m)}</div><div class="bars">`;
    METRICS.forEach(([key, name, d]) => {
      const vals = conds.map(c => [c, value(key, m, c)]);
      const max = Math.max(1e-9, ...vals.map(v => v[1] || 0));
      html += `<div class="metric"><div class="name"><span>${name}</span></div>`;
      vals.forEach(([c, v]) => {
        const w = v == null ? 0 : Math.max(2, (v / max) * 100);
        const label = v == null ? "–" : (d < 0 ? fmtTok(v) : fmt(v, d));
        html += `<div style="display:grid;grid-template-columns:1.2em 1fr 5.5em;gap:8px;align-items:center;font-size:.8rem;margin:3px 0" data-tip="${esc(c)}: ${esc(label)}">
          <span class="dot" style="background:${color(c)}"></span>
          <div style="height:10px;background:${color(c)};width:${w}%;border-radius:0 3px 3px 0;opacity:.85"></div>
          <span class="mono" style="text-align:right;color:var(--ink-2)">${label}</span></div>`;
      });
      html += `</div>`;
    });
    html += `</div>`;
  });
  $("bars").innerHTML = html + `<div class="legend" style="margin-top:10px">${conds.map(c => `<span><span class="dot" style="background:${color(c)}"></span>${esc(c)}</span>`).join("")}</div>`;
}

// Cells table
{
  const cols = [["model","Model"],["condition","Condition"],["n","n"],["successes","Successes"],["success_rate","Success"],["ci_low","CI low"],["ci_high","CI high"],["median_turns","Turns"],["median_total_tokens","Tokens"],["mean_cost_usd","Cost $"],["median_wall_clock_seconds","Wall s"],["mean_partial_score","Checks"],["mean_requirement_score","Requirements"],["n_excluded","Excluded"],["blueprint_read_rate","Blueprint read"],["blueprint_use_rate","Blueprint code used"],["blueprint_adapt_rate","Blueprint adapted"],["blueprint_uptake_rate","Blueprint uptake"],["interaction_rate","Interaction"],["timed_out_rate","Timeouts"]];
  const pct = new Set(["success_rate","ci_low","ci_high","blueprint_read_rate","interaction_rate","timed_out_rate","mean_partial_score","mean_requirement_score","blueprint_use_rate","blueprint_adapt_rate","blueprint_uptake_rate"]);
  $("cells").innerHTML = `<tr>${cols.map(([k,n]) => `<th class="${k==="model"||k==="condition"?"":"num"}">${n}</th>`).join("")}</tr>` +
    DATA.cells.map(c => `<tr>${cols.map(([k]) => { const v = c[k]; const s = k==="model"||k==="condition" ? esc(v) : pct.has(k) ? fmt(v*100,0)+"%" : k==="median_total_tokens" ? fmtTok(v) : k==="mean_cost_usd" ? fmt(v,3) : fmt(v,0); return `<td class="${k==="model"||k==="condition"?"":"num"}">${s}</td>`; }).join("")}</tr>`).join("");
}

// Pairwise tests table
{
  const t = DATA.tests;
  if (!t.length) $("tests").innerHTML = `<tr><td>fewer than two conditions per model</td></tr>`;
  else {
    const keys = Object.keys(t[0]).filter(k => !["task","harness"].includes(k));
    $("tests").innerHTML = `<tr>${keys.map(k => `<th class="${typeof t[0][k]==="number"?"num":""}">${esc(k.replace(/_/g," "))}</th>`).join("")}</tr>` +
      t.map(r => `<tr>${keys.map(k => `<td class="${typeof r[k]==="number"?"num":""}">${typeof r[k]==="number" ? fmt(r[k], Number.isInteger(r[k]) ? 0 : 3) : esc(r[k])}</td>`).join("")}</tr>`).join("");
  }
}

// Requirements and hidden checks: one row per item, one bar per condition
{
  const R = DATA.requirements;
  if (R) {
    $("reqsection").style.display = "";
    $("reqnote").textContent = `Catalog: ${R.source}. A requirement is fulfilled in a run when all its checks pass. `
      + `Bars: share of runs, with the Wilson 95% interval. `
      + (R.gate ? `"gated": the share among runs that passed ${R.gate}; checks downstream of it fail together when it fails. ` : "")
      + `p: Fisher's exact test per pair of conditions, Holm-adjusted over the items of the table.`;
    const labels = Object.fromEntries(R.items.map(i => [i.column, [i.id + " " + i.name, i.checks.join(", ")]]));
    const table = (rates, tests, isReq) => {
      const items = [...new Set(rates.map(r => r.item))];
      const by = (item, cond) => rates.find(r => r.item === item && r.condition === cond);
      const pairs = [...new Map(tests.map(t => [t.condition_a + "|" + t.condition_b, [t.condition_a, t.condition_b]])).values()];
      const short = (c) => c.replace("-baseline", "").replace("-full", "").replace("-generic", "");
      const head = `<tr><th>${isReq ? "Requirement" : "Check"}</th>${conds.map(c => `<th><span class="dot" style="background:${color(c)}"></span> ${esc(c)}</th>`).join("")}`
        + (R.gate ? conds.map(c => `<th class="num">gated · ${esc(short(c))}</th>`).join("") : "")
        + pairs.map(([a, b]) => `<th class="num">p ${esc(short(a))}–${esc(short(b))}</th>`).join("") + `</tr>`;
      const rows = items.map(item => {
        const [label, sub] = isReq ? labels[item] : [item.replace(/^check_/, ""), ""];
        const bars = conds.map(c => { const r = by(item, c); if (!r) return `<td>–</td>`;
          return `<td style="min-width:190px"><div style="background:var(--grid,#eee);border-radius:3px;height:12px;position:relative">
            <div style="background:${color(c)};width:${(r.rate*100).toFixed(1)}%;height:12px;border-radius:3px"></div>
            <div style="position:absolute;top:5px;height:2px;background:var(--ink-2,#555);left:${(r.ci_low*100).toFixed(1)}%;width:${((r.ci_high-r.ci_low)*100).toFixed(1)}%"></div></div>
            <span class="mono" style="font-size:.78rem">${fmt(r.rate*100,0)}% (${r.passed}/${r.n}) · CI ${fmt(r.ci_low*100,0)}–${fmt(r.ci_high*100,0)}%</span></td>`; }).join("");
        const gated = R.gate ? conds.map(c => { const r = by(item, c); return `<td class="num">${r && r.gated_rate != null ? fmt(r.gated_rate*100,0) + "% of " + r.n_gated : "–"}</td>`; }).join("") : "";
        const ps = pairs.map(([a, b]) => { const t = tests.find(x => x.item === item && x.condition_a === a && x.condition_b === b); return `<td class="num">${t ? fmt(t.holm_p,3) : "–"}</td>`; }).join("");
        return `<tr><td style="white-space:normal;max-width:300px"><b>${esc(label)}</b>${sub ? `<div class="note" style="white-space:normal">${esc(sub.replace(/, /g, " · "))}</div>` : ""}</td>${bars}${gated}${ps}</tr>`;
      }).join("");
      return head + rows;
    };
    $("reqs").innerHTML = table(R.rates, R.tests, true);
    $("checks").innerHTML = table(R.check_rates, R.check_tests, false);
  }
}

// Runs with checks and tool timeline
{
  const runs = [...DATA.runs].sort((a,b) => (a.model||"").localeCompare(b.model||"") || condRank(a.condition)-condRank(b.condition) || (a.run_index||0)-(b.run_index||0));
  $("runs").innerHTML = runs.map(r => {
    const m = r.metrics, ok = r.success === true;
    return `<details class="run"><summary>
      <span class="dot" style="background:${color(r.condition)}"></span><b>${esc(r.condition)}</b>
      <span class="chip ${ok?"ok":"fail"}">${ok?"success":"failed"} ${r.passed ?? "–"}/${r.total ?? "–"}</span>
      <span class="mono">${esc(r.model)} #${r.run_index ?? ""}</span>
      <span>${fmt(m.num_turns,0)} turns</span><span>${fmtTok(m.total_tokens)} tokens</span><span>$${fmt(m.total_cost_usd,3)}</span><span>${fmt(m.wall_clock_seconds,0)} s</span>
      <span>blueprint reads ${fmt(m.blueprint_reads,0)} · skill calls ${fmt(m.skill_calls,0)} · blueprint code runs ${fmt(m.blueprint_code_runs,0)}</span>
      ${["rate_limited","ended_waiting","launch_failed"].includes(m.subtype) ? `<span class="chip">excluded: ${esc(m.subtype)}</span>` : ""}
      ${m.needed_interaction ? `<span class="chip fail">asked for input</span>` : ""}${m.timed_out ? `<span class="chip fail">timeout</span>` : ""}${r.stray_containers ? `<span class="chip">stray containers ${r.stray_containers}</span>` : ""}
      <span class="mono" style="color:var(--ink-3);font-size:.75rem">${esc(r.run_id)}</span>
    </summary>
    <div class="chips" style="margin-top:10px">${r.checks.map(c => `<span class="chip ${c.passed?"ok":"fail"}" data-tip="${esc(c.evidence)}">${esc(c.name)}</span>`).join("")}</div>
    <div class="note" style="margin-top:8px">${esc(m.subtype)} · ${fmt(m.tool_calls_total,0)} tool calls (${Object.entries(r.tools||{}).map(([k,v])=>k+" "+v).join(", ")}) · ${fmt(m.bash_calls_failed,0)} failed commands, ${fmt(m.bash_repeats,0)} repeats · ${fmt(m.files_changed,0)} files, ${fmt(m.lines_added,0)} lines
      ${r.bench ? ` · bench p50 ${fmt(r.bench.median_latency_ms,1)} ms, p95 ${fmt(r.bench.p95_latency_ms,1)} ms, ${fmt(r.bench.throughput_rps,0)} req/s` : ""}
      ${r.measures && Object.keys(r.measures).length ? ` · ops ${Object.entries(r.measures).map(([k,v]) => k.endsWith("_bytes") ? k.replace("_bytes","") + " " + fmt(v/1048576,0) + " MiB" : k.replace("_seconds","") + " " + fmt(v,0) + " s").join(", ")}` : ""}
      · MCP servers ${fmt(m.init_mcp_servers,0)}, tools ${fmt(m.init_tools,0)}, slash commands ${fmt(m.init_slash_commands,0)}</div>
    <div class="eyebrow" style="margin-top:12px">Tool calls in order (height: Bash tall, Write medium, Read short, orange = Skill, red outline = error)</div>
    <div class="strip">${r.events.map((e,i) => `<div class="ev ${esc(e.t)}${e.e?" err":""}" data-tip="#${i+1} ${esc(e.t)}${e.e?" (error)":""}\n${esc(e.l)}"></div>`).join("")}</div>
    <div class="ev-list">${r.events.map((e,i) => `<div><span class="mono">${i+1}</span><span class="${e.e?"e":""}">${esc(e.t)}</span><span class="mono">${esc(e.l)}</span></div>`).join("")}</div>
    </details>`;
  }).join("");
}

// Tooltips
{
  const tip = $("tip");
  document.addEventListener("mousemove", ev => {
    const el = ev.target.closest("[data-tip]");
    if (!el) { tip.style.display = "none"; return; }
    tip.textContent = el.getAttribute("data-tip"); tip.style.display = "block";
    const x = Math.min(ev.clientX + 14, window.innerWidth - tip.offsetWidth - 8), y = Math.min(ev.clientY + 14, window.innerHeight - tip.offsetHeight - 8);
    tip.style.left = x + "px"; tip.style.top = y + "px";
  });
}
</script>
"""

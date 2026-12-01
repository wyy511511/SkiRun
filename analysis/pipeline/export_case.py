#!/usr/bin/env python3
"""
A results page for a race whose video is not ours to publish (the generalisation test, THIRD_VIDEO.md).

The page holds numbers only: the pipeline's landmark table, the start of every run as the broadcast clock gives it, and
the official names, times and intermediate times. The pictures come from the rights holder's own public video, embedded
with the YouTube player when the visitor asks for it; nothing of the video is stored or served by this project.

  python3 -I analysis/pipeline/export_case.py OUT.html

Inputs (all in the repository): analysis/data/auto/zau_{runs,landmarks}.json (pipeline output after `prune`),
analysis/data/score/zau_score.json (which entry is which athlete, and the start by the clock),
analysis/data/official/zau_2026-01-10_official.json, and the style sheet of report_en.html.
"""
import json, os, re, sys
import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
sys.path.insert(0, HERE)
from export_coach import nice_name  # noqa: E402

VIDEO_ID = "FyRPOEzNbWw"
RACE = "Women's downhill, Zauchensee (AUT), 10 January 2026"


def load(rel):
    return json.load(open(os.path.join(ROOT, rel), encoding="utf-8"))


def good(h):
    return h is not None and h.get("cls") in ("ok", "src")


def build():
    A, R = load("analysis/data/auto/zau_landmarks.json"), {r["k"]: r for r in load("analysis/data/auto/zau_runs.json")["runs"]}
    score, off = load("analysis/data/score/zau_score.json"), load("analysis/data/official/zau_2026-01-10_official.json")
    official = {q["bib"]: q for q in off["racers"]}
    order = sorted(A["runs_used"], key=lambda k: R[k]["cand"])            # the same numbering as export_web.py
    listed = {x["display"]: x for x in score["listed"]}
    runs = []
    for i, k in enumerate(order, 1):
        x = listed.get(i)
        if not x or x.get("bib") is None or x.get("start_true") is None:
            continue
        q = official[x["bib"]]
        full, family = nice_name(q["name"])
        runs.append({"bib": q["bib"], "name": full, "short": family, "nsa": q.get("nsa", ""), "rank": q.get("rank"), "time": q.get("time"),
                     "splits": q.get("splits") or {}, "start": round(x["start_true"], 2), "auto_late": round(x["start_error"], 2),
                     "hits": {lm["id"]: round(lm["hits"][str(k)]["t"], 3) for lm in A["landmarks"] if good(lm["hits"].get(str(k)))}})
    marks = []
    for lm in A["landmarks"]:                           # where on the course: the median time since the (clock) start at which it is passed
        el = [r["hits"][lm["id"]] - r["start"] for r in runs if lm["id"] in r["hits"]]
        if len(el) >= 3:
            marks.append({"id": lm["id"], "pos": round(float(np.median(el)), 2), "n": len(el)})
    marks.sort(key=lambda m: m["pos"])
    tg = score["time_gaps"]
    return {"video": VIDEO_ID, "race": RACE, "noise": A.get("noise_all", 0.3), "runs": sorted(runs, key=lambda r: r["bib"]), "marks": marks,
            "n_started": off["n_start_list"], "n_finished": off["n_finished"], "split_names": off["split_names"]}, score, tg


PAGE = r"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Generalisation test: Zauchensee</title>
<link rel="icon" href="/favicon.svg" type="image/svg+xml">
__STYLE__
<style>
.two{display:grid;grid-template-columns:1fr 1fr;gap:12px;margin:1em 0}
@media (max-width:760px){.two{grid-template-columns:1fr}}
.vid{background:var(--surface);border:1px solid var(--line);border-radius:12px;padding:8px}
.vid .who{display:flex;gap:8px;align-items:center;flex-wrap:wrap;font-size:14px;margin-bottom:6px}
.vid select{font:inherit;border:1px solid var(--line);border-radius:7px;padding:3px 6px;background:var(--surface);color:inherit;max-width:100%}
.tagA,.tagB{display:inline-block;width:22px;height:22px;line-height:22px;text-align:center;border-radius:5px;color:#fff;font-weight:700;font-size:12px}
.tagA{background:var(--s1)} .tagB{background:var(--s2)}
.frame{position:relative;aspect-ratio:16/9;background:#000;border-radius:8px;overflow:hidden}
.frame iframe,.frame .ph{position:absolute;inset:0;width:100%;height:100%;border:0}
.frame .ph{display:flex;align-items:center;justify-content:center;color:#ccd;font-size:13.5px;text-align:center;padding:16px}
.ov{position:absolute;left:8px;top:8px;background:rgba(5,10,16,.76);color:#fff;border-radius:7px;padding:4px 9px;font-size:12px;line-height:1.45;pointer-events:none;z-index:2}
.ov b{display:block;font:600 16px var(--font-num)} .ov .pos{color:#ff9a8a} .ov .neg{color:#7fe0a0}
.ctl{display:flex;flex-wrap:wrap;gap:8px;align-items:center;margin:.6em 0}
.btn{font:inherit;font-size:14px;border:1px solid var(--line);background:var(--surface);color:var(--ink);border-radius:8px;padding:5px 12px;cursor:pointer}
.btn:hover{border-color:var(--accent)} .btn.pri{background:var(--accent);border-color:var(--accent);color:var(--on-accent)}
.btn:disabled{opacity:.45;cursor:default}
.lms{display:flex;flex-wrap:wrap;gap:5px;margin:.4em 0 1em}
.lms button{font:600 11.5px var(--font-num);border-radius:6px;border:0;padding:3px 7px;cursor:pointer;color:var(--surface)}
.lms .hi{background:var(--gain)} .lms .mid{background:var(--warn)} .lms .lo{background:var(--base)}
.lms button:disabled{opacity:.35;cursor:default}
#gap{touch-action:none;cursor:crosshair} #gap svg{display:block;max-width:100%}
#gap .zero{stroke:var(--muted)} #gap .tk{stroke:var(--grid)} #gap .band{fill:var(--muted);opacity:.17}
#gap .ln{stroke-width:2.6;stroke-linecap:round} #gap .gain{stroke:var(--gain)} #gap .lose{stroke:var(--loss)} #gap .same{stroke:var(--ink-2)}
#gap .lmk{stroke:var(--line)} #gap .t{font:10px var(--font-num);fill:var(--muted)}
#gap .off{fill:var(--ink);stroke:var(--surface);stroke-width:1.5} #gap rect.gain{fill:var(--gain)} #gap rect.lose{fill:var(--loss)} #gap rect.same{fill:var(--base)}
#gap .st{font:600 10px var(--font-num);fill:var(--surface)} #gap .cur{stroke:var(--ink);stroke-width:1.5}
.small{font-size:13.5px;color:var(--muted)}
td.num,th.num{text-align:right;font-family:var(--font-num)}
</style>
</head>
<body>
<header class="top wrap">
  <div class="eyebrow">Alpine Race Compare · generalisation test</div>
  <h1>A race the method had never seen</h1>
  <p class="lede">__RACE__. Not used in development. The pipeline ran on the federation's public stream with the thresholds frozen for the Downhill blind test, and was then scored against the official times.</p>
  <div class="meta">
    <a class="chip" href="/">Super-G page</a><a class="chip" href="/downhill/">Downhill page</a><a class="chip" href="/report.html">Method and benchmark</a>
  </div>
  <div class="summary">
    <div class="row"><div class="k">What is on this page</div><p>Numbers only: when each athlete passes each landmark, the start of every run as the broadcast clock shows it, and the official results. The video is <b>not hosted here</b>. It plays from the federation's own channel, in its own player, and only when you ask for it.</p></div>
    <div class="row"><div class="k">Result</div><p>All <b>55 of 55</b> runs shown with a clock were found. With exact starts the same place is matched to <b>0.14 s</b> on average at the official timing points. The automatic start estimate was 8.3 s late. Before two checks were added, ten runs were listed twice and a replay was taken for a run.</p></div>
  </div>
</header>
<main class="wrap">

<section>
  <h2><span class="n">1</span>Compare two athletes</h2>
  <p class="small">Left: the athlete you choose. Right: the winner by default. The chart is the gap of the left athlete to the right athlete along the course, estimated from the landmarks both have; dots and the bar are the official intermediate times. Click the chart or a landmark: both videos go to that place. From there they play in parallel, so the faster athlete pulls ahead in the picture.</p>
  <div class="two">
    <div class="vid"><div class="who"><span class="tagA">A</span><select id="selA" aria-label="Left athlete"></select></div><div class="frame"><div class="ov" id="ovA"></div><div class="ph" id="phA">The federation's video is not loaded yet.</div><div id="ytA"></div></div></div>
    <div class="vid"><div class="who"><span class="tagB">B</span><select id="selB" aria-label="Right athlete"></select></div><div class="frame"><div class="ov" id="ovB"></div><div class="ph" id="phB">Press "Load the two videos". They come from YouTube.</div><div id="ytB"></div></div></div>
  </div>
  <div class="ctl">
    <button class="btn pri" id="load" type="button">Load the two videos</button>
    <button class="btn" id="toStart" type="button" disabled>⏮ Both to the start</button>
    <button class="btn" id="play" type="button" disabled>▶ Play both</button>
    <button class="btn" id="pause" type="button" disabled>⏸ Pause both</button>
    <span class="small" id="state">Loading contacts youtube-nocookie.com. Player timing is good to about 0.3 s.</span>
  </div>
  <div class="chart">
    <p class="ch" id="gapTitle"></p>
    <p class="cs" id="gapNote"></p>
    <div id="gap"></div>
  </div>
  <p class="small" style="margin-bottom:2px">Landmarks, in course order, with the number of runs each was found in. Green: 80 % of runs or more; orange: 40 to 80 %; grey: fewer. Greyed out: one of the two athletes does not have it.</p>
  <div class="lms" id="lms"></div>
</section>

<section>
  <h2><span class="n">2</span>The test</h2>
  <div class="tbl"><table>
    <thead><tr><th>Question</th><th>Result</th></tr></thead>
    <tbody>
      <tr><td class="k">Runs found</td><td>55 of the 55 runs that the broadcast shows with a clock. 57 athletes started; the two who did not finish are not listed. The first attempt had 11 extra entries: ten runs listed twice and a replay of the winner's run.</td></tr>
      <tr><td class="k">Same place on the course</td><td>__ALIGN__</td></tr>
      <tr><td class="k">Gap, automatic start</td><td>__SHOWN__</td></tr>
      <tr><td class="k">Start time, automatic</td><td>__START__</td></tr>
    </tbody>
  </table></div>
  <p>What broke, in the order it broke: the indexer assumed 29.97 frames per second and this file has 30.00 (changed before the run); ten runs were listed twice; a replay of the winner's run was taken for a run and picked as the reference; the start estimate was 8.3 s late. The second and third are now removed by a last stage of the pipeline. No threshold was adjusted for this race. The full record is in <code>analysis/pipeline/THIRD_VIDEO.md</code> in the repository.</p>
</section>

<section>
  <h2><span class="n">3</span>Every run</h2>
  <p class="small">Start in the video: from the broadcast clock, read by a script. "Automatic start" is how late the pipeline's own estimate was. The link opens the federation's video at that run.</p>
  <div class="tbl"><table id="runs">
    <thead><tr><th class="num">Bib</th><th>Athlete</th><th>Nation</th><th class="num">Official time</th><th class="num">Rank</th><th class="num">Start in the video</th><th class="num">Automatic start</th><th class="num">Landmarks</th><th>Video</th></tr></thead>
    <tbody></tbody>
  </table></div>
</section>

</main>
<footer class="wrap">Video: Audi FIS Ski World Cup live stream, channel "Ski &amp; Snowboard World Cup" on YouTube. Results: official result document on fis-ski.com. This page stores neither.</footer>

<script>
const C = __DATA__;
(function () {
"use strict";
const $ = s => document.querySelector(s), NS = "http://www.w3.org/2000/svg";
const S = (p, tag, a) => { const e = document.createElementNS(NS, tag); for (const k in a) e.setAttribute(k, a[k]); p.appendChild(e); return e; };
const T = (p, x, y, txt, cls, anchor) => { const e = S(p, "text", {x, y, class: cls || "t", "text-anchor": anchor || "start"}); e.textContent = txt; return e; };
const H = (tag, cls, txt) => { const e = document.createElement(tag); if (cls) e.className = cls; if (txt != null) e.textContent = txt; return e; };
const clamp = (v, a, b) => Math.max(a, Math.min(b, v));
const sgn = (v, d) => { d = d == null ? 2 : d; const half = 0.5 * Math.pow(10, -d); return (v >= half ? "+" : v <= -half ? "−" : "±") + Math.abs(v).toFixed(d); };
const mmss = t => { const m = Math.floor(t / 60), s = t - m * 60; return m ? m + ":" + s.toFixed(2).padStart(5, "0") : s.toFixed(2); };
const hms = t => { const h = Math.floor(t / 3600), m = Math.floor(t % 3600 / 60), s = Math.floor(t % 60); return h + ":" + String(m).padStart(2, "0") + ":" + String(s).padStart(2, "0"); };
const BY = {}; C.runs.forEach(r => { BY[r.bib] = r; });
const winner = C.runs.slice().sort((a, b) => a.time - b.time)[0];
let a = C.runs.find(r => r.rank === 2) || C.runs[0], b = winner, view = null, YA = null, YB = null, ready = 0;

/* the same model as the race pages: a piecewise-linear map place <-> video time per run, and a smoothed gap curve */
function lerp(x, pts, i, j) {
  const n = pts.length; if (x <= pts[0][i]) return pts[0][j] + (x - pts[0][i]); if (x >= pts[n - 1][i]) return pts[n - 1][j] + (x - pts[n - 1][i]);
  let lo = 0, hi = n - 1; while (hi - lo > 1) { const mid = (lo + hi) >> 1; if (pts[mid][i] <= x) lo = mid; else hi = mid; }
  return pts[lo][j] + (x - pts[lo][i]) / (pts[hi][i] - pts[lo][i]) * (pts[hi][j] - pts[lo][j]);
}
const maps = {};
function courseMap(r) {
  if (maps[r.bib]) return maps[r.bib]; const pts = [[0, r.start]];
  C.marks.forEach(m => { const t = r.hits[m.id], p = pts[pts.length - 1]; if (t != null && m.pos > p[0] + 0.05 && t > p[1] + 0.05) pts.push([m.pos, t]); });
  return (maps[r.bib] = pts);
}
const posOf = (r, t) => lerp(t, courseMap(r), 1, 0), timeAt = (r, p) => lerp(p, courseMap(r), 0, 1);
function gapCurve(x, y) {
  const pts = [[0, 0, 2]];
  C.marks.forEach(m => { const tx = x.hits[m.id], ty = y.hits[m.id]; if (tx != null && ty != null && m.pos > pts[pts.length - 1][0] + 0.02) pts.push([m.pos, (tx - x.start) - (ty - y.start), 1]); });
  const sm = pts.map(p => { let sw = 0, sv = 0; pts.forEach(q => { const w = q[2] * Math.exp(-Math.pow((q[0] - p[0]) / 4, 2)); sw += w; sv += w * q[1]; }); return [p[0], sv / sw]; });
  return {pts: sm, n: pts.length - 1, last: pts[pts.length - 1][0]};
}

function seekBoth(pos) {                             // both videos to the same place on the course
  if (ready < 2) return; YA.seekTo(timeAt(a, pos), true); YB.seekTo(timeAt(b, pos), true);
}
function drawGap() {
  const box = $("#gap"); box.textContent = ""; view = null;
  $("#gapTitle").textContent = a === b ? "Choose two different athletes" : "Where bib " + a.bib + " (" + a.short + ") wins or loses time against bib " + b.bib + " (" + b.short + ")";
  if (a === b) { $("#gapNote").textContent = ""; return; }
  const gc = gapCurve(a, b), W = box.clientWidth || 880, e = C.noise, P = gc.pts;
  if (gc.n < 2) { $("#gapNote").textContent = "These two athletes share fewer than two landmarks."; return; }
  const offs = Object.keys(a.splits).filter(n => b.splits[n] != null).map(n => ({n, x: (posOf(a, a.start + a.splits[n]) + posOf(b, b.start + b.splits[n])) / 2, g: a.splits[n] - b.splits[n]})).sort((p, q) => p.x - q.x);
  const fin = offs.find(o => o.n === "Fin"), xmax = (fin ? fin.x : gc.last) + 3.2;      // room on the right for the two labels
  let lo = -0.3, hi = 0.3; P.forEach(p => { if (p[0] <= xmax) { lo = Math.min(lo, p[1] - e); hi = Math.max(hi, p[1] + e); } }); offs.forEach(o => { lo = Math.min(lo, o.g - 0.1); hi = Math.max(hi, o.g + 0.1); });
  const pad = (hi - lo) * 0.05; lo -= pad; hi += pad;
  const Lp = 58, Rp = 12, top = 6, ph = 110, barY = top + ph + 4, bh = offs.length ? 14 : 0, Hh = barY + bh + 14, pw = W - Lp - Rp;
  const x = p => Lp + p / xmax * pw, y = g => top + (g - lo) / (hi - lo) * ph, y0 = y(0), f = v => v.toFixed(1);
  const svg = S(box, "svg", {width: W, height: Hh, role: "img", "aria-label": "Gap of bib " + a.bib + " to bib " + b.bib + " along the course"});
  const cp = S(S(svg, "defs", {}), "clipPath", {id: "plot"}); S(cp, "rect", {x: Lp, y: top, width: pw, height: ph});
  const tick = hi - lo > 4 ? 2 : hi - lo > 2 ? 1 : 0.5;
  for (let v = Math.ceil(lo / tick) * tick; v <= hi; v += tick) { if (Math.abs(v) < 1e-9) continue; S(svg, "line", {x1: Lp, x2: W - Rp, y1: y(v), y2: y(v), class: "tk"}); T(svg, Lp - 5, y(v) + 3.5, sgn(v, 1) + " s", "t", "end"); }
  T(svg, Lp - 5, y0 + 3.5, "0", "t", "end");
  const g = S(svg, "g", {"clip-path": "url(#plot)"});
  S(g, "path", {d: "M" + P.map(p => f(x(p[0])) + " " + f(y(p[1] - e))).join("L") + "L" + P.slice().reverse().map(p => f(x(p[0])) + " " + f(y(p[1] + e))).join("L") + "Z", class: "band"});
  let last = -99;
  C.marks.forEach(m => { if (m.pos > xmax || a.hits[m.id] == null || b.hits[m.id] == null) return; const xx = x(m.pos); S(g, "line", {x1: xx, x2: xx, y1: top, y2: top + ph, class: "lmk"}); if (xx - last > 30) { T(svg, xx, Hh - 2, m.id, "t", "middle"); last = xx; } });
  S(svg, "line", {x1: Lp, x2: W - Rp, y1: y0, y2: y0, class: "zero"});
  T(svg, W - Rp - 3, top + 11, "▲ ahead", "t", "end"); T(svg, W - Rp - 3, top + ph - 4, "▼ behind", "t", "end");
  for (let i = 1; i < P.length; i++) { const sl = (P[i][1] - P[i - 1][1]) / (P[i][0] - P[i - 1][0]);
    S(g, "line", {x1: f(x(P[i - 1][0])), y1: f(y(P[i - 1][1])), x2: f(x(P[i][0])), y2: f(y(P[i][1])), class: "ln " + (sl < -0.005 ? "gain" : sl > 0.005 ? "lose" : "same")}); }
  if (offs.length) { T(svg, Lp - 5, barY + 11, "official", "t", "end"); let px = 0, pg = 0, pn = "Start";
    offs.forEach(o => { const d = o.g - pg, cls = d < -0.02 ? "gain" : d > 0.02 ? "lose" : "same", x1 = x(px), x2 = x(Math.min(o.x, xmax)), name = o.n === "Fin" ? "Finish" : o.n;
      S(S(svg, "rect", {x: f(x1 + 1), y: barY, width: f(Math.max(1, x2 - x1 - 2)), height: bh, rx: 3, class: cls}), "title", {}).textContent = pn + " to " + name + ", official: " + (cls === "same" ? "level" : (d < 0 ? "gained " : "lost ") + Math.abs(d).toFixed(2) + " s");
      if (x2 - x1 > 42) T(svg, (x1 + x2) / 2, barY + 11, sgn(d), "st", "middle");
      S(S(svg, "circle", {cx: f(x2), cy: f(y(o.g)), r: 3.6, class: "off"}), "title", {}).textContent = name + ", official: " + sgn(o.g) + " s";
      px = o.x; pg = o.g; pn = name; }); }
  const cur = S(svg, "line", {x1: 0, x2: 0, y1: top, y2: barY + bh, class: "cur", visibility: "hidden"});
  view = {gc, x, xmax, cur};
  $("#gapNote").textContent = "Line: estimated from " + gc.n + " landmarks both athletes have, typically within ±" + e + " s (grey band). Dots and bar: official intermediate times; where a dot lies away from the line, trust the dot. Above the line: ahead.";
  const toPos = ev => clamp((ev.clientX - svg.getBoundingClientRect().left - Lp) / pw * xmax, 0, xmax);
  svg.addEventListener("pointerdown", ev => seekBoth(toPos(ev)));
}
function drawMarks() {
  const box = $("#lms"); box.textContent = ""; const n = C.runs.length;
  C.marks.forEach(m => { const bt = H("button", m.n / n >= 0.8 ? "hi" : m.n / n >= 0.4 ? "mid" : "lo", m.id + " " + m.n + "/" + n); bt.type = "button";
    const both = a.hits[m.id] != null && b.hits[m.id] != null; bt.disabled = !both; bt.title = "About " + m.pos.toFixed(1) + " s after the start" + (both ? ". Click: both videos go here" : ". One of the two athletes does not have it");
    bt.addEventListener("click", () => { if (ready < 2) { $("#state").textContent = "Load the two videos first: then a landmark brings both to that place."; return; } YA.seekTo(a.hits[m.id], true); YB.seekTo(b.hits[m.id], true); }); box.appendChild(bt); });
}
function paint() {                                   // corner boxes and the marker follow the two players
  [[a, b, YA, "#ovA"], [b, a, YB, "#ovB"]].forEach(([r, o, Y, id], i) => {
    const el = $(id); let t = null; try { if (ready >= 2) { const st = Y.getPlayerState(); if (st !== -1 && st !== 5) t = Y.getCurrentTime(); } } catch (e) {}      // not started yet: no time to show
    const e = t == null ? null : t - r.start, head = "Bib " + r.bib + " " + r.name;
    let l2 = "#" + r.rank + " · " + mmss(r.time), l3 = "", cls = "";
    if (e != null) { l2 = e < 0 ? "Start in " + (-e).toFixed(1) + " s" : e > r.time ? "Finish " + mmss(r.time) : "Time ≈ " + e.toFixed(1);
      if (r !== o && e >= 0 && e <= r.time) { const gc = i === 0 ? view && view.gc : gapCurve(r, o), m = posOf(r, t); if (gc && gc.n >= 2 && m <= gc.last + 2) { const gv = lerp(m, gc.pts, 0, 1); l3 = "vs bib " + o.bib + " ≈ " + sgn(gv, 1) + " s"; cls = gv > 0.05 ? "pos" : gv < -0.05 ? "neg" : ""; } }
      if (i === 0 && view) { const xx = view.x(clamp(posOf(r, t), 0, view.xmax)); view.cur.setAttribute("x1", xx); view.cur.setAttribute("x2", xx); view.cur.setAttribute("visibility", "visible"); } }
    const sig = head + "|" + l2 + "|" + l3; if (el.dataset.sig === sig) return; el.dataset.sig = sig; el.textContent = "";
    el.appendChild(document.createTextNode(head)); el.appendChild(H("b", "", l2)); if (l3) el.appendChild(H("span", cls, l3)); });
}
function pick() { a = BY[+$("#selA").value]; b = BY[+$("#selB").value]; drawGap(); drawMarks(); if (ready >= 2) { YA.seekTo(a.start - 2, true); YB.seekTo(b.start - 2, true); } }
[["#selA", () => a], ["#selB", () => b]].forEach(([id, cur]) => { const sel = $(id);
  C.runs.slice().sort((p, q) => p.time - q.time).forEach(r => { const o = H("option", "", "#" + r.rank + " · bib " + r.bib + " · " + r.name + " · " + mmss(r.time)); o.value = r.bib; sel.appendChild(o); });
  sel.value = cur().bib; sel.addEventListener("change", pick); });
const tb = $("#runs tbody");
C.runs.forEach(r => { const tr = H("tr"); [[r.bib, "num"], [r.name], [r.nsa], [mmss(r.time), "num"], [r.rank, "num"], [hms(r.start), "num"], [sgn(r.auto_late, 1) + " s", "num"], [Object.keys(r.hits).length + " of " + C.marks.length, "num"]].forEach(([v, c]) => tr.appendChild(H("td", c || "", String(v))));
  const td = H("td"), link = H("a", "", "open at this run"); link.href = "https://www.youtube.com/watch?v=" + C.video + "&t=" + Math.max(0, Math.floor(r.start - 3)) + "s"; link.rel = "noopener"; link.target = "_blank"; td.appendChild(link); tr.appendChild(td); tb.appendChild(tr); });

/* the rights holder's player, loaded only on request */
$("#load").addEventListener("click", () => {
  $("#load").disabled = true; $("#state").textContent = "Loading the player…";
  window.onYouTubeIframeAPIReady = () => {
    const mk = (id, r) => new YT.Player(id, {host: "https://www.youtube-nocookie.com", videoId: C.video, width: "100%", height: "100%",
      playerVars: {start: Math.max(0, Math.floor(r.start - 2)), playsinline: 1, rel: 0, mute: 1},
      events: {onReady: () => { ready++; if (ready >= 2) { ["#toStart", "#play", "#pause"].forEach(q => { $(q).disabled = false; }); $("#phA").hidden = $("#phB").hidden = true; $("#state").textContent = "Both videos are muted. Player timing is good to about 0.3 s."; drawMarks(); } },
               onError: () => { $("#state").textContent = "The player reported an error. Use the links in the table below."; }}});
    YA = mk("ytA", a); YB = mk("ytB", b);
  };
  const s = document.createElement("script"); s.src = "https://www.youtube.com/iframe_api"; s.onerror = () => { $("#state").textContent = "The player could not be loaded. Use the links in the table below."; $("#load").disabled = false; }; document.head.appendChild(s);
});
$("#toStart").addEventListener("click", () => { YA.seekTo(a.start - 2, true); YB.seekTo(b.start - 2, true); });
$("#play").addEventListener("click", () => { YA.playVideo(); YB.playVideo(); });
$("#pause").addEventListener("click", () => { YA.pauseVideo(); YB.pauseVideo(); });
drawGap(); drawMarks(); paint(); setInterval(paint, 200);
let lw = 0; new ResizeObserver(() => { const w = $("#gap").clientWidth; if (w !== lw) { lw = w; drawGap(); } }).observe($("#gap"));
window.__case = {state: () => ({a: a.bib, b: b.bib, ready, lines: document.querySelectorAll("#gap .ln").length, dots: document.querySelectorAll("#gap .off").length, rows: tb.children.length, marks: $("#lms").children.length})};
})();
</script>
</body>
</html>
"""


def main():
    out = sys.argv[1]
    data, score, tg = build()
    style = re.search(r"<style>.*?</style>", open(os.path.join(ROOT, "report_en.html"), encoding="utf-8").read(), flags=re.S).group(0)
    al, sh, st = tg["inside_landmarks"]["alignment_error"], tg["inside_landmarks"]["gap_shown_on_the_page_error"], score["start_time"]
    sp = st["spread_after_removing_the_common_offset"]
    page = (PAGE.replace("__STYLE__", style).replace("__RACE__", data["race"]).replace("__DATA__", json.dumps(data, ensure_ascii=False, separators=(",", ":")))
            .replace("__ALIGN__", f"With exact starts: <b>{al['mean_abs']:.2f} s</b> average error at the official timing points that lie between landmarks (median {al['median_abs']:.2f} s, nine in ten under {al['p90_abs']:.2f} s, worst {al['max_abs']:.2f} s; {al['n']} comparisons against the winner).")
            .replace("__SHOWN__", f"{sh['mean_abs']:.2f} s average error (median {sh['median_abs']:.2f} s). With no alignment at all: {tg['inside_landmarks']['no_alignment_baseline']['mean_abs']:.2f} s.")
            .replace("__START__", f"{st['median_error_s']:.1f} s late ({st['min_s']:.1f} to {st['max_s']:.1f}). After removing that offset: {sp['mean_abs']:.2f} s on average, {sp['median_abs']:.2f} s in the median; {st['within_1s_of_the_common_offset']} of {st['n']} within 1 s."))
    open(out, "w", encoding="utf-8").write(page)
    print(f"{out}: {len(data['runs'])} runs, {len(data['marks'])} landmarks, {len(page) // 1024} KB")


if __name__ == "__main__":
    main()

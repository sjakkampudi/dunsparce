"""`dunsparce view`: one self-contained HTML page for stepping through a run.

It needs only the run directory: no ROM, emulator or model. Frames are embedded, so the
file can be sent to someone who has none of those. It works on finished, interrupted,
crashed, still-running and empty runs.
"""

from __future__ import annotations

import base64
import json
from pathlib import Path
from typing import Any

from dunsparce.tools.runs import RunRecord


def _data_uri(path: Path) -> str | None:
    if not path.is_file():
        return None
    return "data:image/png;base64," + base64.b64encode(path.read_bytes()).decode()


def build_view_data(record: RunRecord) -> dict[str, Any]:
    images: dict[str, str] = {}

    def image(rel: str | None) -> str | None:
        if not rel:
            return None
        if rel not in images:
            uri = _data_uri(record.path / rel)
            if uri is None:
                return None
            images[rel] = uri
        return rel

    milestones_at: dict[int, list[str]] = {}
    errors_at: dict[int, list[str]] = {}
    resumed_at: dict[int, list[str]] = {}
    for event in record.events:
        if event.get("type") == "milestone":
            milestones_at.setdefault(int(event.get("step", 0)), []).append(event["name"])
        elif event.get("type") == "run_resumed":
            resumed_at.setdefault(int(event.get("step", 0)), []).append(
                "resumed" + ("" if event.get("agent_state") else " without agent state")
            )
        elif event.get("type") == "error":
            errors_at.setdefault(int(event.get("step", 0) or 0), []).append(
                event.get("message", "")
            )

    steps = [
        {
            "step": 0,
            "frame": image("frames/000000.png"),
            "observation": {},
            "action": None,
            "milestones": milestones_at.get(0, []),
            "errors": errors_at.get(0, []),
            "resumed": resumed_at.get(0, []),
        }
    ]
    current_notes: dict | str | None = None
    for event in record.steps:
        n = int(event["step"])
        step_info = event.get("info") or {}
        if step_info.get("notes_updated"):
            current_notes = step_info.get("notes")
        observation = {}
        for name, part in (event.get("observation") or {}).items():
            entry = {k: v for k, v in part.items() if k != "ref"}
            if part.get("ref"):
                entry["image"] = image(part["ref"])
            observation[name] = entry
        steps.append(
            {
                "step": n,
                "frame": image(event.get("frame_ref")),
                "game_frame": event.get("frame"),
                "action": event.get("action"),
                "action_error": event.get("action_error"),
                "thought": event.get("thought"),
                "info": event.get("info") or {},
                "usage": event.get("usage"),
                "totals": event.get("totals") or {},
                "observation": observation,
                "milestones": milestones_at.get(n, []),
                "errors": errors_at.get(n, []),
                "resumed": resumed_at.get(n, []),
                "notes": current_notes,
            }
        )
    m = record.manifest
    return {
        "run": {
            "id": record.run_id,
            "label": m.get("label"),
            "scenario": m.get("scenario"),
            "agent": m.get("agent"),
            "stop_reason": m.get("stop_reason")
            or ("still running" if not m.get("ended_at") else "crashed"),
            "error": m.get("error"),
            "totals": m.get("totals"),
            "goal": (m.get("assistance") or {}).get("goal"),
        },
        "steps": steps,
        "images": images,
    }


def write_view(record: RunRecord) -> Path:
    data = json.dumps(build_view_data(record)).replace("</", "<\\/")
    out = record.path / "view.html"
    out.write_text(TEMPLATE.replace("__DATA__", data).replace("__TITLE__", record.run_id))
    return out


TEMPLATE = """<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<title>__TITLE__</title>
<style>
  :root { color-scheme: light dark; --muted: #888; --line: #8884; --accent: #2f7d5b; --bad: #c0392b; }
  body { font: 14px/1.45 system-ui, sans-serif; margin: 0; padding: 16px 20px; max-width: 1180px; }
  h1 { font-size: 16px; margin: 0 0 2px; }
  .meta { color: var(--muted); margin-bottom: 12px; }
  .layout { display: grid; grid-template-columns: auto minmax(0, 1fr); gap: 20px; align-items: start; }
  .screen img { width: 480px; image-rendering: pixelated; border: 1px solid var(--line); display: block; }
  .screen .none { width: 480px; height: 432px; display: grid; place-items: center; border: 1px dashed var(--line); color: var(--muted); }
  .controls { display: flex; gap: 8px; align-items: center; margin: 10px 0; flex-wrap: wrap; }
  .controls input[type=range] { width: 300px; }
  button, select { font: inherit; padding: 3px 10px; }
  .label { color: var(--muted); font-size: 12px; text-transform: uppercase; letter-spacing: .04em; margin-top: 12px; }
  .thought { font-size: 16px; white-space: pre-wrap; }
  .action { font-family: ui-monospace, monospace; }
  .error { color: var(--bad); font-weight: 600; }
  .milestone { color: var(--accent); font-weight: 600; }
  .jumps a { margin-right: 10px; cursor: pointer; text-decoration: underline; }
  .seen img { width: 160px; image-rendering: pixelated; border: 1px solid var(--line); }
  pre { background: #8881; padding: 8px; overflow: auto; max-height: 220px; margin: 4px 0; white-space: pre-wrap; word-break: break-word; }
  pre.map { white-space: pre; word-break: normal; max-height: none; line-height: 1.15; }
  .numbers span { margin-right: 16px; }
</style>
</head>
<body>
<h1 id="title"></h1>
<div class="meta" id="meta"></div>
<div class="layout">
  <div>
    <div class="screen" id="screen"></div>
    <div class="controls">
      <button id="prev" title="Left arrow">&#9664;</button>
      <button id="play" title="Space">Play</button>
      <button id="next" title="Right arrow">&#9654;</button>
      <select id="rate"><option value="1000">1 step/s</option><option value="500" selected>2 steps/s</option><option value="200">5 steps/s</option><option value="100">10 steps/s</option></select>
      <input type="range" id="slider" min="0" value="0">
      <span id="position"></span>
    </div>
    <div class="label">Jump to</div>
    <div class="jumps" id="jumps"></div>
  </div>
  <div id="detail"></div>
</div>
<script id="data" type="application/json">__DATA__</script>
<script>
const data = JSON.parse(document.getElementById("data").textContent);
const steps = data.steps, images = data.images;
let index = 0, timer = null;
const $ = id => document.getElementById(id);
const esc = s => String(s ?? "").replace(/[&<>"]/g, c => ({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;"}[c]));
const fmtAction = a => a ? `${a.name}(${Object.entries(a.args || {}).map(([k, v]) => `${k}=${JSON.stringify(v)}`).join(", ")})` : "";

const run = data.run;
$("title").textContent = `${run.scenario} — ${run.label || run.id}`;
const agent = run.agent || {};
$("meta").textContent = `agent ${agent.type || "?"}${agent.model ? " (" + agent.model + ")" : ""} · stopped: ${run.stop_reason}`
  + (run.error ? ` (${run.error})` : "") + ` · ${steps.length - 1} steps` + (run.goal ? ` · goal: ${run.goal}` : "");
$("slider").max = steps.length - 1;

const jumps = [];
steps.forEach((s, i) => {
  s.milestones.forEach(m => jumps.push([i, `★ ${m} (step ${s.step})`]));
  if (s.action_error) jumps.push([i, `✗ rejected at step ${s.step}`]);
  s.errors.forEach(() => jumps.push([i, `⚠ error at step ${s.step}`]));
  (s.resumed || []).forEach(r => jumps.push([i, `↻ ${r} after step ${s.step}`]));
});
$("jumps").innerHTML = jumps.length ? jumps.map(([i, t]) => `<a data-i="${i}">${esc(t)}</a>`).join("") : "<span style='color:var(--muted)'>no milestones or errors</span>";
$("jumps").onclick = e => { if (e.target.dataset.i) show(+e.target.dataset.i); };

function show(i) {
  index = Math.max(0, Math.min(steps.length - 1, i));
  const s = steps[index];
  $("slider").value = index;
  $("position").textContent = `step ${s.step} / ${steps[steps.length - 1].step}`;
  $("screen").innerHTML = s.frame && images[s.frame] ? `<img alt="screen after step ${s.step}" src="${images[s.frame]}">` : `<div class="none">no frame</div>`;
  let html = "";
  if (index === 0) {
    html += `<div class="label">Start</div><div>The screen before the first decision.</div>`;
    if (steps.length === 1) html += `<div class="label">Steps</div><div>This run has no steps yet.</div>`;
  } else {
    html += `<div class="label">Thought</div><div class="thought">${s.thought ? esc(s.thought) : "<i style='color:var(--muted)'>none recorded</i>"}</div>`;
    html += `<div class="label">Action</div><div class="action">${esc(fmtAction(s.action))}</div>`;
    if (s.action_error) html += `<div class="label">Rejected</div><div class="error">${esc(s.action_error)}</div>`;
    const t = s.totals || {}, u = s.usage || {};
    html += `<div class="label">Usage</div><div class="numbers"><span>this step: ${u.requests ? `${u.requests} requests, ${u.input_tokens ?? "?"} in / ${u.output_tokens ?? "?"} out tokens, $${u.cost_usd ?? "unknown"}` : "no model requests"}</span><br><span>so far: ${t.requests ?? 0} requests, ${t.input_tokens ?? "?"} in / ${t.output_tokens ?? "?"} out tokens, cost $${t.cost_usd ?? "unknown"}</span><span>frame ${s.game_frame ?? "?"}</span></div>`;
    const seen = Object.entries(s.observation || {});
    if (seen.length) {
      html += `<div class="label">What the agent was shown before this step</div><div class="seen">`;
      for (const [name, p] of seen) {
        html += `<div>${esc(name)} <span style="color:var(--muted)">(${esc(p.kind)}, ${esc(p.visibility)})</span></div>`;
        if (p.image && images[p.image]) html += `<img alt="${esc(name)}" src="${images[p.image]}">`;
        else if (p.source === "nav" && p.data) html += `<pre>${esc(navSummary(p.data))}</pre>`;
        else if (p.data !== undefined) html += `<pre>${esc(typeof p.data === "string" ? p.data : JSON.stringify(p.data, null, 2))}</pre>`;
      }
      html += `</div>`;
    }
    const shown = (s.info || {}).navigation;
    if (shown) {
      html += `<div class="label">Navigation shown to the model</div>`;
      for (const [k, v] of Object.entries(shown)) html += `<div style="color:var(--muted)">${esc(k)}</div><pre${k === "map" ? ' class="map"' : ""}>${esc(typeof v === "string" ? v : JSON.stringify(v, null, 2))}</pre>`;
    }
    const read = (s.info || {}).resources_read || [];
    if (read.length) html += `<div class="label">Resources read</div><div>${read.map(esc).join(", ")}</div>`;
    if (s.notes) {
      const updated = (s.info || {}).notes_updated;
      const changed = new Set((s.info || {}).notes_sections || []);
      let body = typeof s.notes === "string" ? esc(s.notes)
        : Object.entries(s.notes).map(([k, v]) => `${changed.has(k) ? "<b>" : ""}[${esc(k)}] ${esc(v || "(empty)")}${changed.has(k) ? "</b>" : ""}`).join(String.fromCharCode(10));
      html += `<div class="label">Notes${updated ? " (updated this step)" : ""}${(s.info || {}).notes_nudged ? " (reminded to update)" : ""}</div><pre>${body}</pre>`;
    } else if ((s.info || {}).notes_nudged) {
      html += `<div class="label">Notes</div><div>(none yet; reminded to update)</div>`;
    }
    const info = Object.entries(s.info || {}).filter(([k]) => !["reasoning", "notes", "navigation"].includes(k));
    if (s.info && s.info.reasoning) html += `<div class="label">Reasoning</div><pre>${esc(s.info.reasoning)}</pre>`;
    if (info.length) html += `<div class="label">Agent info</div><pre>${esc(JSON.stringify(Object.fromEntries(info), null, 2))}</pre>`;
  }
  s.milestones.forEach(m => html += `<div class="label">Milestone</div><div class="milestone">★ ${esc(m)}</div>`);
  s.errors.forEach(m => html += `<div class="label">Error</div><div class="error">${esc(m)}</div>`);
  (s.resumed || []).forEach(r => html += `<div class="label">Operator</div><div>↻ ${esc(r)} here</div>`);
  if (index === steps.length - 1 && index > 0) html += `<div class="label">Outcome</div><div>${esc(run.stop_reason)}</div>`;
  $("detail").innerHTML = html;
}
function navSummary(d) {
  return `area ${d.area}, x=${d.x}, y=${d.y}, facing [${d.facing}], ${d.free ? "free to walk" : "not free"}, ${(d.cells || []).length} visible cells`;
}
function stop() { clearInterval(timer); timer = null; $("play").textContent = "Play"; }
function play() {
  if (timer) return stop();
  if (index >= steps.length - 1) show(0);
  $("play").textContent = "Pause";
  timer = setInterval(() => { if (index >= steps.length - 1) stop(); else show(index + 1); }, +$("rate").value);
}
$("prev").onclick = () => { stop(); show(index - 1); };
$("next").onclick = () => { stop(); show(index + 1); };
$("play").onclick = play;
$("rate").onchange = () => { if (timer) { stop(); play(); } };
$("slider").oninput = e => { stop(); show(+e.target.value); };
document.addEventListener("keydown", e => {
  if (e.target.tagName === "SELECT") return;
  if (e.key === "ArrowRight") { stop(); show(index + 1); e.preventDefault(); }
  else if (e.key === "ArrowLeft") { stop(); show(index - 1); e.preventDefault(); }
  else if (e.key === "Home") { stop(); show(0); }
  else if (e.key === "End") { stop(); show(steps.length - 1); }
  else if (e.key === " ") { play(); e.preventDefault(); }
});
const linked = steps.findIndex(s => "#" + s.step === location.hash);
show(linked >= 0 ? linked : 0);
window.addEventListener("hashchange", () => { const i = steps.findIndex(s => "#" + s.step === location.hash); if (i >= 0) show(i); });
</script>
</body>
</html>
"""

"""
Minimal Interactive Frontend for EV Fleet Charging & Routing Optimization.
Uses Python's built-in HTTP server (no extra packages needed).
Run: venv/bin/python app.py   -> open http://localhost:8000
"""
import json
import os
import traceback
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlparse

import numpy as np
from easy_lp import (
    DEFAULT_WEIGHTS,
    SOC_MIN,
    build_options,
    evaluate_plan,
    greedy_with_price_baseline,
    load_data,
    make_scenario,
    nearest_station_baseline,
    solve_easy_lp,
)
from hard_milp import solve_hard_milp
from heuristic import solve_heuristic

PORT = 8000
DATA_CACHE = None


def get_data():
    global DATA_CACHE
    if DATA_CACHE is None:
        DATA_CACHE = load_data()
    return DATA_CACHE


def run_interactive(params):
    K = int(params.get("K", 100))
    seed = int(params.get("seed", 0))
    weights = {
        "w_time": float(params.get("w_time", 1.0)),
        "w_wait": float(params.get("w_wait", 2.0)),
        "w_energy": float(params.get("w_energy", 1.0)),
        "w_peak": float(params.get("w_peak", 0.2)),
        "w_fail": 5000.0,
    }

    ev, loc, xy, stations, load_hr, std_hr, queue_hr = get_data()
    sc = make_scenario(ev, loc, xy, stations, load_hr, std_hr, queue_hr, K=K, seed=seed)

    # Easy LP + Baselines
    opts_easy = build_options(sc, weights=weights, kappa=0.0, use_taper=False)
    lp_res = solve_easy_lp(sc, opts_easy, weights=weights)
    rounded_ev = evaluate_plan(sc, opts_easy, lp_res["rounded_indices"], weights=weights)
    nearest_ev = evaluate_plan(sc, opts_easy, nearest_station_baseline(sc, opts_easy), weights=weights)
    greedy_ev = evaluate_plan(sc, opts_easy, greedy_with_price_baseline(sc, opts_easy, weights=weights), weights=weights)

    # Hard MILP + Heuristic
    opts_hard = build_options(sc, weights=weights, kappa=0.10, use_taper=True)
    hard_res = solve_hard_milp(sc, opts_hard, weights=weights, use_plugs=True, z=1.64, queue_cong_slope=10.0, time_limit=45)
    heur_res = solve_heuristic(sc, opts_hard, weights=weights, z=1.64, queue_cong_slope=10.0, seed=seed)

    easy_obj = lp_res["objective"]
    hard_obj = hard_res["solver_objective"]
    por_abs = hard_obj - easy_obj
    por_pct = (por_abs / easy_obj * 100.0) if easy_obj > 0 else 0.0
    heur_gap = ((heur_res["objective"] - hard_obj) / hard_obj * 100.0) if hard_obj > 0 else 0.0

    # Vehicle plan table (first 25 vehicles for clean display)
    loc_names = sc["loc_names"]
    st_locs = sc["stations"]
    clock = sc["clock"]
    vehicles_table = []
    for k in range(min(K, 25)):
        v = sc["vehicles"][k]
        o_easy = opts_easy[lp_res["rounded_indices"][k]]
        o_hard = opts_hard[hard_res["chosen_indices"][k]]

        def fmt(o):
            if o["kind"] == "station":
                st = loc_names[st_locs[o["station"]]]
                return f"Charge @ {st} ({clock[o['start']]:.2f}h, {o['power']:.0f} kW)"
            return o["kind"].capitalize()

        vehicles_table.append({
            "id": k,
            "route": f"{loc_names[v['origin']]} -> {loc_names[v['dest']]}",
            "easy_choice": fmt(o_easy),
            "hard_choice": fmt(o_hard),
        })

    checks = {
        "Easy LP Optimal": bool(lp_res["success"]),
        "Hard MILP Optimal": hard_res["status"] == "Optimal",
        "SOC >= 15% (All)": bool(all(opts_hard[i]["min_soc"] >= SOC_MIN - 1e-9 for i in hard_res["chosen_indices"])),
        "Hard Grid Overloads = 0": hard_res["eval"]["grid_overloads"] == 0,
        "Hard Plug Overloads = 0": hard_res["eval"]["plug_overloads"] == 0,
    }

    return {
        "params": {"K": K, "seed": seed, **weights},
        "methods": [
            {"name": "Nearest Station (Baseline)", "obj": nearest_ev["objective"], "time": "-", "overloads": nearest_ev["grid_overloads"], "valid": nearest_ev["valid"]},
            {"name": "Greedy + Dynamic Price", "obj": greedy_ev["objective"], "time": "-", "overloads": greedy_ev["grid_overloads"], "valid": greedy_ev["valid"]},
            {"name": "Easy LP (HiGHS)", "obj": easy_obj, "time": f"{lp_res['runtime_sec']:.3f}s", "overloads": 0, "valid": True},
            {"name": "Rounded LP (Naive)", "obj": rounded_ev["objective"], "time": "-", "overloads": rounded_ev["grid_overloads"], "valid": rounded_ev["valid"]},
            {"name": "Hard MILP (HiGHS)", "obj": hard_obj, "time": f"{hard_res['runtime_sec']:.2f}s", "overloads": hard_res["eval"]["grid_overloads"], "valid": hard_res["eval"]["valid"]},
            {"name": "Heuristic (SA)", "obj": heur_res["objective"], "time": f"{heur_res['runtime_sec']:.3f}s", "overloads": heur_res["eval"]["grid_overloads"], "valid": heur_res["eval"]["valid"]},
        ],
        "summary": {
            "easy_obj": easy_obj,
            "hard_obj": hard_obj,
            "por_abs": por_abs,
            "por_pct": por_pct,
            "heur_gap_pct": heur_gap,
            "easy_frac_vehicles": lp_res["fractional_vehicles"],
            "hard_counts": hard_res["eval"]["counts"],
        },
        "checks": checks,
        "vehicles": vehicles_table,
    }


HTML_PAGE = """<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8">
<title>EV Fleet Charging & Routing Optimization</title>
<style>
  body { font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif; margin: 0; background: #f5f7fa; color: #1e293b; }
  header { background: #0f172a; color: #fff; padding: 16px 28px; display: flex; justify-content: space-between; align-items: center; }
  header h1 { margin: 0; font-size: 18px; }
  main { max-width: 1180px; margin: 20px auto; padding: 0 20px; }
  .card { background: #fff; border-radius: 8px; padding: 18px 20px; margin-bottom: 18px; box-shadow: 0 1px 3px rgba(0,0,0,0.08); }
  .controls { display: flex; flex-wrap: wrap; gap: 14px; align-items: flex-end; }
  .field { display: flex; flex-direction: column; gap: 4px; font-size: 12px; font-weight: 600; color: #475569; }
  .field input { padding: 7px 10px; border: 1px solid #cbd5e1; border-radius: 6px; width: 90px; font-size: 14px; }
  button { background: #0284c7; color: #fff; border: none; padding: 9px 18px; border-radius: 6px; font-size: 14px; font-weight: 600; cursor: pointer; }
  button:disabled { background: #94a3b8; cursor: wait; }
  .kpis { display: grid; grid-template-columns: repeat(auto-fit, minmax(180px, 1fr)); gap: 12px; margin-bottom: 18px; }
  .kpi { background: #fff; border-radius: 8px; padding: 14px 16px; box-shadow: 0 1px 3px rgba(0,0,0,0.08); }
  .kpi .label { font-size: 12px; color: #64748b; }
  .kpi .val { font-size: 22px; font-weight: 700; margin-top: 4px; color: #0f172a; }
  table { width: 100%; border-collapse: collapse; font-size: 13px; }
  th, td { text-align: left; padding: 8px 10px; border-bottom: 1px solid #e2e8f0; }
  th { background: #f8fafc; color: #475569; font-weight: 600; }
  .badge { display: inline-block; padding: 2px 8px; border-radius: 12px; font-size: 11px; font-weight: 700; }
  .pass { background: #dcfce7; color: #166534; }
  .fail { background: #fee2e2; color: #991b1b; }
  .checks { display: flex; flex-wrap: wrap; gap: 8px; }
  .figs { display: grid; grid-template-columns: repeat(auto-fit, minmax(360px, 1fr)); gap: 14px; }
  .figs img { width: 100%; border-radius: 6px; border: 1px solid #e2e8f0; }
  h2 { font-size: 15px; margin: 0 0 12px 0; color: #0f172a; }
</style>
</head>
<body>
<header>
  <h1>Multi-Objective EV Fleet Charging &amp; Routing Optimization</h1>
  <span id="status" style="font-size:13px;color:#94a3b8;">Ready</span>
</header>
<main>
  <div class="card">
    <h2>Scenario &amp; Objective Weights</h2>
    <div class="controls">
      <div class="field">Fleet Size (K)<input id="K" type="number" value="100" min="10" max="200"></div>
      <div class="field">Seed<input id="seed" type="number" value="0" min="0" max="99"></div>
      <div class="field">w_time<input id="w_time" type="number" step="0.1" value="1.0"></div>
      <div class="field">w_wait<input id="w_wait" type="number" step="0.1" value="2.0"></div>
      <div class="field">w_energy<input id="w_energy" type="number" step="0.1" value="1.0"></div>
      <div class="field">w_peak<input id="w_peak" type="number" step="0.05" value="0.2"></div>
      <button id="runBtn" onclick="runOpt()">Run Optimization</button>
    </div>
  </div>

  <div class="kpis">
    <div class="kpi"><div class="label">Easy LP Objective</div><div class="val" id="k_easy">-</div></div>
    <div class="kpi"><div class="label">Hard MILP Objective</div><div class="val" id="k_hard">-</div></div>
    <div class="kpi"><div class="label">Price of Realism</div><div class="val" id="k_por">-</div></div>
    <div class="kpi"><div class="label">Heuristic Gap</div><div class="val" id="k_gap">-</div></div>
    <div class="kpi"><div class="label">Hard Decisions (D / C / F)</div><div class="val" id="k_dcf">-</div></div>
  </div>

  <div class="card">
    <h2>Verification Checks</h2>
    <div class="checks" id="checks"></div>
  </div>

  <div class="card">
    <h2>Method Comparison</h2>
    <table>
      <thead><tr><th>Method</th><th>Objective</th><th>Runtime</th><th>Grid Overloads</th><th>Valid?</th></tr></thead>
      <tbody id="methodsBody"></tbody>
    </table>
  </div>

  <div class="card">
    <h2>Vehicle Schedule Sample (First 25 Vehicles)</h2>
    <table>
      <thead><tr><th>ID</th><th>Route</th><th>Easy LP Choice</th><th>Hard MILP Choice</th></tr></thead>
      <tbody id="vehBody"></tbody>
    </table>
  </div>

  <div class="card">
    <h2>Project Figures</h2>
    <div class="figs" id="figs"></div>
  </div>
</main>
<script>
const FIG_FILES = [
  "station_load_vs_grid.png", "price_of_realism.png", "decision_breakdown.png",
  "pareto_curve.png", "runtime_vs_k.png", "network_map.png", "forecast_comparison.png"
];
document.getElementById("figs").innerHTML = FIG_FILES.map(f => `<img src="/figures/${f}" alt="${f}">`).join("");

function render(data) {
  const s = data.summary;
  document.getElementById("k_easy").textContent = s.easy_obj.toFixed(1);
  document.getElementById("k_hard").textContent = s.hard_obj.toFixed(1);
  document.getElementById("k_por").textContent = `+${s.por_pct.toFixed(1)}% (+${s.por_abs.toFixed(0)})`;
  document.getElementById("k_gap").textContent = `${s.heur_gap_pct.toFixed(2)}%`;
  const c = s.hard_counts;
  document.getElementById("k_dcf").textContent = `${c.direct} / ${c.station} / ${c.fail}`;

  document.getElementById("checks").innerHTML = Object.entries(data.checks).map(([k, v]) =>
    `<span class="badge ${v ? 'pass' : 'fail'}">${v ? 'PASS' : 'FAIL'}: ${k}</span>`
  ).join("");

  document.getElementById("methodsBody").innerHTML = data.methods.map(m =>
    `<tr><td>${m.name}</td><td>${m.obj.toFixed(2)}</td><td>${m.time}</td><td>${m.overloads}</td>
     <td><span class="badge ${m.valid ? 'pass' : 'fail'}">${m.valid ? 'VALID' : 'INVALID'}</span></td></tr>`
  ).join("");

  document.getElementById("vehBody").innerHTML = data.vehicles.map(v =>
    `<tr><td>${v.id}</td><td>${v.route}</td><td>${v.easy_choice}</td><td>${v.hard_choice}</td></tr>`
  ).join("");
}

async function runOpt() {
  const btn = document.getElementById("runBtn");
  const st = document.getElementById("status");
  btn.disabled = true; st.textContent = "Solving Easy LP + Hard MILP + Heuristic...";
  try {
    const payload = {
      K: +document.getElementById("K").value,
      seed: +document.getElementById("seed").value,
      w_time: +document.getElementById("w_time").value,
      w_wait: +document.getElementById("w_wait").value,
      w_energy: +document.getElementById("w_energy").value,
      w_peak: +document.getElementById("w_peak").value,
    };
    const res = await fetch("/api/run", { method: "POST", headers: {"Content-Type": "application/json"}, body: JSON.stringify(payload) });
    const data = await res.json();
    if (data.error) throw new Error(data.error);
    render(data);
    st.textContent = `Done (K=${payload.K}, seed=${payload.seed})`;
  } catch (e) {
    st.textContent = "Error: " + e.message;
  } finally {
    btn.disabled = false;
  }
}
window.onload = runOpt;
</script>
</body>
</html>
"""


class Handler(BaseHTTPRequestHandler):
    def log_message(self, format, *args):
        pass

    def do_GET(self):
        path = urlparse(self.path).path
        if path == "/" or path == "/index.html":
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.end_headers()
            self.wfile.write(HTML_PAGE.encode("utf-8"))
        elif path.startswith("/figures/"):
            fpath = os.path.join("figures", os.path.basename(path))
            if os.path.isfile(fpath):
                self.send_response(200)
                self.send_header("Content-Type", "image/png")
                self.end_headers()
                with open(fpath, "rb") as f:
                    self.wfile.write(f.read())
            else:
                self.send_error(404)
        else:
            self.send_error(404)

    def do_POST(self):
        if urlparse(self.path).path == "/api/run":
            length = int(self.headers.get("Content-Length", 0))
            body = json.loads(self.rfile.read(length) or b"{}")
            try:
                out = run_interactive(body)
                resp = json.dumps(out).encode("utf-8")
                self.send_response(200)
            except Exception as e:
                traceback.print_exc()
                resp = json.dumps({"error": str(e)}).encode("utf-8")
                self.send_response(500)
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            self.wfile.write(resp)
        else:
            self.send_error(404)


if __name__ == "__main__":
    print(f"Starting EV Fleet Optimization Frontend at http://localhost:{PORT}")
    ThreadingHTTPServer(("127.0.0.1", PORT), Handler).serve_forever()

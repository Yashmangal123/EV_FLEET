"""Loopback-only HTTP application for comparing the fleet optimization models."""
import argparse
import json
import traceback
from functools import lru_cache
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlparse

from comparison import run_comparison, unexpected_failures
from easy_lp import DEFAULT_WEIGHTS, SLOT_MIN, START_HOUR, build_options, checked_weights, load_data, make_scenario
from hard_milp import HARD_KAPPA
from project_io import FIGURES

FIGURE_NAMES = frozenset({"station_load_vs_grid.png", "price_of_realism.png", "decision_breakdown.png",
                          "pareto_curve.png", "runtime_vs_k.png", "network_map.png", "forecast_comparison.png",
                          "algorithm_comparison.png", "grid_sensitivity.png"})
LABELS = {"nearest": "Nearest station", "greedy": "Greedy with price", "easy_lp": "EASY LP (fractional)",
          "rounded": "Rounded LP", "hard_relaxation": "HARD LP relaxation", "hard_milp": "HARD MILP",
          "heuristic": "Simulated annealing"}


@lru_cache(maxsize=1)
def get_data():
    return load_data()


def integer_parameter(params, key, default, lower, upper):
    value = params.get(key, default)
    if type(value) is not int or not lower <= value <= upper:
        raise ValueError(f"{key} must be an integer from {lower} to {upper}")
    return value


def numeric_parameter(params, key, default, upper):
    value = params.get(key, default)
    if type(value) not in (int, float) or not 0 <= value <= upper:
        raise ValueError(f"{key} must be a finite number from 0 to {upper}")
    return float(value)


def run_interactive(params, time_limit=10):
    if not isinstance(params, dict):
        raise ValueError("The request must be a JSON object")
    k = integer_parameter(params, "K", 100, 1, 200)
    seed = integer_parameter(params, "seed", 0, 0, 2**32 - 1)
    grid = numeric_parameter(params, "grid_mult", 1.0, 5)
    weights = checked_weights({name: numeric_parameter(params, name, default, 1000)
                               if name != "w_fail" else default for name, default in DEFAULT_WEIGHTS.items()})
    sc = make_scenario(*get_data(), K=k, seed=seed, grid_mult=grid)
    comparison = run_comparison(sc, weights, time_limit=time_limit)
    failures = unexpected_failures(comparison)
    if failures:
        raise RuntimeError(f"Unexpected verification failures: {failures}")
    methods = comparison["methods"]
    lp, hard = methods["easy_lp"], methods["hard_milp"]
    easy_options = build_options(sc, weights)
    hard_options = build_options(sc, weights, kappa=HARD_KAPPA, use_taper=True)

    def choices(record, options):
        return {a["vehicle"]: options[a["option"]] for a in record["verification"].get("allocations", [])}

    easy = choices(methods["rounded"], easy_options)
    hard_choices = choices(hard, hard_options)

    def describe(option):
        if option is None:
            return "Unavailable"
        if option["kind"] == "station":
            s = sc["loc_names"][sc["stations"][option["station"]]]
            hour, minute = divmod(int(START_HOUR * 60 + SLOT_MIN * option["start"]), 60)
            return f"Charge at {s} · {hour:02d}:{minute:02d} · {option['power']:.0f} kW avg"
        return "Unserved" if option["kind"] == "fail" else "Direct"

    results = []
    for name, label in LABELS.items():
        record = methods[name]
        evaluation = record["eval"] or {}
        results.append(dict(name=label, obj=record["objective"], time=record["runtime_sec"], status=record["status"],
                            bound=record["dual_bound"], mip_gap=record["mip_gap"], served=evaluation.get("served"),
                            unserved=evaluation.get("unserved"), overloads=evaluation.get("grid_overloads"),
                            plug_overloads=evaluation.get("plug_overloads"), valid=record["verification"]["passed"]))
    return dict(params=comparison["params"], methods=results,
                summary=dict(easy_obj=lp["objective"], hard_obj=hard["objective"],
                             price_of_realism=comparison["price_of_realism"],
                             heur_gap_pct=comparison["heuristic_vs_incumbent_pct"],
                             hard_counts=hard["eval"]["counts"] if hard["eval"] else None,
                             nominal_background_overloads=comparison["nominal_background_overloads"],
                             robust_background_overloads=comparison["robust_background_overloads"]),
                checks={f"HARD {key.replace('_', ' ')}": passed
                        for key, passed in hard["verification"]["checks"].items()},
                vehicles=[dict(id=v["id"], route=f"{sc['loc_names'][v['origin']]} → {sc['loc_names'][v['dest']]}",
                               easy_choice=describe(easy.get(v["id"])), hard_choice=describe(hard_choices.get(v["id"])))
                          for v in sc["vehicles"][:25]])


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
      <div class="field">Fleet Size (K)<input id="K" type="number" value="100" min="1" max="200"></div>
      <div class="field">Seed<input id="seed" type="number" value="0" min="0" max="4294967295"></div>
      <div class="field">w_time<input id="w_time" type="number" step="0.1" value="1.0"></div>
      <div class="field">w_wait<input id="w_wait" type="number" step="0.1" value="2.0"></div>
      <div class="field">w_energy<input id="w_energy" type="number" step="0.1" value="1.0"></div>
      <div class="field">w_peak<input id="w_peak" type="number" step="0.05" value="0.2"></div>
      <label class="field">Grid multiplier<input id="grid_mult" type="number" min="0" max="5" step="0.05" value="1"></label>
      <button id="runBtn" onclick="runOpt()">Run Optimization</button>
    </div>
  </div>

  <div class="kpis">
    <div class="kpi"><div class="label">Easy LP Objective</div><div class="val" id="k_easy">-</div></div>
    <div class="kpi"><div class="label">Hard MILP Objective</div><div class="val" id="k_hard">-</div></div>
    <div class="kpi"><div class="label">Price of Realism</div><div class="val" id="k_por">-</div></div>
    <div class="kpi"><div class="label">Annealing vs MILP incumbent</div><div class="val" id="k_gap">-</div></div>
    <div class="kpi"><div class="label">Hard Decisions (D / C / F)</div><div class="val" id="k_dcf">-</div></div>
  </div>

  <div class="card">
    <h2>Verification Checks</h2>
    <div class="checks" id="checks"></div>
  </div>

  <div class="card">
    <h2>Method Comparison</h2>
    <table>
      <thead><tr><th>Method</th><th>Objective</th><th>Runtime</th><th>Status</th><th>Served</th><th>Unserved</th><th>Grid</th><th>Plugs</th><th>Verified</th></tr></thead>
      <tbody id="methodsBody"></tbody>
    </table>
  </div>

  <div class="card">
    <h2>Vehicle Schedule Sample (First 25 Vehicles)</h2>
    <table>
      <thead><tr><th>ID</th><th>Route</th><th>Largest-share LP choice</th><th>Hard MILP Choice</th></tr></thead>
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
  "pareto_curve.png", "runtime_vs_k.png", "network_map.png", "forecast_comparison.png",
  "algorithm_comparison.png", "grid_sensitivity.png"
];
document.getElementById("figs").innerHTML = FIG_FILES.map(f => `<img src="/figures/${f}" alt="${f}">`).join("");

function fmt(value, digits = 2) {
  return value === null ? "—" : value.toFixed(digits);
}

function renderRows(id, rows) {
  const table = document.getElementById(id);
  table.replaceChildren();
  for (const row of rows) {
    const tr = table.insertRow();
    for (const value of row) tr.insertCell().textContent = value;
  }
}

function render(data) {
  const s = data.summary;
  const price = s.price_of_realism;
  document.getElementById("k_easy").textContent = fmt(s.easy_obj, 1);
  document.getElementById("k_hard").textContent = fmt(s.hard_obj, 1);
  document.getElementById("k_por").textContent = price.exact ? fmt(price.incumbent_pct) + "%"
    : price.lower_pct !== null && price.upper_pct !== null
      ? fmt(price.lower_pct) + "% to " + fmt(price.upper_pct) + "%" : "Unavailable";
  document.getElementById("k_gap").textContent = s.heur_gap_pct === null ? "—" : fmt(s.heur_gap_pct) + "%";
  const c = s.hard_counts;
  document.getElementById("k_dcf").textContent = c ? c.direct + " / " + c.station + " / " + c.fail : "—";
  const checks = document.getElementById("checks");
  checks.replaceChildren();
  for (const [label, pass] of Object.entries(data.checks)) {
    const badge = document.createElement("span");
    badge.className = "badge " + (pass ? "pass" : "fail");
    badge.textContent = (pass ? "PASS · " : "FAIL · ") + label;
    checks.append(badge);
  }
  if (!checks.children.length) {
    checks.textContent = "No HARD incumbent. Robust background overloads: " + s.robust_background_overloads;
  }
  renderRows("methodsBody", data.methods.map(m => [
    m.name, fmt(m.obj), fmt(m.time, 3) + " s", m.status
      + (m.bound === null ? "" : " · bound " + fmt(m.bound))
      + (m.mip_gap === null ? "" : " · gap " + fmt(100 * m.mip_gap) + "%"),
    fmt(m.served, 1), fmt(m.unserved, 1), fmt(m.overloads, 0), fmt(m.plug_overloads, 0),
    m.valid === null ? "—" : m.valid ? "PASS" : "FAIL"
  ]));
  renderRows("vehBody", data.vehicles.map(v => [v.id, v.route, v.easy_choice, v.hard_choice]));
}

async function runOpt() {
  const btn = document.getElementById("runBtn");
  const st = document.getElementById("status");
  btn.disabled = true; st.textContent = "Solving Easy LP + Hard MILP + Heuristic...";
  try {
    const payload = {
      K: +document.getElementById("K").value,
      seed: +document.getElementById("seed").value,
      grid_mult: +document.getElementById("grid_mult").value,
      w_time: +document.getElementById("w_time").value,
      w_wait: +document.getElementById("w_wait").value,
      w_energy: +document.getElementById("w_energy").value,
      w_peak: +document.getElementById("w_peak").value,
    };
    const res = await fetch("/api/run", { method: "POST", headers: {"Content-Type": "application/json"}, body: JSON.stringify(payload) });
    const data = await res.json();
    if (!res.ok) throw new Error(data.error || "Request failed");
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
    def send_content(self, status, content_type, body):
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def send_json(self, status, data):
        self.send_content(status, "application/json", json.dumps(data, allow_nan=False).encode())

    def do_GET(self):
        path = urlparse(self.path).path
        if path in ("/", "/index.html"):
            self.send_content(200, "text/html; charset=utf-8", HTML_PAGE.encode())
        elif path.startswith("/figures/"):
            name = path.removeprefix("/figures/")
            if name in FIGURE_NAMES and (FIGURES / name).is_file():
                self.send_content(200, "image/png", (FIGURES / name).read_bytes())
            else:
                self.send_error(404)
        else:
            self.send_error(404)

    def do_POST(self):
        if urlparse(self.path).path != "/api/run":
            self.send_error(404)
            return
        try:
            length = int(self.headers.get("Content-Length", 0))
            if not 1 <= length <= 8192:
                raise ValueError("A JSON body from 1 to 8192 bytes is required")
            body = json.loads(self.rfile.read(length))
            result = run_interactive(body, self.server.milp_time_limit)
        except (ValueError, TypeError) as exc:
            self.send_json(400, {"error": str(exc)})
            return
        except Exception:
            traceback.print_exc()
            self.send_json(500, {"error": "Optimization failed. See the server log."})
            return
        self.send_json(200, result)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=8000)
    parser.add_argument("--time-limit", type=float, default=10)
    args = parser.parse_args()
    with ThreadingHTTPServer(("127.0.0.1", args.port), Handler) as server:
        server.milp_time_limit = args.time_limit
        print(f"EV Fleet server listening at http://127.0.0.1:{server.server_port}", flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            print("Server stopped")


if __name__ == "__main__":
    main()

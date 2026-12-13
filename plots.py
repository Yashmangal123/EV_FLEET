"""Generate all 6 publication-quality figures into figures/."""
import json
import os
import matplotlib.pyplot as plt
import numpy as np
from easy_lp import DEFAULT_WEIGHTS, build_options, evaluate_plan, load_data, make_scenario, nearest_station_baseline


def main():
    os.makedirs("figures", exist_ok=True)
    with open("results/easy_results.json") as f:
        easy_data = json.load(f)
    with open("results/hard_results.json") as f:
        hard_data = json.load(f)
    with open("results/experiments_results.json") as f:
        exp_data = json.load(f)

    ev, loc, xy, stations, load_hr, std_hr, queue_hr = load_data()
    sc = make_scenario(ev, loc, xy, stations, load_hr, std_hr, queue_hr, K=100, seed=0)

    opts_easy = build_options(sc, DEFAULT_WEIGHTS, kappa=0.0, use_taper=False)
    nearest_ev = evaluate_plan(sc, opts_easy, nearest_station_baseline(sc, opts_easy), DEFAULT_WEIGHTS)
    hard_charge = np.array(hard_data["full"]["eval"]["charge_load"])
    near_charge = np.array(nearest_ev["charge_load"])

    fig, axes = plt.subplots(2, 2, figsize=(12, 8), sharex=True)
    clock = sc["clock"]
    for s, ax in enumerate(axes.flat):
        st_name = sc["loc_names"][sc["stations"][s]]
        ax.plot(clock, sc["Lhat"][s] + near_charge[s], "--", color="#d62728", label="Nearest (Uncoordinated)")
        ax.plot(clock, sc["Lhat"][s] + hard_charge[s], "-", color="#2ca02c", lw=2, label="Hard MILP (Optimal)")
        ax.axhline(sc["G"][s], color="black", lw=1.5, linestyle=":", label=f"Grid Limit ({sc['G'][s]:.1f} kW)")
        ax.fill_between(clock, 0, sc["Lhat"][s], color="gray", alpha=0.2, label="Background Load")
        ax.set_title(f"Station {st_name} ({sc['plugs'][s]} plugs)")
        ax.set_ylabel("Load (kW)")
        ax.grid(alpha=0.3)
        if s == 0:
            ax.legend(fontsize=8)
    axes[1, 0].set_xlabel("Hour of Day")
    axes[1, 1].set_xlabel("Hour of Day")
    plt.suptitle("Station Load vs Grid Limit Across the Day", fontsize=13, fontweight="bold")
    plt.tight_layout()
    plt.savefig("figures/station_load_vs_grid.png", dpi=200)
    plt.close()

    e_cnt = easy_data["lp_counts_fractional"]
    h_cnt = hard_data["full"]["eval"]["counts"]
    cats = ["Direct", "Charge at Station", "Fail (Unserved)"]
    e_vals = [e_cnt["direct"], e_cnt["station"], e_cnt["fail"]]
    h_vals = [h_cnt["direct"], h_cnt["station"], h_cnt["fail"]]
    x_pos = np.arange(len(cats))
    fig, ax = plt.subplots(figsize=(7, 4.5))
    ax.bar(x_pos - 0.18, e_vals, width=0.35, label="Easy LP", color="#1f77b4")
    ax.bar(x_pos + 0.18, h_vals, width=0.35, label="Hard MILP", color="#ff7f0e")
    ax.set_xticks(x_pos)
    ax.set_xticklabels(cats)
    ax.set_ylabel("Number of Vehicles")
    ax.set_title("Fleet Decision Breakdown: Easy LP vs Hard MILP")
    ax.legend()
    ax.grid(axis="y", alpha=0.3)
    plt.tight_layout()
    plt.savefig("figures/decision_breakdown.png", dpi=200)
    plt.close()

    par = exp_data["pareto"]
    waits = [p["wait_time_min"] for p in par]
    bills = [p["energy_bill"] for p in par]
    fig, ax = plt.subplots(figsize=(7, 4.5))
    ax.plot(waits, bills, marker="o", color="#9467bd", lw=2)
    for p in par:
        ax.annotate(f"w_wait={p['w_wait']}", (p["wait_time_min"], p["energy_bill"]),
                    textcoords="offset points", xytext=(6, 4), fontsize=8)
    ax.set_xlabel("Total Waiting Time (minutes)")
    ax.set_ylabel("Total Electricity Bill")
    ax.set_title("Pareto Trade-Off Curve: Waiting Time vs Electricity Cost")
    ax.grid(alpha=0.3)
    plt.tight_layout()
    plt.savefig("figures/pareto_curve.png", dpi=200)
    plt.close()

    sc_rows = exp_data["scaling"]
    ks = [r["K"] for r in sc_rows]
    fig, ax = plt.subplots(figsize=(7, 4.5))
    ax.plot(ks, [r["lp_time"] for r in sc_rows], marker="o", label="Easy LP (HiGHS)")
    ax.plot(ks, [r["milp_time"] for r in sc_rows], marker="s", label="Hard MILP (CBC)")
    ax.plot(ks, [r["heur_time"] for r in sc_rows], marker="^", label="Heuristic (SA)")
    ax.set_xlabel("Fleet Size (K vehicles)")
    ax.set_ylabel("Runtime (seconds)")
    ax.set_title("Solver Runtime Scaling with Fleet Size K")
    ax.legend()
    ax.grid(alpha=0.3)
    plt.tight_layout()
    plt.savefig("figures/runtime_vs_k.png", dpi=200)
    plt.close()

    fig, ax = plt.subplots(figsize=(7, 6))
    non_st = [i for i in range(len(xy)) if i not in stations]
    ax.scatter(xy[non_st, 0], xy[non_st, 1], c="#1f77b4", s=60, label="Cities / Ports / Warehouses")
    ax.scatter(xy[stations, 0], xy[stations, 1], c="#d62728", marker="^", s=180, label="Power Plant Stations")
    for i, name in enumerate(sc["loc_names"]):
        ax.annotate(name, (xy[i, 0], xy[i, 1]), textcoords="offset points", xytext=(4, 4), fontsize=8)
    for v in sc["vehicles"][:15]:
        o_xy, d_xy = xy[v["origin"]], xy[v["dest"]]
        ax.plot([o_xy[0], d_xy[0]], [o_xy[1], d_xy[1]], color="gray", alpha=0.25, lw=0.8)
    ax.set_xlabel("X Coordinate (km)")
    ax.set_ylabel("Y Coordinate (km)")
    ax.set_title("31-Node Network Map & Charging Stations (First 15 Trips Shown)")
    ax.legend()
    ax.grid(alpha=0.3)
    plt.tight_layout()
    plt.savefig("figures/network_map.png", dpi=200)
    plt.close()

    lad = exp_data["ablation_ladder"]
    labels = [r["step"] for r in lad]
    objs = [r["objective"] for r in lad]
    fig, ax = plt.subplots(figsize=(8.5, 4.5))
    bars = ax.bar(labels, objs, color=["#1f77b4"] + ["#ff7f0e"] * (len(labels) - 1))
    for b, r in zip(bars, lad):
        ax.text(b.get_x() + b.get_width() / 2, r["objective"] + 200,
                f"+{r['por_pct']:.1f}%", ha="center", fontsize=8, fontweight="bold")
    ax.set_ylabel("Total Objective Cost")
    ax.set_title("Price of Realism: Step-by-Step Complexity Ladder")
    plt.xticks(rotation=20, ha="right")
    ax.grid(axis="y", alpha=0.3)
    plt.tight_layout()
    plt.savefig("figures/price_of_realism.png", dpi=200)
    plt.close()
    print("Saved all 6 figures to figures/")


if __name__ == "__main__":
    main()

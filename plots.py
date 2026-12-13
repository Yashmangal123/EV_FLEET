"""Generate the optimization figures from measured project results."""
import os

from project_io import FIGURES, ROOT, read_result

os.environ.setdefault("MPLCONFIGDIR", str(ROOT / ".mplconfig"))
import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np

from easy_lp import load_data, make_scenario

LABELS = {"easy_lp": "EASY LP", "nearest": "Nearest", "greedy": "Priced greedy",
          "rounded": "Rounded LP", "hard_relaxation": "HARD relaxation", "hard_milp": "HARD MILP",
          "heuristic": "Annealing"}


def save(fig, name):
    fig.tight_layout()
    fig.savefig(FIGURES / name, dpi=180)
    plt.close(fig)


def main():
    FIGURES.mkdir(exist_ok=True)
    exp = read_result("experiments_results.json")
    main_case = exp["comparison"]
    methods = main_case["methods"]
    params = main_case["params"]
    sc = make_scenario(*load_data(), K=params["K"], seed=params["seed"], grid_mult=params["grid_mult"],
                       tariff_mult=params["tariff_mult"])

    fig, axes = plt.subplots(2, 2, figsize=(11, 7), sharex=True)
    for s, ax in enumerate(axes.flat):
        if s >= sc["S"]:
            ax.set_visible(False)
            continue
        clock, bg = sc["clock"], sc["Lhat"][s]
        ax.fill_between(clock, 0, bg, alpha=0.13, color="gray", step="post", label="Background")
        for name, color in [("nearest", "#d1495b"), ("hard_milp", "#228a67")]:
            if methods[name]["eval"]:
                ax.step(clock, bg + methods[name]["eval"]["charge_load"][s], where="post", color=color,
                        label=LABELS[name])
        ax.axhline(sc["G"][s], color="black", linestyle=":", label="Grid limit")
        ax.step(clock, sc["G"][s] - params["robust_z"] * sc["Sigma"][s], color="#774a9e", where="post",
                linestyle="--", label="HARD nominal load ceiling")
        ax.set(title=f"Station {sc['loc_names'][sc['stations'][s]]} · {sc['plugs'][s]} plugs",
               ylabel="Load (kW)", xlabel="Hour")
        ax.grid(alpha=0.2)
    axes[0, 0].legend(fontsize=8, loc="upper right")
    fig.suptitle("Slot-average station load and grid limits")
    save(fig, "station_load_vs_grid.png")

    names = [name for name in LABELS if methods[name]["eval"]]
    fig, ax = plt.subplots(figsize=(10, 4.6))
    bars = ax.bar([LABELS[name] for name in names], [methods[name]["objective"] for name in names],
                  color=["#21867a" if methods[name]["verification"]["passed"] else "#bc5462" for name in names])
    ax.bar_label(bars, labels=["" if methods[n]["verification"]["passed"] else "grid violation"
                               for n in names], padding=3, fontsize=8)
    ax.set(ylabel="Weighted objective", title="Same fleet, nominal EASY options and robust HARD options")
    ax.tick_params(axis="x", rotation=18)
    ax.margins(y=0.15)
    ax.grid(axis="y", alpha=0.2)
    save(fig, "algorithm_comparison.png")

    fig, ax = plt.subplots(figsize=(7.5, 4.5))
    names = [name for name in ("easy_lp", "hard_milp", "heuristic") if methods[name]["eval"]]
    x = np.arange(3)
    for i, name in enumerate(names):
        counts = methods[name]["eval"]["counts"]
        ax.bar(x + (i - (len(names) - 1) / 2) * 0.23, [counts[k] for k in ("direct", "station", "fail")],
               width=0.23, label=LABELS[name])
    ax.set(xticks=x, xticklabels=["Direct", "Charge", "Unserved"], ylabel="Vehicles or assignment shares",
           title="Fleet decisions")
    ax.legend()
    ax.grid(axis="y", alpha=0.2)
    save(fig, "decision_breakdown.png")

    fig, ax = plt.subplots(figsize=(7.5, 4.6))
    for row in exp["pareto"]:
        if row["eval"] is None:
            continue
        e = row["eval"]
        x, y = e["wait_time_min"], e["energy_bill"]
        ax.scatter(x, y, marker="o" if row["nondominated"] else "x", color="#774a9e")
        ax.annotate(f"{row['w_wait']:g} / {row['w_energy']:g}", (x, y), xytext=(5, 5),
                    textcoords="offset points", fontsize=8)
    ax.set(xlabel="Total waiting (min)", ylabel="Electricity bill (currency units)",
           title="Weight sweep · wait weight / bill weight")
    ax.grid(alpha=0.2)
    ax.margins(0.15)
    save(fig, "pareto_curve.png")

    fig, ax = plt.subplots(figsize=(7.5, 4.6))
    for name in ("easy_lp", "hard_milp", "heuristic"):
        records = [row["methods"][name] for row in exp["scaling"]]
        ks = [row["params"]["K"] for row in exp["scaling"]]
        ax.plot(ks, [r["runtime_sec"] for r in records], "o-", label=LABELS[name])
        if name == "hard_milp":
            for k, record in zip(ks, records):
                if not record["optimal"]:
                    ax.annotate("limit", (k, record["runtime_sec"]), fontsize=8, xytext=(3, 5),
                                textcoords="offset points")
    ax.set(xlabel="Fleet size", ylabel="Runtime (s, log scale)", title="Runtime versus fleet size", yscale="log")
    ax.legend()
    ax.grid(alpha=0.2)
    save(fig, "runtime_vs_k.png")

    fig, (ax, bottom) = plt.subplots(2, 1, figsize=(7.5, 6.3), sharex=True)
    grid = exp["grid_sensitivity"]
    scales = [r["params"]["grid_mult"] for r in grid]
    for name in ("easy_lp", "greedy", "hard_milp", "heuristic"):
        ax.plot(scales, [r["methods"][name]["objective"] if r["methods"][name]["eval"]
                        and r["methods"][name]["eval"]["valid"] else np.nan for r in grid],
                "o-", label=LABELS[name])
    bottom.plot(scales, [r["robust_background_overloads"] for r in grid], "s-", color="#bc5462",
                label="Robust background violations")
    bottom.plot(scales, [r["nominal_background_overloads"] for r in grid], "o-", label="Nominal background violations")
    ax.set(ylabel="Weighted objective", title="Grid sensitivity · feasible objectives")
    bottom.set(xlabel="Grid capacity multiplier", ylabel="Station-slots")
    for a in (ax, bottom):
        a.legend()
        a.grid(alpha=0.2)
    save(fig, "grid_sensitivity.png")

    fig, ax = plt.subplots(figsize=(7, 6))
    xy, stations = sc["xy"], sc["stations"]
    other = sorted(set(range(len(xy))) - set(stations))
    ax.scatter(*xy[other].T, c="#296ca4", s=30, label="Other nodes")
    ax.scatter(*xy[stations].T, c="#d1495b", marker="^", s=110, label="Charging stations")
    for name, coords in zip(sc["loc_names"], xy):
        ax.annotate(name, coords, xytext=(4, 4), textcoords="offset points", fontsize=8)
    for vehicle in sc["vehicles"][:15]:
        ax.plot(*xy[[vehicle["origin"], vehicle["dest"]]].T, color="gray", alpha=0.25)
    ax.set(xlabel="X (assumed km)", ylabel="Y (assumed km)", aspect="equal",
           title="Charging network and first 15 origin–destination pairs")
    ax.legend()
    ax.grid(alpha=0.2)
    save(fig, "network_map.png")

    fig, ax = plt.subplots(figsize=(9, 4.8))
    ladder = exp["ablation_ladder"]
    for i, row in enumerate(ladder):
        if row["por_pct"] is not None:
            upper, lower = row["por_pct"], row["por_lower_pct"]
            ax.scatter(i, upper, color="#774a9e", marker="o" if row["optimal"] else "^", zorder=2)
            if lower is not None and not row["optimal"]:
                ax.vlines(i, lower, upper, color="#774a9e", linewidth=2)
            label = f"{upper:+.1f}%" + ("" if row["optimal"] else " incumbent")
            ax.annotate(label, (i, upper), xytext=(0, 5), ha="center", textcoords="offset points", fontsize=8)
    ax.axhline(0, color="gray", lw=1)
    ax.set(xticks=range(len(ladder)), xticklabels=[r["step"] for r in ladder],
           ylabel="Change vs EASY optimum (%)", title="Price of Realism ablation · bars span solver bound to incumbent")
    ax.tick_params(axis="x", rotation=20)
    ax.margins(y=0.16)
    ax.grid(axis="y", alpha=0.2)
    save(fig, "price_of_realism.png")
    print("Saved eight optimization figures to figures/")


if __name__ == "__main__":
    main()

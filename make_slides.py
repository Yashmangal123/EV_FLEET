"""Regenerate the final presentation from the validated experiment artifacts."""
from project_io import FIGURES, ROOT, read_result
from pptx import Presentation
from pptx.util import Inches, Pt


def number(value, decimals=2):
    return "Unavailable" if value is None else f"{value:,.{decimals}f}"


def add_title_slide(prs, title, subtitle):
    slide = prs.slides.add_slide(prs.slide_layouts[0])
    slide.shapes.title.text = title
    slide.placeholders[1].text = subtitle


def add_bullet_slide(prs, title, bullets, image_path=None):
    slide = prs.slides.add_slide(prs.slide_layouts[1])
    slide.shapes.title.text = title
    tf = slide.placeholders[1].text_frame
    tf.clear()
    for idx, b in enumerate(bullets):
        p = tf.paragraphs[0] if idx == 0 else tf.add_paragraph()
        p.text = b
        p.font.size = Pt(18)
    if image_path:
        slide.placeholders[1].width = Inches(4.1)
        slide.shapes.add_picture(str(FIGURES / image_path), Inches(4.65), Inches(1.6), width=Inches(5.1))


def main():
    exp = read_result("experiments_results.json")
    data = read_result("data_audit.json")
    forecast = read_result("forecast_results.json")
    c = exp["comparison"]
    methods = c["methods"]
    lp, hard, sa = (methods[key] for key in ("easy_lp", "hard_milp", "heuristic"))
    k, seed = c["params"]["K"], c["params"]["seed"]
    price = c["price_of_realism"]
    gap = hard["mip_gap"]
    hard_status = "Proven optimum" if hard["optimal"] else hard["status"]
    price_line = (f"Price of Realism {price['incumbent_pct']:.2f}%." if price["exact"] else
                  f"Price of Realism interval {number(price['lower_pct'])}% to {number(price['upper_pct'])}%."
                  if price["lower_pct"] is not None and price["upper_pct"] is not None else
                  "Price of Realism unavailable for this solve.")
    prs = Presentation()
    add_title_slide(prs, "Multi-Objective EV Fleet Charging & Routing Optimization",
                    "Tanush Shah · Yash Mangal · Aayushi Agarwal · Devansh Dhoka\nOptimization course project")
    pages = [
        ("1. Motivation", ["A fleet shares finite charging power and plugs.",
                           "Each vehicle can drive directly, charge at one station, or remain unserved.",
                           "We jointly choose station, start slot and charge rate."], None),
        ("2. Data and network", [
            f"{data['ev_audit']['rows']:,} EV records and {data['ev_audit']['cols']} fields.",
            f"{data['loc_audit']['rows']} map nodes with four charging stations.",
            f"{data['diagnostics']['soc_below_15_pct']:.1f}% of source records start below the 15% SOC floor.",
            "Road distances use 1.25× straight-line distance. Tariffs and grid capacities are modeled."], "network_map.png"),
        ("3. Forecasting", [
            "Train on the earliest 80% and score on the latest 20%. Calendar predictors are known ahead of time.",
            "Load MAE (kW), in order for hourly average, Ridge and gradient boosting: "
            + " / ".join(f"{m['mae']:.3f}" for m in forecast["Charging_Load_kW"].values()),
            "The simulator uses full-history hourly averages as descriptive profiles."], "forecast_comparison.png"),
        ("4. EASY linear program", [
            "One unit of assignment per vehicle, with fractional option weights.",
            "Per-slot nominal grid limits and a peak variable for each station.",
            "Objective combines minutes, electricity bill, peak and a penalty for unserved vehicles.",
            f"K={k}, seed={seed}. Objective {number(lp['objective'])}. Status {lp['status']}."], None),
        ("5. HARD mixed-integer program", [
            "Binary choices, plug capacity, two-rate taper above 65% SOC, and an occupancy penalty.",
            "Add 10% driving energy and a 1.64 SD background load margin.",
            f"SciPy HiGHS MILP status: {hard_status}.",
            f"Verified incumbent {number(hard['objective'])}; solver bound {number(hard['dual_bound'])}.",
            f"Native solver gap: {gap:.2%}." if gap is not None else "Native solver gap unavailable."], None),
        ("6. Baselines and verification", [
            f"Nearest and largest-share rounding generate {methods['nearest']['eval']['grid_overloads']} and "
            f"{methods['rounded']['eval']['grid_overloads']} nominal grid violations.",
            f"HARD MILP verification: {'passed' if hard['verification']['passed'] else 'unavailable or failed'}. "
            f"Annealing verification: {'passed' if sa['verification']['passed'] else 'unavailable or failed'}.",
            "Checks reconstruct SOC, charge energy, capacity and cost from the decisions."], "station_load_vs_grid.png"),
        ("7. Price of Realism", [
            f"K={k}, seed={seed}. {price_line}",
            f"Full HARD status: {hard_status}.",
            "Taper and energy margins change option coefficients. The HARD relaxation bounds the HARD integer problem."],
         "price_of_realism.png"),
        ("8. Weight sweep", ["Six weighted LP solutions on the same fleet.",
                             "Dominance checks include time, waiting, bill, peak and unserved share.",
                             "The chart projects the solutions onto waiting and bill."], "pareto_curve.png"),
        ("9. Fleet-size scaling", ["Measured on 20, 50, 100 and 200 vehicles.",
                                   "A limit annotation marks a MILP without an optimality proof.",
                                   "Annealing returns the best feasible schedule visited."], "runtime_vs_k.png"),
        ("10. Limitations and future work", [
            "Scenario profiles, station parameters and trip lengths are modeled.",
            "The grid limit applies to slot-average load.",
            "Future work includes rolling-horizon scheduling, calibrated station telemetry and stress testing."], None),
    ]
    for title, bullets, image in pages:
        add_bullet_slide(prs, title, bullets, image)
    prs.save(ROOT / "EV_Fleet_Optimization_Final.pptx")
    print("Saved EV_Fleet_Optimization_Final.pptx")


if __name__ == "__main__":
    main()

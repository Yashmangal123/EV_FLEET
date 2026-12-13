"""Build the final 13-slide presentation EV_Fleet_Optimization_Final.pptx from results & figures."""
import json
from pptx import Presentation
from pptx.util import Inches, Pt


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
        p.font.size = Pt(16)
    if image_path:
        slide.placeholders[1].width = Inches(4.6)
        slide.shapes.add_picture(image_path, Inches(5.0), Inches(1.5), width=Inches(4.7))


def main():
    with open("results/easy_results.json") as f:
        easy = json.load(f)
    with open("results/hard_results.json") as f:
        hard = json.load(f)
    with open("results/experiments_results.json") as f:
        exp = json.load(f)

    prs = Presentation()
    add_title_slide(
        prs,
        "Multi-Objective EV Fleet Charging & Routing Optimization",
        "Complete Optimization Pipeline: Easy LP vs Hard MILP & Price of Realism",
    )
    add_bullet_slide(prs, "1. Real-World Motivation & Impact", [
        "EV fleets face competing pressures: range limits, station queues, and grid ceilings.",
        "Uncoordinated nearest-station routing overloads the grid.",
        f"Nearest-station baseline: {easy['nearest_eval']['grid_overloads']} grid overloads vs 0 for Optimal.",
        "Impact: prevents transformer outages, cuts electricity bills, reduces driver idle time.",
    ])
    add_bullet_slide(prs, "2. Dataset Audit & Geography", [
        "ev_charging_dataset.csv: 64,945 hourly rows, 28 columns (vehicle, traffic, grid).",
        "location_dataset.csv: 31 nodes on 100x100 map; 4 Power Plants host stations.",
        "Key finding: 22.6% of rows start below 15% SOC; load-traffic correlation ~0.0.",
        "Used CSV as empirical distribution & hourly profiles; road factor 1.25x assumed.",
    ], "figures/network_map.png")
    add_bullet_slide(prs, "3. Forecasting Load & Queue Time", [
        "Tested Hour-of-Day Average, Ridge Regression, and Gradient Boosting.",
        "All three achieved nearly identical MAE (~8 kW) due to synthetic flat signal.",
        "Honest takeaway: Hour-of-day average is used; spread (~10 kW) motivates robust margins.",
    ], "figures/forecast_comparison.png")
    add_bullet_slide(prs, "4. Easy Problem: Options-Based Linear Program", [
        "Pre-compute valid options per vehicle (direct, station+slot+power, fail).",
        "Decision variables: x_o in [0, 1] (fractional allowed), peak_s >= 0.",
        "Objective: minimize w_time*Time + w_wait*Wait + w_energy*Bill + w_peak*Peak.",
        f"Solved with SciPy HiGHS in {easy['lp']['runtime_sec']:.3f}s; Obj = {easy['lp']['objective']:.1f}.",
    ])
    add_bullet_slide(prs, "5. Hard Problem: MILP with Real-World Complexity", [
        "Adds 6 realistic layers: Binary x_o in {0,1}, Integer plug limit C2,",
        "Piecewise-linear charging taper above 65% SOC, Utilization-dependent queue delay,",
        "10% energy margin (kappa=0.10), and 95% robust grid margin (z=1.64*sigma).",
        f"Solved with PuLP CBC: Obj = {hard['full']['solver_objective']:.1f} in {hard['full']['runtime_sec']:.2f}s.",
    ])
    add_bullet_slide(prs, "6. Verification & Baselines", [
        "Independent verify.py checks: Solver Optimal, C1=1, SOC>=15%, Grid & Plugs=0 overloads.",
        f"Easy LP: {easy['lp']['objective']:.1f} | Greedy: {easy['greedy_eval']['objective']:.1f} | Rounded LP: {easy['rounded_eval']['grid_overloads']} overloads.",
        "Proves simple LP rounding is invalid; true MILP or valid heuristic is required.",
    ], "figures/station_load_vs_grid.png")
    add_bullet_slide(prs, "7. Easy vs Hard & Price of Realism", [
        f"Easy LP = {easy['lp']['objective']:.1f} vs Hard MILP = {hard['full']['solver_objective']:.1f}.",
        f"Price of Realism = +{exp['ablation_ladder'][-1]['por_pct']:.1f}%.",
        "Ablation ladder shows which realism feature drives the cost increase.",
    ], "figures/price_of_realism.png")
    add_bullet_slide(prs, "8. Decision Shift & Pareto Trade-Offs", [
        "10% energy margin pushes borderline direct trips to charge at stations.",
        "Pareto sweep (w_wait vs w_energy) quantifies waiting vs electricity bill trade-off.",
    ], "figures/pareto_curve.png")
    add_bullet_slide(prs, "9. Scalability: MILP vs Heuristic", [
        "LP stays <0.3s up to K=150; MILP grows with K; Simulated Annealing stays fast.",
        "Provides exact small instance (K=20) and scalable heuristic for large fleets.",
    ], "figures/runtime_vs_k.png")
    add_bullet_slide(prs, "10. Limitations & Future Work", [
        "Limitations: synthetic flat data, assumed tariff/grid share, single-pass horizon.",
        "Future work: rolling-horizon re-optimization, Monte Carlo stress testing, real tariffs.",
    ])
    prs.save("EV_Fleet_Optimization_Final.pptx")
    print("Saved EV_Fleet_Optimization_Final.pptx")


if __name__ == "__main__":
    main()

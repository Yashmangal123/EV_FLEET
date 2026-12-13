"""Compact classroom demonstration of the shared EASY formulation."""
import argparse

from easy_lp import build_options, evaluate_plan, load_data, make_scenario, solve_easy_lp


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--K", type=int, default=100)
    parser.add_argument("--seed", type=int, default=0)
    args = parser.parse_args()
    sc = make_scenario(*load_data(), K=args.K, seed=args.seed)
    options = build_options(sc)
    lp = solve_easy_lp(sc, options)
    print(f"{sc['K']} vehicles, {sc['S']} stations, {len(options)} options")
    print(f"Status {lp['status']}")
    if not lp["success"]:
        return 1
    print(f"Optimal continuous objective {lp['objective']:.2f}")
    rounded = lp["rounded_indices"]
    e = evaluate_plan(sc, options, rounded)
    print(f"Largest-share choices {e['counts']}; nominal grid overloads {e['grid_overloads']}")
    for v, index in zip(sc["vehicles"][:5], rounded):
        o = options[index]
        choice = o["kind"]
        if choice == "station":
            station = sc["loc_names"][sc["stations"][o["station"]]]
            hour, minute = divmod(8 * 60 + 15 * o["start"], 60)
            choice = f"charge at {station} at {hour:02d}:{minute:02d}"
        print(f"Vehicle {v['id']}: {sc['loc_names'][v['origin']]} to {sc['loc_names'][v['dest']]} | {choice}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

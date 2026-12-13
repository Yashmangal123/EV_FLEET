"""Scenario generation, nominal option enumeration, EASY LP and baselines."""
import argparse
import math
import time

import numpy as np
import pandas as pd
from scipy.optimize import linprog

from model_matrix import by_vehicle, grid_headroom, instance
from project_io import EV_FILE, LOCATION_FILE, RESULTS, read_ev, write_json

H = 64
START_HOUR = 8
SLOT_H = 0.25
SLOT_MIN = SLOT_H * 60
SOC_MIN = 0.15
SOC_TARGET = 0.80
SOC_KNEE = 0.65
TAPER_RATE = 0.60
ROAD_FACTOR = 1.25
MAX_WAIT_SLOTS = 8
LEVELS = (1.0, 0.5, 0.33)
GRID_SHARE = 0.4
DEFAULT_WEIGHTS = dict(w_time=1.0, w_wait=2.0, w_energy=1.0, w_peak=0.2, w_fail=5000.0)
TOL = 1e-6


def checked_weights(weights):
    weights = DEFAULT_WEIGHTS if weights is None else weights
    if any(not math.isfinite(weights[name]) or weights[name] < 0 for name in DEFAULT_WEIGHTS):
        raise ValueError("Objective weights must be finite and nonnegative")
    return weights


def add_weight_args(parser):
    for name in ("time", "wait", "energy", "peak"):
        parser.add_argument(f"--w-{name}", type=float, default=DEFAULT_WEIGHTS[f"w_{name}"])


def weights_from_args(args):
    return checked_weights({name: getattr(args, name, default) for name, default in DEFAULT_WEIGHTS.items()})


def load_data(ev_path=EV_FILE, loc_path=LOCATION_FILE):
    ev = read_ev(ev_path)
    loc = pd.read_csv(loc_path)
    xy = loc["Coordinates"].str.strip("()").str.split(",", expand=True).astype(float).to_numpy()
    stations = loc.index[loc["Type"] == "Power Plant"].tolist()
    hour = pd.to_datetime(ev["Date_Time"]).dt.hour
    grouped = ev.groupby(hour)
    load = grouped["Charging_Load_kW"].mean().reindex(range(24))
    spread = grouped["Charging_Load_kW"].std().reindex(range(24))
    queue = grouped["Queue_Time_mins"].mean().reindex(range(24))
    if not stations or len(loc) < 2 or xy.shape != (len(loc), 2) or not np.isfinite(xy).all():
        raise ValueError("The map requires finite coordinate pairs and at least one charging station")
    if any(not np.isfinite(profile).all() or (profile < 0).any() for profile in (load, spread, queue)):
        raise ValueError("Finite nonnegative load, spread and queue statistics are required for each hour")
    return ev, loc, xy, stations, load.to_numpy(), spread.to_numpy(), queue.to_numpy()


def road_dist(a, b):
    return math.hypot(a[0] - b[0], a[1] - b[1]) * ROAD_FACTOR


def make_scenario(ev, loc, xy, stations, load_by_hour, std_by_hour, queue_by_hour,
                  K=100, seed=0, grid_mult=1.0, tariff_mult=1.0):
    if K < 1 or seed < 0:
        raise ValueError("Fleet size must be positive and seed nonnegative")
    if not all(math.isfinite(x) and x >= 0 for x in (grid_mult, tariff_mult)):
        raise ValueError("Grid and tariff multipliers must be finite and nonnegative")
    rng = np.random.default_rng(seed)
    traffic = float(ev["Traffic_Data"].mean())
    speed = 55.0 / (1.0 + 0.06 * traffic)
    factor = (1.0 + 0.03 * traffic) * (1.0 + 0.005 * abs(float(ev["Temperature_C"].mean()) - 22.0))
    clock = START_HOUR + np.arange(H) * SLOT_H
    hour = clock.astype(int)
    price = np.where((clock >= 17) & (clock < 21), 14.0, np.where((clock >= 11) & (clock < 17), 9.0, 6.0))
    busy = rng.uniform(0.8, 1.2, len(stations))[:, None]
    background = busy * load_by_hour[hour]
    plugs = np.maximum(rng.choice(ev["Station_Capacity_EV"].to_numpy(), len(stations)), 2).astype(int)
    scenario = {
        "K": K, "H": H, "S": len(stations), "seed": seed, "grid_mult": grid_mult,
        "tariff_mult": tariff_mult, "xy": xy, "stations": stations, "st_xy": xy[stations],
        "loc_names": loc["Location"].tolist(), "speed": speed, "factor": factor,
        "clock": clock, "price": price * tariff_mult, "Lhat": background,
        "Sigma": busy * std_by_hour[hour], "Qhat": busy * queue_by_hour[hour], "plugs": plugs,
        "P_station": float(ev["Charging_Rate_kW"].max()),
        "G": (background.mean(axis=1) + GRID_SHARE * plugs * float(ev["Charging_Rate_kW"].mean())) * grid_mult,
        "vehicles": [],
    }
    parameters = ev[["Battery_Capacity_kWh", "State_of_Charge_%", "Energy_Consumption_Rate_kWh/km",
                     "Charging_Rate_kW"]].to_numpy(dtype=float)
    discarded = 0
    for k in range(K):
        for _ in range(10_000):
            row = int(rng.integers(len(ev)))
            origin, dest = (int(value) for value in rng.integers(len(loc), size=2))
            if origin != dest:
                dep = int(rng.integers(0, 16) if rng.random() < 0.4 else rng.integers(16, 40))
                battery, soc, cons, power = map(float, parameters[row])
                v = dict(id=k, B=battery, soc0=soc / 100, cons=cons, Pk=power, origin=origin,
                         dest=dest, dep=dep, source_row=row)
                if (all(math.isfinite(value) for value in parameters[row])
                        and battery > 0 and 0 <= soc <= 100 and cons >= 0 and power > 0
                        and next(vehicle_options(scenario, v, DEFAULT_WEIGHTS, 0.0, False), None)):
                    scenario["vehicles"].append(v)
                    break
            discarded += 1
        else:
            raise ValueError(f"Unable to sample a nominally serviceable vehicle at index {k}")
    scenario["discarded_draws"] = discarded
    return scenario


def charge_profile(energy, bulk, power, use_taper):
    """Slot averages integrating the bulk, taper and idle parts of each slot."""
    if energy <= 0 or power <= 0:
        raise ValueError("Charging energy and power must be positive")
    if not use_taper:
        slots = math.ceil(energy / (power * SLOT_H))
        return (energy / (slots * SLOT_H),) * slots
    rate = TAPER_RATE * power
    bulk_hours = bulk / power
    duration = bulk_hours + (energy - bulk) / rate

    def delivered(hours):
        return min(energy, power * min(hours, bulk_hours) + rate * max(0.0, hours - bulk_hours))

    return tuple((delivered((i + 1) * SLOT_H) - delivered(i * SLOT_H)) / SLOT_H
                 for i in range(math.ceil(duration / SLOT_H)))


def vehicle_options(sc, vehicle, weights, kappa, use_taper):
    xy, factor = sc["xy"], sc["factor"] * (1 + kappa)
    v = vehicle
    origin, dest = xy[v["origin"]], xy[v["dest"]]
    per_km = v["cons"] * factor / v["B"]
    distance = road_dist(origin, dest)
    end_soc = v["soc0"] - distance * per_km
    if end_soc >= SOC_MIN:
        trip = distance / sc["speed"] * 60
        yield dict(vehicle=v["id"], kind="direct", station=-1, start=0, slots=0, profile=(),
                   time=trip, wait=0.0, bill=0.0, cost=weights["w_time"] * trip, min_soc=end_soc)
    for s, station in enumerate(sc["st_xy"]):
        first, last = road_dist(origin, station), road_dist(station, dest)
        arrival_soc = v["soc0"] - first * per_km
        end_soc = SOC_TARGET - last * per_km
        if not SOC_MIN <= arrival_soc < SOC_TARGET or end_soc < SOC_MIN:
            continue
        arrival_min = v["dep"] * SLOT_MIN + first / sc["speed"] * 60
        arrival_slot = int(arrival_min // SLOT_MIN)
        if arrival_slot >= sc["H"]:
            continue
        ready = math.ceil((arrival_min + sc["Qhat"][s, arrival_slot]) / SLOT_MIN)
        energy = v["B"] * (SOC_TARGET - arrival_soc)
        bulk = v["B"] * max(0.0, SOC_KNEE - arrival_soc)
        for level in LEVELS:
            profile = charge_profile(energy, bulk, level * min(v["Pk"], sc["P_station"]), use_taper)
            slots = len(profile)
            for start in range(ready, min(ready + MAX_WAIT_SLOTS, sc["H"] - slots) + 1):
                trip = (first + last) / sc["speed"] * 60 + slots * SLOT_MIN
                wait = start * SLOT_MIN - arrival_min
                bill = float(np.dot(sc["price"][start:start + slots], profile)) * SLOT_H
                cost = weights["w_time"] * trip + weights["w_wait"] * wait + weights["w_energy"] * bill
                yield dict(vehicle=v["id"], kind="station", station=s, start=start, slots=slots,
                           profile=profile, power=energy / (slots * SLOT_H), level=level,
                           time=trip, wait=wait, bill=bill, cost=cost, min_soc=min(arrival_soc, end_soc),
                           distance_to_station=first)


def build_options(sc, weights=None, kappa=0.0, use_taper=False):
    weights = checked_weights(weights)
    if not math.isfinite(kappa) or kappa < 0:
        raise ValueError("Energy margin must be finite and nonnegative")
    options = []
    for v in sc["vehicles"]:
        options.extend(vehicle_options(sc, v, weights, kappa, use_taper))
        options.append(dict(vehicle=v["id"], kind="fail", station=-1, start=0, slots=0, profile=(),
                            time=0.0, wait=0.0, bill=0.0, cost=weights["w_fail"], min_soc=None))
    return options


def solve_easy_lp(sc, options, weights=None, *, use_plugs=False, z=0.0, queue_cong_slope=0.0):
    weights = checked_weights(weights)
    c, aeq, aub, bub = instance(sc, options, weights, plugs=use_plugs, z=z, congestion=queue_cong_slope)
    n, s, h = len(options), sc["S"], sc["H"]
    t0 = time.perf_counter()
    res = linprog(c, A_ub=aub, b_ub=bub, A_eq=aeq, b_eq=np.ones(sc["K"]),
                  bounds=[(0, 1)] * n + [(0, None)] * (len(c) - n), method="highs")
    out = dict(status=res.message, status_code=int(res.status), success=bool(res.success),
               runtime_sec=time.perf_counter() - t0, n_options=n, objective=None, x=None,
               peaks=None, rounded_indices=None, rounding_runtime_sec=None, fractional_vehicles=None, is_integral=None)
    if not res.success:
        return out
    x = res.x[:n]
    rounding_start = time.perf_counter()
    rounded = [max(indices, key=x.__getitem__) for indices in by_vehicle(sc["K"], options)]
    rounding_runtime = time.perf_counter() - rounding_start
    fractional = int(np.sum(x[rounded] < 1 - TOL))
    shadow = -res.ineqlin.marginals[:s * h]
    slack = res.ineqlin.residual[:s * h]
    maximum = int(np.argmax(shadow))
    out.update(objective=float(res.fun), x=x.tolist(), peaks=res.x[n:n + s].tolist(),
               rounded_indices=rounded, rounding_runtime_sec=rounding_runtime,
               fractional_vehicles=fractional, is_integral=fractional == 0,
               max_shadow_price=float(shadow[maximum]), max_shadow_station=maximum // h,
               max_shadow_slot=maximum % h, binding_grid_slots=int(np.sum(slack <= TOL)),
               positive_shadow_slots=int(np.sum(shadow > TOL)), grid_shadow_prices=shadow.reshape(s, h).tolist())
    return out


def evaluate_plan(sc, options, chosen_indices=None, weights=None, z=0.0, *,
                  check_plugs=False, queue_cong_slope=0.0, fractions=None, details=True):
    weights = checked_weights(weights)
    shape = (sc["S"], sc["H"])
    charge = np.zeros(shape)
    plugs = np.zeros(shape)
    assignment = np.zeros(sc["K"])
    trip = wait = bill = 0.0
    counts = dict(direct=0.0, station=0.0, fail=0.0)
    allocation = enumerate(fractions) if fractions is not None else ((idx, 1) for idx in chosen_indices)
    for idx, share in allocation:
        if share == 0:
            continue
        option = options[idx]
        assignment[option["vehicle"]] += share
        counts[option["kind"]] += share
        trip += share * option["time"]
        wait += share * option["wait"]
        bill += share * option["bill"]
        if option["kind"] == "station":
            start = option["start"]
            span = (option["station"], slice(start, start + option["slots"]))
            charge[span] += np.asarray(option["profile"]) * share
            plugs[span] += share
    if fractions is None:
        counts = {kind: int(value) for kind, value in counts.items()}
    peak = float((sc["Lhat"] + charge).max(axis=1).sum())
    headroom = grid_headroom(sc, z)
    grid_overloads = int(np.sum(charge > headroom + TOL))
    background_overloads = int(np.sum(headroom < -TOL))
    plug_overloads = int(np.sum(plugs > sc["plugs"][:, None] + TOL))
    fail = counts["fail"] * weights["w_fail"]
    congestion = float(np.maximum(plugs - 1, 0).sum() * queue_cong_slope)
    objective = (weights["w_time"] * trip + weights["w_wait"] * (wait + congestion)
                 + weights["w_energy"] * bill + weights["w_peak"] * peak + fail)
    valid = bool(np.allclose(assignment, 1, rtol=0, atol=TOL) and grid_overloads == 0
                 and (not check_plugs or plug_overloads == 0))
    result = dict(objective=objective, objective_with_queue_cong=objective, trip_time_min=trip,
                  wait_time_min=wait, queue_cong_minutes=congestion, energy_bill=bill, peak_sum_kw=peak,
                  fail_cost=fail, counts=counts, served=counts["direct"] + counts["station"],
                  unserved=counts["fail"], grid_overloads=grid_overloads, plug_overloads=plug_overloads,
                  background_overloads=background_overloads, plugs_enforced=check_plugs, valid=valid)
    if details:
        result.update(charge_load=charge.tolist(), plug_use=plugs.tolist())
    return result


def nearest_station_baseline(sc, options):
    chosen = []
    for indices in by_vehicle(sc["K"], options):
        def priority(i):
            o = options[i]
            rank = {"direct": 0, "station": 1, "fail": 2}[o["kind"]]
            return rank, o.get("distance_to_station", 0), o["start"], o["time"] + o["wait"]
        chosen.append(min(indices, key=priority))
    return chosen


def greedy_with_price_baseline(sc, options, weights=None, lam=0.5):
    weights = checked_weights(weights)
    used = np.zeros((sc["S"], sc["H"]))
    headroom = grid_headroom(sc)
    grouped = by_vehicle(sc["K"], options)
    chosen = [None] * sc["K"]
    for v in sorted(sc["vehicles"], key=lambda v: v["dep"]):
        k = v["id"]
        best_score = math.inf
        for i in grouped[k]:
            o = options[i]
            score = o["cost"]
            if o["kind"] == "station":
                span = (o["station"], slice(o["start"], o["start"] + o["slots"]))
                proposed = used[span] + o["profile"]
                if np.any(proposed > headroom[span] + TOL):
                    continue
                util = float(np.mean(proposed / np.maximum(headroom[span], TOL)))
                score += weights["w_energy"] * o["bill"] * lam * util
            if score < best_score:
                chosen[k], best_score = i, score
        o = options[chosen[k]]
        if o["kind"] == "station":
            used[o["station"], o["start"]:o["start"] + o["slots"]] += o["profile"]
    return chosen


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--K", type=int, default=100)
    parser.add_argument("--seed", type=int, default=0)
    add_weight_args(parser)
    args = parser.parse_args()
    weights = weights_from_args(args)
    sc = make_scenario(*load_data(), K=args.K, seed=args.seed)
    options = build_options(sc, weights)
    lp = solve_easy_lp(sc, options, weights)
    names = {"rounded": lp["rounded_indices"], "nearest": nearest_station_baseline(sc, options),
             "greedy": greedy_with_price_baseline(sc, options, weights)}
    fractional = evaluate_plan(sc, options, weights=weights, fractions=lp["x"]) if lp["success"] else None
    out = dict(K=args.K, seed=args.seed, weights=weights, lp=lp, lp_eval=fractional,
               lp_counts_fractional=fractional["counts"] if fractional else None)
    print(f"EASY LP K={args.K} seed={args.seed} | {lp['status']} | objective={lp['objective']} "
          f"| {lp['runtime_sec']:.3f}s | fractional vehicles={lp['fractional_vehicles']}")
    for label, indices in names.items():
        e = evaluate_plan(sc, options, indices, weights) if indices is not None else None
        out[f"{label}_eval"] = e
        if e:
            print(f"  {label:8s} objective={e['objective']:.2f} served={e['served']} "
                  f"unserved={e['unserved']} grid={e['grid_overloads']} plugs={e['plug_overloads']} valid={e['valid']}")
    write_json(RESULTS / "easy_results.json", out)
    print("Saved results/easy_results.json")
    return 0 if lp["success"] else 1


if __name__ == "__main__":
    raise SystemExit(main())

"""Sparse option incidence matrices shared by both HiGHS formulations."""
import numpy as np
from scipy.sparse import coo_matrix, csr_matrix, eye, hstack, vstack


def by_vehicle(k, options):
    grouped = [[] for _ in range(k)]
    for i, option in enumerate(options):
        grouped[option["vehicle"]].append(i)
    return grouped


def grid_headroom(sc, z=0.0):
    return sc["G"][:, None] - sc["Lhat"] - z * sc["Sigma"]


def instance(sc, options, weights, *, plugs=False, z=0.0, congestion=0.0):
    k, s, h = sc["K"], sc["S"], sc["H"]
    n, slots = len(options), s * h
    q = slots if congestion > 0 else 0
    rows, columns, powers = [], [], []
    for i, option in enumerate(options):
        if option["kind"] == "station":
            first = option["station"] * h + option["start"]
            rows.extend(range(first, first + option["slots"]))
            columns.extend([i] * option["slots"])
            powers.extend(option["profile"])
    power = coo_matrix((powers, (rows, columns)), shape=(slots, n)).tocsr()
    occupancy = coo_matrix((np.ones(len(rows)), (rows, columns)), shape=(slots, n)).tocsr()
    assignments = coo_matrix(
        (np.ones(n), ([o["vehicle"] for o in options], np.arange(n))), shape=(k, n)
    ).tocsr()
    peak = coo_matrix((-np.ones(slots), (np.arange(slots), np.repeat(np.arange(s), h))),
                      shape=(slots, s)).tocsr()
    no_peak, no_queue = csr_matrix((slots, s)), csr_matrix((slots, q))
    aub = [hstack((power, no_peak, no_queue)), hstack((power, peak, no_queue))]
    bub = [grid_headroom(sc, z).ravel(), -sc["Lhat"].ravel()]
    if plugs:
        aub.append(hstack((occupancy, no_peak, no_queue)))
        bub.append(np.repeat(sc["plugs"], h))
    if q:
        aub.append(hstack((congestion * occupancy, no_peak, -eye(q))))
        bub.append(np.full(q, congestion))
    c = np.array([o["cost"] for o in options] + [weights["w_peak"]] * s + [weights["w_wait"]] * q)
    aeq = hstack((assignments, csr_matrix((k, s + q))), format="csr")
    return c, aeq, vstack(aub, format="csr"), np.concatenate(bub)

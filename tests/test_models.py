import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import numpy as np
import pandas as pd
from scipy.optimize import OptimizeResult

from comparison import run_comparison, unexpected_failures
from easy_lp import DEFAULT_WEIGHTS, build_options, charge_profile, load_data, make_scenario, solve_easy_lp
from experiments import nondominated
from forecasting import temporal_split
from hard_milp import solve_hard_milp
from project_io import read_ev
from verify import verify_solution


class ModelTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = load_data()

    def test_dataset_branches_and_divergence(self):
        self.assertEqual(self.data[0].shape, (64945, 28))
        with tempfile.TemporaryDirectory() as work:
            path = Path(work) / "conflict.csv"
            path.write_text("<<<<<<< HEAD\nx\n1\n=======\nx\n2\n>>>>>>> other\n")
            with self.assertRaisesRegex(ValueError, "branches differ"):
                read_ev(path)
            path.write_text("x\n1\n")
            self.assertEqual(read_ev(path)["x"].tolist(), [1])

    def test_sampling_is_independent_of_grid_and_fleet_size(self):
        small = make_scenario(*self.data, K=3, seed=17, grid_mult=0.7)
        larger = make_scenario(*self.data, K=6, seed=17, grid_mult=1.5)
        self.assertEqual(small["vehicles"], larger["vehicles"][:3])
        options = build_options(larger)
        for v in larger["vehicles"]:
            self.assertTrue(any(o["vehicle"] == v["id"] and o["kind"] != "fail" for o in options))

    def test_signed_background_grid_constraint(self):
        sc = make_scenario(*self.data, K=2, grid_mult=0)
        result = run_comparison(sc, time_limit=1, iters=5)
        self.assertEqual(result["methods"]["easy_lp"]["status"], "Infeasible")
        self.assertEqual(result["methods"]["hard_milp"]["status"], "Infeasible")
        self.assertIsNone(result["methods"]["hard_milp"]["objective"])
        self.assertGreater(result["robust_background_overloads"], 0)
        self.assertEqual(unexpected_failures(result), [])

    def test_taper_integrates_bulk_crossing_and_partial_final_slot(self):
        # 5 kWh at 40 kW, then 6 kWh at 24 kW.
        self.assertTrue(np.allclose(charge_profile(11, 5, 40, True), [32, 12]))
        self.assertTrue(np.allclose(charge_profile(11, 5, 40, False), [22, 22]))

    def test_time_limit_keeps_raw_gap_and_checks_canonical_incumbent(self):
        sc = make_scenario(*self.data, K=2)
        options = build_options(sc)
        binary = np.array([float(o["kind"] == "fail") for o in options])
        true_peaks = sc["Lhat"].max(axis=1)
        vec = np.r_[binary, true_peaks + 5]
        raw = 10000 + DEFAULT_WEIGHTS["w_peak"] * sum(true_peaks + 5)
        response = OptimizeResult(status=1, message="time limit", x=vec, fun=raw,
                                  mip_dual_bound=9000.0, mip_gap=(raw - 9000) / raw)
        with patch("hard_milp.milp", return_value=response):
            result = solve_hard_milp(sc, options, z=0, queue_cong_slope=0)
        self.assertFalse(result["optimal"])
        self.assertEqual(result["solver_objective"], raw)
        self.assertAlmostEqual(result["auxiliary_objective_slack"], 4)
        self.assertEqual(result["eval"]["unserved"], 2)
        self.assertLess(result["incumbent_gap"], result["mip_gap"])

    def test_timeout_without_candidate(self):
        sc = make_scenario(*self.data, K=1)
        with patch("hard_milp.milp", return_value=OptimizeResult(status=1, message="time limit", x=None, fun=None)):
            result = solve_hard_milp(sc, build_options(sc))
        self.assertIsNone(result["chosen_indices"])
        self.assertIsNone(result["incumbent_objective"])
        self.assertEqual(result["status"], "Limit reached")

    def test_shadow_price_via_headroom_perturbation(self):
        sc = dict(K=1, S=1, H=1, Lhat=np.array([[0.0]]), Sigma=np.array([[0.0]]), G=np.array([5.0]))
        options = [
            dict(vehicle=0, kind="station", station=0, start=0, slots=1, profile=(10.0,), cost=0.0),
            dict(vehicle=0, kind="fail", cost=100.0),
        ]
        weights = dict(DEFAULT_WEIGHTS, w_peak=0)
        base = solve_easy_lp(sc, options, weights)
        perturbed = solve_easy_lp(dict(sc, G=np.array([5.01])), options, weights)
        self.assertAlmostEqual(base["objective"], 50)
        self.assertAlmostEqual(base["max_shadow_price"], (base["objective"] - perturbed["objective"]) / 0.01)
        self.assertEqual(base["binding_grid_slots"], 1)

    def test_verifier_rejects_duplicate_fractional_binaries(self):
        sc = make_scenario(*self.data, K=2)
        options = build_options(sc)
        x = np.zeros(len(options))
        x[[i for i, o in enumerate(options) if o["kind"] == "fail"]] = [0.5, 1.0]
        result = verify_solution(sc, options, x, 0, binary=True)
        self.assertFalse(result["checks"]["one_assignment_per_vehicle"])
        self.assertFalse(result["checks"]["binary_integrality"])
        self.assertFalse(result["checks"]["objective_matches"])

    def test_pareto_marks_dominated_but_preserves_ties_and_tradeoffs(self):
        self.assertEqual(nondominated([[1, 4], [2, 3], [3, 4], [1, 4]]), [True, True, False, True])

    def test_temporal_split_keeps_equal_timestamps_together(self):
        dates = pd.to_datetime(["2021-01-08", "2021-01-02", "2021-01-01", "2021-01-08", "2021-01-03"])
        a, b = temporal_split(pd.DataFrame({"Date_Time": dates}))
        self.assertEqual((len(a), len(b)), (3, 2))
        self.assertLess(a["Date_Time"].max(), b["Date_Time"].min())

    def test_zero_peak_price_keeps_feasibility(self):
        sc = make_scenario(*self.data, K=5, seed=17)
        result = run_comparison(sc, dict(DEFAULT_WEIGHTS, w_peak=0), time_limit=2, iters=10)
        self.assertEqual(unexpected_failures(result), [])


if __name__ == "__main__":
    unittest.main()

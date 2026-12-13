"""Run the project pipeline with the active interpreter and fail on an unexpected error."""
import argparse
import shlex
import subprocess
import sys

from project_io import ROOT


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--time-limit", type=float, default=15, help="seconds per MILP solve")
    args = parser.parse_args()
    limit = ["--time-limit", str(args.time_limit)]
    scripts = [
        ["data_exploration.py"], ["forecasting.py"], ["easy_lp.py"], ["hard_milp.py", *limit],
        ["heuristic.py"], ["verify.py", *limit], ["experiments.py", *limit], ["plots.py"], ["make_slides.py"],
    ]
    for script, *flags in scripts:
        command = [sys.executable, "-u", "-B", str(ROOT / script), *flags]
        print(f"\n$ {shlex.join(command)}", flush=True)
        subprocess.run(command, cwd=ROOT, check=True)
    print("\nALL PIPELINE STEPS COMPLETED")


if __name__ == "__main__":
    main()

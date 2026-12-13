"""Master script: runs the entire project pipeline in order."""
import subprocess
import sys

SCRIPTS = [
    ["data_exploration.py"],
    ["forecasting.py"],
    ["easy_lp.py", "--K", "100", "--seed", "0"],
    ["hard_milp.py", "--K", "100", "--seed", "0", "--time-limit", "60"],
    ["heuristic.py", "--K", "100", "--seed", "0"],
    ["verify.py"],
    ["experiments.py"],
    ["plots.py"],
    ["make_slides.py"],
]

for cmd in SCRIPTS:
    print(f"\n>>> Running: python {' '.join(cmd)}")
    subprocess.run([sys.executable] + cmd, check=True)
print("\nALL STEPS COMPLETED SUCCESSFULLY.")

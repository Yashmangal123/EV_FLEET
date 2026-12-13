# Multi-Objective EV Fleet Charging & Routing Optimization

Complete end-to-end optimization pipeline for coordinating EV fleet routing and charging under grid, plug, battery, and uncertainty constraints.

## Setup
```bash
pip install -r requirements.txt
```
Place `ev_charging_dataset.csv` and `location_dataset.csv` in the project root folder.

## Run Everything in One Command
```bash
python run_all.py
```

## Individual Scripts (in order)
```bash
python data_exploration.py
python forecasting.py
python easy_lp.py --K 100 --seed 0
python hard_milp.py --K 100 --seed 0 --time-limit 60
python heuristic.py --K 100 --seed 0
python verify.py
python experiments.py
python plots.py
python make_slides.py
```
Outputs are saved to `results/`, `figures/`, and `EV_Fleet_Optimization_Final.pptx`.

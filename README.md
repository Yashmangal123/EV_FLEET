<<<<<<< HEAD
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
=======
# EV Fleet Charging & Routing: Team Reference Guide

**This is for us, not for submission.** It explains the whole project from scratch, with worked examples taken from our own data and code, so that any of the four of us can explain any part.

How to use it:
- Read **Part A** (the problem and data) and **Part B** (the maths) before anyone writes code.
- **Part C** is how the code is organised and how to run it.
- **Part D** is viva preparation: problems we faced, limitations, and a question bank.

Every number marked **[real]** was produced by our own code on our own data (100 vehicles, 4 stations, seed 0). Numbers marked **[toy]** are tiny hand-sized examples I checked with the solver so you can follow the arithmetic. **Re-run the code and refresh all [real] numbers before using them in slides or the report.**

---

# PART A: Understand the problem and the data

## A1. The project in plain words

Picture a Friday at 11:30. A delivery van, "vehicle 24", sits at the M power plant on our map. It has to reach location B, 80 km away. Its battery is at 27.7%. The trip needs about 25.7 kWh, but above the 15% safety floor it only has 6.9 kWh to spend. It **cannot** make the trip without charging.

Now imagine 33 vehicles in the same situation, spread over a day, and only four charging stations. Each station's power grid can only supply a limited number of kW at once, on top of the electricity it already supplies to other users. If every vehicle charges at once at the nearest station, the grid is overloaded.

So we must decide, for every vehicle: **which station, starting when, and how fast?** The goal is a small total of:
- trip time (driving + charging),
- waiting time (queue and deliberate delays),
- electricity bill,
- peak load at each station,

while **never** letting a battery drop below 15% and **never** overloading a station's grid.

That is an optimisation problem: many linked decisions, a shared limited resource, and several competing goals.

**The 30-second pitch (everyone memorise):**
> We coordinate the charging of an EV fleet. For each vehicle we choose the station and the time to charge so that total trip time, waiting, electricity cost and grid peak are minimal, while batteries stay above 15% and no station's grid is overloaded. We solve an easy version as a linear program and a hard version with yes/no decisions, plug limits and safety margins, and we measure the price of realism: how much the best achievable cost rises when we add realism.

## A2. What the course (rubric) wants, in detail

| Milestone | Weight | What the marker looks for | How we earn it |
|---|---|---|---|
| Proposal and motivation | 10% | Group intro; dataset source, size, key variables; *why we need optimisation* and the impact | A1, A3, A5 |
| Mathematical formulation | 10% | **Two** problems on the **same** data, "easy" and "hard", each with variables, objective and constraints in maths | Part B |
| Solution | 5% | Implemented in Python; objective value and key variable values; **verification** | Part C |
| Analysis | 5% | How the added complexity changed the optimal solution; the **price of realism**; a visual of the key trade-offs | B9, B10, C5 |
| Final report + code | assessed with the above | Submitted on LMS in early December | Whole repo |

Things to remember:
- Group size is 2-4; we are 4.
- Generative AI is allowed at every level. **Our job is to verify and organise what it produces.** That means: run everything, check every number against a saved output, and understand every part well enough to explain it.
- The assessment is the presentations plus the final report and code.

The rubric says the easy problem "can be a linear program". Our **forecasting** idea from the first slides is *not* an optimisation problem with an optimal value, so it cannot be the easy problem. That is why the easy problem is the LP described in Part B, and forecasting became just the supply of input numbers.

## A3. The data

### The two files

**`ev_charging_dataset.csv`** (Kaggle: "EV charging Load Dataset and Optimal Routing")
- 64,945 rows, **28 columns**, one row per hour from 2017-01-01 to 2024-05-30. (The deck says 26 on slide 2 and 28 on slide 4. The file has 28. Fix slide 2.)
- Columns we actually use:

| Column | Meaning | Where it is used |
|---|---|---|
| `Battery_Capacity_kWh` | size of the vehicle's battery | vehicle battery B |
| `State_of_Charge_%` | how full the battery is | starting charge |
| `Energy_Consumption_Rate_kWh/km` | energy used per km | vehicle consumption |
| `Charging_Rate_kW` | how fast the vehicle can charge | vehicle charger limit; also the station's power |
| `Station_Capacity_EV` | number of chargers (plugs) | station plugs |
| `Charging_Load_kW` | load on the station | background load forecast |
| `Queue_Time_mins` | queue time | queue forecast |
| `Traffic_Data`, `Temperature_C` | conditions | speed and energy-use adjustments |
| `Date_Time` | timestamp | to group the above by hour of day |

**What a real row looks like [real]:**

| Date_Time | Battery | SOC | kWh/km | Charge rate | Plugs | Queue | Load | Traffic | Temp |
|---|---|---|---|---|---|---|---|---|---|
| 2017-01-01 00:00 | 66.7 kWh | 50.2% | 0.154 | 49.5 kW | 1 | 5.7 min | 30.8 kW | 3 | 14.0 C |
| 2017-01-01 01:00 | 82.7 kWh | 59.4% | 0.119 | 45.7 kW | 2 | 6.4 min | 47.4 kW | 1 | 38.9 C |
| 2017-01-01 02:00 | 82.1 kWh | 14.5% | 0.100 | 39.2 kW | 2 | 4.2 min | 44.5 kW | 3 | 22.2 C |

Look at the second row: 38.9 C at one in the morning in January, and a different battery size every hour. Consecutive rows are clearly unrelated. This is the first sign the file is synthetic. Row 3 also starts below 15%.

**`location_dataset.csv`**
- 31 named locations, each with a **type** and (x, y) coordinates on a 100 x 100 map. First rows [real]: A = City (0, 0); B = Port (5, 10); C = Warehouse (15, 5); D = Power Plant (20, 30).
- Types: 12 City, 5 Port, 4 Power Plant, 4 Industrial Zone, 3 Warehouse, 3 Mining Site.
- We place the charging stations at the **4 Power Plants** (D, M, V, AB), because that is where electricity is.

### What we found when we examined the data

1. **IDs are constant.** `Vehicle_ID`, `Charging_Station_ID` and `Session_Start_Hour` each have a single value in all 64,945 rows. So the file is *one hourly series for one station*, not many stations.
2. **Nothing predicts load or queue.** The correlation of load with traffic is **-0.001** and with temperature **0.0**; queue time versus load is **0.01** [real]. Average load by hour of day is flat: 39.9 kW at midnight, 40.2 at 06:00, 40.3 at noon, 40.0 at 18:00, 39.8 at 23:00 [real].
3. **We tried machine learning anyway.** Ridge regression and gradient boosting did no better than simply using the hour-of-day average (error about 8 kW for all three).
4. **Inconsistent columns.** The `Weekday` column agrees with the real weekday of the timestamp only 14% of the time, and `Station_Capacity_EV` takes several values for the same station.
5. **22.6% of rows start below 15% charge** [real], which would break our 15% rule at departure. The average starting charge is only 28.5%, average battery 74.7 kWh, average consumption 0.177 kWh/km [real].

### What this means for the project (the story to tell)

- **We dropped the ML forecaster.** The "forecast" is the **hour-of-day average** of load and queue time. Honest wording: "the data has no pattern beyond the average, so the average is all it supports." Reporting a negative finding honestly is a good answer.
- **The leftover uncertainty is useful.** Load is about 40 kW with a spread of about 10 kW. That spread is the reason the hard problem includes **safety margins**. A weakness of the data became part of the argument.
- **The CSV has no road network**, so the map comes from `location_dataset.csv`.
- **We treat the EV file as a source of realistic distributions**, not as a real history. Each vehicle copies a random real row.

### From the data vs assumed by us (say this openly)

| Comes from the CSV files | Assumed by us (the data does not contain it) |
|---|---|
| Vehicle battery, start charge, kWh/km, vehicle charger power | Electricity price: 6 (cheap hours), 9 (11:00-17:00), 14 (17:00-21:00) per kWh |
| Number of plugs; station power (the fastest rate in the data, 94 kW) | Grid limit rule: background load + 0.4 x plugs x average charging rate |
| Hour-of-day average load, queue time, traffic, temperature | Road distance = 1.25 x straight line; 1 map unit = 1 km |
| Map coordinates and location types | Random start, destination and departure times (40% morning, 60% afternoon) |
| | Formulas for how traffic and temperature change speed and energy use |
| | The objective weights; charging to 80%; the 10% and 95% safety levels |

**Proof the code reads the CSV, not hardcoded numbers:** I made copies of the file and changed them. Multiplying `Charging_Load_kW` by 1.5 moved the average forecast load from 41 kW to 62 kW. Setting every battery to 30 kWh raised the number of vehicles that must charge from 33 to 47 [real]. You can repeat this test to convince yourself, or a TA.

## A4. Why does this need optimisation? (motivation answer)

- A simple rule like "go to the nearest station" ignores that stations share a limited grid. In our run the nearest-station rule overloaded the grid in **26 station-time slots**; the optimal plan overloaded it in **none** [real].
- The problem has many linked decisions and conflicting goals. Charging faster is quicker but loads the grid; charging later is cheaper but costs waiting; every vehicle you move affects everyone else. No fixed rule balances all that.
- Impact: lower cost, fewer overloads, less queuing, safer batteries. Overloaded grids mean outages or expensive peak charges.

---

# PART B: The maths, step by step

## B1. Units and time (get these right or everything is wrong)

- **kW** is a *rate* of power. **kWh** is an *amount* of energy. Energy = power x time.
- Example: charging at 40 kW for 15 minutes (0.25 hour) delivers 40 x 0.25 = **10 kWh**.
- **State of charge (SOC)** is the battery level as a fraction. A 53.9 kWh battery at 27.7% holds 53.9 x 0.277 = 14.9 kWh.
- **Time slots:** we cut the day into 15-minute slots. We use 64 slots = 16 hours, from 08:00 to 24:00. Slot 0 is 08:00, slot 14 is 11:30.
- Why slots: it turns "continuous time" into a finite list, which is what an optimiser needs.

## B2. How far can a vehicle go? (the physics we use)

For one leg of a trip:

  energy used (kWh) = distance (km) x consumption (kWh/km) x condition factor x (1 + kappa)

- distance = straight line x 1.25 (roads are longer).
- condition factor = (1 + 0.03 x traffic) x (1 + 0.005 x |temperature - 22|): bad traffic and extreme temperatures use more energy. (Our own simple formula.)
- kappa is the **safety margin**: 0 in the easy problem, 0.10 in the hard problem.
- SOC after the leg = SOC before - energy used / battery size. **This must stay at or above 0.15.**

**Worked example [real], vehicle 24:** M to B, 80.0 km, battery 53.9 kWh, starts at 27.7%, consumption 0.300 kWh/km, leaves at 11:30, condition factor 1.072.
- Direct trip needs 0.300 x 80.0 x 1.072 = **25.7 kWh**.
- Usable energy above the 15% floor = (0.277 - 0.15) x 53.9 = **6.9 kWh**.
- 25.7 > 6.9, so **driving directly is impossible**. It must charge.
- With 6.9 kWh it can travel only about 21 km before hitting 15%. The other three stations are further than that, so **only station M is reachable**, and M happens to be where the vehicle starts.

## B3. The key idea: options

**We do not ask the solver to work out routes, battery levels and timing.** Instead we write down, in advance, **every sensible choice** a vehicle has, and compute each choice's cost with ordinary Python. The solver then only has to **pick one choice per vehicle**.

Why this matters: figuring out battery levels and timing inside the optimiser would involve products and conditions that make the problem non-linear and much harder. Pre-computing turns it into "choose one item from a list", which is linear.

A vehicle has three kinds of options:

| Option | Meaning |
|---|---|
| **direct** | Drive straight to the destination, no charging. Only created if the battery lasts (stays at or above 15%). |
| **station** | Drive to station s, start charging in slot t, at full, half or one-third power, then drive on. Created for every station that is reachable, every start slot from arrival up to 2 hours later, and every power level. |
| **fail** | The vehicle is not served. Cost 5000. It exists only so the model always has a solution. |

**The 15% rule is enforced while building options.** An option that would drop the battery below 15% on either leg is simply never created. So the solver cannot violate the rule, however it optimises.

**Worked example [real], vehicle 24 has 28 options:** 27 station options (all at M: 3 power levels x 9 possible start times) plus the "fail" option. No "direct" option, because that is impossible.

Its three cheapest options:

| Start | Slots | Power | Wait | Trip | Cost |
|---|---|---|---|---|---|
| 11:30 | 3 | 38 kW | 4.1 min | 143 min | **404** |
| 11:45 | 3 | 38 kW | 19.1 min | 143 min | 434 |
| 11:30 | 5 | 23 kW | 4.1 min | 173 min | 434 |

**How the cost of one option is computed (the LP's choice for vehicle 24) [real]:**

  cost = 1.0 x trip time + 2.0 x waiting + 1.0 x electricity bill
       = 1.0 x 172.9 + 2.0 x 4.1 + 1.0 x 253.3 = **434.5**

and the energy check: 28.1 kWh = 22.5 kW x 5 slots x 0.25 h.

## B4. The EASY problem: a Linear Program

A **linear program (LP)** minimises a linear function subject to linear constraints. It has a single global best answer, which a solver finds quickly and reliably.

**Variables**
- x_o, between 0 and 1, for every option o: "how much of vehicle k's decision goes to option o".
- peak_s >= 0 for every station: the highest load station s ever has.

**Objective (minimise)**

  total = sum over all options of ( 1.0 x TripTime + 2.0 x Wait + 1.0 x EnergyBill ) x x_o  +  0.2 x sum over stations of peak_s

The four terms are the four goals. The weights (alpha = 1, beta = 2, gamma = 1, delta = 0.2) say how much we care about each. They are our choice.

**Constraints**

| Name | Maths | Plain meaning |
|---|---|---|
| C1 | for every vehicle k: sum of x_o over its options = 1 | each vehicle gets exactly one option's worth of decision |
| C3 | for every station s and slot tau: sum of (power_o x x_o) over options charging then <= G_s - Lhat(s, tau) | the grid is never overloaded |
| C4 | for every s, tau: peak_s >= Lhat(s, tau) + sum of (power_o x x_o) | peak_s is at least the load in every slot, so minimising it finds the true peak |

(G_s is the grid limit; Lhat is the forecast background load. G_s - Lhat is the **headroom**, the kW left for charging.)

**What the numbers look like [real]:** 7,283 options plus 4 peak variables = 7,287 variables, and 612 constraints. It solves in about 0.12 seconds, with status Optimal and objective **24,806.4**.

### A tiny example you can solve by hand [toy]

Two vehicles, A and B, each need 40 kW for one slot. The grid has only 60 kW of headroom, so they **cannot both charge in slot 1**. Each can charge in slot 1 (cost 0) or in slot 2 (extra waiting cost 10).

The LP is: minimise 10 x (A2 + B2) with A1 + A2 = 1, B1 + B2 = 1, and 40 A1 + 40 B1 <= 60.

- The grid constraint says A1 + B1 <= 1.5. So at most 1.5 "vehicle-units" fit in slot 1; the rest, 0.5, must wait.
- **LP optimum = 10 x 0.5 = 5.** One optimal solution: B charges fully in slot 1 (B1 = 1), and A is split half in slot 1, half in slot 2.
- The split is not physically possible: a vehicle cannot be half here and half there. That is the "easy" part: **fractions allowed**.
- In the **hard** (yes/no) version one vehicle must wait entirely: **cost = 10**.

So here the price of realism is (10 - 5) / 5 = 100%. In our real data it is much smaller because there are many options, so fractions can usually be avoided; but the logic is identical.

## B5. Why is this "easy"? And what does the hard problem add?

The easy problem **leaves out four things**. The hard problem puts them back.

| # | Real-life feature | Easy problem | Hard problem |
|---|---|---|---|
| 1 | A vehicle takes exactly one option | x between 0 and 1 (fractions) | x is 0 or 1 |
| 2 | A station has a limited number of plugs | no limit | **C2:** at most plugs_s vehicles charging at s in any slot |
| 3 | Weather and traffic may use more energy than expected | kappa = 0 | kappa = 10% extra energy on every leg |
| 4 | The load forecast may be wrong | C3 uses Lhat | C3 becomes: ... <= G_s - Lhat - z x sigma, z = 1.64 |

**Item 1 turns the LP into a mixed-integer linear program (MILP).** MILPs are NP-hard in general (solve time can explode as problems grow). Because the LP is the "relaxation" of the MILP (we loosened yes/no to fractions), **easy optimum <= hard optimum** always. We use this as a check.

**Item 3, worked example [real], vehicle 20:** AB to G, 124.1 km, battery 67.4 kWh, starts at 35.2%.
- In the easy problem it drives directly and arrives with **15.5%**, just above the 15% floor.
- It uses 0.197 x 67.4 = 13.28 kWh. With the 10% margin that becomes 14.61 kWh, so it arrives with **13.5%**, below 15%.
- So the direct option disappears; the vehicle must now charge up to 80%, which adds an electricity bill and time. A few such vehicles raise the cost noticeably. In our run, the number of vehicles that must charge rose from **33 to 37** when the margin was added [real].

**Item 4, worked example [toy]:** a station has a grid limit of 120 kW, forecast background load of 40 kW, and forecast spread (sigma) of 10 kW.
- Nominal headroom: 120 - 40 = **80 kW**. A 75 kW charge fits.
- Robust headroom: 120 - 40 - 1.64 x 10 = **63.6 kW**. A 75 kW charge no longer fits; the vehicle must charge slower (for example half power) or wait.
- Why 1.64? For a normally distributed error, going 1.64 spreads above the mean covers about 95% of cases. So we plan as if the load might be 16.4 kW higher than expected. This is the "chance-constraint" idea in simple form.
- It costs money (slower charging, more waiting) but protects against overloads when the forecast is wrong. That is exactly the trade-off the hard problem captures.

## B6. Price of realism

  price of realism = ( hard optimum - easy optimum ) / easy optimum

It answers: "how much more does the best achievable plan cost once we respect real-world features?"

**Real example [real], seed 0, first two steps only:** easy LP = 24,806; adding yes/no choices and the plug limit (same options, no safety margins) = 25,273. That is (25,273 - 24,806) / 24,806 = **+1.9%**. The safety margins (kappa, z) add much more on top. In all six fleets we checked, the ordering LP <= yes/no model <= greedy held.

Remember two caveats:

1. The percentage depends heavily on the random fleet (which vehicles happen to be near the battery limit, how tight each station's grid is). In an earlier 5-fleet study (not saved, so **re-run `yash_extras.py --seeds 5`**) the full hard model was between about **9% and 73% above** the easy LP, with an average near 35%. Never quote one fleet alone.
2. A very large percentage can come from **unserved vehicles**: each one adds the 5000 "fail" penalty. In that study, unserved vehicles appeared in some fleets once the robust margin was added, because the smallest station (only 85 kW of grid) had too little headroom left. If vehicles are unserved, say so instead of quoting only the percentage.

## B7. Shadow prices: what the LP tells us beyond the answer

Every constraint has a **shadow price** (a "dual variable"): *how much the total cost would fall if that constraint were loosened by one unit.*

**Real example [real]:** the largest shadow price in our run is **2.87 per kW**, at **station V at 10:00**.
- Station V is the smallest: 2 plugs, grid limit 85.1 kW, background load 45.3 kW, leaving **39.8 kW** of headroom.
- The LP uses exactly 39.8 kW there: the slot is **full**. The nearest-station rule put 0 kW in that slot.
- Meaning: one more kW of headroom at V at 10:00 would reduce the total cost by 2.87. The slot falls in the cheap-tariff hours (before 11:00 the price is 6), so the LP wants to push charging there, but the grid caps it.
- Overall, 22 of the 256 station-slots (4 stations x 64 slots) are "binding" like this.

**Toy version [toy]:** in the two-vehicle example, the grid constraint has shadow price **0.25 per kW**. Check: moving one kW of charging out of slot 1 costs 10/40 = 0.25. Yes.

Why it matters: shadow prices are the **fair congestion price**. A station operator could charge each kW at that time more, by exactly this amount, to steer vehicles to quieter times. Our greedy method's price formula (price x (1 + lam x how-busy-it-is)) is a rough approximation of these.

## B8. The two baselines and why the LP beats them

**Baseline 1, nearest station (no coordination).** If a vehicle can drive directly, it does. Otherwise it charges at the nearest station, starting immediately, at full power. It ignores grid and price.

**Baseline 2, greedy with dynamic price.** Vehicles decide **one by one** in order of departure. Each takes its cheapest option that still fits the grid. If a station is already busy, its electricity price is raised to push later vehicles away. It never looks ahead and never changes an earlier decision.

**Why greedy can be wrong [toy]:** two vehicles, one slot that fits only one of them.
- A (leaves first): slot 1 costs 0, slot 2 costs 1.
- B: slot 1 costs 0, slot 2 costs 20.
- Greedy handles A first, A takes slot 1 (cost 0), so B is forced to slot 2: **total 20**.
- The optimum gives slot 1 to B and slot 2 to A: **total 1**.
- Greedy cannot see that A taking slot 1 hurts B a lot. The LP/MILP sees all vehicles at once.

**Real example [real], vehicle 24 again:** the three methods gave it different options.

| Method | Option chosen | Its own cost |
|---|---|---|
| Nearest station | 3 slots at 38 kW | 404 |
| **Easy LP** | 5 slots at 23 kW | 434 |
| Greedy | 8 slots at 14 kW | 479 |

The LP **deliberately gives vehicle 24 a slower, costlier option than it could have had**, because that frees grid capacity for others and lowers the *total*. Individually worse, collectively better: that is coordination. Greedy also ended up with a slow option, but for the wrong reason (the earlier vehicles consumed the capacity).

**Results [real]:**

| Method | Objective | vs LP | Grid overloads | Valid? |
|---|---|---|---|---|
| Nearest station | 24,692.9 | -0.46% | 26 | no |
| Greedy + dynamic price | 25,917.3 | +4.48% | 0 | yes |
| **Easy LP** | **24,806.4** | 0 | 0 | yes |
| LP rounded to yes/no | 24,604.6 | -0.81% | 26 | no |

How to read this:
- **A method that overloads the grid is not a valid solution**, even though its cost looks lower. Nearest-station "wins" only by breaking the rules. That is why every table has the overload count and a valid column.
- Among valid solutions the LP is best; greedy is 4.5% worse here.
- **Simply rounding the LP** (giving each vehicle its largest share) breaks the grid limit 26 times. This is the argument for needing the true yes/no model.

**Sensitivity [real]: what if the grid were tighter or looser?**

| Grid capacity (x current) | Easy LP | Greedy | Greedy unserved vehicles |
|---|---|---|---|
| 0.7 | 30,272 | 60,400 | 7 |
| 0.8 | 26,010 | 40,765 | 3 |
| 0.9 | 25,182 | 27,183 | 0 |
| 1.0 | 24,806 | 25,917 | 0 |
| 1.25 | 24,555 | 24,593 | 0 |
| 1.5 | 24,508 | 24,593 | 0 |

The LP's cost rises smoothly as the grid tightens; greedy collapses, leaving vehicles unserved. When the grid is generous, the two almost agree. **This is the strongest argument that coordination (optimisation) is needed exactly when resources are scarce.**

## B9. Multiple objectives, weights and the Pareto front

We have four goals: trip time, waiting, cost, peak load. We combine them with a **weighted sum**: alpha x time + beta x wait + gamma x cost + delta x peak.

- **What the weights mean:** alpha = 1 means "one minute of trip time costs 1 unit"; beta = 2 means "a minute of waiting is twice as bad as a minute of driving"; delta = 0.2 means each kW of peak costs 0.2.
- **Changing the weights changes the answer.** A big beta makes the optimiser avoid waiting at the expense of cost; a big gamma makes it charge in cheap hours even if vehicles wait longer.
- **Pareto front:** run the model with many weight settings and plot, for example, total waiting against electricity cost. The points form a curve: along it you cannot reduce one without increasing the other. That curve is the *trade-off* the rubric asks us to "visualise and discuss".
- **How to produce it (Devansh):** loop over beta (or gamma) values, solve each time, record the separate totals, scatter-plot. `evaluate` already returns trip, wait, energy and peak separately.
- Limitation to mention: a weighted sum can only find "convex" parts of the front.

## B10. Why not other approaches? (likely "why" questions)

- **Why not a full routing model (arcs and vehicle-routing)?** It would be far larger and mostly non-linear. Our option-based model still decides station, timing and charging power together, stays linear, and is small enough to solve in a fraction of a second.
- **Why not machine learning for the whole problem?** We have no historical decisions to learn from, and the data has no predictive signal. Optimisation is the right tool when we know the rules and want the best decision.
- **Why not just greedy?** It is fast, but the results above show it is worse and collapses when the grid is tight.
- **Why keep the LP at all if the hard problem is the "real" one?** It is a fast lower bound, it gives shadow prices, and it quantifies the price of realism.

---

# PART C: Implementation guide

## C1. Pipeline and files

```
ev_charging_dataset.csv ---> vehicle rows + hour-of-day forecasts ---+
                                                                     +--> SCENARIO --> OPTIONS
location_dataset.csv ------> map + station sites --------------------+     (everything)   (every choice
                                                                                            of every vehicle)
                     +---------------------------+----------------------------+
                     v                           v                            v
              EASY LP (Yash)             HARD MILP (Tanush)           BASELINES (Yash)
              fractions, no plugs,       yes/no, plugs, kappa, z      nearest, greedy
              no margins
                     \___________________________|____________________________/
                                                 v
                              SAME evaluate() function for everyone
                                                 v
                  EXPERIMENTS, PLOTS, SLIDES, REPORT (Devansh); data story (Aayushi)
```

**Golden rule:** easy and hard share the **same options** and the **same objective**. If they did not, the "price of realism" would compare different things.

| File | Owner | Purpose |
|---|---|---|
| `yash_core.py` | Yash | Everything for the easy problem: reading data, scenario, options, easy LP, baselines, verification, plots |
| `yash_extras.py` | Yash (optional) | Reference yes/no solver and the price-of-realism study over several random fleets |
| hard-model file | Tanush | The hard MILP |
| data and forecast work | Aayushi | Data analysis, hour-of-day forecast, data slides |
| experiments, slides, report | Devansh | Comparison tables, Pareto, price of realism, final deck and report |

## C2. What is inside `yash_core.py`

| Function | What it does, in plain words |
|---|---|
| `load_ev_data` | Reads the EV CSV; collects vehicle values and the 24 hourly averages |
| `load_locations` | Reads the map file and turns "(20, 30)" text into numbers |
| `make_scenario` | Builds the 100 vehicles, 4 stations, forecasts, prices; **redraws any vehicle that cannot be served** |
| `options_for_vehicle`, `build_options` | Lists every option of every vehicle, with the 15% rule applied |
| `option_cost` | Cost of one option (weighted time + wait + bill) |
| `build_matrices` | Turns the model into plain number tables for the solver. Switches: `use_plugs`, `z` |
| `solve_easy_lp` | Solves the easy LP; returns objective, choices, and shadow prices |
| `nearest_station`, `greedy_with_price` | The two baselines |
| `evaluate` | Scores any plan the same way and counts grid overloads |
| `verify_lp` | The independent correctness checks |
| `make_pictures`, `main` | Plots, tables and the printed explanation |

Every setting at the top of the file is tagged `[CSV]`, `[RULE]`, `[CHOICE]` or `[ASSUMED]`. The program also prints a "from the CSV / assumed" table when it runs.

## C3. How to run

```
python yash_core.py --ev ev_charging_dataset.csv --loc location_dataset.csv
python yash_extras.py --seeds 5          # a few minutes; harmless "Highs..." solver messages
```
Needs: numpy, pandas, scipy, matplotlib. Results are written to `results/`.

**What the printout means, line by line:**
- STEP 1-2: files read; data-source table (what came from the CSV, what is assumed).
- STEP 3: "7,283 options; 33 of 100 vehicles must charge": how many choices exist, and how many vehicles genuinely need a station.
- STEP 4: the LP size and its optimal objective.
- STEP 6: PASS/FAIL checks, the comparison table, shadow-price summary, grid sensitivity.
- STEP 7: files saved.

**How Tanush reuses our code:**
```python
from yash_core import (load_ev_data, load_locations, make_scenario, build_options,
                       build_matrices, evaluate, WEIGHTS)
data = load_ev_data("ev_charging_dataset.csv")
names, types, xy = load_locations("location_dataset.csv")
sc = make_scenario(data, names, types, xy, K=100, seed=0)
options = build_options(sc, kappa=0.10)                     # 10% energy margin
cost, A_eq, b_eq, A_ub, b_ub = build_matrices(sc, options, WEIGHTS, use_plugs=True, z=1.64)
# ...then solve with yes/no variables (see solve_integer in yash_extras.py for a working example)
```

## C4. Verification: why each check exists

The rubric requires verification. Our checks and what mistake each one would catch:

| Check | Catches |
|---|---|
| Solver status is Optimal | the solver failed or gave up |
| Each vehicle has exactly one option (C1) | a bug in how options are linked to vehicles |
| All x between 0 and 1 | numerical or modelling errors |
| No grid overload in any slot (C3) | a wrong grid constraint |
| Battery never below 15% | a bug in the option builder |
| Objective recomputed by hand equals the solver's | the model and the scoring disagree about the objective |
| LP <= greedy | the LP being not optimal, or greedy cheating |
| (extras) LP <= yes/no model <= greedy | the relaxation logic being broken |

All pass for fleets (seeds) 0-5. Verification says "this answer is correct for our model". It does **not** say "our model is realistic" (that is *validation*; we are open about our assumptions instead).

## C5. Experiments to run, and what each should show

| # | Experiment | Expected message | Owner |
|---|---|---|---|
| 1 | Method comparison (nearest, greedy, easy LP, hard) | coordination beats rules; nearest cheats | Devansh |
| 2 | Price-of-realism ladder (add yes/no, plugs, kappa, z one at a time) | which realism costs most | Devansh (code in extras) |
| 3 | Grid sensitivity | LP degrades smoothly, greedy collapses | already in `yash_core.py` |
| 4 | Weight sweep, Pareto plot | trade-offs between goals | Devansh |
| 5 | Scaling: 20, 50, 100, 200 vehicles, record solve time | LP stays under a second; integer model slower | Devansh / Tanush |
| 6 | Several random fleets | report averages and ranges | everyone |

**Rule for numbers:** every number on a slide or in the report must come from a file in `results/`. Never copy a number from memory or from a chat.

## C6. Status snapshot

| Item | Status |
|---|---|
| Data reading, scenario builder | Done (`yash_core.py`) |
| Options with the 15% rule | Done |
| Easy LP, solved and verified | Done |
| Two baselines | Done |
| Grid sensitivity, shadow prices, 5 figures | Done |
| Reference yes/no solver and price-of-realism code | Written; results **not saved yet**: re-run |
| Hard MILP as Tanush's deliverable | **Tanush to confirm** |
| Weight sweep / Pareto plot | Not done |
| Rolling-horizon re-solving, stress test | Not done (future work) |
| Slides, final report | Not done |

---

# PART D: Viva preparation

## D1. Problems we faced (have these ready)

1. **No predictive signal in the data.** We tested ML; it matched the hour-of-day average. We dropped it and said so honestly.
2. **No station network in the EV CSV.** We used the location file as the map and the Power Plants as stations.
3. **Early demos left vehicles unserved.** Causes: trips too long for any battery, batteries too low to reach any station, charging power too high for the grid headroom. Fixes: redraw vehicles the system cannot serve; add half and one-third power charging.
4. **Unfair comparisons.** Nearest-station looked cheapest because it overloads the grid. We added an overload count and a "valid" flag to every table.
5. **The price of realism swings between random fleets**, and sometimes the swing is unserved vehicles. We report ranges and always show unserved counts.
6. **Too many hardcoded assumptions.** Early versions invented grid limits and charger power. We replaced them with values derived from the CSV and labelled everything still assumed.
7. **Data and deck inconsistencies:** 26 vs 28 columns, a constant station ID, an unreliable weekday column.
8. **Tool limits:** the integer-model study takes minutes; the solver prints noisy but harmless messages.

## D2. Limitations (say them before the TA does)

- The data looks synthetic and has no pattern beyond averages.
- Prices, grid limits, road factor and the traffic and temperature formulas are our assumptions.
- One planning pass over 16 hours; no re-planning as conditions change.
- Every charging vehicle charges to 80%; charging speed does not taper as the battery fills.
- Direct trips have zero energy bill; only recharged energy is billed.
- The forecast is just an hour-of-day average.
- Results depend on the random fleet.

**What we would do with more time:** re-plan every 15-30 minutes with fresh forecasts (rolling horizon); stress-test by randomly perturbing load and consumption many times and counting overloads; add charging-speed taper (a genuinely non-linear effect); calibrate prices and grid limits with real data.

## D3. What each person must be able to explain

| Person | Owns | Must explain |
|---|---|---|
| **Aayushi** | Data and forecast | What each file contains; the evidence of no signal (-0.001 correlation, flat hourly averages); why average not ML; what is from data vs assumed |
| **Yash** | Easy LP, baselines, verification | Options idea; variables, objective and C1, C3, C4; why it is linear and "easy"; greedy vs LP (vehicle 24 and the greedy trap); shadow prices; the verification checks |
| **Tanush** | Hard MILP | Yes/no variables; plug limit; kappa and z with the vehicle 20 and 63.6 kW examples; why NP-hard; easy <= hard |
| **Devansh** | Experiments, slides, report | Weights and the Pareto front; price of realism and its variability; sensitivity table; limitations |

Everyone must also give the 30-second pitch and the data story.

## D4. TA question bank (with answers)

### The overall idea
**1. What problem are you solving?**
Choosing which station each EV charges at, and when, to minimise trip time, waiting, electricity cost and grid peak, while keeping batteries at or above 15% and never overloading a station's grid.

**2. Why does it need optimisation?**
Vehicles compete for a limited shared grid. Rules like "nearest station" ignore that and, in our run, overloaded the grid in 26 station-slots, while the optimal plan overloaded none. The goals also conflict, so we need something that weighs them.

**3. What is the impact?**
Fewer grid overloads, shorter queues, lower electricity cost, and no stranded vehicles.

**4. What are your easy and hard problems?**
Easy: a linear program with fractional choices, no plug limit and no safety margins. Hard: yes/no choices, plug limits, a 10% energy margin and a robust grid margin.

**5. What is the price of realism?**
The relative increase in the optimal cost from easy to hard. It varies a lot between random fleets (roughly 9% to 73% in our study) so we report a range, and we check whether unserved vehicles drive it.

### The data
**6. Which data and why?**
The EV charging dataset (64,945 hourly rows, 28 columns) for vehicles and forecasts, and a 31-location map file for geography. Together they provide vehicles, a network and station sites.

**7. How did you use them?**
Vehicles copy random real rows; forecasts are hour-of-day averages; stations sit at the four Power Plants; distances come from map coordinates.

**8. Is the data real?**
It looks synthetic: constant IDs, a flat load by hour, correlations near zero, a wrong weekday column. We treat it as a source of realistic value ranges and say so.

**9. Why no machine learning?**
We tested ridge regression and gradient boosting; neither beat the hour-of-day average. With no signal, an average is the honest forecast.

**10. What did you assume because the data lacks it?**
Electricity prices, grid limits, the road factor and units, the random start/destination/departure choices, and the traffic and temperature formulas.

**11. How do you handle batteries below 15% in the data?**
22.6% of rows start below 15%. We keep the real distribution but redraw any vehicle that cannot reach a station and finish its trip while staying above 15%.

**12. How do you know the code really uses the CSV?**
We edited copies of the file: scaling the load column by 1.5 moved the forecast from 41 to 62 kW, and setting all batteries to 30 kWh raised vehicles needing a charge from 33 to 47.

### The method
**13. Why a linear program for the easy problem?**
It has one global optimum, solves in about 0.1 s, and the rubric asks for an LP or convex problem.

**14. How did you make a routing-and-timing problem linear?**
By precomputing all options (route, timing, energy, battery levels) so the solver only picks one per vehicle.

**15. How do you guarantee the battery stays at or above 15%?**
Options that would violate it are never created, so no choice can break the rule.

**16. What is the "fail" option?**
A very costly option (5000) that guarantees the model always has a solution; any use of it tells us the fleet cannot be fully served.

**17. Explain the constraints.**
C1: every vehicle gets exactly one option. C3: station load plus background load stays under the grid limit in every slot. C4: defines the peak. C2 (hard only): at most as many vehicles charging as there are plugs.

**18. What do alpha, beta, gamma, delta mean?**
Relative importance of trip time, waiting, electricity cost and peak load. Larger weights make the optimiser protect that goal more.

**19. Why is the LP a lower bound on the hard problem?**
Allowing fractions only enlarges the set of allowed solutions, so the best easy answer cannot be worse than the best hard answer.

**20. Why does simply rounding the LP fail?**
Rounding each vehicle to its biggest share broke the grid limit in 26 slots in our run, so rounding does not give a valid plan.

**21. What is a shadow price?**
How much the total cost would fall if a constraint were loosened by one unit. Ours were as high as 2.87 per kW at station V at 10:00, identifying the bottleneck and a fair congestion price.

**22. What is the greedy baseline and why is it worse?**
Vehicles pick one by one, busy stations cost more. It never looks ahead, so an early choice can force a later vehicle into a very bad one. It was 4.5% worse here and collapsed as the grid tightened.

**23. Why a weighted sum, and what is the Pareto front?**
It is simple and lets us trace trade-offs by changing weights. The Pareto front is the set of plans where improving one goal necessarily worsens another.

**24. Why z = 1.64 and kappa = 10%?**
z = 1.64 is the one-sided 95% point of a normal distribution, so we plan for load 1.64 spreads above the forecast. 10% is a margin for traffic and weather. Both are adjustable choices.

**25. Why not a full vehicle-routing model?**
It would be much larger and non-linear. Our option-based model still chooses station, timing and charging power and stays small and fast.

### Results and verification
**26. How did you verify the solution?**
Solver status Optimal; one option per vehicle; no overload; battery at or above 15%; objective recomputed independently; LP at most greedy; and across six random fleets LP <= yes/no model <= greedy.

**27. How long does it take?**
About 0.1 s at 100 vehicles and about 0.3 s at 200 for the LP. The yes/no model takes seconds to minutes.

**28. Why did nearest-station look cheaper than the LP?**
Because it overloads the grid (26 slots). It is not a valid solution.

**29. What drives the price of realism?**
The 10% energy margin pushes borderline vehicles from "drive directly" to "must charge" (33 to 37 vehicles in our run), and the robust grid margin removes headroom, which can leave small stations unable to serve some vehicles.

**30. Why do the numbers vary between runs?**
The fleet is random. We fix seeds and report averages and ranges.

**31. What did the sensitivity analysis show?**
As the grid tightens the LP cost rises smoothly (24,806 to 30,272 at 70% capacity) whereas greedy rises to 60,400 and leaves 7 vehicles unserved. With a generous grid they nearly agree.

### Problems and limits
**32. What problems did you face?** See D1.

**33. What are the limitations?** See D2.

**34. Did you use AI?**
Yes, the course allows it. Our responsibility was to run everything, check each number against saved outputs and understand it, which we can demonstrate.

### Tricky questions
**35. Isn't your hard problem still linear?**
Its constraints are linear, but the yes/no decisions make it NP-hard. The rubric lists non-convex or non-linear features as examples, not requirements. Our stretch idea is charging-speed taper, which is non-linear.

**36. If easy and hard are close, was the hard problem pointless?**
The gap depends on how tight the grid is and how many vehicles are near the battery limit; it ranged from small to large. That variability is itself a finding, and the hard model is what guarantees a feasible, physically valid plan.

**37. How do you know your LP code is right and not just running?**
Independent recomputation of the objective, constraint checks, and the ordering LP <= yes/no model <= greedy that must always hold.

**38. What happens if the grid capacity doubles?**
Cost falls slightly and the LP and greedy converge; the sensitivity table shows that above 1.25x they nearly agree.

**39. Why should we trust your forecast?**
We do not over-claim: it is an hour-of-day average, which is all the data supports. The uncertainty is what the robust margin protects against.

**40. Is this realistic?**
Partly. The structure (shared grid, plugs, battery floor, time-of-use prices) is realistic. The numbers (prices, grid limits, random trips) are assumptions, which we have labelled.

## D5. If you get stuck in the viva

- It is fine to say "we assumed X because the data did not provide it" or "I'm not certain, but I would expect...".
- Never invent a number. Say "that is in our results file; I recall roughly...".
- If you do not know another person's part, say who owns it and give the one-line version from D3.
- Use a concrete example. "Take vehicle 24..." lands better than abstract maths.

## D6. Team rules

1. One owner per file; ask before editing someone else's.
2. `main` must always run.
3. **No invented numbers**; every number comes from a saved file.
4. Regenerate all numbers from final code before presenting.
5. Fix random seeds; report ranges over several fleets.
6. Everyone runs the code once on their own machine before the viva.
7. After each milestone, explain your part to the other three in 15 minutes.

---

# APPENDIX

## Common mistakes to avoid
- Mixing kW (rate) with kWh (energy).
- Calling a plan "better" when it overloads the grid.
- Quoting the price of realism from one random fleet.
- Saying the data predicts load. It does not.
- Treating assumed numbers (prices, grid limits) as facts from the data.
- Forgetting that fractions in the LP are not a real plan.

## Glossary
- **State of charge (SOC):** battery level as a fraction of capacity.
- **Slot:** a 15-minute block of time.
- **Headroom:** grid limit minus background load = kW left for charging.
- **Option:** one complete pre-computed choice for one vehicle.
- **Relaxation:** loosening a hard requirement (yes/no) to get an easier problem that bounds the real one.
- **LP / MILP:** linear program / mixed-integer linear program.
- **Shadow price (dual):** value of loosening a constraint by one unit.
- **Pareto front:** plans where no goal can improve without another worsening.
- **Robust:** designed to still work when forecasts are wrong.
- **Price of realism:** (hard optimum - easy optimum) / easy optimum.
- **Verification vs validation:** is the answer right for the model, vs is the model realistic.
- **Seed:** a number that makes random choices repeatable.

## Formula cheat sheet
- Energy (kWh) = power (kW) x time (h)
- Leg energy = distance x consumption x condition factor x (1 + kappa)
- SOC after a leg = SOC before - energy / battery size, must be >= 0.15
- Headroom = G - Lhat (easy); G - Lhat - 1.64 x sigma (hard)
- Option cost = 1.0 x trip min + 2.0 x wait min + 1.0 x bill
- Total = sum of option costs x x_o + 0.2 x sum of peaks
- Price of realism = (hard - easy) / easy
>>>>>>> 18394047d99d20ae96041a94044988c17cf53fd2

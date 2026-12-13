# Mathematical formulation

## Scenario and units

Slot $t$ spans 15 minutes, with $\Delta=0.25$ h and $t=0,\ldots,63$ starting at 08:00. Charging must finish by midnight. The final driving leg can continue after midnight. Origins and destinations are distinct sampled map nodes. Locations D, M, V and AB host stations. Road length is $d(a,b)=1.25\lVert a-b\rVert_2$ km, assuming a map unit is a kilometre. Travel speed is $55/(1+0.06\bar T)$ km/h, where $\bar T$ is mean traffic index. With mean temperature $\bar\theta$, driving energy for vehicle $k$ is

$$
E_k(d)=d\,c_k(1+0.03\bar T)(1+0.005|\bar\theta-22|)(1+\kappa).
$$

Here $c_k$ is in kWh/km, $B_k$ is battery capacity in kWh, and $\kappa$ is 0 for EASY and 0.10 for HARD. SOC is a fraction. After each driving leg it decreases by $E_k(d)/B_k$. Constant positive consumption makes the end of a driving leg its lowest point. The simulator redraws nominally unserviceable candidates with a bounded retry count. This conditions the fleet on having at least one nominal option before shared capacity is imposed. The seeds and discarded draw counts are saved.

## Enumerating vehicle options

Each vehicle has an option set $O_k$. The direct option requires destination SOC of at least 0.15. Station options require arrival SOC in $[0.15,0.8)$ and destination SOC of at least 0.15 after charging to 0.80. Required charging energy is $E=B_k(0.80-\mathrm{SOC}_{arrival})$. For each station the candidate rates are $P=\ell\min(P_k,P_{station})$ with $\ell\in\{1,0.5,0.33\}$. The single modeled station-rate ceiling is the maximum observed charging rate. Charging has unit efficiency.

- **EASY constant-power profile.** Use $n=\lceil E/(P\Delta)\rceil$ slots and average power $E/(n\Delta)$ in each slot.
- **HARD taper.** Bulk energy is $E_b=B_k\max(0,0.65-\mathrm{SOC}_{arrival})$, followed by $E-E_b$ at $0.6P$. Duration before rounding is $E_b/P+(E-E_b)/(0.6P)$ hours. Integrate this piecewise rate over each slot, including any transition or partial final slot, to get the per-slot average $p_{ot}$. The sum $\Delta\sum_t p_{ot}$ is exactly $E$ to numerical tolerance.

If a vehicle reaches a station $a$ minutes after 08:00, it is ready in slot $r=\lceil(a+\widehat Q_{s,\lfloor a/15\rfloor})/15\rceil$. Starts are $r$ through $\min(r+8,64-n)$. Waiting is $15t-a$ minutes and includes the historical queue estimate, alignment delay, and optional delay. Trip time is driving plus reserved charging time $15n$. The bill is $b_o=\Delta\sum_t \pi_t p_{ot}$ with assumed tariff $\pi_t$ of 6 per kWh before 11:00 and from 21:00, 9 from 11:00 to 17:00, and 14 from 17:00 to 21:00. Currency is unspecified. The bill covers station charging. Direct trips carry zero charging bill. Fail options use no resources, add no travel or waiting, and incur an objective penalty.

## Shared objective and constraints

Let $x_o$ be an option decision. Let $a_{ost}=1$ when option $o$ occupies station $s$ in slot $t$, including its final reserved slot, and 0 otherwise. Let $p_{ost}$ be the option's slot-average kW with zero outside its reservation. Define $P_{st}=\sum_o p_{ost}x_o$, $A_{st}=\sum_o a_{ost}x_o$, and $y_s$ as the nominal peak epigraph.

$$
\min \sum_o x_o(w_T T_o+w_W W_o+w_E b_o+w_F\mathbf{1}_{fail,o})
+ w_P\sum_s y_s + w_W\sum_{s,t}q_{st}
$$

Default weights are $(w_T,w_W,w_E,w_P,w_F)=(1,2,1,0.2,5000)$. They convert different units into a common score. The finite penalty allows an explicitly unserved outcome in the weighted objective. It is neither a proof that every unserved vehicle was physically impossible to serve nor lexicographic maximization of service.

| Constraint | Mathematical form | Model |
| --- | --- | --- |
| Assignment (C1) | $\sum_{o\in O_k}x_o=1$ | Both |
| Plug capacity (C2) | $A_{st}\le C_s$ | HARD |
| Grid limit (C3) | $P_{st}+\widehat L_{st}+z\sigma_{st}\le G_s$ | Both, $z=0$ for EASY |
| Peak epigraph (C4) | $y_s\ge P_{st}+\widehat L_{st}$ | Both |
| Congestion epigraph | $q_{st}\ge 10(A_{st}-1)$ and $q_{st}\ge0$ | HARD |

EASY has $0\le x_o\le1$ and excludes $q$. HARD has $x_o\in\{0,1\}$ and uses $z=1.64$. The congestion term adds 10 minute-equivalents for each additional simultaneously active charging vehicle per slot. It is an occupancy penalty. Only the historical queue estimate delays the earliest charging start. The robust grid margin is a one-sided normal-quantile heuristic based on historical within-hour standard deviation. There is no calibrated joint reliability claim. The grid constraint retains signed headroom $G_s-\widehat L_{st}-z\sigma_{st}$. If background alone violates the limit, the model is infeasible. A fail assignment cannot fix the background.

Station profiles are the EV dataset's hour-of-day load mean, load standard deviation, and queue mean multiplied by a sampled station factor in $[0.8,1.2)$. Plug counts are sampled from the input capacity column with a minimum of two; the calibrated scenario limit is $G_s=g(\overline{\widehat L}_s+0.4 C_s\overline P)$ where $g$ is the grid multiplier and $\overline P$ is mean observed rate. Background charging contributes kW and the historical queue estimate. Its individual plug occupancy is unavailable, so $C_s$ caps the modeled fleet's simultaneous use.

## Bounds, evidence and shadow prices

The binary-only model uses the same options and coefficients as EASY, so dropping integrality gives exactly EASY. Dropping integrality while keeping every HARD coefficient and constraint gives the HARD relaxation, a lower bound on HARD. Changing the taper profile and energy margin can change the feasible columns and their costs. The full EASY and HARD models therefore have no guaranteed ordering on arbitrary input.

For EASY optimum $Z_E>0$, Price of Realism is $100(Z_H-Z_E)/Z_E$ with absolute difference $Z_H-Z_E$. For limited solves, apply the same formula to the best verified HARD upper bound and the strongest available lower bound. The standard comparison uses the better of MILP and annealing as the upper bound and the greater of the solver bound and the HARD relaxation as the lower bound. The ablation uses each step's native dual bound and independently evaluated MILP incumbent. Percentages are unavailable with no positive reference. The native SciPy gap and the gap implied by a verified incumbent are both recorded where available. See [SciPy milp](https://docs.scipy.org/doc/scipy/reference/generated/scipy.optimize.milp.html).

A grid shadow price is the negative derivative of the minimized LP objective with respect to one station-slot RHS, in objective units per additional kW near the solved basis. Zero slack identifies a binding row. A binding row can have zero marginal. Changing a station-wide grid limit moves 64 RHS values at once. See [SciPy HiGHS linprog](https://docs.scipy.org/doc/scipy/reference/optimize.linprog-highs.html).

For a hand-check, one vehicle can contribute 10 kW in one slot for zero option cost or take a failure option costing 100. With 5 kW headroom and zero peak weight, the LP selects half of each and costs 50. The binary model must select failure and costs 100. Locally moving headroom from 5.00 to 5.01 kW saves 0.10 objective units, a shadow price of 10 units/kW. A regression test implements this example.

## Dominance and verification

The positive weighted sweep solves the continuous EASY problem for the same fleet at six weight pairs. For sampled outcomes $u,v$, $u$ dominates $v$ if $u$ is no larger in driving-plus-charging time, waiting time, bill, peak sum and unserved share, and is strictly smaller in at least one component beyond numerical tolerance. Equal points can coexist. The waiting/bill chart is a projection of these outcomes. The finite weighted sweep does not enumerate the full frontier or the integer frontier.

Verification reconstructs driving energy, charging and price from the scenario and raw assignment vector. It checks bounds, assignment sums, binary integrality where required, served SOC, charge timing, grid loading, plug occupancy where enforced, peak epigraphs for the LPs and cost within $10^{-4}$ absolute or $10^{-9}$ relative tolerance. HiGHS' raw MILP vector is also checked against the sparse inequalities and objective. On a timed solve, setting continuous peak and congestion variables to their minimum feasible values for the same binary choices can improve the incumbent. This keeps the schedule and solver status intact.

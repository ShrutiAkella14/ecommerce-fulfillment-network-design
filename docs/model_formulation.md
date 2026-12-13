# Model formulation — hub-network MILP (M0, M1, M2)

This document defines every symbol, the objective and every constraint of the network models, and checks each one against **Fixture H**, a two-commodity network solved by hand. The Phase 8 model code and its known-answer tests implement exactly what is written here.

Spec reference: Phase 2 §12 (MILP architecture) and §19 (Fixture H). All money is in BRL (2018 prices).

## 1. Business question

Today every Olist seller ships each parcel **direct** by courier to the customer. The alternative is a **cross-dock hub**: parcels are collected (first mile), consolidated on a truck to a hub near the customers (linehaul), sorted (handling) and delivered on a short courier leg (last leg).

A hub saves courier cost on the long direct leg but adds handling, truck trips and a fixed yearly cost. Trucks and hubs carry fixed costs, so whether a hub pays off depends on volume. The models answer:

- **M0**: what does today's all-direct network cost?
- **M1**: which hubs, at which size, and which commodities routed through them, minimise total cost?
- **M2**: what does it cost to guarantee that a share α of shipments arrives within D days?

## 2. Fixture H, solved by hand

One origin O and one candidate hub H with one size: fixed cost 100 per year, capacity 100 parcels per year (1,000 kg at 10 kg per parcel; CN-76).

| Commodity | w (kg) | n (shipments) | Direct cost | Last-leg cost via H | p direct | p via H |
|---|---:|---:|---:|---:|---:|---:|
| k1 | 600 | 60 | 900 | 300 | 0.50 | 0.90 |
| k2 | 300 | 30 | 400 | 350 | 0.80 | 0.95 |

First mile + handling cost 1.0 BRL per parcel (each Fixture H parcel weighs 10 kg). One truck trip costs 50 and carries Q·LF = 500 kg. An active lane runs at least F_min = 1 trip. Partial trips above the minimum are priced proportionally.

| Option | Last leg | First mile + handling | Trips × 50 | Hub fixed | Direct | **Total** |
|---|---:|---:|---:|---:|---:|---:|
| M0: all direct | — | — | — | — | 900 + 400 | **1,300** |
| k1 via H, k2 direct | 300 | 60 | 1.2 × 50 = 60 | 100 | 400 | **920** |
| k2 via H, k1 direct | 350 | 30 | 1.0 × 50 = 50 (0.6 raised to the minimum) | 100 | 900 | **1,430** |
| both via H | 650 | 90 | 1.8 × 50 = 90 | 100 | — | **930** |

**M1 = 920**: k1 goes via the hub and k2 stays direct. With the truck already running for k1, moving k2 to the hub would cost 350 + 30 + 0.6 × 50 = 410 against 400 direct. On its own, k2 cannot justify the hub: it would carry a full minimum trip and the whole fixed cost (1,430).

## 3. Sets

| Set | Meaning | Full model (base year Aug 2017 – Jul 2018) | Fixture H |
|---|---|---|---|
| O | origin clusters = seller states with flow; linehaul departs from `core.origin_gateway` | ≤ 23 | {O} |
| D | destination nodes = customer CEP3 zones | 849 | — |
| K | commodities k = (o, d) with flow; K_o = commodities leaving origin o | 5,675 | {k1, k2} |
| H | candidate hubs (Phase 2 §13) | 18 on the old base year; recount pending | {H} |
| R_k ⊆ H | hubs allowed for k after distance pruning | a handful per k | R_k1 = R_k2 = {H} |
| S | hub sizes | {S, L} | one size |

## 4. Parameters

Classes: OBS observed, DER derived, FIT fitted model, FC forecast, EXT external source, ASM assumption, SCN scenario setting.

| Symbol | Meaning | Unit | Class | Fixture H |
|---|---|---|---|---|
| $w_k$ | design-year billable (cubic) kg of k = base-year billable kg × regional growth g × volume multiplier V; trucks and hubs fill by volume (CN-38) | kg/yr | OBS × FC × SCN | k1 600, k2 300 |
| $n_k$ | design-year shipments of k | shipments/yr | OBS × FC × SCN | k1 60, k2 30 |
| $C^{dir}_k$ | annual courier cost of sending all of k direct (freight model FM1) | BRL/yr | FIT | k1 900, k2 400 |
| $C^{last}_{kh}$ | annual courier cost of k's last leg from hub h (FM1) | BRL/yr | FIT | k1 300, k2 350 |
| $c^{fm}$, $c^{hd}$ | first-mile collection cost and hub handling cost, per parcel (CN-72) | BRL/parcel | ASM (derived) | sum 1.0 |
| $T_{oh}$ | cost of one truck trip o → h = tariff per km × circuity × km(o, h) + loading charge | BRL/trip | EXT × ASM × DER | 50 |
| $Q$, $LF$ | truck payload and planned load factor | kg, share | ASM | Q 500, LF 1.0 (Q·LF = 500) |
| $F_{min}$ | minimum trips per year on an active lane | trips/yr | ASM | 1 |
| $F_s$ | annual fixed cost of a hub of size s (area × rent × 12 + fixed opex) | BRL/yr | EXT × ASM | 100 |
| $K_s$ | annual throughput capacity of a hub of size s, in parcels (CN-76) | parcels/yr | ASM (derived) | 100 |
| $a$ | seller adoption = largest share of each k allowed through hubs | share | SCN | 1 (0.5 in the adoption test) |
| $p_{k0}$, $p_{kh}$ | P(lead time ≤ D) direct and via hub h (transit model TM1) | probability | FIT | k1 0.50 / 0.90, k2 0.80 / 0.95 |
| $\alpha$ | service target = share of shipments delivered within D days (M2 only) | share | SCN | 0.90 and 0.96 in the tests |

## 5. Decision variables

| Variable | Type | Meaning | Fixture H optimum (M1) |
|---|---|---|---|
| $x_{k0}$ | continuous in [0, 1] | share of k sent direct | k1 0, k2 1 |
| $x_{kh}$ | continuous in [0, 1] | share of k routed via hub h | k1 1, k2 0 |
| $y_{hs}$ | binary | 1 if hub h opens at size s | 1 |
| $v_{oh}$ | binary | 1 if the truck lane o → h is active | 1 |
| $t_{oh}$ | continuous ≥ 0 | truck trips per year on lane o → h | 1.2 |

Routing uses shares, not whole commodities. A commodity is a flow of many parcels, so splitting it is physically meaningful, and the adoption (a = 0.5) and service (M2) cases need split flows. Trips are continuous: above the minimum, partial trips are priced proportionally. This is a stated approximation that slightly understates truck cost on lightly loaded lanes, because real trips come in whole numbers.

## 6. Objective (M1)

Minimise total annual logistics cost:

```math
\min\; Z =
\underbrace{\sum_{k} C^{dir}_k\, x_{k0}}_{\text{direct courier}}
+ \underbrace{\sum_{k}\sum_{h \in R_k} \big(C^{last}_{kh} + (c^{fm} + c^{hd})\, n_k\big)\, x_{kh}}_{\text{last leg + first mile + handling}}
+ \underbrace{\sum_{o}\sum_{h} T_{oh}\, t_{oh}}_{\text{linehaul trucks}}
+ \underbrace{\sum_{h}\sum_{s} F_s\, y_{hs}}_{\text{hub fixed cost}}
```

| Term | Pays for | Fixture H at the M1 optimum |
|---|---|---:|
| Direct courier | the share of each commodity still sent direct | 900 × 0 + 400 × 1 = 400 |
| Hub variable cost | last leg, first mile and handling for the share routed via a hub | (300 + 1.0 × 60) × 1 + (350 + 1.0 × 30) × 0 = 360 |
| Linehaul trucks | trips on each active lane | 50 × 1.2 = 60 |
| Hub fixed cost | every hub opened, at its chosen size | 100 × 1 = 100 |
| **Total Z** | | **920** |

Every term is linear in the variables. $C^{dir}_k$ and $C^{last}_{kh}$ are annual totals for the whole commodity, so routing a share $x$ of k costs $x$ times the total. First mile and handling are charged per parcel ($n_k$) because both are derived per parcel (CN-72); trucks and hub capacity use billable kg ($w_k$, CN-38). The objective on its own would route k1 through a closed hub on zero trucks at no cost; the constraints in section 7 rule that out.

## 7. Constraints (M1)

Each constraint is checked against the Fixture H optimum (k1 via H, k2 direct, hub open, 1.2 trips).

### 7.1 Routing

**C1 — every shipment is routed.** Each commodity is split between direct and hub routes, and the shares add up to 1.

```math
x_{k0} + \sum_{h \in R_k} x_{kh} = 1 \qquad \forall k
```

Fixture H: k1 0 + 1 = 1; k2 1 + 0 = 1.

**C2 — seller adoption.** At most a share $a$ of each commodity may use hubs; the rest stays direct.

```math
\sum_{h \in R_k} x_{kh} \le a \qquad \forall k
```

Fixture H: with $a = 1$, 1 ≤ 1 and 0 ≤ 1. With $a = 0.5$ the optimum sends half of each commodity via H: 450 + 180 + 200 + 190 + 50 + 100 = 1,170. Lane kg is 300 + 150 = 450, below 500, so k2's half rides on the minimum trip that k1 already pays for (190 via H against 200 direct).

### 7.2 Hubs

**C3 — one size per site.** A site is opened at most once, at one size. Without it, a site could open at both sizes and add the capacities together.

```math
\sum_{s} y_{hs} \le 1 \qquad \forall h
```

Fixture H: one size, $y = 1 \le 1$.

**C4 — hub capacity.** Throughput through a hub, in parcels (CN-76), cannot exceed the capacity of the size opened. A closed hub has zero capacity, so no flow can pass through it.

```math
\sum_{k} n_k\, x_{kh} \le \sum_{s} K_s\, y_{hs} \qquad \forall h
```

Fixture H: 60 × 1 + 30 × 0 = 60 ≤ 100 × 1 parcels.

**C5 — valid inequality.** A commodity can use a hub only if the hub is open.

```math
x_{kh} \le \sum_{s} y_{hs} \qquad \forall k,\; h \in R_k
```

Fixture H: $x_{k1,H} = 1 \le 1$; $x_{k2,H} = 0 \le 1$.

C5 does not change the optimal solution: C4 already blocks flow through a closed hub. It tightens the LP relaxation that CBC solves first. With C4 alone the relaxation can set $y = 60 / 100 = 0.6$ and pay 60 of the 100 fixed cost; C5 forces $y \ge x_{k1,H} = 1$. A tighter bound means fewer branch-and-bound nodes.

### 7.3 Linehaul trucks

By hand, trips on a lane were $\max(\text{kg} / (Q \cdot LF),\; F_{min})$. A MILP cannot use $\max$ directly, so C6 and C7 state two lower bounds; trips cost money in the objective, so the solver sets $t_{oh}$ to the larger of the two.

**C6 — truck capacity.** Trips must carry all kg routed from origin o to hub h.

```math
Q \cdot LF \cdot t_{oh} \ge \sum_{k \in K_o} w_k\, x_{kh} \qquad \forall o, h
```

Fixture H: 500 × 1.2 = 600 ≥ 600 × 1 + 300 × 0 = 600.

**C7 — minimum frequency.** An active lane runs at least $F_{min}$ trips per year, however little it carries.

```math
t_{oh} \ge F_{min}\, v_{oh} \qquad \forall o, h
```

Fixture H: 1.2 ≥ 1 × 1. In the adoption case ($a = 0.5$) the lane carries 450 kg, C6 needs only 0.9 trips, and C7 raises it to 1.

**C8 — no flow on an inactive lane.** Kg can move from o to h only if the lane is switched on. The multiplier is the total kg leaving origin o, the smallest value that never cuts off a feasible flow.

```math
\sum_{k \in K_o} w_k\, x_{kh} \le \Big(\sum_{k \in K_o} w_k\Big)\, v_{oh} \qquad \forall o, h
```

Fixture H: 600 ≤ 900 × 1. Without C8 the solver could leave $v_{oh} = 0$, skip the minimum trip and price a lightly used lane at a fraction of a trip, which would flatter hubs at low volume.

**C9 — a lane needs an open hub.**

```math
v_{oh} \le \sum_{s} y_{hs} \qquad \forall o, h
```

Fixture H: 1 ≤ 1. C4 already blocks flow through a closed hub; C9 also stops a lane being switched on towards a closed hub and tightens the LP relaxation.

### 7.4 Variable domains and forced scenarios

```math
x_{k0},\, x_{kh} \in [0, 1], \qquad t_{oh} \ge 0, \qquad y_{hs},\, v_{oh} \in \{0, 1\}
```

Forced scenarios fix $y_{hs}$ before solving. Forcing H closed in Fixture H ($y = 0$) sets C4's capacity to 0 and C9's lane to 0, so everything goes direct: objective 1,300, equal to M0. That equality is identity check 7 in section 9.

## 8. M0 and M2

### 8.1 M0 — status quo

No solver. Every commodity goes direct ($x_{k0} = 1$ for all k).

```math
Z_{M0} = \sum_{k} C^{dir}_k, \qquad \text{service}_{M0} = \frac{\sum_k n_k\, p_{k0}}{\sum_k n_k}
```

Fixture H: $Z_{M0}$ = 900 + 400 = 1,300; service = (60 × 0.50 + 30 × 0.80) / 90 = 0.600. On the real data, M0 is reconciled against observed freight paid and the observed on-time share.

### 8.2 M2 — service frontier

M2 is M1 plus one constraint: at least a share $\alpha$ of all shipments must arrive within D days.

**C10 — service floor.**

```math
\sum_{k} n_k \Big(p_{k0}\, x_{k0} + \sum_{h \in R_k} p_{kh}\, x_{kh}\Big) \ge \alpha \sum_{k} n_k
```

Fixture H:

- The M1 optimum delivers (60 × 0.90 + 30 × 0.80) / 90 = 0.867.
- **α = 0.90** needs 81 on-time shipments against 78. Moving a share z of k2 to H adds 30 × (0.95 − 0.80) × z = 4.5z, so z = 2/3. Lane kg becomes 600 + 200 = 800, i.e. 1.6 trips. Cost = 400/3 + 360 + 380 × 2/3 + 50 × 1.6 + 100 = **926.67**, so the tighter promise costs 6.67 more than M1.
- **α = 0.96** cannot be met: with every commodity on its fastest route the best share is (60 × 0.90 + 30 × 0.95) / 90 = 0.917. The result is **Infeasible** and is reported with no cost.

M2 is swept over α for each chosen D to trace the cost–service frontier.

**Transit variant (CN-83).** $p_{k0}$ and $p_{kh}$ use the design-year transit location, which carries the June-to-July 2018 speed-up one more month (trend φ = 1). `hubnet no-speedup` rebuilds them with φ = 0 (transit held at the July 2018 level, re-derived from the stored month effects) and re-runs M0 (S00), M1 (S01) and M2 (S08 and the SW9 frontier). The M1 objective and constraints contain no $p$, so S00 and S01 must keep their cost to the cent and their hubs; the run checks this and fails otherwise. Only the service shares, the S08 floor and the M2 results may move.

**Delivery days and tonne-km of a solution (CN-84).** `hubnet kpis` adds two KPIs to every solved scenario case of the latest PASS `scenarios` and `no-speedup` runs, without solving again. It rebuilds each case's route options (same parameters, same transit φ) and joins the stored flows $f_r$ (shipments on route r).

- **K29, mean purchase-to-delivery days.** For one service parcel j on route r, days = handoff$_j$ + $\tau_r$ + E[T], where T = max(exp($\mu_{jr}$ + e), $t_{min}$) and e is drawn evenly from the N stored transit residuals — the same distribution that gives $p_{kr}$. With residuals sorted and i = the number of residuals at or below ln $t_{min}$ − $\mu$:

```math
E[T] = \frac{1}{N}\Big(e^{\mu} \sum_{j > i} e^{r_j} + i\, t_{min}\Big), \qquad \text{K29} = \frac{\sum_r f_r\, \bar d_r}{\sum_r f_r}
```

  with $\bar d_r$ the parcel-weighted mean days of route r.
- **K30, tonne-km and average haul.** Route km: direct = kg-weighted mean of the parcels' seller-to-customer great-circle km × circuity; via hub h = linehaul road km (origin gateway to h) + hub-to-CEP3 great-circle km × circuity. The first mile from the seller to the gateway is not modeled and not counted. With actual kg $w_r$ = $f_r$ × (actual kg per shipment of k): tonne-km = $\sum_r w_r\, km_r$ / 1000; average haul = $\sum_r w_r\, km_r / \sum_r w_r$.
- **Proof that the rebuild is the solved network.** For every case, $\sum_r f_r$ must equal the stored shipments (relative 1e-6) and $\sum_r f_r\, p_{rD} / \sum_r f_r$ must equal the stored service share at every D (absolute 1e-6). Any miss fails the run.

## 9. Solver, status and identity checks

**Solver.** PuLP 2.9.0 with CBC (`pulp.PULP_CBC_CMD`), one thread, fixed seed, relative gap 1e-4, time limit from config. Every solve records the PuLP status, the solution status and the achieved gap.

**Status rules.**

- Only a proven-optimal solve is `Optimal`.
- A time-limited incumbent is `Feasible (gap g)` and is labelled as such.
- `Infeasible`, `NotSolved` and `Error` rows carry no cost and no KPIs. They are never plotted or reported as values.

**Identity checks** run after every `Optimal` or `Feasible` solve. A failure raises `SolutionCheckError`.

1. Objective = direct + last leg + first mile + handling + linehaul + fixed (relative tolerance 1e-6).
2. Route shares sum to 1 for every k (C1, tolerance 1e-6).
3. Hub throughput ≤ capacity of the chosen size; no flow via an unopened hub; no flow on an inactive lane.
4. Trips ≥ kg / (Q · LF), and trips ≥ $F_{min}$ on every active lane.
5. Binaries within 1e-6 of 0 or 1.
6. M2 only: the service floor C10 holds.
7. M1 with every $y$ forced to 0 costs exactly M0.

## 10. Known-answer tests (Fixture H)

| Test | Case | Expected |
|---|---|---|
| `test_m0` | all direct | 1,300; service 0.600 |
| `test_m1_opens_hub` | M1, a = 1 | hub open; k1 via H, k2 direct; 1.2 trips; 920 |
| `test_forced_closure` | M1, y forced to 0 | everything direct; 1,300 |
| `test_adoption_half` | M1, a = 0.5 | k1 and k2 each 50% via H; 1 trip; 1,170 |
| `test_m2_service` | M2, α = 0.90 | k2 hub share 2/3; 1.6 trips; 926.67 |
| `test_m2_infeasible` | M2, α = 0.96 | `Infeasible`; no cost |
| `test_capacity_binds_in_parcels` | M1, capacity 50 parcels | 5/6 of k1 via H; 360 × 5/6 + 900 / 6 + 50 + 100 + 400 = 1,000 |

All seven values were worked by hand and re-solved from this exact formulation with PuLP 2.9.0 and CBC on Dec 2, 2026 (the capacity case was added with CN-76). The Phase 8 model tests assert them.

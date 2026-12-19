# Assumptions ledger

Every network-model input that does not come from the Olist data, with its value, test range, source and the sweep
or check that tests it. Values are the ones stored with the inputs run (run 883, `model_param_snapshot`) and the
sources are those in `config/parameters.yaml`; `tests/unit/test_docs_scenarios.py` rebuilds both tables below from
those two places.

## Classes

| Class | Meaning |
|---|---|
| EXT | External published value: a regulation, an official statistic, a market report or a published study |
| ASM | Analyst assumption: no public source fits, so the value is chosen, given a low–high range, and tested |
| CFG | Run setting (solver, seed, source runs): changes how the model runs, not what it assumes; not listed here |

## Parameters

| Parameter | Class | Value | Low | High | Unit | Tested by | Source or reason |
|---|---|---|---|---|---|---|---|
| `firstmile.axles` | ASM | 2 | 2 | 2 | axles | SW7 | Light 2-axle collection truck |
| `firstmile.parcels_per_route` | ASM | 300 | 150 | 600 | parcels/route | SW7 | Parcels collected per daily route |
| `firstmile.route_km_per_day` | ASM | 120 | 60 | 200 | km/day | SW7 | Collection route from sellers to the hub, priced with the ANTT table |
| `hub.area_m2_l` | ASM | 15,000 | 15,000 | 15,000 | m2 | SW2 | Large hub; Mercado Livre cross-docks are 50,000 m2 at national scale |
| `hub.area_m2_s` | ASM | 5,000 | 5,000 | 5,000 | m2 | SW2 | Small hub; condominium module sizes |
| `hub.dwell_hours` | ASM | 12 | 6 | 24 | h | not swept (hub-route days) | Cross-docks turn freight within the day |
| `hub.fixed_staff_fte_l` | ASM | 12 | 6 | 24 | FTE | SW2 | Management, security, admin for a large hub |
| `hub.fixed_staff_fte_s` | ASM | 6 | 3 | 12 | FTE | SW2 | Management, security, admin for a small hub |
| `hub.handling_parcels_per_worker_day` | ASM | 300 | 150 | 875 | parcels/worker-day | SW7 | High = Mercado Livre Cajamar automated level (~875); manual sorting lower |
| `hub.occupancy_addon_share` | ASM | 0.2 | 0.1 | 0.3 | share of rent | SW2 | Condominium fee + IPTU; listing R$ 6 on R$ 30 rent; ILOS occupancy ~half of storage cost |
| `hub.operating_days_per_year` | ASM | 300 | 250 | 360 | days/yr | not swept (capacity) | Cross-dock operating calendar |
| `hub.rent` | EXT | 20.3616 (national) |  |  | R$/m2/month (base-year) | SW2, DM1 | D7: Colliers Q3 2017 national asking rent; low/high = cheapest/most expensive state |
| `hub.throughput_parcels_per_m2_day` | ASM | 2 | 1 | 4 | parcels/m2/day | not swept (capacity) | Below Mercado Livre Cajamar automated level (~3-4: >50,000 m2, 150-200k deliveries/day) |
| `labor.employer_charge_rate` | EXT | 0.7 | 0.37 | 1.03 | share of salary | SW2, SW7 | Senado TD 288: 25.82%-102.60%; ~37% statutory minimum (Lucro Presumido/Real) |
| `labor.minimum_wage_brl_month` | EXT | 954 | 954 | 954 | R$/month | SW2, SW7 | Brazil minimum wage 2018 (Decreto 9.255/2017) |
| `labor.wage_to_minimum_ratio` | ASM | 1.22 | 1 | 1.5 | ratio | SW2, SW7 | Logistics assistant: 2026 CAGED average R$ 1,975.03 / 2026 minimum R$ 1,621 |
| `labor.workdays_per_month` | ASM | 22 | 20 | 26 | days/month | SW7 | Standard working month |
| `linehaul.axles` | ASM | 5 | 5 | 6 | axles | SW3 | Tractor 4x2 + 3-axle box semi-trailer (2S3), common general-cargo combination; ANTT rate is per axle |
| `linehaul.circuity` | EXT | 1.23 | 1.12 | 1.35 | road km per great-circle km | SW8 | Ballou, Rahardja & Sakai (2002) Brazil 1.23 (SD 0.11); high = Brazilian study 1.345 under 891 km |
| `linehaul.driving_hours_per_day` | EXT | 10 | 8 | 12 | h/day | not swept (hub-route days) | Lei 13.103/2015 art. 235-C: 8 h + up to 2 h overtime (4 h by collective agreement) |
| `linehaul.empty_return_share` | ASM | 1 | 0.38 | 1 | share of trips | SW3 | Olist flows run one way (out of SP); low = industry estimate of ~38% empty running (weak source) |
| `linehaul.load_factor` | ASM | 0.7 | 0.5 | 0.9 | share of truck capacity | SW4 | No public source for parcel linehaul cube use; swept by SW4 |
| `linehaul.speed_kmh` | EXT | 65 | 50 | 70 | km/h | not swept (hub-route days) | ESALQ-LOG/USP technical report 2 for ANTT: median 65 km/h for 5+ axles |
| `linehaul.tariff` | EXT | table |  |  | R$/km/axle by distance band (base-year) | SW3, S05 | D6: ANTT Resolucao 5.820/2018 general cargo |
| `linehaul.trailer_volume_m3` | EXT | 90 | 80 | 100 | m3 | SW4 | Box semi-trailer, internal 13.62 x 2.46 x 2.70 m, 90 m3, payload 31,400 kg (DSV Brazil trailer specs) |
| `network.candidate_threshold_share` | ASM | 0.005 | 0 | 0.005 | share of national kg | candidate check | Spec 13: candidate states >= 0.5% of base-year kg; check at 0% |
| `network.departures_per_week` | ASM | 3 | 1 | 6 | departures/week | SW6, S09 | Minimum departures on an active lane; SW6 grid |
| `network.l_max_km` | ASM | 1,200 | 600 | 1,500 | km | pruning check | Spec 13 max hub-to-customer great-circle distance; CN-77: 600 failed the pruning check at V=100 (Salvador hub hidden); 1200 is the first level whose check at 1500 passes; low = original spec value |
| `network.rho` | ASM | 1.9 | 1.3 | 2.2 | ratio | pruning check | Spec 13 max detour ratio via hub; CN-77: raised with l_max_km; pruning check at 2.2; low = original spec value |
| `parcel.cubic_divisor_cm3_per_kg` | EXT | 6,000 | 6,000 | 6,000 | cm3/kg | fixed (Correios rule) | Correios/IATA cubic-weight divisor 6000 (166.7 kg per m3) |

`hub.rent` and `linehaul.tariff` are read from reference tables in `sql/30_ref`. Rent is Colliers' Q3 2017 national
asking rent; the cheapest and most expensive states give the range. The tariff is the ANTT Resolução 5.820/2018
general-cargo minimum price per km per axle, by distance band. One national rent applies to every hub city.

**How the "Tested by" column reads.**

- **Sweeps (SW) and scenarios (S)** are described in [scenario_design.md](scenario_design.md). A sweep that scales a
  cost (SW2 hub fixed cost, SW3 trip cost, SW7 first mile and handling) tests every input inside that cost at once.
- **Pruning check and candidate check.** S01 is solved again with these inputs at their loosest values.
- **Not swept (capacity).** These inputs only set hub capacity, and capacity never binds: the highest hub use in
  any 100× scenario is 80.2%.
- **Not swept (hub-route days).** These inputs move only the delivery days of hub routes. They change M1's service
  figures but not its costs or hubs; they can change M2's choices. The trend step in delivery days is tested
  separately by run 858 (no further speed-up).
- **Fixed.** The cubic divisor is the carriers' published rule.

## Derived inputs

| Derived input | Value | How it is built |
|---|---|---|
| Small hub (S): fixed cost a year | R$ 1,608,492 | 5,000 m²; capacity 3,000,000 parcels a year |
| Large hub (L): fixed cost a year | R$ 4,683,016 | 15,000 m²; capacity 9,000,000 parcels a year |
| Hub handling per parcel | R$ 0.30 | one loaded worker-day ÷ parcels per worker-day |
| First mile per parcel | R$ 1.00 | one ANTT-priced collection route ÷ parcels per route |
| Truck payload | 15,000 billable kg | trailer volume ÷ cubic divisor; load factor applied on top |
| Minimum trips on an active truck lane | 156 a year | departures a week × 52 |
| Candidate hubs | 18 | top customer city of each state that receives at least 0.5% of base-year kg |

A hub's fixed cost is rent × area × 12, plus the occupancy add-on, plus fixed staff. A loaded worker costs the
minimum wage × the wage ratio × (1 + employer charges). Truck trip cost is the ANTT rate × road km × axles. With
`linehaul.empty_return_share` = 1 every trip is priced as a round trip, because Olist's flows run one way, out of
São Paulo.

## Price basis

Rent and the ANTT tariff (also used for first-mile routes) are converted with IPCA into base-year reais: the
average price level of Aug 2017 – Jul 2018 (`sql/30_ref/32_ref_price_index.sql`). The minimum wage (R$ 954,
January 2018) is used as is; January 2018 prices were within 0.2% of the base-year average. Parcel freight
stays at the level customers paid in June – July 2018 ([freight_model.md](freight_model.md)). By IPCA, prices
then were 2.3% above the base-year average. That gap is small next to the sweeps, which move each
cost by 25% or more.

## Modelling assumptions

| Assumption | Why | Tested by |
|---|---|---|
| Freight paid by customers stands in for what carriers charge | Carrier rates are not public; Olist's freight is the only observed parcel price | SW5 (0.6× to 1.4×), S04 |
| Each flow goes direct or through exactly one hub | Scope of the question: does one cross-dock stop pay? | — |
| Origins grouped by seller state at a gateway; destinations by 3-digit postcode (CEP3) | Keeps the model a manageable size; all 5,675 base-year flows are kept | — |
| Candidate hubs: the top customer city of each state with at least 0.5% of base-year kg | Spec Sec. 13: limits candidates to states with real volume | Candidate check (0%) |
| A hub serves customers within 1,200 km, on routes at most 1.9 × the direct distance | Removes long detours before solving (spec Sec. 13; values raised in CN-77) | Pruning check (1,500 km, 2.2) |
| Every flow grows by its region's forecast; 100× scales all flows alike | Keeps the observed shape of the network while testing scale | S02, S03; SW1 |
| An active truck lane runs at least 3 departures a week | Gives every active lane a regular service | SW6, S09 |
| Delivery days on a hub route = seller handoff + time through the hub + last-leg transit, with the 2018 speed-up carried one step forward | See [transit_model.md](transit_model.md) | Run 858 |
| All costs are per year at the prices above; no inflation is projected into the design year | Options are compared at one set of prices | SW2, SW3, SW5, SW7 |

Limitations that follow from these assumptions are collected in [limitations.md](limitations.md).

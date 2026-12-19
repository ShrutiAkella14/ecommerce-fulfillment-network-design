# Decision log

Every change made to the frozen design (Phase 2 specification), with its date and reason. The design was frozen
before any code was written; after that, nothing in it changed without a numbered change note (CN). I approved each
change before it was built. The AI assistant proposed and drafted most of them, usually with the measurement that
made the change necessary (see [ATTRIBUTION.md](../ATTRIBUTION.md)).

A change note records a departure from the written plan. Decisions the plan left open (values for a scenario, the
choice of external sources) are listed after the change notes. `tests/unit/test_docs_decision_log.py` checks that
every change note from CN-01 to CN-85 appears here once, in order, and that every CN cited elsewhere in the
documentation is listed.

## Phase 4: environment, raw data, geolocation, reference data (Nov 24–25, 2026)

| CN | Date | Decision | Reason |
|---|---|---|---|
| CN-01 | 2026-11-24 | PostgreSQL fixed at 17.12 | One version across documents |
| CN-02 | 2026-11-24 | Virtual environment built from Anaconda's Python 3.12.4 | Same 3.12 series, no second interpreter; CI uses 3.12 with the pinned files |
| CN-03 | 2026-11-24 | `requirements-lock.txt` added (full freeze) | Transitive dependencies would otherwise float |
| CN-04 | 2026-11-24 | `.env` uses the standard `PG*` names; environment values take priority | Native to libpq/psycopg; works in CI |
| CN-05 | 2026-11-24 | Role `hubnet` owns the database and schemas; locale C; PUBLIC access revoked | Least privilege; deterministic sorting |
| CN-06 | 2026-11-24 | Always name the solver explicitly (CBC) | Several solvers were installed and can return different optimal ties. Superseded by CN-80 (HiGHS) |
| CN-07 | 2026-11-24 | `.gitattributes`: LF line ends for text | Byte-identical outputs on Windows and Linux |
| CN-08 | 2026-11-24 | Raw data in `data/raw/`, git-ignored; repository outside OneDrive | Licensed data is never committed; the repository is kept outside OneDrive |
| CN-09 | 2026-11-24 | The command line lists only commands that exist | No advertised-but-broken commands (a version-1 error) |
| CN-10 | 2026-11-24 | Schemas created by `sql/00_schemas.sql`, re-run by every build | One source of truth |
| CN-11 | 2026-11-24 | Raw-file check R03 reads `config/raw_files.yaml` | Parsing a Markdown table is brittle |
| CN-12 | 2026-11-24 | Row check R01 counts CSV records, not lines | Review texts contain quoted line breaks |
| CN-13 | 2026-11-24 | Raw tables carry source file, row number and load time | Row-level lineage without extra code |
| CN-14 | 2026-11-24 | Data-quality result table deferred, then built in step 4 (see CN-27) | Needed the stg layer first |
| CN-15 | 2026-11-24 | Only the command line prints; library modules log | Keeps presentation apart from logic |
| CN-16 | 2026-11-24 | Missing postcode locations fall back to the 3-digit zone median, then the state median (D1) | 161 of 162 missing prefixes have a zone neighbour; city names are too dirty to use |
| CN-17 | 2026-11-24 | Exact duplicate geolocation rows removed before medians (D2) | 261,831 duplicates (26%) would weight some points twice |
| CN-18 | 2026-11-24 | Postcodes whose points spread over 50 km (P95) are flagged (D3) | 131 used prefixes are too spread out to locate reliably |
| CN-19 | 2026-11-24 | A seller's state comes from its postcode location, not the typed state (D4) | 49 sellers' typed state disagrees with their location |
| CN-20 | 2026-11-24 | Model fits exclude shipments with a fallback or flagged location; flows keep them; gate: at least 99% exact at both ends | Fits need reliable distances; totals must stay complete (measured 99.50%) |
| CN-21 | 2026-11-24 | Geolocation reads postcodes from the stg layer, not raw | Each layer reads only from the layer below |
| CN-22 | 2026-11-24 | City names not normalised | No city fallback after CN-16 |
| CN-23 | 2026-11-24 | Database tests live in `tests/sql` and skip when no database is reachable | The offline suite runs anywhere |
| CN-24 | 2026-11-24 | Payment-versus-freight check corrected to exact decimals; money stored as `numeric`, never float | The original profile compared float sums and miscounted orders on the one-cent boundary |
| CN-25 | 2026-11-24 | The typed seller state is stored as `stated_state`; two missing-date flags added | Prevents accidental use of the typed state; flags cover every missing date |
| CN-26 | 2026-11-24 | Shipping limits over 60 days after purchase are flagged and left out of the dispatch KPI | 10 of 100,010 shipments; implausible as a dispatch promise |
| CN-27 | 2026-11-24 | Audit log: every check run stored with its commit, expected value and status; failures stored before the error | Every dashboard number traces to a logged, passing check run |
| CN-28 | 2026-11-24 | Raw rebuild drops tables with CASCADE | A check view depends on raw tables |
| CN-29 | 2026-11-24 | Run end time uses `clock_timestamp()` | `now()` returns the transaction start, so durations read 0 s; the two affected log rows were left as recorded |
| CN-30 | 2026-11-25 | Every rebuild DROP ends in CASCADE, enforced by a test | A second build on an existing database failed |
| CN-31 | 2026-11-25 | Reference data stored as SQL `VALUES` files, each row with its source | Small, reviewable, rebuilt by the same command |
| CN-32 | 2026-11-25 | Money in base-year reais using IPCA (D5) | Matches the period of Olist's freight values. The base year moved with CN-68 |
| CN-33 | 2026-11-25 | Truck cost from ANTT Resolução 5.820/2018, loading charge 0, empty return priced on the doubled band (D6) | The 2018 table includes loading and has no separate loading coefficient |
| CN-34 | 2026-11-25 | One national warehouse rent; every observation stored with its source (D7) | Regional rent data are patchy; SW2 covers the uncertainty |
| CN-35 | 2026-11-25 | One check view per layer, combined into one; log table changed only by idempotent `ALTER` | Adds layers without touching Python; the log is never recreated |
| CN-36 | 2026-11-25 | Paste-integrity protocol: every file verified by fingerprint and line counts before commit | A long paste was silently scrambled once; the build caught it |
| CN-37 | 2026-11-25 | Parameters in their own module; scenario files added with the phases that use them | Smaller, testable modules |
| CN-38 | 2026-11-25 | Truck capacity in billable (cubic) kg: 15,000 kg per trailer | Parcels fill a trailer by volume long before its weight limit |
| CN-39 | 2026-11-25 | Hub handling, first-mile and fixed costs derived from listed inputs, not typed | No public cross-dock cost benchmark exists; every cost traces to inputs with ranges |
| CN-40 | 2026-11-25 | `parameters.yaml` points at reference tables instead of copying their values | No number stored twice |

## Phase 5: SQL core layer and marts (Nov 25, 2026)

| CN | Date | Decision | Reason |
|---|---|---|---|
| CN-41 | 2026-11-25 | Products record separately whether weight and dimensions are observed or filled in | A product can have observed dimensions and an estimated weight |
| CN-42 | 2026-11-25 | Lateness measured on calendar dates, as signed days against the promise | Counting same-day deliveries as late would overstate the late rate |
| CN-43 | 2026-11-25 | A duration is blank when either timestamp is missing or out of order | Impossible durations are never averaged |
| CN-44 | 2026-11-25 | Delivered = status delivered **and** a delivery date | 7 delivered orders have no date |
| CN-45 | 2026-11-25 | Every shipment has a distance (`NOT NULL`) | Zero or missing distances were a version-1 error |
| CN-46 | 2026-11-25 | All 27 states kept as hub candidates in SQL; the 0.5% threshold applied from `parameters.yaml` | One source for the threshold |
| CN-47 | 2026-11-25 | Checks report deviations, so PASS = 0; money gaps in cents, weight gaps in grams | One convention for every check |
| CN-48 | 2026-11-25 | Exception lanes: at least 30 shipments, freight per kg at or above P90 and late rate at or above P75 | The specification left the late threshold open; both thresholds are shown |
| CN-49 | 2026-11-25 | Freight bands by distance × weight, not distance × same state | Freight per kg depends strongly on parcel weight |
| CN-50 | 2026-11-25 | Business queries grouped in four files; audit views built after the dq tables | A fresh database would otherwise fail |
| CN-51 | 2026-11-25 | A month is flagged as censored when late orders could not yet have arrived | Marks months the data ends too early to judge |

## Phase 6: freight, transit and demand models (Nov 25 – Dec 1, 2026)

| CN | Date | Decision | Reason |
|---|---|---|---|
| CN-52 | 2026-11-25 | Freight-model distance floor of 5 km | ln(0) is undefined and freight per kg is flat below 20 km |
| CN-53 | 2026-11-25 | Parcels paying under R$ 1 left out of the freight fit | 57 parcels (0.06%) priced as promotions, not shipping |
| CN-54 | 2026-11-25 | ln(items) replaces items in the freight model | The linear term priced 15–21-item parcels at up to 98× what was paid |
| CN-55 | 2026-11-25 | Price level separated from shape; validation one month ahead | Prices stepped up in March and June 2018; one fit over all months mixed old and new prices |
| CN-56 | 2026-11-25 | Design-year freight level = the level of the final fit window | The latest price regime |
| CN-57 | 2026-11-25 | Freight gate (c): a region or distance band with ≥ 5% of spend fails beyond ±10% | Fixed before the test |
| CN-58 | 2026-11-25 | Distance elasticity varies by range (hinges at 100, 300, 1,000 km) | Lets the price curve bend while staying continuous |
| CN-59 | 2026-11-25 | Freight model refitted on a rolling 3-month window | The only pre-declared window passing all three gates |
| CN-60 | 2026-11-25 | Model results stored in schema `model`, every row tagged with its run | History survives rebuilds; every number traces to a run |
| CN-61 | 2026-11-25 | A run that fails a gate is stored, marked FAIL and exits non-zero; later steps read only the latest PASS run | Failures stay on record and cannot be used by mistake |
| CN-62 | 2026-12-01 | Executed notebooks git-ignored | Untracked files would mark every run as built on uncommitted code |
| CN-63 | 2026-12-01 | Transit model gets month effects and the same rolling, one-month-ahead validation | Deliveries got faster through 2018 |
| CN-64 | 2026-12-01 | Transit gates set before any result | Pass/fail cannot be tuned to the result |
| CN-65 | 2026-12-01 | Transit trend carried one step forward; the strength φ chosen by a rule fixed in advance | Carries the 2018 speed-up without extrapolating it |
| CN-66 | 2026-12-01 | Transit result tables, with the CN-61 failure rule | Same storage pattern as freight |
| CN-67 | 2026-12-01 | Data cut off at Jul 31, 2018 for every time-based model | August 2018 is incomplete, unevenly by region |
| CN-68 | 2026-12-01 | Base year Aug 2017 – Jul 2018; design year Aug 2018 – Jul 2019 | The last 12 complete months after CN-67 |
| CN-69 | 2026-12-01 | Analysis window Jan 2017 – Jul 2018 | One definition of complete months everywhere |
| CN-70 | 2026-12-01 | Demand band from each method's own 3-month-ahead error, not the range across methods | A method shown to be worse than naive would otherwise set the high case |
| CN-71 | 2026-12-01 | Forecast result tables; the database refuses a forecast trained on its own target month | Leakage is impossible to store |

## Phase 8: network optimization (Dec 2, 2026)

| CN | Date | Decision | Reason |
|---|---|---|---|
| CN-72 | 2026-12-02 | First mile and hub handling charged per parcel, not per kg | Both costs are per parcel; a national average kg would misprice heavy and light flows |
| CN-73 | 2026-12-02 | Rules for flows the freight model cannot price directly (one flow; regions without a coefficient, flagged) | Every flow gets a price, and every gap is counted |
| CN-74 | 2026-12-02 | A flow with no seller handoff uses its state's median handoff (flagged) | 7 flows; 0.18% of parcels |
| CN-75 | 2026-12-02 | Four companion tables store every network input | Every input number traces to a stored row |
| CN-76 | 2026-12-02 | Hub capacity in parcels; trucks stay in billable kg | Converting capacity to kg would bring back the distortion CN-72 removed |

## Phase 9: scenarios and sensitivity (Dec 3–4, 2026)

| CN | Date | Decision | Reason |
|---|---|---|---|
| CN-77 | 2026-12-03 | Route pruning loosened to 1,200 km and a 1.9 detour ratio | At 600 km the pruning check failed at 100× and hid the Salvador hub |
| CN-78 | 2026-12-03 | Mean delivery days and tonne-km deferred to Phase 11 | They need route data not yet stored; never estimated meanwhile |
| CN-79 | 2026-12-03 | Guard on CBC for the service-floor model: warm start and a hard stop that records NotSolved | CBC ignored its time limit on M2 |
| CN-80 | 2026-12-04 | HiGHS replaces CBC for every solve; CBC kept as a cross-check | CBC froze on M2; HiGHS solved it in about 30 s and matched CBC everywhere else |

## Phase 10: testing and validation (Dec 5, 2026)

| CN | Date | Decision | Reason |
|---|---|---|---|
| CN-81 | 2026-12-05 | End-to-end test split: planted defects in synthetic data, plus a full rebuild from the real files compared table by table | Many checks pass only at real Olist counts, so a synthetic end-to-end run would prove little |
| CN-82 | 2026-12-05 | Database triggers refuse result rows under an unsolved case | Closes the last path by which an infeasible case could show a cost |
| CN-83 | 2026-12-05 | "No further speed-up" variant: the transit trend step removed, run on its own | Tests whether service results depend on the 2018 speed-up continuing |
| CN-84 | 2026-12-05 | Mean delivery days and tonne-km computed from stored flows, with no re-solve | Implements CN-78; the recomputed service shares must equal the stored ones |

## Phase 13: documentation (Dec 18, 2026)

| CN | Date | Decision | Reason |
|---|---|---|---|
| CN-85 | 2026-12-18 | This decision log added to the documentation | Shows who decided what, when and why |

## Decisions the plan left open

| When | Decision | Where it is described |
|---|---|---|
| Nov 25, 2026 | External sources for prices, trucks, hubs and labour (D5–D10) | [assumptions_ledger.md](assumptions_ledger.md) |
| Nov 25, 2026 | Freight weight basis: actual kg, because it beat billable kg on the holdout | [freight_model.md](freight_model.md) |
| Dec 3, 2026 | 100× as the stress-test volume (2 × the first volume at which a hub opens), fixed before any stress scenario | [scenario_design.md](scenario_design.md) |
| Dec 3, 2026 | S08 target (+5 points within 10 days) and S09 frequency (5 departures a week) | [scenario_design.md](scenario_design.md) |
| Dec 12, 2026 | Frozen run set (`config/final_runs.yaml`) and the export of model tables and aggregate marts | [architecture.md](architecture.md) |
| Phase 12 (Dec 2026) | Dashboard reads only the frozen runs, through a read-only login | [architecture.md](architecture.md) |
| Dec 18, 2026 | How AI assistance is disclosed | [ATTRIBUTION.md](../ATTRIBUTION.md) |

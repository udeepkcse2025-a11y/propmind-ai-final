# Recurring Issue Detection Scenarios (`backend/tests/test_qa_scenarios.py`)

31 deterministic scenarios executed against the real PostgreSQL database using mocked normalizer outputs (`_DictNormalizer`) to verify positive grouping, negative separation, topology honesty, and idempotency.

---

## Positive Cases (Expected: 1 Cluster Created, Idempotent on Re-run)

| ID | Scenario | Topology Linked | Initial Result | After Fix | Notes |
| :--- | :--- | :---: | :---: | :---: | :--- |
| S01 | Kitchen pipe leak across 2 flats | No | PASS | PASS | Unverified topology warning preserved |
| S02 | Kitchen sink leak + pipe leak sharing symptom `pipe_leak` | No | PASS | PASS | Live regression case |
| S03 | Bathroom drain block/slow/backflow across 3 floors | Yes (`DRAINAGE_STACK`) | PASS | PASS | `infrastructure_group_id` populated |
| S04 | Tamil + English drainage complaints | No | PASS | PASS | Multilingual cross-unit grouping |
| S05 | Telugu + Hindi drainage complaints | No | PASS | PASS | Multilingual cross-unit grouping |
| S06 | Malayalam + English pipe leak | No | PASS | PASS | Multilingual cross-unit grouping |
| S07 | `PLUMBING` backflow + `DRAINAGE` blockage | No | PASS | PASS | Compatible water/drain categories |
| S08 | Low water pressure across 3 flats | Yes | PASS | PASS | Explicit stack link verified |
| **S09** | **Ceiling seepage (`PLUMBING` + `STRUCTURAL`)** | **No** | **FAIL (False Negative)** | **PASS** | **Bug found & fixed in `issue_detection.py`: allowed `STRUCTURAL` category for `seepage` family** |
| S10 | Corridor switchboard power trip (2 flats) | No | PASS | PASS | Same electrical family |
| S11 | Lift vibration + lift stuck (2 flats) | No | PASS | PASS | Same `lift_operation` family |
| S12 | Corridor cleaning issue (2 flats) | No | PASS | PASS | Same area & family |
| S13 | Parking gate security issue (2 flats) | No | PASS | PASS | Same area & family |
| S14 | Balcony drain blockage + slow drain (2 flats) | No | PASS | PASS | Same area & family |
| S15 | Living room wall crack (2 flats) | No | PASS | PASS | Same area & family |

## Negative / Edge Cases (Expected: 0 Clusters Created)

| ID | Scenario | Result | Outcome |
| :--- | :--- | :---: | :--- |
| S16 | Same complaint repeated twice by 1 unit | PASS | Correctly excluded (< 2 distinct units) |
| S17 | Kitchen tap leak vs bathroom drain blockage | PASS | Different area & family |
| S18 | Kitchen tap leak vs kitchen drain blockage | PASS | Different family (`fixture_leak` vs `drainage_flow`) |
| S19 | Electrical trip vs plumbing leak (same area) | PASS | Different category & family |
| S20 | Bathroom drain vs balcony drain | PASS | Different area |
| S21 | Generic `"water"` / `"other"` keyword only | PASS | `issue_family` unknown → excluded |
| S22 | One complaint 45 days old, one 1 day old | PASS | Outside 30-day rolling window |
| S23 | Both complaints 50–60 days old | PASS | Outside 30-day rolling window |
| S24 | Single complaint only | PASS | < 2 distinct units |
| S25 | Incompatible category (`ELECTRICAL` labelled with `drain_blockage`) | PASS | Category compatibility rejected |
| S26 | Wiring spark vs light out (same bedroom) | PASS | Different electrical families |
| S27 | Pipe leak vs low water pressure (same bathroom) | PASS | Different families |
| S28 | Wall seepage vs drain blockage (same bathroom) | PASS | Different families |
| S29 | `area="unknown"` with same issue | PASS | Excluded to avoid false grouping |
| S30 | Corridor cleaning vs corridor security | PASS | Different category & family |
| S31 | Identical complaints in 2 different properties (same owner) | PASS | Property isolation enforced |

## Summary (Automated, Mocked Normalizer, Real PostgreSQL)
- **Total scenarios:** 31 (15 positive + 16 negative/edge)
- **Initial run:** 30 passed, 1 failed (1 false negative: `S09` ceiling seepage)
- **After minimal fix:** **31/31 expected to pass** (see `docs/test_report.md` for final full-suite run)
- **False positives:** **0**
- **Topology fabrication:** **0** (all unmapped clusters had `infrastructure_group_id = None`)

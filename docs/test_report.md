# PropMind AI — Comprehensive QA & Validation Report

**Date:** 2026-12-20  
**Environment:** Windows 11, Python 3.12.10, PostgreSQL (local `development`), Alembic head `f6c2d4e8a1b3`, `GEMINI_API_KEY` configured (never logged or printed), `OTP_REQUIRED=false`.  
**Scope:** Automated API/DB/detection/security testing, reproducible 505-complaint QA dataset validation, controlled 100/500/1,000-complaint performance benchmarks, static checks, and frontend build verification.

> **Honesty notice:** This report does **not** claim production readiness. Automated tests run against real PostgreSQL with SAVEPOINT rollback and **mocked external AI providers** (`_DictNormalizer`, `_RecordingFakeTranslator`, `_CapturingFakeProvider`). See *Tests Not Executed* below.

---

## 1. Final Automated Verification Summary

| Check | Type | Command | Result |
| :--- | :--- | :--- | :--- |
| **Backend pytest** | Automated (real PostgreSQL, mocked AI) | `pytest backend\tests -q` | **`115 passed, 0 failed, 1 warning`** (134.64s) |
| **Ruff linter** | Static check | `ruff check app tests` | **`All checks passed!`** (0 findings) |
| **Mypy typecheck** | Static check | `mypy app` | **`Success: no issues found in 47 source files`** |
| **Frontend typecheck** | Static check | `npm run typecheck` (`tsc --noEmit`) | **Passed** (0 errors) |
| **Frontend build** | Production bundle | `npm run build` (`tsc -b && vite build`) | **Passed** (12.73s; single-chunk advisory `> 500 kB`) |
| **QA seed idempotency** | Real PostgreSQL | `python -m app.qa_seed` (×2) + `--cleanup` | **Passed** (exact counts identical; 202 users & 50 files cleaned) |

*Warning:* 1 pre-existing `StarletteDeprecationWarning` regarding `httpx` in `fastapi.testclient`.

---

## 2. Dataset Validation

See [docs/test_dataset.md](test_dataset.md).  
Generated **2 owners, 10 properties, 20 blocks, 300 apartment units, 5 explicit drainage stacks, 200 active tenants, 505 complaints** (`150 en`, `100 ta`, `75 te`, `75 hi`, `50 ml`, `55 mixed`), **50 synthetic PNG attachments**, and **60 maintenance worker assignments**. Verified idempotent on re-run and cleanly removed via `--cleanup` without affecting real or demo accounts.

---

## 3. Detection Scenario Matrix (31 Scenarios)

See [docs/test_scenarios.md](test_scenarios.md).
- **Initial run:** 30/31 passed, **1 false negative** (`S09_ceiling_seepage_2_flats`), **0 false positives**.
- **Final run (after minimal fix):** **31/31 passed**, **0 false positives**, **0 false negatives**, **0 fabricated topology links**.

---

## 4. Bug Found & Fixed

- **`S09` False Negative — `PLUMBING` vs `STRUCTURAL` ceiling seepage:**
  - **Root cause:** In `backend/app/services/issue_detection.py`, `_categories_compatible()` only allowed `PLUMBING` ↔ `DRAINAGE`, so a ceiling seepage complaint filed under `STRUCTURAL` failed to group with an identical ceiling seepage complaint filed under `PLUMBING`.
  - **Fix:** Added a 2-line rule allowing `ComplaintCategory.STRUCTURAL` specifically when `issue_family == "seepage"`. Does not affect electrical, lift, cleaning, security, or crack separation.
  - **Verification:** Re-ran the full 115-test suite → **115/115 passed**.
- **Import order (`I001`) in new test file `test_qa_scenarios.py`:** Fixed with `ruff check --fix`.

---

## 5. Security & Data Integrity Findings

Verified by `test_qa_security_and_workflows.py` and existing RBAC/DB-constraint test modules:
- **SQL injection-like input:** `"'; DROP TABLE complaints; --"` stored verbatim via SQLAlchemy parameterized queries; table intact.
- **Sensitive data exposure:** `hashed_password` never appears in tenant/owner API responses.
- **RBAC & cross-owner isolation:** `401` unauthenticated, `403` wrong role, `404` cross-owner/cross-property on properties, units, infrastructure stacks, complaints, attachments, translations, clusters, and verification.
- **Malformed IDs:** Non-UUID paths return `422` cleanly (never `500`); unknown UUIDs return `404`.
- **Upload validation:** Disguised/unsupported SVGs rejected (`400`); valid PNGs inaccessible without auth (`401`).
- **Database constraints:** Composite foreign keys block cross-property unit/block/complaint/infrastructure/cluster links directly in PostgreSQL (`IntegrityError`).

---

## 6. Performance Benchmarks (Real PostgreSQL, Rolled Back)

Measured via `tracemalloc` and `time.perf_counter()` running `run_recurring_issue_detection` directly (mocked/disabled AI provider to avoid overloading Gemini):

| Total Complaints | Active Evaluated | Run 1 Time | Run 2 (Idempotent) | Peak Python Memory | Clusters Created | Duplicate Clusters on Rerun |
| :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| **100** | 66 | 488.8 ms | 66.1 ms | 1,202 KB | 4 | **0** |
| **500** | 333 | 856.2 ms | 189.6 ms | 2,040 KB | 4 | **0** |
| **1,000** | 666 | 1,600.9 ms | 260.7 ms | 3,949 KB | 4 | **0** |

*Observation:* Linear time and memory scaling; idempotent re-runs execute in ~66–261 ms with zero duplicate clusters.

---

## 7. Tests Not Executed & Why

| Test Area | Status | Reason |
| :--- | :--- | :--- |
| **Live Gemini API load / multilingual quality benchmark** | Not executed | Avoids quota exhaustion, latency variability, and non-deterministic costs during automated QA. |
| **Automated Playwright / Cypress browser E2E** | Not executed | No browser E2E framework is installed in `frontend/package.json`. |
| **Production multi-worker concurrency / durable queue stress test** | Not executed | Current architecture uses single-process FastAPI `BackgroundTasks` for local/demo deployment. |
| **Live SMS OTP delivery (Twilio)** | Not executed | `OTP_PROVIDER=disabled` and `OTP_REQUIRED=false` in this environment. |

---

## 8. Known Limitations

1. **Unconfigured AI key:** Without `GEMINI_API_KEY`, non-English complaints cannot be translated or normalized and are marked `SKIPPED`.
2. **Heuristic attention level:** `HIGH` / `MEDIUM` / `LOW` is rule-based, not a statistical probability.
3. **Background tasks:** FastAPI `BackgroundTasks` runs in-process; a durable queue (e.g., Celery/Arq) is recommended before multi-worker production deployment.
4. **Frontend bundle size:** Vite reports a single JS chunk of ~673 kB (non-blocking advisory; code-splitting would improve initial load).

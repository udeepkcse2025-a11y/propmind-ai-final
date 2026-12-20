# QA Test Dataset (`backend/app/qa_seed.py`)

This document describes the isolated, reproducible, synthetic dataset used to validate PropMind AI at realistic scale.

---

## Safety Guarantees

- **Non-production guard:** Refuses to run when `ENVIRONMENT=production`.
- **Isolated identity scope:** Uses only synthetic `@propmind.qa` emails and fake `+9198000xxxxx` / `+9198001xxxxx` phone numbers.
- **Zero impact on real or demo data:** Never modifies real user accounts or `demo.owner@propmind.test`.
- **Explicit data flag:** All generated complaints set `is_demo_data=true`.
- **Clean removal:** `python -m app.qa_seed --cleanup` deletes all `@propmind.qa` records (via PostgreSQL cascade) and all `qa_*.png` files from `private_storage/complaints/`.

## Commands

```powershell
# From backend/
python -m app.qa_seed            # Idempotent reset & seed (deterministic RNG seed: 20261220)
python -m app.qa_seed --cleanup  # Remove ONLY @propmind.qa rows and qa_* files
```

## Exact Generated Counts (Verified Twice for Idempotency)

| Entity | Count | Details |
| :--- | :---: | :--- |
| **Owners** | 2 | `qa.owner.1@propmind.qa` (`ta`), `qa.owner.2@propmind.qa` (`en`) |
| **Properties** | 10 | `QA Residency 01` … `QA Residency 10` (5 per owner, Chennai & Bengaluru) |
| **Building Blocks** | 20 | `Tower A` & `Tower B` per property (5 floors × 3 units/block) |
| **Apartment Units** | 300 | 30 units per property (`A-101..A-503`, `B-101..B-503`) |
| **Infrastructure Groups** | 5 | `QA-P{odd}-Stack-D1` (`DRAINAGE_STACK`) linked to Tower A 01-series; even properties intentionally unmapped |
| **Active Tenants** | 200 | 20 per property (`qa.tenant.001@propmind.qa` … `qa.tenant.200@propmind.qa`) |
| **Complaints** | 505 | Spanning `OPEN`, `ACKNOWLEDGED`, `IN_PROGRESS`, `RESOLVED`, `CLOSED`, dates 0–140 days ago |
| **Synthetic Image Attachments** | 50 | 64×64 PNGs generated via Pillow with prefix `qa_` |
| **Maintenance Assignments** | 60 | Worker name, role/trade, synthetic phone, scheduled visit datetime |

## Complaint Language Distribution

| Language Bucket | Count | Normalization Status |
| :--- | :---: | :--- |
| English (`en`) | 150 | `NORMALIZED` |
| Tamil (`ta`) | 100 | `NORMALIZED` |
| Telugu (`te`) | 75 | `NORMALIZED` |
| Hindi (`hi`) | 75 | `NORMALIZED` |
| Malayalam (`ml`) | 50 | `NORMALIZED` |
| Mixed / unclear text | 55 | `SKIPPED` |
| **Total** | **505** | |

## Idempotency Verification

Executed `python -m app.qa_seed` twice back-to-back:
- **Run 1:** `{'owners': 2, 'properties': 10, 'units': 300, 'tenants': 200, 'complaints': 505, 'attachments': 50, 'worker_assignments': 60}`
- **Run 2:** `{'owners': 2, 'properties': 10, 'units': 300, 'tenants': 200, 'complaints': 505, 'attachments': 50, 'worker_assignments': 60}`
- **Cleanup:** `{'deleted_users': 202, 'removed_files': 50}`

# PropMind AI

> **PropMind AI helps apartment owners understand complaints in any language and spot shared infrastructure problems before they turn into repeated repairs.**

---

## Problem

> **Smart Property Management**
>
> *Build an intelligent platform for property owners and tenants to manage rentals, maintenance requests, payments, and property-related services.*

Managing rental properties involves coordinating tenant communication, maintenance requests, and property-related services across multiple units and residents. In practice, these workflows are often fragmented:

- **Scattered tenant communication:** Residents and owners may communicate across different channels and languages, leading to misunderstood reports, slow responses, and missing context.
- **Unstructured maintenance requests:** Issues are frequently submitted without consistent categorization, clear descriptions, or visual evidence, making triage and prioritization time-consuming.
- **Isolated ticket handling:** When maintenance requests are reviewed one by one, property owners can miss patterns—such as multiple apartments experiencing symptoms from the same underlying infrastructure fault—causing repeated repairs and higher costs.
- **Opaque service coordination:** Without clear tracking for worker assignments, visit schedules, status updates, and resolution confirmation, both owners and tenants lack visibility into ongoing property-related services.

While the broader Smart Property Management vision also spans rentals and payments (listed under **Planned** below), **PropMind AI** focuses first on solving the core communication and maintenance challenges through:

- **Multilingual tenant complaints** that preserve each resident's original message while translating it for the owner's preferred language.
- **AI-assisted complaint reporting** that turns uploaded photos into editable draft titles, descriptions, and categories.
- **Cross-apartment recurring infrastructure issue detection** that groups related complaints with transparent evidence for owner verification.
- **Maintenance assignment and tracking** covering worker details, visit schedules, and status updates through resolution.
- **Owner and tenant communication** keeping both sides aligned from issue submission to resolution confirmation or reopening.

## Solution & Complaint Workflow

PropMind AI preserves every tenant's original complaint, optionally translates it into the owner's preferred language, normalizes its meaning across languages, and runs a deterministic detection engine to surface **possible shared infrastructure issues** with full evidence for owner verification.

```text
Tenant submits complaint (+ optional photo / AI draft in tenant language)
        │
        ▼
FastAPI stores original complaint verbatim (never overwritten)
        │
        ├─► Background task 1: Translate into owner's preferred language (if different)
        ├─► Background task 2: Normalize meaning & extract area/symptoms (en/ta/te/hi/ml)
        └─► Background task 3: Deterministic recurring-issue detection
                │
                ▼
Owner reviews cluster evidence + attention level + building heatmap
        │
        ▼
Owner verifies (Confirm / Dismiss / Resolve) & assigns maintenance professional
        │
        ▼
Tenant sees worker details + visit schedule, confirms resolution or reopens
```

---

## Features

### Working Now
- **Authentication & role-based access:** Owner registration, Argon2id password hashing, JWT auth, strict `OWNER` / `TENANT` guards, and database-enforced property isolation.
- **Properties, blocks & flats:** Create/manage residential properties, building blocks/towers, floors, apartment units, and explicit shared infrastructure topology (drainage stacks, water risers, electrical shafts, lift cores).
- **Tenant invitations:** Owner-generated invite links with password activation, optional phone OTP behind `OTP_REQUIRED` feature flag (default `false`), and move-out / reassignment history.
- **Complaints with private photos:** Tenant submission, status lifecycle (`OPEN → ACKNOWLEDGED → IN_PROGRESS → RESOLVED → CLOSED`), and authenticated local private image storage (max 5 images, 5 MB each, EXIF stripped).
- **Gemini image draft assistant:** Optional Vision AI analysis returning a review-required draft title, description, and category directly in the tenant's language (`en`, `ta`, `te`, `hi`, `ml`).
- **Tenant-to-owner translation:** Automatic background translation into the owner's preferred language (plus on-demand **Translate now** retry button) displayed side-by-side with the original text.
- **Recurring issue detection with evidence & owner verification:** Groups active complaints across distinct apartments with 7 structured evidence signals, rule-based `attention_level` (`HIGH` / `MEDIUM` / `LOW`), neutral cluster titles, auto-resolve/reopen lifecycle, and owner **Confirm / Dismiss / Resolve** actions.
- **Dynamic building heatmap:** Live `Property → Block → Floor → Apartment` grid derived strictly from actual units, active complaints, clusters, and infrastructure stack links.
- **Maintenance assignment & visit schedule:** Owners assign a professional (name, role/trade, phone, expected visit datetime) directly on a complaint without needing a separate worker login.
- **Tenant resolution confirm or reopen:** Tenants see the assigned professional and visit time, and can confirm a `RESOLVED` complaint (`→ CLOSED`) or reopen it (`→ IN_PROGRESS`).

### Planned
- Real SMS OTP delivery in production
- Voice-based complaint submission
- WhatsApp Business API notifications
- Online rent and maintenance payments

---

## Architecture & Tech Stack

See [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) for the Mermaid data-flow diagram and [docs/DETECTION.md](docs/DETECTION.md) for exact grouping rules and evidence signals.

- **Frontend:** React 19, TypeScript, Vite, Tailwind CSS v4, React Router 7, `lucide-react`
- **Backend:** Python 3.12, FastAPI, Pydantic v2, SQLAlchemy 2, Alembic, `httpx`, Pillow
- **Database:** PostgreSQL 14+
- **Security:** `argon2-cffi`, `PyJWT`, composite foreign keys enforcing cross-property integrity
- **AI (optional):** Gemini Interactions API (`gemini-3.5-flash-lite`) with graceful `Disabled*` fallbacks
- **Quality:** `pytest`, `ruff`, `mypy`, `tsc`

---

## Setup & Run Steps

### Prerequisites
- **PostgreSQL** 14+
- **Python** 3.11+ (verified with 3.12.10)
- **Node.js** 18+ and **npm**

### 1. Create PostgreSQL Database
```sql
CREATE DATABASE propmind_ai;
```

### 2. Backend Setup (`backend/`)

**Windows (PowerShell):**
```powershell
cd backend
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
Copy-Item .env.example .env
# Edit backend\.env with DATABASE_URL, a strong JWT_SECRET_KEY, and optional GEMINI_API_KEY
alembic upgrade head
python -m app.seed
uvicorn app.main:app --reload --host 127.0.0.1 --port 8000
```

**macOS / Linux:**
```bash
cd backend
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
cp .env.example .env
# Edit backend/.env with DATABASE_URL, a strong JWT_SECRET_KEY, and optional GEMINI_API_KEY
alembic upgrade head
python -m app.seed
uvicorn app.main:app --reload --host 127.0.0.1 --port 8000
```

API root: `http://127.0.0.1:8000/api/` · Health: `http://127.0.0.1:8000/api/health` · Swagger docs: `http://127.0.0.1:8000/docs`

### 3. Frontend Setup (`frontend/`)

**Windows (PowerShell):**
```powershell
cd frontend
npm install
Copy-Item .env.example .env
npm run dev
```

**macOS / Linux:**
```bash
cd frontend
npm install
cp .env.example .env
npm run dev
```

Frontend dev server: `http://localhost:5173`

---

## Demo Accounts (Seeded by `python -m app.seed`)

The seed script creates **Green Residency** (Chennai) with Tower A & Tower B (32 flats), 2 explicit drainage stacks in Tower A, 14 active tenants, 11 complaints (`is_demo_data=true`), and 1 detected `HIGH`-attention cluster (`A-101`, `A-201`, `A-301`). It is safe to re-run and only deletes its own demo records.

| Role | Email | Password | Language | Notes |
| :--- | :--- | :--- | :--- | :--- |
| **Owner** | `demo.owner@propmind.com` | `DemoOwner123` | English (`en`) | Owns Green Residency |
| **Tenant (A-401)** | `tenant.a401@propmind.com` | `DemoTenant123` | Telugu (`te`) | No complaints yet — submit a bathroom drainage complaint live to watch the cluster grow from 3 to 4 |
| **Other Tenants** | `tenant.a101@propmind.com` … `tenant.b404@propmind.com` | `DemoTenant123` | Mixed (`te`, `hi`, `ml`, `ta`, `en`) | Includes `A-102` electrical & `B-203` balcony drain negative cases |

---

## Running Tests & Static Checks

Backend tests run against a real PostgreSQL database (each test wraps its changes in a rolled-back SAVEPOINT so your database stays clean).

```powershell
# From backend/
.\.venv\Scripts\python.exe -m pytest tests -q
.\.venv\Scripts\ruff.exe check app tests
.\.venv\Scripts\mypy.exe app

# From frontend/
npm run typecheck
npm run build
```

**Latest verified run:**
- **`pytest tests -q`:** `83 passed, 1 warning in 107.03s` (1 pre-existing `StarletteDeprecationWarning` from `fastapi.testclient`)
- **`ruff check app tests`:** `All checks passed!`
- **`mypy app`:** `Success: no issues found in 46 source files`
- **`npm run typecheck`:** Passed (0 errors)

---

## AI Usage & Limitations

- **AI output is always a suggestion:** Vision drafts require tenant review and manual submission; translations are clearly labelled **AI translation** alongside the verbatim original text.
- **Detection is rule-based and explainable:** Clusters are formed using deterministic rules over normalized attributes and explicit topology links—never black-box clustering.
- **`attention_level` is a heuristic, not a probability:** `HIGH` / `MEDIUM` / `LOW` reflects the count of matched signals and affected units; there are no fabricated confidence percentages.
- **Demo data is illustrative:** Seeded records set `is_demo_data=true` and display an **Illustrative data** badge in the owner UI.
- **OTP is behind a feature flag:** `OTP_REQUIRED` defaults to `false` for frictionless local testing and demos; setting `OTP_REQUIRED=true` re-enables strict OTP enforcement without code changes.
- **Optional Gemini API key:** If `GEMINI_API_KEY` is blank, AI draft/translation endpoints degrade safely without blocking complaint submission or English fallback detection.

---

## Future Scope

- Durable background job queue (Celery / Arq) for multi-worker deployments
- Dedicated SMS gateway integration for production OTP verification
- Voice-to-complaint transcription for residents who prefer speaking in regional languages
- Automated WhatsApp status updates and payment tracking
- Preventive maintenance analytics across historical 180+ day cluster data

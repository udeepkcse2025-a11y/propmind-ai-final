# PropMind AI

> **"Other platforms manage complaints. PropMind AI finds the problem behind them."**

[![GitHub Repository](https://img.shields.io/badge/GitHub-propmind--ai--final-181717?logo=github)](https://github.com/udeepkcse2025-a11y/propmind-ai-final)

**Repository:** https://github.com/udeepkcse2025-a11y/propmind-ai-final

---

## 1. Project Title and Overview

**PropMind AI** is a smart property maintenance and recurring infrastructure issue detection platform for residential property owners and tenants.

When residents submit complaints in different languages, PropMind AI preserves every original message verbatim, optionally translates it into the owner's preferred language, normalizes its meaning across languages, and runs a **deterministic, explainable detection engine** to surface **possible shared infrastructure issues** across apartments—helping owners verify root causes and coordinate maintenance instead of fixing isolated symptoms repeatedly.

> **Scope note:** While the broader Smart Property Management problem statement includes rentals and payments, PropMind AI focuses primarily on **intelligent multilingual maintenance management and recurring infrastructure issue detection**. Payments, payment gateways, voice complaints, WhatsApp integration, and live SMS OTP delivery are **not implemented** in the current version (see [Section 20: Future Roadmap](#20-future-roadmap)).

---

## 2. Original Problem Statement

**Smart Property Management**

> *"Build an intelligent platform for property owners and tenants to manage rentals, maintenance requests, payments, and property-related services."*

---

## 3. Problem Explanation

Managing residential rental properties involves coordinating tenant communication, maintenance requests, and property-related services across many units and residents. In practice, existing workflows often suffer from four core gaps:

- **Fragmented multilingual communication:** Tenants and owners may communicate across different channels and languages (such as English, Tamil, Telugu, Hindi, and Malayalam), leading to misunderstandings, delayed triage, and lost context.
- **Unstructured maintenance reporting:** Complaints are frequently submitted with vague text, inconsistent categories, or no visual context, forcing owners to spend time clarifying basic details before dispatching help.
- **Isolated ticket handling:** When complaints are reviewed one by one, owners miss cross-apartment patterns—for example, three flats on the same drainage stack reporting similar symptoms. This results in repeated patchwork repairs and higher long-term costs.
- **Opaque service coordination:** Without clear tracking for maintenance professional assignments, visit schedules, status updates, and tenant resolution confirmation, neither owners nor tenants have reliable visibility into ongoing repairs.

---

## 4. Our Proposed Solution

PropMind AI combines **AI-assisted intake and translation** with **deterministic, evidence-backed detection** inside a single owner-and-tenant web application:

- **AI suggestions remain editable and transparent:** Optional Gemini Vision analysis drafts a complaint title, description, and category in the tenant's language, and translation clearly marks itself as **AI translation** alongside the verbatim original text.
- **Detection is rule-based, not black-box:** Related complaints across distinct apartments are grouped by deterministic rules over normalized attributes (`area`, `issue_family`, `symptoms`) and explicit infrastructure topology links.
- **Owners verify before acting:** Every detected cluster is labeled a **possible shared issue** with structured evidence signals and a rule-based attention level (`HIGH` / `MEDIUM` / `LOW`)—never a confirmed diagnosis or fabricated probability percentage.
- **End-to-end maintenance tracking:** Owners assign maintenance professionals with visit schedules directly on complaints, and tenants can view those details and confirm or reopen resolved issues.

---

## 5. Key Features

### Implemented & Verified
- **AI-powered image complaint assistant:** Optional Gemini Vision analysis generates a review-required draft title, description, and category directly in the tenant's selected language (`en`, `ta`, `te`, `hi`, `ml`). Tenants can edit the draft before submitting.
- **Multilingual complaint handling:** Supports submitting and normalizing complaints in **English, Tamil, Telugu, Hindi, and Malayalam**.
- **Owner-language translation while preserving original complaints:** Original tenant titles and descriptions are never overwritten. When the tenant and owner languages differ, a background task translates complaints into the owner's preferred language, displayed side-by-side in the owner complaint detail view with an on-demand **Translate now** retry endpoint.
- **Cross-apartment recurring infrastructure issue detection:** Deterministic engine scans active complaints (`OPEN`, `ACKNOWLEDGED`, `IN_PROGRESS`) within a rolling time window (default 30 days) on the same property and groups matching symptoms across **2 or more distinct apartments**.
- **Evidence-based issue clusters:** Each cluster stores 7 structured evidence signals (`same_issue_family`, `same_area`, `same_block_or_tower`, `shared_infrastructure_link`, `time_proximity`, `multi_language`, `historical_recurrence`), a rule-based `attention_level` (`HIGH` / `MEDIUM` / `LOW`), neutral titles (e.g., *"Possible shared plumbing issue: A-101, A-201, A-301"*), and owner actions (**Confirm**, **Dismiss**, **Resolve**) with optional notes.
- **Building heatmap:** Dynamic `Property → Block → Floor → Apartment` grid derived strictly from actual unit records, active complaints, clusters, and explicit infrastructure stack links.
- **Maintenance professional assignment and tracking:** Owners assign a professional (name, role/trade, phone number, expected visit date/time) directly on a complaint—no separate worker login required—and update complaint status (`OPEN → ACKNOWLEDGED → IN_PROGRESS → RESOLVED → CLOSED`).
- **Tenant complaint status and resolution confirmation:** Tenants track complaint progress, view the assigned professional and visit schedule, and can **confirm resolution** (`RESOLVED → CLOSED`) or **reopen** (`RESOLVED → IN_PROGRESS`).
- **Role-based owner and tenant authentication:** Argon2id password hashing, JWT authentication, strict `OWNER` / `TENANT` route guards, database-enforced property isolation, owner-generated tenant invitation links (with optional phone OTP behind `OTP_REQUIRED`, default `false`), and single-session enforcement blocking account switching without explicit sign-out.
- **Private complaint photo attachments:** Authenticated local file storage outside public frontend directories (up to 5 images per complaint, 5 MB max each, EXIF metadata stripped via Pillow).
- **Explicit infrastructure topology management:** Owners define `DRAINAGE_STACK`, `WATER_RISER`, `ELECTRICAL_SHAFT`, `LIFT_CORE`, `COMMON_AREA`, and `OTHER` groups and link units explicitly—vertical alignment is never assumed automatically.

### Not Implemented (Planned)
- Online rental payments / payment gateways
- Full lease accounting & automated rent billing
- Voice-based complaint submission
- WhatsApp Business API notifications
- Live production SMS OTP delivery (Twilio client exists behind `OTP_PROVIDER=twilio`, currently disabled by default with `OTP_REQUIRED=false`)

---

## 6. How PropMind AI Works

1. **Owner sets up property topology:** The owner registers properties, building blocks/towers, floors, apartment units, and optional shared infrastructure groups (e.g., *Tower A Drainage Stack 1*), then invites tenants via generated invite links.
2. **Tenant reports an issue:** The tenant logs in, writes a complaint in their preferred language (optionally attaching up to 5 photos), and can request an **AI draft** in their own language before editing and submitting.
3. **Original complaint is stored verbatim:** FastAPI persists the complaint and images in PostgreSQL and private disk storage without overwriting the original text.
4. **Background processing runs (non-blocking):**
   - **Translation:** Translates title and description into the owner's preferred language if different (skipped when languages match or AI is disabled).
   - **Normalization:** Extracts structured `{area, component, issue_type, symptoms}` in English for cross-language matching.
   - **Detection:** Runs the deterministic recurring-issue detection engine for the property.
5. **Owner reviews insights & heatmap:** The owner inspects the **Insights** dashboard, building heatmap, and cluster evidence modal—checking affected units, original vs. translated text, matched/unmatched evidence signals, and the heuristic `attention_level`.
6. **Owner verifies & assigns maintenance:** The owner marks a possible shared issue as **Confirmed**, **Dismissed**, or **Resolved**, assigns a maintenance professional with a visit schedule, and updates complaint status.
7. **Tenant confirms or reopens:** The tenant views worker details and visit timing, then confirms completion (`CLOSED`) or reopens the complaint (`IN_PROGRESS`), which automatically triggers cluster re-evaluation.

```mermaid
flowchart TD
    T["Tenant submits complaint (+ optional photo)"] --> AI["Optional Gemini Vision Draft (in tenant language)"]
    AI --> API["FastAPI Backend"]
    T --> API
    API --> DB[("PostgreSQL (verbatim original preserved)")]
    API --> ST["Private Local Image Storage (EXIF stripped)"]
    API --> BG1["Background: Translate to Owner Language"]
    API --> BG2["Background: Normalize Symptoms (en/ta/te/hi/ml)"]
    BG1 --> DB
    BG2 --> DET["Deterministic Detection Engine"]
    DET --> DB
    DB --> OWN["Owner Dashboard: Insights, Evidence & Building Heatmap"]
    OWN --> VER["Owner Verifies (Confirm / Dismiss / Resolve)"]
    OWN --> MAINT["Assign Maintenance Worker & Visit Schedule"]
    MAINT --> TEN["Tenant Views Details & Confirms / Reopens"]
    TEN --> DET
```

---

## 7. What Makes PropMind AI Different

| Typical Complaint Tracker | PropMind AI |
| :--- | :--- |
| Handles each complaint as an isolated ticket | Detects **possible shared infrastructure issues** across distinct apartments |
| Assumes everyone writes in one language | Supports **5 languages** (`en`, `ta`, `te`, `hi`, `ml`), preserves original text, and translates for the owner |
| Black-box AI scores or fabricated confidence % | **Deterministic rules**, 7 transparent evidence signals, and a clearly labeled heuristic `attention_level` (`HIGH`/`MEDIUM`/`LOW`) |
| Assumes vertically aligned flats share a pipe | Uses **explicit owner-mapped topology**; marks unmapped links as unverified |
| Generic keyword matching (false positives) | Matches normalized `(area, issue_family)` with category rules so kitchen tap leaks stay separate from bathroom drain blockages |
| Closed tickets linger in alerts | Excludes `RESOLVED`/`CLOSED` complaints, **auto-resolves** cleared clusters, and **never overwrites** owner `DISMISSED` decisions |

---

## 8. System Architecture

See [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) for the detailed architecture diagram and [docs/DETECTION.md](docs/DETECTION.md) for exact grouping rules, evidence signals, and attention-level heuristics.

```mermaid
flowchart LR
    subgraph Client ["Frontend (React 19 + TypeScript + Vite)"]
        UI["Owner & Tenant Dashboards / Heatmap / Insights"]
    end

    subgraph Server ["Backend (FastAPI + SQLAlchemy 2 + Pydantic v2)"]
        R["REST API Routers (/api/*)"]
        S["Services: AI Provider, Translator, Normalizer, Detection Engine, Storage"]
        BG["FastAPI BackgroundTasks"]
    end

    subgraph Data ["Data & External Services"]
        PG[("PostgreSQL 14+ (Alembic)")]
        FS["Private Disk Storage (EXIF-stripped images)"]
        GM["Gemini Interactions API (optional)"]
    end

    UI -->|HTTPS / JWT Bearer| R
    R --> S
    R --> BG
    S --> PG
    BG --> S
    S --> FS
    S -.->|Optional, graceful fallback| GM
```

---

## 9. Technology Stack

| Layer | Technologies |
| :--- | :--- |
| **Frontend** | React 19, TypeScript 5.8, Vite 6, Tailwind CSS v4, React Router 7, `lucide-react` |
| **Backend** | Python 3.12 (3.11+ supported), FastAPI, Uvicorn, Pydantic Settings v2, SQLAlchemy 2.0, Alembic, `httpx`, Pillow, `python-multipart` |
| **Database** | PostgreSQL 14+ (`psycopg[binary]` v3 driver) |
| **Authentication & Security** | `argon2-cffi` (Argon2id), `PyJWT`, `email-validator`, PostgreSQL composite foreign keys |
| **AI (Optional)** | Gemini API (`gemini-3.5-flash-lite` default) via `httpx` with `Disabled*` fallbacks |
| **Testing & Quality** | `pytest`, `ruff`, `mypy`, `tsc` |

---

## 10. Project Folder Structure

```text
PropMind AI/
├── backend/
│   ├── alembic/
│   │   └── versions/               # 11 Alembic migrations (head: f6c2d4e8a1b3)
│   ├── app/
│   │   ├── models/                 # SQLAlchemy models (user, property, tenant, invitation,
│   │   │                           #   complaint, attachment, infrastructure, issue_cluster)
│   │   ├── routers/                # FastAPI routers (auth, properties, tenants, invitations,
│   │   │                           #   complaints, attachments, ai, infrastructure, insights, health)
│   │   ├── schemas/                # Pydantic request/response schemas
│   │   ├── services/               # ai_provider, complaint_normalizer, complaint_translator,
│   │   │                           #   issue_detection, invitation_templates, otp_provider, phone, storage
│   │   ├── config.py               # Environment settings
│   │   ├── database.py             # Engine & session management
│   │   ├── dependencies.py         # Auth & role dependencies
│   │   ├── main.py                 # FastAPI entrypoint
│   │   ├── security.py             # Argon2id hashing & JWT helpers
│   │   ├── seed.py                 # Re-runnable demo dataset seed (Green Residency)
│   │   └── qa_seed.py              # Isolated QA dataset seed (@propmind.qa)
│   ├── tests/                      # 14 pytest modules (real PostgreSQL w/ SAVEPOINT rollback)
│   ├── .env.example
│   ├── alembic.ini
│   ├── pyproject.toml
│   └── requirements.txt
├── frontend/
│   ├── src/
│   │   ├── components/             # auth, owner, tenant, and landing components
│   │   ├── context/                # AuthContext (single-session enforcement)
│   │   ├── hooks/
│   │   ├── lib/                    # API client & helpers
│   │   ├── pages/
│   │   │   ├── owner/              # Overview, Properties, BuildingFlats, Tenants,
│   │   │   │                       #   Complaints, ComplaintDetail, Insights, Settings
│   │   │   ├── tenant/             # Overview, MyApartment, Complaints, ComplaintDetail, Settings
│   │   │   └── ...                 # Landing, Login, Register, Invite, Unauthorized
│   │   ├── types/
│   │   ├── App.tsx
│   │   └── main.tsx
│   ├── .env.example
│   ├── package.json
│   └── vite.config.ts
├── docs/
│   ├── ARCHITECTURE.md
│   ├── DETECTION.md
│   ├── test_dataset.md
│   ├── test_report.md
│   └── test_scenarios.md
├── .gitignore
└── README.md
```

---

## 11. Installation and Local Setup

### Prerequisites
- **PostgreSQL** 14+
- **Python** 3.11+ (verified with Python 3.12.10)
- **Node.js** 18+ and **npm**
- **Git**

### Clone the Repository (Windows PowerShell)
```powershell
git clone https://github.com/udeepkcse2025-a11y/propmind-ai-final.git
cd propmind-ai-final
```

### Install Backend Dependencies (Windows PowerShell)
```powershell
cd backend
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
Copy-Item .env.example .env
```

### Install Frontend Dependencies (Windows PowerShell)
```powershell
cd ..\frontend
npm install
Copy-Item .env.example .env
```

---

## 12. Environment Variable Configuration

Edit `backend\.env` and `frontend\.env` after copying from `.env.example`. **Never commit `.env` files or real secrets.**

### Backend (`backend/.env`)

| Variable | Default / Example | Required | Purpose |
| :--- | :--- | :---: | :--- |
| `APP_NAME` | `PropMind AI API` | No | FastAPI app title |
| `APP_VERSION` | `0.1.0` | No | API version string |
| `ENVIRONMENT` | `development` | No | Runtime environment (`development` / `production`) |
| `API_PREFIX` | `/api` | No | Base REST route prefix |
| `HOST` / `PORT` | `127.0.0.1` / `8000` | No | Server bind address and port |
| `CORS_ORIGINS` | `http://localhost:5173,http://127.0.0.1:5173` | Yes | Comma-separated allowed frontend origins |
| `DATABASE_URL` | `postgresql://postgres:postgres@localhost:5432/propmind_ai` | **Yes** | PostgreSQL connection URL |
| `JWT_SECRET_KEY` | *(generate random 32+ char secret)* | **Yes** | Secret for signing JWT access tokens |
| `JWT_ALGORITHM` | `HS256` | No | JWT signing algorithm |
| `ACCESS_TOKEN_EXPIRE_MINUTES` | `60` | No | JWT expiry duration in minutes |
| `UPLOAD_STORAGE_DIR` | `./private_storage/complaints` | No | Local private directory for complaint photos |
| `MAX_ATTACHMENT_SIZE_BYTES` | `5242880` | No | Max upload size per image (5 MB) |
| `MAX_ATTACHMENTS_PER_COMPLAINT` | `5` | No | Max images allowed per complaint |
| `GEMINI_API_KEY` | *(blank = disabled)* | No | Optional Google Gemini API key for drafts, translation, and normalization |
| `GEMINI_VISION_MODEL` | `gemini-3.5-flash-lite` | No | Gemini model name |
| `AI_REQUEST_TIMEOUT_SECONDS` | `60` | No | Timeout for AI provider calls |
| `AI_MAX_IMAGE_DIMENSION` | `1024` | No | Max resized image dimension sent to AI |
| `FRONTEND_BASE_URL` | `http://localhost:5173` | No | Base URL used when building tenant invite links |
| `INVITATION_EXPIRY_DAYS` | `7` | No | Tenant invitation validity period |
| `OTP_REQUIRED` | `false` | No | Set `true` to enforce SMS OTP on invitation acceptance |
| `OTP_EXPIRY_MINUTES` | `5` | No | OTP code lifetime |
| `OTP_MAX_ATTEMPTS` | `5` | No | Max failed OTP verification attempts |
| `OTP_RESEND_COOLDOWN_SECONDS` | `60` | No | Minimum wait between OTP resends |
| `OTP_MAX_SENDS_PER_HOUR` | `5` | No | Rate limit for OTP sends |
| `OTP_HASH_SECRET` | *(blank = uses `JWT_SECRET_KEY`)* | No | Optional dedicated HMAC secret for OTP hashes |
| `OTP_PROVIDER` | `disabled` | No | `disabled`, `development` (dev only), or `twilio` |
| `TWILIO_ACCOUNT_SID` | *(blank)* | If Twilio | Twilio Account SID |
| `TWILIO_AUTH_TOKEN` | *(blank)* | If Twilio | Twilio Auth Token |
| `TWILIO_FROM_NUMBER` | *(blank)* | If Twilio | Twilio sender phone number |

Generate a strong `JWT_SECRET_KEY` in PowerShell:
```powershell
python -c "import secrets; print(secrets.token_urlsafe(48))"
```

### Frontend (`frontend/.env`)

| Variable | Default / Example | Required | Purpose |
| :--- | :--- | :---: | :--- |
| `VITE_API_BASE_URL` | `http://127.0.0.1:8000/api` | **Yes** | Base URL of the FastAPI backend API |

---

## 13. Database Setup and Migrations

1. Create the PostgreSQL database (via `psql` or pgAdmin):
   ```sql
   CREATE DATABASE propmind_ai;
   ```
2. Apply all Alembic migrations (current head: `f6c2d4e8a1b3`):
   ```powershell
   cd backend
   .\.venv\Scripts\Activate.ps1
   alembic upgrade head
   ```
3. *(Optional)* Load the re-runnable demo dataset (**Green Residency**):
   ```powershell
   python -m app.seed
   ```
   `app.seed` deletes **only** previous demo records owned by `demo.owner@propmind.com` and the demo tenant accounts it created, then recreates valid rows using the real Argon2id password helper and runs detection once.

---

## 14. Running Backend and Frontend

Open two Windows PowerShell terminals:

**Terminal 1 — Backend (`http://127.0.0.1:8000`):**
```powershell
cd backend
.\.venv\Scripts\Activate.ps1
uvicorn app.main:app --reload --host 127.0.0.1 --port 8000
```
- API root: `http://127.0.0.1:8000/api/`
- Health check: `http://127.0.0.1:8000/api/health`
- Swagger UI: `http://127.0.0.1:8000/docs`

**Terminal 2 — Frontend (`http://localhost:5173`):**
```powershell
cd frontend
npm run dev
```

*(Note: No live deployment URL is configured yet.)*

---

## 15. Demo Accounts

Seeded by `python -m app.seed` in **backend/app/seed.py**. The script creates **Green Residency** (Chennai) with Tower A & Tower B (32 flats), 2 explicit drainage stacks in Tower A, 14 active tenants, seeded complaints (`is_demo_data=true`), and 1 detected `HIGH`-attention cluster (`A-101`, `A-201`, `A-301`).

| Role | Email | Password | Preferred Language | Notes |
| :--- | :--- | :--- | :--- | :--- |
| **Owner** | `demo.owner@propmind.com` | `DemoOwner123` | English (`en`) | Owns Green Residency |
| **Tenant (A-401)** | `tenant.a401@propmind.com` | `DemoTenant123` | Telugu (`te`) | Has no complaints initially — submit a bathroom drainage complaint live to watch the cluster grow from 3 to 4 |
| **Other Tower A Tenants** | `tenant.a101@propmind.com` … `tenant.a402@propmind.com` | `DemoTenant123` | Mixed (`te`, `ml`, `ta`, `hi`, `en`) | Includes `A-101`/`A-201`/`A-301` cluster & `A-102` electrical negative case |
| **Tower B Tenants** | `tenant.b101@propmind.com`, `tenant.b203@propmind.com`, `tenant.b302@propmind.com`, `tenant.b404@propmind.com` | `DemoTenant123` | Mixed (`ta`, `en`, `hi`, `te`) | Includes `B-203` separate-stack drainage negative case |

> **Session rule:** Sign out of the current account before signing in with a different role/account.

---

## 16. Testing and Verification Results

Backend tests run against a real PostgreSQL database (each test wraps mutations in a rolled-back `SAVEPOINT`, and external AI calls are mocked in automated tests).

```powershell
# Backend (from backend/)
.\.venv\Scripts\python.exe -m pytest tests -q
.\.venv\Scripts\ruff.exe check app tests
.\.venv\Scripts\mypy.exe app

# Frontend (from frontend/)
npm run typecheck
npm run build
```

| Check | Result | Notes |
| :--- | :--- | :--- |
| **Backend `pytest`** | **116 passed, 0 failed** | 1 pre-existing `StarletteDeprecationWarning` from `httpx` in `fastapi.testclient` |
| **Ruff (`app tests`)** | **Passed** | 0 lint findings |
| **Mypy (`app`)** | **Passed** | 0 type errors |
| **Frontend `npm run typecheck`** | **Passed** | 0 TypeScript errors |
| **Frontend `npm run build`** | **Passed** | Vite non-blocking single-chunk bundle-size advisory (`> 500 kB`, ~673 kB) |

Additional QA reports:
- [docs/test_report.md](docs/test_report.md) — dataset validation, security checks, and 100/500/1,000-complaint detection benchmarks (note: that snapshot predates the latest regression test, when the suite had 115 tests)
- [docs/test_scenarios.md](docs/test_scenarios.md) — 31 detection scenarios (positive & negative cases)
- [docs/test_dataset.md](docs/test_dataset.md) — reproducible `@propmind.qa` dataset details

---

## 17. Screenshots and Demo Video

- **Demo Video:** [**Watch PropMind AI Demo**](https://www.youtube.com/watch?v=ydlR3zHnruA) — <https://www.youtube.com/watch?v=ydlR3zHnruA>

### Screenshots

#### 1. Tenant Dashboard
![Tenant Dashboard](docs/screenshots/tenant-dashboard.png)
*Resident portal overview showing the assigned apartment details, move-in date, and preferred language.*

#### 2. Tenant Complaint Form
![Tenant Complaint Form](docs/screenshots/tenant-complaint-form.png)
*Complaint submission form with optional Vision AI Draft Assistant, photo uploads, and category selection in the tenant's language.*

#### 3. Owner Dashboard
![Owner Dashboard](docs/screenshots/owner-dashboard.png)
*Portfolio overview displaying total properties, building blocks, apartment units, active tenants, and recent properties.*

#### 4. Building & Flats Management
![Building and Flats Management](docs/screenshots/building-flats.png)
*Manage building blocks/towers, floors, and apartment units organized dynamically by block and floor.*

#### 5. Tenant Management
![Tenant Management](docs/screenshots/tenant-management.png)
*Directory of active residents with contact info, preferred languages, unit assignments, and quick search/filters.*

#### 6. Owner Complaints List
![Owner Complaints List](docs/screenshots/owner-complaints.png)
*Multilingual complaints view showing the translated title for the owner alongside the tenant's original complaint text.*

#### 7. AI Insights Dashboard
![AI Insights Dashboard](docs/screenshots/ai-insights.png)
*Recurring infrastructure issue detection displaying possible shared issues, heuristic attention level, matched evidence signals, and the dynamic building heatmap.*

#### 8. Issue Evidence & Verification Modal
![Issue Evidence Modal](docs/screenshots/issue-evidence.png)
*Detailed cluster evidence showing explicit topology verification, structured evidence signals, common symptoms, time range, and grouping reasons.*

---

## 18. Business Model and Target Users

### Target Users
- **Independent landlords & residential building owners** managing multi-unit apartments or residential complexes.
- **Property management teams & resident associations** coordinating multilingual residents and recurring maintenance issues.
- **Tenants** who want an easy way to report issues in their preferred language and track repair visits clearly.

### Potential Business Model *(conceptual — billing is not implemented)*
- **Freemium / Per-unit SaaS:** Free tier for small properties, monthly per-unit subscription for larger complexes needing recurring issue detection, multilingual AI assistance, and multi-block topology insights.
- **Enterprise / Society Licensing:** Custom plans for property management firms overseeing multiple buildings.

---

## 19. Current Limitations

- **Optional Gemini API key:** If `GEMINI_API_KEY` is blank, AI image drafts, translation, and AI-powered normalization are skipped safely; only a strict English-only fallback runs for detection.
- **Heuristic attention level:** `HIGH` / `MEDIUM` / `LOW` is a rule-based heuristic, not a statistical probability, and requires owner verification.
- **Manual topology mapping:** Owners must explicitly create infrastructure groups and link units for `shared_infrastructure_link` evidence to match.
- **In-process background tasks:** Translation, normalization, and detection run via FastAPI `BackgroundTasks` (suitable for single-instance demos/deployments; a durable queue is recommended for multi-worker production).
- **SMS OTP disabled by default:** `OTP_REQUIRED=false` and `OTP_PROVIDER=disabled` for local development and hackathon demos.
- **Bundle size & deprecation warnings:** Frontend emits a single JS chunk `> 500 kB` (~673 kB) advisory during Vite build; backend tests report 1 `StarletteDeprecationWarning` from `fastapi.testclient`.
- **No automated browser E2E suite:** No Playwright or Cypress tests are currently installed in `frontend/package.json`.

---

## 20. Future Roadmap

- Durable background job queue (e.g., Celery / Arq) for multi-worker production scaling
- Code-splitting for smaller frontend production chunks
- Automated Playwright / Cypress end-to-end browser tests
- Live SMS OTP provider rollout for production tenant onboarding
- Voice-to-complaint transcription in regional languages
- WhatsApp Business API notifications for complaint updates
- Online rent tracking and payment gateway integration
- Long-term preventive maintenance analytics across 180+ day historical cluster trends

---

## 21. Security Considerations

- **Password & token security:** Passwords are hashed with **Argon2id** (`argon2-cffi`); sessions use signed **JWTs** (`PyJWT`).
- **Role-based access control & isolation:** Strict `OWNER` / `TENANT` route guards and ownership checks prevent cross-owner/cross-property reads and mutations (`401` unauthenticated, `403` wrong role, `404` cross-owner resource).
- **Database-level integrity:** Composite foreign keys in PostgreSQL prevent cross-property unit, block, complaint, infrastructure group, and cluster links.
- **Single active session on the client:** `AuthContext` blocks logging into another account until the current user explicitly signs out.
- **Private image storage:** Complaint photos are stored outside public frontend directories, served only via authenticated endpoints, validated for file type/size, and stripped of EXIF metadata with Pillow.
- **SQL injection protection:** All queries use SQLAlchemy parameterized statements.
- **Secrets management:** `.env` files and `private_storage/` are excluded via `.gitignore`; no secrets or API keys are committed.
- **Demo data separation:** Seeded records are flagged `is_demo_data=true` and visibly labeled **Illustrative data** in the owner UI.

---

## 22. Team / Credits

### Team Members

**Udeep — AI & Backend Developer**
- FastAPI backend architecture and API development.
- AI integration and multilingual complaint understanding.
- Recurring infrastructure issue detection.
- Database integration and backend testing.

**Shivaganapathy — Frontend & Product Developer**
- React and TypeScript frontend development.
- Tenant and owner dashboards.
- Complaint submission and maintenance workflows.
- Responsive UI and frontend integration.

### Project & Credits
- **Repository:** https://github.com/udeepkcse2025-a11y/propmind-ai-final
- **Core Open-Source Libraries:** FastAPI, SQLAlchemy, Alembic, Pydantic, React, Vite, Tailwind CSS, `lucide-react`, Pillow, `argon2-cffi`, `PyJWT`
- **AI Provider (Optional):** Google Gemini API

---

## 23. License

This project is licensed under the **MIT License** — see the [LICENSE](LICENSE) file for details.

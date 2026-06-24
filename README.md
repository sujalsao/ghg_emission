# 🌍 GHG Carbon Emissions Reporting Platform
### Proof-of-Concept for Exascale Deep Tech & AI Pvt. Ltd.

[![Python](https://img.shields.io/badge/Python-3.11-blue)](https://python.org)
[![FastAPI](https://img.shields.io/badge/API-FastAPI-green)](https://fastapi.tiangolo.com)
[![SQLite](https://img.shields.io/badge/DB-SQLite-orange)](https://sqlite.org)
[![Docker](https://img.shields.io/badge/Deploy-Docker-blue)](https://docker.com)
[![GHG Protocol](https://img.shields.io/badge/Standard-GHG%20Protocol-brightgreen)](https://ghgprotocol.org)

---

## 📋 Overview

A full-stack GHG Protocol-aligned carbon emissions platform implementing:

- **Scope 1 (Direct)** — fuel combustion, fleet, industrial processes
- **Scope 2 (Indirect)** — purchased electricity, district heating
- **Historical accuracy engine** — uses the emission factor valid at the time of the activity
- **Advanced analytics** — YoY comparison, emission intensity, hotspot breakdown, monthly trends
- **Full audit trail** — every manual override is logged with who, when, why, old/new values

---

## 🏗️ Architecture

```
┌─────────────────────────────────────────────────────┐
│                   Browser (Port 8000)                │
│         Single-Page Dashboard (Vanilla JS)          │
│         Chart.js · Stacked Bar · Donut · Line       │
└────────────────────┬────────────────────────────────┘
                     │ HTTP / REST
┌────────────────────▼────────────────────────────────┐
│              FastAPI Application                     │
│   /api/emissions  /api/analytics/*  /api/factors    │
│   /api/audit-log  /api/business-metrics             │
└────────────────────┬────────────────────────────────┘
                     │ SQLAlchemy ORM
┌────────────────────▼────────────────────────────────┐
│              SQLite Database                         │
│  EmissionFactors │ EmissionRecords │ AuditLog        │
│  BusinessMetrics                                    │
└─────────────────────────────────────────────────────┘
```

**Technology Stack:**

| Layer | Technology | Why |
|-------|-----------|-----|
| Backend | FastAPI + Uvicorn | Async, auto-docs, Pydantic validation |
| ORM | SQLAlchemy 2.0 | Type-safe DB access, easy migration to Postgres |
| Database | SQLite (dev) / Postgres (prod) | Zero-config for POC; swap via `DATABASE_URL` env var |
| Frontend | Vanilla JS + Chart.js | No build step required, runs anywhere |
| Container | Docker + docker-compose | Single-command deployment |

---

## 🗃️ Database Schema

```sql
-- Versioned emission factors (core of historical accuracy)
EmissionFactors:
  id, activity_type, scope, unit, co2e_factor,
  source, valid_from, valid_to, is_active, notes

-- Every emission entry — links to the valid factor at activity_date
EmissionRecords:
  id, factor_id (FK), organization, activity_date, activity_type,
  scope, quantity, unit, co2e_calculated, co2e_override, is_overridden,
  source_location, notes

-- Full audit trail for every manual override
AuditLog:
  id, record_id (FK), action, old_value, new_value,
  changed_by, reason, timestamp

-- Key business metrics for intensity calculations
BusinessMetrics:
  id, date, metric_name, value, unit, notes
```

**Historical Accuracy Design:** The `EmissionFactors` table stores versioned records with `valid_from` and `valid_to` dates. The calculation engine queries: `WHERE valid_from <= activity_date AND (valid_to IS NULL OR valid_to >= activity_date)` — ensuring every historical record uses the factor that was actually valid on that date, not the current one.

---

## 🚀 Quick Start

### Option 1: Docker (Recommended — zero setup)

```bash
# 1. Clone
git clone https://github.com/sujal23100/ghg-platform-2.git
cd ghg-emissions-platform

# 2. Build & run (DB auto-seeded on first start)
docker-compose up --build

# 3. Open dashboard
open http://localhost:8000

# 4. View auto-generated API docs
open http://localhost:8000/api/docs
```

> ✅ Database is seeded automatically with 3 years of mock data on first startup.

---

### Option 2: Local Development

```bash
# Prerequisites: Python 3.10+

# 1. Clone & create virtualenv
git clone https://github.com/sujal23100/ghg-platform-2.git
cd ghg-emissions-platform
python3 -m venv venv
source venv/bin/activate        # macOS/Linux
# venv\Scripts\activate         # Windows

# 2. Install dependencies
pip install -r backend/requirements.txt

# 3. Start server (DB initializes + seeds automatically)
uvicorn backend.main:app --host 0.0.0.0 --port 8000 --reload

# 4. Open
open http://localhost:8000
```

---

## 🌐 API Reference

| Method | Endpoint | Description |
|--------|----------|-------------|
| `GET`  | `/` | Dashboard frontend |
| `GET`  | `/health` | Health check |
| `GET`  | `/api/docs` | Swagger UI |
| `GET`  | `/api/factors` | List emission factors (versioned) |
| `POST` | `/api/emissions` | Create Scope 1 or 2 record |
| `GET`  | `/api/emissions` | List records (filter by scope/year) |
| `PATCH`| `/api/emissions/{id}/override` | Manual override with audit |
| `DELETE`| `/api/emissions/{id}/override` | Revert override |
| `GET`  | `/api/audit-log` | Full audit trail |
| `POST` | `/api/business-metrics` | Add business metric |
| `GET`  | `/api/analytics/yoy` | Year-over-Year emissions |
| `GET`  | `/api/analytics/hotspot` | Emission source breakdown |
| `GET`  | `/api/analytics/intensity` | kgCO₂e per unit of production |
| `GET`  | `/api/analytics/monthly-trend` | Monthly trend data |
| `GET`  | `/api/analytics/dashboard` | All KPI card data in one call |

### Example: Create a Scope 1 Record

```bash
curl -X POST http://localhost:8000/api/emissions \
  -H "Content-Type: application/json" \
  -d '{
    "activity_date": "2024-06-15",
    "activity_type": "Diesel",
    "scope": "Scope1",
    "quantity": 500,
    "unit": "Litres",
    "source_location": "Plant A"
  }'
```

**Response:**
```json
{
  "id": 121,
  "factor_id": 3,
  "activity_date": "2024-06-15",
  "activity_type": "Diesel",
  "scope": "Scope1",
  "quantity": 500.0,
  "unit": "Litres",
  "co2e_calculated": 1370.0,
  "co2e_final": 1370.0,
  "is_overridden": false
}
```

### Example: Manual Override (with audit)

```bash
curl -X PATCH http://localhost:8000/api/emissions/121/override \
  -H "Content-Type: application/json" \
  -d '{
    "new_co2e_value": 1320.0,
    "changed_by": "Dr. Priya Sharma (Environmental Lead)",
    "reason": "Verified against on-site meter — actual consumption was 482L not 500L"
  }'
```

### Example: YoY Analytics

```bash
curl "http://localhost:8000/api/analytics/yoy?year=2024"
```

### Example: Emission Intensity

```bash
curl "http://localhost:8000/api/analytics/intensity?year=2024&metric_name=Tonnes%20of%20Steel%20Produced"
```

---

## 📊 Milestone Coverage

### M1: System Design & Data Modeling 
- ✅ Architecture diagram in README
- ✅ Versioned `EmissionFactors` table with `valid_from`/`valid_to`
- ✅ `EmissionRecords` with FK to factor used
- ✅ `AuditLog` with full change tracking
- ✅ `BusinessMetrics` for intensity calculations
- ✅ Pre-populated with 3 years of mock data incl. expired factors

### M2: Advanced Analytics & Reporting Engine 
- ✅ **YoY API** (`/api/analytics/yoy`) — Scope 1 + Scope 2 + monthly breakdowns
- ✅ **Intensity API** (`/api/analytics/intensity`) — kgCO₂e per Tonne of Steel
- ✅ **Hotspot API** (`/api/analytics/hotspot`) — breakdown by source with percentages
- ✅ **Historical accuracy** — `get_factor_for_date()` always selects the valid factor for the activity date (verified with 2020–2024 expired/active factors in DB)

### M3: Core Backend API & Logic
- ✅ `POST /api/emissions` — creates Scope 1 & 2 records, validates scope match
- ✅ `PATCH /api/emissions/{id}/override` — manual override
- ✅ `DELETE /api/emissions/{id}/override` — revert override
- ✅ Full audit log: action, old/new values, who, when, why

### M4: Frontend Interface & Visualization 
- ✅ **Stacked Bar Chart** — YoY emissions with Scope 1 + Scope 2 stacks, current vs previous year
- ✅ **Donut Chart** — Emission hotspot % breakdown by source
- ✅ **Intensity Gauge** — kgCO₂e / Tonne Steel KPI card with fill bar
- ✅ **Line Chart** — Monthly emission trend with Scope 1, Scope 2, Total lines
- ✅ Submit form for Scope 1/2 records + business metrics
- ✅ Records table with inline override modal
- ✅ Audit log table with action coloring

---

## 🔧 Environment Variables

| Variable | Default | Description |
|----------|---------|-------------|
| `DATABASE_URL` | `sqlite:///./ghg_platform.db` | DB connection string |

For PostgreSQL: `DATABASE_URL=postgresql://user:pass@host:5432/ghg_db`

---

## 📝 Pre-seeded Data

On first startup, the database is populated with:

- **13 emission factors** — Diesel, Natural Gas, Petrol, LPG, Coal, Grid Electricity, District Heating — spanning 2020–2024 with expired and active versions
- **72 business metrics** — Monthly Tonnes of Steel Produced + Employee count for 2022–2024
- **120 emission records** — Monthly Diesel, Natural Gas, Grid Electricity (+ LPG from 2024)

---

## 👤 Author

Submitted for: **Data Science Developer Intern — Exascale Deep Tech & AI Pvt. Ltd.**  
Assignment: GHG Carbon Emissions Reporting Platform POC  
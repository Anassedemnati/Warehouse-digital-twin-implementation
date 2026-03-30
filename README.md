# 🏭 WDT — Warehouse Digital Twin

> Real-time Digital Twin for warehouse storage, supply chain orders, and article management.

## 🎯 Overview

WDT simulates and monitors a warehouse in real time:

- **Stock levels** per article per storage location
- **Inbound / outbound order flows** with priority and risk detection
- **Supplier lead times** and automatic reorder triggers
- **Picking route optimization** (nearest-neighbour)
- **KPI monitoring** with live alerts via WebSocket

## 🛠 Tech Stack

| Layer | Technology |
|---|---|
| Backend API | Python 3.11 + FastAPI |
| Database | PostgreSQL 15 + SQLAlchemy 2 |
| Simulation | SimPy 4 |
| Forecasting | Prophet + scikit-learn |
| Reports | openpyxl (Excel) |
| Dashboard | Streamlit |
| Deployment | Docker Compose + Nginx |

## 🚀 Quick Start

### Prerequisites

- Docker & Docker Compose
- Python 3.11+ (for local dev)

### 1. Clone & configure

```bash
cp .env.example .env
# Edit .env with your database credentials
```

### 2. Start with Docker

```bash
make dev        # Development mode (hot-reload)
make prod       # Production mode (gunicorn + nginx)
```

### 3. Run locally (without Docker)

```bash
python -m venv .venv
.venv\Scripts\activate        # Windows
pip install -r requirements.txt
alembic upgrade head
python -m uvicorn main:app --reload --host 0.0.0.0 --port 8000
```

### 4. Seed sample data

```bash
make seed
# or
python -m data.seed_articles
```

### 5. Launch dashboard

```bash
streamlit run dashboard/app.py
```

## 📁 Project Structure

```
wdt/
├── config.py                  # Environment variables & constants
├── main.py                    # FastAPI entry point + WebSocket
├── database/
│   ├── models.py              # SQLAlchemy ORM models
│   ├── schemas.py             # Pydantic v2 schemas
│   ├── crud.py                # CRUD operations
│   └── connection.py          # DB engine & session
├── simulation/
│   ├── engine.py              # SimPy simulation core
│   ├── inventory.py           # Stock level simulation
│   ├── orders.py              # Order flow simulation
│   ├── supply_chain.py        # Supplier & lead time sim
│   └── optimizer.py           # Slot & picking optimizer
├── api/
│   ├── routes_articles.py     # Article endpoints
│   ├── routes_orders.py       # Order endpoints
│   ├── routes_stock.py        # Stock movement endpoints
│   ├── routes_simulation.py   # Simulation endpoints
│   └── routes_kpi.py          # KPI & dashboard endpoints
├── services/
│   ├── forecasting.py         # Demand forecasting
│   ├── alerts.py              # KPI breach alerts
│   ├── sync.py                # ERP/WMS sync loop
│   └── excel_export.py        # openpyxl report generation
├── data/
│   ├── seed_articles.py       # Seed articles / SKUs
│   ├── seed_warehouse.py      # Seed warehouse layout
│   └── sample_orders.json     # Sample test orders
├── dashboard/
│   └── app.py                 # Streamlit dashboard
└── tests/
    ├── test_inventory.py
    ├── test_orders.py
    └── test_simulation.py
```

## 📊 API Docs

Once the server is running, visit:

- **Swagger UI:** http://localhost:8000/docs
- **ReDoc:** http://localhost:8000/redoc

## 🧪 Testing

```bash
make test
# or
pytest -v --cov=. --cov-report=term-missing
```

## 📄 License

Internal — proprietary.

---

*WDT v1.0 — March 2026*

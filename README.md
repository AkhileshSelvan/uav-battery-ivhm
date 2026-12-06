# UAV Battery IVHM Dashboard

Predictive UAV battery health monitoring prototype (`SoC`, `SoH`, `SoP`, `RUL`, 12-cell digital twin `C1`–`C12`, and live TreeSHAP explainability) trained on the KIT Li-ion Battery Aging Dataset v2.

See `SPEC.md` for the full API and artifact contract.

## Run Locally

### 1. Backend (FastAPI — Port 8000)

~~~bash
cd backend
python -m venv .venv
# Windows: .venv\Scripts\activate  |  macOS/Linux: source .venv/bin/activate
pip install -r requirements.txt
uvicorn main:app --reload --port 8000
~~~

### 2. Frontend (Next.js — Port 3000)

~~~bash
cd frontend
npm install
npm run dev
~~~

Open `http://localhost:3000` (API health check: `http://localhost:8000/api/health`).

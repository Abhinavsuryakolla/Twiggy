# Twiggy Genie

Full-stack guardrailed AI food-ordering platform built with **FastAPI + MongoDB Atlas + Streamable HTTP MCP + LangGraph** (`Backend/`) and **React + Vite + Tailwind CSS** (`frontend/`).

## Documentation
- Backend architecture, MCP server, LangGraph Genie agent, SSE streams, and pytest suites: [Backend/README.md](Backend/README.md)
- Frontend auth shell, profile editor, API client, and responsive workspace: [frontend/README.md](frontend/README.md)

## Quick Start

### 1. Backend
```powershell
cd Backend
.\.venv\Scripts\Activate.ps1
uvicorn app.main:app --reload --port 8000
```

### 2. Frontend
```bash
cd frontend
npm install
npm run dev
```

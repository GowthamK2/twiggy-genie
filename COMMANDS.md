# Development Commands
## Milestone 5 — MCP Development Commands

Start the local development server:

```powershell
$env:PORT = "8001"
python -m uvicorn backend.app.main:app --host 127.0.0.1 --port 8001 --reload
```

Verify MCP connectivity and tool registration:

```powershell
python -m backend.scripts.verify_mcp
```

Verify restaurant discovery:

```powershell
python -m backend.scripts.verify_discovery
```

Verify ordering lifecycle:

```powershell
python -m backend.scripts.verify_ordering
```

Verify MCP security:

```powershell
python -m backend.scripts.verify_mcp_security
```

Run backend regression tests:

```powershell
python -m pytest -q
```

Run lint validation:

```powershell
python -m ruff check backend
```

The ordering and security verification scripts create synthetic development database records.
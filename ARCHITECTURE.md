# System Architecture

## Implemented Foundation Architecture

FastAPI
    |
Application Configuration
    |
SQLAlchemy Session
    |
SQLAlchemy Engine and Connection Pool
    |
Psycopg 3
    |
PostgreSQL 18.7 (Docker)

### Infrastructure Decisions

- Local PostgreSQL host: 127.0.0.1
- Local PostgreSQL port: 5433
- PostgreSQL container port: 5432
- Application port: 8000
- Database migration tool: Alembic
- Application database access: Synchronous SQLAlchemy
- Migration connection pooling: NullPool

### Health Endpoints

- GET /health: Application liveness
- GET /api/v1/health: Versioned liveness
- GET /api/v1/ready: Database connectivity readiness

### Planned Architecture Components

- Authentication and user profiles
- Commerce API and database models
- Deterministic safety guardrails
- Order confirmation service
- Authenticated remote MCP server
- LangGraph agent and MCP client
- React frontend and SSE streaming
- Order tracking and preference memory
- Voice and group ordering
- Evaluation and deployment infrastructure

The planned components are not implemented as of Day 1.

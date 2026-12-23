# Design Decisions

## ADR-002 - Docker PostgreSQL for Local Development

Decision:
Use Docker PostgreSQL on host port 5433.

Reason:
Provides a reproducible database environment without
conflicting with the native PostgreSQL installation.

Trade-off:
Requires Docker Desktop to be running.

## ADR-003 - SQLAlchemy Synchronous Sessions

Decision:
Use synchronous SQLAlchemy with Psycopg 3.

Reason:
Reduces implementation complexity and supports explicit
business transaction management.

Trade-off:
Async agent and MCP handlers must avoid blocking the
event loop with synchronous database operations.

## ADR-004 - Separate Liveness and Readiness

Decision:
Keep application liveness independent of PostgreSQL.
Use a separate readiness endpoint for database connectivity.

Reason:
A temporary database outage should not incorrectly
indicate that the application process has crashed.

Evidence:
Actual readiness responses transitioned from HTTP 200
to HTTP 503 and back to HTTP 200 after a database restart.

Limitation:
Schema readiness is not checked yet.

## ADR-005 - Alembic Schema Management

Decision:
Use Alembic instead of relying on create_all for schema
evolution.

Reason:
Supports version-controlled and reviewable schema changes.

Trade-off:
Generated migrations require manual inspection.

## ADR-006 - Explicit Transaction Boundaries

Decision:
Business services will explicitly control commit and
rollback operations.

Reason:
Order creation, confirmation consumption and cart updates
must be atomic.

Status:
Session infrastructure and rollback behavior verified.
Business-level transactions remain to be implemented.

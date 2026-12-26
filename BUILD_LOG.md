## Block 1.4 - Dataset Validation

Date: 2026-12-23

Implemented:
- JSON dataset loader.
- Record count validation.
- Unique identifier validation.
- Foreign-key integrity checks.
- Dietary and allergen field validation.
- Restaurant availability validation.
- Evaluation intent structure validation.
- Dataset statistics.
- Eight dataset regression tests.
- Pytest configuration.

Technical decision:
Support spice levels 0-5 based on actual source data.

Verification:
15 tests passed.
Zero dataset validation errors.
Zero Ruff errors.

Next:
FastAPI application foundation.# Development Build Log

## Block 1.5 - FastAPI Application Foundation

Date: 2026-12-23

Implemented:
- Typed configuration using Pydantic Settings.
- Cached application settings.
- Environment-based configuration.
- Centralized application logging.
- Modular API routers.
- FastAPI application lifespan.
- Configured CORS middleware.
- Structured exception responses.
- Sensitive exception detail protection in production.
- Automated API documentation.
- 13 API integration tests.

Verified endpoints:
- GET /
- GET /health
- GET /api/v1/health
- GET /docs
- GET /redoc
- GET /openapi.json

Security foundations:
- Local environment file excluded from Git.
- Explicit allowed frontend origins.
- Production debug mode disabled.
- Generic internal server error responses.
- Authentication response headers preserved.

Results:
- All 28 tests passed.
- Zero warnings.
- Zero Ruff errors.

Next:
Docker PostgreSQL integration and database sessions.


## Day 1 - Database Foundation

### Block 1.6.1 - PostgreSQL Container

- Configured PostgreSQL 18 using Docker Compose.
- Created a persistent named volume.
- Bound PostgreSQL to localhost port 5433.
- Avoided conflict with native PostgreSQL on port 5432.
- Configured environment-based credentials.
- Verified container health and TCP connectivity.
- Verified database identity using PostgreSQL CLI.

### Block 1.6.2 - SQLAlchemy Integration

- Added PostgreSQL settings using Pydantic.
- Used SecretStr to reduce accidental credential exposure.
- Constructed connection URL using SQLAlchemy URL.create.
- Configured SQLAlchemy engine and connection pooling.
- Created declarative ORM base.
- Implemented database session factory.
- Implemented session dependency with rollback and cleanup.
- Verified authenticated database connectivity using Python.

### Block 1.6.3 - Database Readiness

- Implemented GET /api/v1/ready.
- Used SELECT 1 for database availability verification.
- Returned HTTP 503 when PostgreSQL was unavailable.
- Verified recovery after restarting PostgreSQL.
- Added six automated readiness tests.

Observed readiness responses:

- Healthy database: HTTP 200
- Stopped database: HTTP 503
- Restarted database: HTTP 200

FastAPI was not restarted during the recovery test.

### Block 1.6.4 - Alembic and Integration Tests

- Initialized Alembic migration environment.
- Integrated Alembic with application configuration.
- Configured SQLAlchemy metadata for future migrations.
- Verified online PostgreSQL migration connectivity.
- Added five real database integration tests.
- Verified transactional rollback using a temporary table.
- Resolved duplicate INI configuration and Ruff issues.

### Final Technical Verification

- Automated tests: 39 passed
- Dependency checks: 21 passed
- Regression duration: 1.81 seconds
- Ruff: All checks passed
- PostgreSQL container: Healthy

## Day 2 — Block 2.1: Core Database Models

### Implemented

- Restaurant and dish catalogue models preserving original dataset fields and IDs.
- User identity, dietary preferences and delivery address models.
- Version-controlled carts and cart items.
- Expiring order confirmation records with high-value approval requirements.
- Order and order item purchase snapshots.
- PostgreSQL-compatible schema constraints and indexes.
- Alembic metadata registration.
- Consolidated schema verification script and automated tests.

### Engineering decisions

- UUID identifiers for application-created entities.
- Decimal monetary calculations using PostgreSQL NUMERIC.
- PostgreSQL ARRAY for allergens.
- JSONB for purchase snapshots.
- Partial unique indexes for active personal carts and default addresses.
- Restrictive deletion policies for historical purchase references.

### Pending

Initial database migration, dataset insertion, runtime authorization, transaction locking and order safety enforcement.

## 2026-12-25 - Initial PostgreSQL Migration

### Implemented

- Generated initial Alembic migration.
- Reviewed generated PostgreSQL DDL.
- Applied migration revision 59ef0ea2c82a.
- Created all nine core commerce tables.
- Verified physical schema and indexes.
- Added 34 real PostgreSQL integration tests.
- Implemented rollback-only test transactions.
- Used SAVEPOINTs to isolate expected SQL failures.
- Verified SQLSTATE codes and constraint names.

### Verification

- PostgreSQL integration tests: 34 passed in 1.09s.
- Full regression suite: 123 passed in 1.97s.
- All nine business tables remained empty after tests.
- Alembic detected no pending upgrade operations.
- Ruff corrected one lint issue with no remaining issues.

### Engineering decisions

Database constraints provide defense in depth.
Application services must still enforce authorization,
ownership, consent, expiry and transactional consistency.

Integration tests currently use local Docker PostgreSQL.
CI must provision a dedicated disposable test database.

### Next

Implement transactional and idempotent catalogue seeding.

## 2026-12-25 - Catalogue Seeding Completed

Implemented transactional catalogue seeding using
SQLAlchemy and PostgreSQL.

Features:
- Batched inserts of up to 500 records.
- ON CONFLICT DO NOTHING.
- RETURNING for accurate insertion counts.
- Decimal monetary conversion.
- Full source-to-database field verification.
- Caller-owned transaction management.

Verified:
- 120 restaurants and 3000 dishes.
- Repeat execution inserted zero records.
- All 3120 records matched the source.
- 18 seeding tests passed in 3.16 seconds.
- 141 regression tests passed in 4.78 seconds.
- Zero residual test users or orders.

Resolved ERR-007:
Boolean validator return contract mismatch.

## Authentication and User Management

Date: 2026-12-25

Implemented:
- Argon2id password security utilities.
- JWT creation and verification.
- Authenticated signup, login and profile retrieval.
- Partial profile updates.
- Address creation, retrieval, update and deletion.
- Default address management using PostgreSQL row locks.
- User-scoped address ownership validation.
- Request validation and mass-assignment prevention.

Verification:
- Security utility tests: 24 passed.
- Authentication API tests: 23 passed.
- Profile and address tests: 47 passed.
- Full regression suite: 235 passed in 14.41 seconds.
- Profile and address suite: 47 passed in 7.16 seconds.
- Database rollback verified.
- No additional migration required.

Database state:
- Users: 1
- Addresses: 0
- Restaurants: 120
- Dishes: 3000
- Orders: 0

Pending:
- Evaluation token contract confirmation.
- Concurrent mutation testing.
- Deployment security hardening.

## Commerce Search Engine

Date: 2026-12-25

Implemented:
- Haversine geographical distance calculation.
- Simulated delivery travel time and ETA.
- Restaurant and dish search schemas.
- SQLAlchemy catalogue queries.
- PostgreSQL ARRAY overlap allergen filtering.
- Diet restriction intersection.
- Effective search budget calculation.
- Address-aware delivery estimates.
- Restaurant and menu API endpoints.
- Authentication and ownership enforcement.

Verified:
- ETA unit tests: 15 passed in 0.14 seconds.
- Catalogue integration tests: 38 passed in 6.26 seconds.
- Full regression suite: 288 passed in 28.61 seconds.
- Ruff: all checks passed.

Actual catalogue observations:
- Chennai restaurants: 20.
- Open Chennai restaurants: 19.
- Eligible spicy vegetarian dishes under INR 300,
  excluding peanut: 64.
- Original restaurant and dish IDs preserved.

Database state:
- Users: 1
- Addresses: 0
- Restaurants: 120
- Dishes: 3000
- Orders: 0

All temporary integration test records rolled back.
## 2026-12-25 - Deterministic Safety and Cart Commerce

Implemented a shared safety engine used by catalogue
search and transactional cart operations.

Cart restrictions are persisted in PostgreSQL so that
subsequent requests cannot silently weaken existing
dietary, allergen or budget constraints.

Implemented authenticated endpoints:

- GET /api/v1/cart
- POST /api/v1/cart/items
- PATCH /api/v1/cart/items/{dish_id}
- DELETE /api/v1/cart/items/{dish_id}
- DELETE /api/v1/cart

Successful mutations increment cart version and revoke
pending or approved confirmations.

Verification:
- 47 cart integration tests passed.
- 372 total backend tests passed.
- Full regression execution time: 21.39 seconds.
- Ruff validation passed.
- Test database records rolled back successfully.

Next milestone: secure checkout and order placement.

## Milestone 4 — Secure Checkout and Order Management

### Implementation completed

- Typed checkout, approval and order schemas.
- Deterministic checkout snapshots using canonical JSON and SHA-256.
- User-bound, cart-bound and address-bound confirmation IDs.
- Ten-minute confirmation expiration.
- Explicit password-based approval authorization.
- Two sequential approvals for orders above INR 2,000.
- Single-use confirmation consumption.
- Atomic order placement with PostgreSQL row locking.
- Historical order item and delivery address snapshots.
- Time-based order status simulation.
- Order history, tracking and cancellation APIs.
- Structured checkout error handling.
- End-to-end checkout integration tests.
- Independent-session concurrent placement verification.

### Verification results

| Verification | Result |
|---|---|
| Checkout integration tests | 36 passed |
| Concurrent placement test | 1 passed |
| Repeated concurrency runs | 5/5 passed |
| Full backend regression | 562 passed |
| Full regression duration | 28.97 seconds |
| Ruff violations | 0 |
| Remaining concurrency test users | 0 |

### Concurrency verification

Two concurrent placement requests using the same approved confirmation produced exactly one successful order and one HTTP 409 conflict in the tested scenario.

Database assertions verified that the confirmation was consumed, the cart was marked ordered and exactly one order was persisted.

### Remaining limitations

- Concurrent request submission does not prove every possible transaction interleaving is safe.
- Trusted approval UI and external MCP approval integration remain pending.
- Approval rate limiting remains pending.
- Order status simulation currently synchronizes on request rather than through live push events.
- Evaluation token compatibility and natural-language intent evaluations remain pending.


## Milestone 5 — Authenticated Remote MCP Server

### Implementation

- Integrated the official Python MCP SDK.
- Implemented Streamable HTTP transport at `/mcp`.
- Added request-scoped JWT bearer authentication.
- Implemented a Commerce API adapter that forwards authenticated requests.
- Registered all eight mandatory commerce tools with typed inputs and structured outputs.
- Reused deterministic Commerce API safety rules.
- Excluded unnecessary restaurant descriptions from MCP responses to reduce prompt injection exposure.
- Kept trusted checkout approval outside the MCP tool layer.
- Added real MCP client verification scripts.

### Verification Results

- Automated pytest regression: 576 passed.
- Ordering lifecycle verification: 18/18 checkpoints passed.
- MCP security verification: 12/12 checkpoints passed.
- Concurrent identity isolation: 10 repeated rounds passed.
- Mandatory MCP tools: 8/8 functionally verified.

### Pending Work

- Evaluation token endpoint contract.
- External AI assistant interoperability and OAuth discovery.
- Trusted frontend checkout approval.
- Natural-language agent orchestration.
- Additional MCP error-handling and cart-editing edge cases.
- Dataset evaluation intents and production deployment.

## Persistent multi-turn AI discovery

- Implemented provider-independent conversation history.
- Persisted conversation preferences in PostgreSQL.
- Added deterministic discovery argument guards.
- Implemented authenticated persistent chat API.
- Added atomic conversation version checking.
- Implemented grounded recommendation rendering.
- Optimized straightforward discovery to one LLM inference.
- Added previous-recommendation exclusion for follow-ups.
- Added provider rate-limit and nested exception handling.
- Added redundant spice keyword normalization.
- Verified real multi-turn Groq and Gemini integration.
- Added concurrent conversation regression tests.

Validation:
- Full suite: 786 tests passed.
- Same-conversation concurrent updates: conflict protection tested.
- Independent conversations: concurrent execution tested.
- No cart mutations or orders during discovery verification.

## Step 7 - Trusted Conversational Cart Execution

Completed:
- Deterministic cart intent resolution.
- Verified ordinal, dish ID and quantity selection.
- Structured chat cart responses.
- Client conversation version validation.
- Atomic cart and conversation persistence.
- Catalogue price and delivery preference revalidation.
- Sequential and concurrent replay protection.
- Concurrent aggregate budget enforcement.
- LLM-free execution of supported cart commands.

Verification:
- 46 additional automated tests.
- 832 total tests passed.
- All three concurrent cart mutation scenarios passed.
- Ruff passed.
- Alembic reported no schema drift.

Architecture:
Internal trusted cart commands use shared commerce services
within a PostgreSQL transaction. External MCP tools remain
unchanged.
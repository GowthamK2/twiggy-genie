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

## Core Commerce Schema Decisions

### Preserve source identifiers

Use the original restaurant and dish identifiers to maintain dataset integrity and evaluation compatibility.

### Monetary precision

Use Decimal and PostgreSQL NUMERIC instead of binary floating-point arithmetic for monetary values.

### Versioned carts

Bind order previews to a cart version and canonical purchase snapshot. Reject stale confirmations when purchase details change.

### Explicit approval

Store approval state separately from the confirmation identifier. A confirmation identifier alone is not proof of user consent.

Require separate verified approval actions for high-value purchases above ₹2,000.

### Purchase snapshots

Store historical dish details, prices and delivery address information to prevent catalogue changes from altering previous purchases.

### Database integrity

Use foreign keys, check constraints, unique constraints and partial unique indexes as additional integrity boundaries.

### Known limitations

The schema does not independently enforce cross-table ownership consistency, genuine user consent, all order state transitions or concurrent approval consumption. These require transactional service logic and integration tests.

PostgreSQL-specific types reduce database portability. Group ordering, tracking events and preference memory require additional implementation.

## Decision: Database-Level Defense in Depth

### Context

An AI-driven commerce system must not depend solely on
LLM instructions for transaction integrity.

### Decision

Enforce structural invariants using PostgreSQL constraints,
foreign keys and partial unique indexes.

Use unique cart and confirmation references in orders
to prevent duplicate purchases at the database level.

### Alternatives

1. Application validation only.
2. Database validation only.
3. Application validation combined with database constraints.

### Selected approach

Option 3.

### Rationale

Application services enforce business rules and authorization.

Database constraints provide an additional protection layer
against invalid writes and implementation errors.

### Verification

34 real PostgreSQL integration tests passed.

### Limitations

Database constraints alone cannot establish genuine consent,
validate cross-table ownership or prevent every race condition.

Order placement requires transactional locking,
ownership checks and atomic confirmation consumption.

## Design Decision - Idempotent Catalogue Seeding

Context:
The assignment provides a fixed catalogue with
original restaurant and dish identifiers.

Alternatives:
1. Delete and reinsert catalogue records.
2. Automatically overwrite existing records.
3. Insert missing records and verify existing values.

Decision:
Option 3.

Implementation:
- PostgreSQL ON CONFLICT DO NOTHING.
- Full source-to-database field comparison.
- Single caller-owned transaction.
- Original dataset IDs preserved.

Benefits:
- Prevents duplicate catalogue records.
- Avoids silent data overwrites.
- Detects unexpected catalogue changes.
- Supports repeatable initialization.

Limitations:
- Designed for a fixed initial catalogue.
- Production catalogue updates require a separate
  synchronization and versioning strategy.
- Concurrent catalogue updates are not tested.
- Rollback integration test covers insertion helpers
  within a SAVEPOINT, not every CLI failure scenario.

## Authentication and Address Management

### Password Security
Argon2id is used instead of storing plaintext passwords
or using fast general-purpose hashes.

### JWT Authentication
Tokens identify users through validated UUID subject claims.
Signature, issuer, audience and expiration are verified.

### Resource Ownership
Address queries include the authenticated user ID.
Unauthorized resource access returns HTTP 404.

### Profile Updates
PATCH updates only explicitly supplied fields.
Unexpected fields are rejected by Pydantic.

### Default Address
The first address automatically becomes the default.
Deleting the default promotes another saved address.
A partial unique index prevents multiple default addresses.
User-row locking serializes address mutation requests.

### Integration Testing
Tests execute against PostgreSQL using transaction
savepoints and outer transaction rollback.

### Limitations
Concurrent address operations are not yet tested.
Coordinates are client supplied and not geocoded.
Profile and address changes must be revalidated at checkout.
JWT revocation and rate limiting remain pending.

## Commerce Search and ETA

### Deterministic Search

The backend enforces dietary, allergen, price and
availability restrictions independently of the LLM.

### Dietary Restrictions

Requested dietary permissions are intersected with
stored profile permissions. Jain requirements are
enforced through the jain_friendly field.

### Allergen Restrictions

Stored and requested allergens are combined using
set union. PostgreSQL ARRAY overlap excludes
dishes containing declared prohibited allergens.

### Search Budget

The stricter of the stored default budget and
requested maximum dish price is applied.

Final cart totals require independent validation.

### Delivery ETA

ETA consists of preparation time and estimated
travel time.

Simulation assumptions:
- Earth radius: 6371 km.
- Road distance multiplier: 1.3.
- Average delivery speed: 25 km/h.
- Minimum travel time: 5 minutes.

No ETA is fabricated when a delivery address
is unavailable.

### Limitations

- No live traffic or routing integration.
- No real-world cross-contamination verification.
- Availability uses the dataset is_open flag.
- ETA filtering and sorting currently run in Python.
- Raw catalogue descriptions are untrusted content.
- Cart and checkout safety require revalidation.
- Evaluation token contract remains unconfirmed.
## Persistent Cart Safety Policy

### Decision

Persist effective dietary restrictions, excluded
allergens, maximum total and Jain requirements in
the active cart.

### Rationale

Multi-turn conversations may omit previously stated
restrictions. Persisting the effective policy prevents
later cart requests from silently weakening them.

### Policy combination

- Allowed dietary types: intersection.
- Excluded allergens: union.
- Maximum total: minimum applicable budget.
- Jain requirement: logical OR.

### Trade-offs

This conservative approach also retains effective
profile restrictions until the cart is abandoned.

A legitimate preference change may require an explicit
cart reset. The AI agent must not use cart clearing
as an autonomous safety bypass.

## Transactional Cart Mutation

Cart mutations use user and cart row locks, validate
proposed state, increment cart version and revoke
outdated confirmations within the transaction.

Rejected operations are rolled back.

Sequential integration tests verify these behaviors.
Concurrent-request testing remains necessary.

## Structured Safety Errors

Safety conflicts return HTTP 409 with machine-readable
violation codes and proposed monetary totals.

This enables clients and agents to identify failures
without parsing arbitrary natural-language messages.

## Current Limitations

Delivery fees currently use a zero-fee policy.
Checkout must independently validate the delivery
address, authoritative prices and final cart safety.

High-value approval count is calculated, but genuine
user consent and confirmation consumption require
the upcoming checkout implementation.


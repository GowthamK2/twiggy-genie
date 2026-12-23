# Errors and Resolutions


# Errors and Resolutions

## ERR-001: Python launcher unavailable

Problem:
The py command was not recognized.

Resolution:
Used the existing Python interpreter directly.

Status: Resolved for project development.

## ERR-002: PostgreSQL CLI not recognized

Problem:
psql and pg_isready were not accessible.

Root cause:
PostgreSQL bin directory was missing from PATH.

Resolution:
Added the PostgreSQL 18 bin directory to the
current PowerShell session.

Status: Resolved for current terminal session.

## ERR-003: PostgreSQL authentication failure

Problem:
Initial password authentication failed.

Resolution:
Subsequent authentication succeeded.

Status: Resolved.

## ERR-004: Docker Engine unavailable

Problem:
Docker CLI could not connect to the Docker Engine.

Resolution:
Docker Desktop was started and engine
connectivity was verified.

Verification:
Successfully executed the hello-world container.

Status: Resolved.

## ERR-005: Docker Compose version command

Problem:
docker compose --version displayed command usage.

Resolution:
Used docker compose version.

Status: Resolved.

## Dataset Validation and Code Quality Issues

Date: 2026-12-23
Status: Resolved

### Spice-Level Mismatch
- README specifies spice levels 1-5.
- Actual dataset contains 430 dishes with spice level 0.
- Updated validation to accept integer levels 0-5.
- Preserved original dataset records and identifiers.
- Added regression tests for zero-spice records.

### Ruff I001
- Cause: Import formatting.
- Resolution: Ruff automatic fix.

### Ruff TRY004
- Cause: ValueError used for an invalid object type.
- Resolution: Replaced ValueError with TypeError.

### Verification
- Dataset validation: PASSED
- Validation errors: 0
- Ruff: PASSED
- Pytest: 15 passed in 1.43 seconds.

## Pytest Collection Warning

Date: 2026-12-23
Status: Resolved

Problem:
Pytest attempted to collect the TestPayload Pydantic
model as a test class.

Root Cause:
Pytest automatically discovers classes whose names
begin with Test.

Resolution:
Renamed TestPayload to QuantityPayload and updated
its references.

Verification:
- 13 API tests passed in 0.41 seconds.
- 28 total tests passed in 1.59 seconds.
- Zero warnings.

Lesson Learned:
Avoid test discovery naming conventions for ordinary
helper classes and application models.
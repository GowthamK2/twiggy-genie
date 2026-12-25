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


## Day 1 - Database Foundation Errors

### DuplicateOptionError in Alembic

Error:
configparser.DuplicateOptionError

Root cause:
The script_location option appeared twice in the
[alembic] section of alembic.ini.

Resolution:
Removed the duplicate configuration entry.

Verification:
- Exactly one script_location entry remains.
- Python ConfigParser validation passed.
- Alembic connected successfully to PostgreSQL.

Status: Resolved

### Ruff BLE001

Error:
Do not catch blind exception: Exception

Affected file:
backend/scripts/verify_dependencies.py

Root cause:
The dependency diagnostic script intentionally catches
package import failures to continue checking other packages.

Resolution:
Added a targeted noqa: BLE001 suppression with an
explanatory comment.

Verification:
- Ruff checks passed.
- All 21 dependency import checks passed.

Status: Resolved

### Missing Database Test File

Error:
File or directory not found:
backend/tests/test_database.py

Root cause:
The integration test file had not yet been created.

Resolution:
Created and saved the database integration test file.

Verification:
- File existence check returned True.
- All five database integration tests passed.
- Full regression suite passed all 39 tests.

Status: Resolved

## ERR-007 - Dataset Validator Return Contract Mismatch

Date: 2026-12-25
Status: RESOLVED
Component: backend/scripts/seed_catalogue.py

### Symptom

Dataset validation passed with zero errors,
but the seed script reported validation failure.

### Root cause

validate_dataset() returns a Boolean.

The seed script incorrectly expected integer
exit code 0 as the success value.

### Resolution

Replaced:

if validation_result != 0:

With:

if validation_result is not True:

### Verified result

- 120 restaurants inserted.
- 3000 dishes inserted.
- All 3120 records verified.
- Original IDs preserved.
- Transaction committed successfully.

### Lesson

Verify function return contracts before integrating
existing modules.

Add regression tests for both successful and
failed validation paths.

Regression verification:
- Validator success path: PASSED
- Validator failure path: PASSED
- All 18 catalogue seeding tests: PASSED
- Full regression suite: 141 PASSED

Final status: RESOLVED AND REGRESSION TESTED
## ERR-010 - Ruff style violations in safety service

Resolution: corrected Decimal construction style and
applied Ruff fixes.

Verification: all 37 safety service tests passed.

## ERR-011 - Cart service import ordering

Resolution: applied Ruff automatic import fixes.

Verification: service imports and regression tests
passed.

## Cart integration test implementation

Three Ruff-fixable issues were reported and corrected.
Exact individual rule codes were not captured.

All 47 cart integration tests passed on the first
functional execution. No functional failures recorded.

## Milestone 5 — Uvicorn Port Binding Conflict

**Error:** WinError 10048 — Only one usage of each socket address is normally permitted.

**Root cause:** An existing Uvicorn process was already listening on port 8001.

**Resolution:**

1. Identified the listening process using Get-NetTCPConnection.
2. Verified its command line using Get-CimInstance.
3. Stopped the confirmed Twiggy Genie process.
4. Verified that the port was released.
5. Set the application PORT environment variable to 8001.
6. Restarted Uvicorn with automatic development reload.

**Learning:** Environment variables belong to the process environment. Changing a variable in another terminal does not update an already-running server.

**Status:** Resolved and verified through subsequent successful MCP requests.

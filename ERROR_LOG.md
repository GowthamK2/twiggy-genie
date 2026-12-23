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

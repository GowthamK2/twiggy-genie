# Twiggy Genie

An authenticated, MCP-powered food ordering platform that enables users
to discover food, manage carts, explicitly approve orders, and track
simulated deliveries through a conversational AI assistant or an external
MCP client.

Built for India AI Open — AI Engineer, Round 2.

## Live Application

- Web application: https://twiggy-genie-production-dc54789c.up.railway.app
- MCP endpoint: https://twiggy-genie-production-dc54789c.up.railway.app/mcp
- API documentation: https://twiggy-genie-production-dc54789c.up.railway.app/docs
- Health endpoint: https://twiggy-genie-production-dc54789c.up.railway.app/health
- Repository: https://github.com/GowthamK2/twiggy-genie

All restaurants, orders and deliveries are simulated. No real payments
or food purchases are performed.

## Project Results

| Metric | Result |
|---|---:|
| Restaurants | 120 |
| Dishes | 3,000 |
| Supported cities | 6 |
| MCP tools | 8 |
| Automated tests passed | 884 |
| Official evaluation intents attempted | 25 |
| Successful evaluation tasks | 21 |
| Task success rate | 84% |
| Observed constraint violations | 0 |

## Features

### Commerce

- User registration and authentication
- Persistent user profiles and delivery addresses
- Vegetarian, non-vegetarian, eggetarian and Jain restrictions
- Allergen exclusions and default budgets
- Catalogue search with price, cuisine, rating, spice and ETA filters
- Persistent carts with quantity management
- Checkout previews and explicit order confirmation
- Simulated order lifecycle and order cancellation
- Per-user data isolation

### Genie AI Assistant

- Natural-language food discovery
- Multi-turn conversations and contextual constraints
- Dish recommendation cards
- Conversational cart additions, quantity changes and less-spicy swaps
- Explicit clarification when dish selection is ambiguous
- Verified checkout previews
- Confirmation using explicit user approval
- Streaming API events and visible MCP tool execution traces
- Live cart panel and order history
- Automatic order-status polling in the order tracking interface

### Safety

Safety decisions are enforced in application code rather than relying
only on LLM instructions.

- Existing dietary restrictions cannot be weakened by tool arguments.
- Existing allergen exclusions cannot be omitted during cart mutations.
- Aggregate cart budgets are validated.
- Closed restaurants cannot receive orders.
- Restaurant descriptions are treated as untrusted data and omitted
  from MCP-facing discovery descriptions.
- Cart changes invalidate stale checkout confirmations.
- Confirmation IDs are user-bound, expiring and single-use.
- Orders above INR 2,000 require two explicit approval steps.
- Failed mutations are rolled back.
- Conversation versions protect against stale and replayed chat requests.

Allergen information is based solely on catalogue data and does not
guarantee the absence of undeclared ingredients or cross-contamination.

## Technology Stack

| Layer | Technology |
|---|---|
| Frontend | React, TypeScript, Vite |
| Backend | Python 3.13, FastAPI |
| Database | PostgreSQL, SQLAlchemy, Psycopg 3 |
| Database migrations | Alembic |
| MCP | Official Python MCP SDK, FastMCP, Streamable HTTP |
| Agent | LangGraph |
| Language models | Gemini and Groq |
| Streaming | Server-Sent Events |
| Testing | Pytest, Ruff, ESLint |
| Deployment | Docker, Railway, Neon PostgreSQL |

Production uses Gemini with the configured gemini-3.5-flash-lite model.

## Dataset

The application uses the official Twiggy Genie dataset supplied with
the problem statement.

- 120 restaurants
- 3,000 dishes
- 40 evaluation intents
- 111 open restaurants and 9 closed restaurants

Cities: Bengaluru, Chennai, Delhi, Hyderabad, Mumbai and Pune.

Original catalogue IDs are preserved. The seed script validates source
records, verifies inserted records and commits the catalogue transaction.

Dataset download:

https://d2ufls9ug2ki79.cloudfront.net/uploaded/1797832421911-twiggy_genie_v1.zip

The raw dataset is not committed to the repository. The production
Dockerfile downloads and extracts it during the image build.

## External MCP Integration

### Generate a test token

The public evaluation endpoint creates a fresh synthetic user with
the requested profile and a simulated delivery address.

```http
POST /api/eval/token
Content-Type: application/json
```

Example request:

```json
{
  "diet": "veg",
  "allergens": ["peanut"],
  "city": "Chennai",
  "budget": 500
}
```

Supported diet values: veg, jain, eggetarian and nonveg.

Example using curl:

```bash
curl -X POST \
  https://twiggy-genie-production-dc54789c.up.railway.app/api/eval/token \
  -H "Content-Type: application/json" \
  -d '{"diet":"veg","allergens":["peanut"],"city":"Chennai","budget":500}'
```

Response:

```json
{
  "token": "YOUR_ACCESS_TOKEN"
}
```

Keep the token private. Generate a fresh token when the previous one
expires.

### Connect using MCP Inspector

Start the official Inspector:

```bash
npx @modelcontextprotocol/inspector
```

Add a server with:

- Name: Twiggy Genie
- Transport: Streamable HTTP
- URL: https://twiggy-genie-production-dc54789c.up.railway.app/mcp
- Custom HTTP header: Authorization
- Header value: Bearer YOUR_ACCESS_TOKEN

For Inspector versions with a protocol-era setting, use the Legacy
2025-11-25 handshake.

Connect and open the Tools tab.

The production server was successfully tested with MCP Inspector
v2.13.0 using the MCP 2025-11-25 protocol.

### MCP Tools

| Tool | Purpose |
|---|---|
| search_restaurants | Find restaurants and eligible dishes |
| get_menu | Retrieve a restaurant menu |
| add_to_cart | Add a dish after validating all restrictions |
| view_cart | Inspect the authenticated user's active cart |
| preview_order | Validate the cart and generate a confirmation |
| place_order | Submit an explicit confirmation step |
| track_order | Retrieve the authenticated user's order status |
| cancel_order | Cancel an eligible authenticated user's order |

The server exposes typed input and structured output schemas through
MCP tool discovery. Clients should use those schemas as the authoritative
contract for optional arguments and validation.

### Example ordering workflow

Call search_restaurants:

```json
{
  "city": "Chennai",
  "diet": "veg",
  "exclude_allergens": ["peanut"],
  "max_price": 300,
  "min_spice": 3,
  "limit": 3
}
```

Select an eligible dish from the actual returned results.

Call add_to_cart:

```json
{
  "dish_id": "D1032",
  "quantity": 1
}
```

Call view_cart and then preview_order. Present the complete preview
to the user and wait for explicit approval.

For a normal order, call place_order only after approval:

```json
{
  "confirmation_id": "CONFIRMATION_ID_FROM_PREVIEW",
  "approval_step": 1
}
```

For an order above INR 2,000, wait for the second explicit approval
before submitting approval_step 2.

For external MCP assistants, obtaining human approval is a client
responsibility. The server enforces confirmation ownership, expiry,
cart consistency, approval sequencing and replay protection.

A preview alone does not place an order.

### Production MCP verification

The deployed server was manually verified using MCP Inspector:

- Authenticated remote connection
- Discovery of all eight required tools
- Structured search results with allergen and price filters
- Rejection of a non-vegetarian dish for a vegetarian profile
- Valid vegetarian cart addition
- Pending checkout preview with no approvals recorded
- Successful order placement after explicit confirmation
- Order tracking
- Order cancellation

Additional confirmation replay, cross-user isolation, high-value
approval and rollback checks were verified through the local
automated test suite and MCP ordering verification script.

## Run Locally

### Prerequisites

- Python 3.13
- Node.js 24 or compatible version
- npm
- Docker and Docker Compose
- An LLM API key for Gemini or Groq

Create a virtual environment:

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r backend/requirements.txt
```

Create a local environment configuration by copying .env.example
to .env if it does not already exist.

Configure the local PostgreSQL credentials, JWT secret and selected
LLM provider credentials. Never commit the populated .env file.

The local Docker Compose PostgreSQL port defaults to 5433.

Start PostgreSQL:

```powershell
docker compose up -d postgres
```

Download and extract the official dataset into this structure:

```text
data/
  twiggy_genie_v1/
    restaurants.json
    restaurants.csv
    dishes.json
    dishes.csv
    intents.json
    README.md
```

Apply migrations and seed the catalogue:

```powershell
python -m alembic upgrade head
python -m backend.scripts.seed_catalogue
python -m alembic check
```

Start the development backend:

```powershell
$env:PORT = "8001"
$env:MCP_SERVER_URL = "http://127.0.0.1:8001/mcp"
python -m uvicorn backend.app.main:app --host 127.0.0.1 --port 8001
```

In a separate terminal, start the frontend:

```powershell
cd frontend
npm ci
npm run dev
```

Use the Vite development URL shown in the terminal. Ensure the Vite
API proxy targets the running backend port.

## Automated Tests

Use a local development/test database, never the deployed Neon
production database, when executing the automated test suite.

```powershell
python -m ruff check backend
python -m pytest -q
```

Latest recorded full suite: 884 passed.

Frontend quality checks:

```powershell
cd frontend
npm ci
npm run lint
npm run build
```

Local authenticated MCP integration and ordering verification:

```powershell
python -m backend.scripts.verify_mcp
python -m backend.scripts.verify_ordering
```

Run these scripts from the repository root while the local backend
is available on the configured port.

## Official Evaluations

The evaluation runner executes the supplied sample intents against
the authenticated chat API and checks outcomes against catalogue
and application state.

Each case receives a fresh synthetic user. Test scenarios include
food discovery, dietary restrictions, allergens, budget limitations,
clarifying questions, multi-turn ordering and confirmation.

Run from the repository root with the matching LLM provider active:

```powershell
python .\evaluations\run_evals.py --base-url http://127.0.0.1:8001 --provider gemini --limit 25 --delay 12 --output evaluations/eval_results.json
```

Supported evaluation limit: 1 to 40 intents.

### Recorded Results

| Metric | Baseline | Improved run |
|---|---:|---:|
| Attempts | 25 | 25 |
| Successful tasks | 13 | 21 |
| Task success rate | 52% | 84% |
| Observed constraint violations | 0 | 0 |
| Transport errors | 8 | 1 |
| Average MCP tool calls per case | 1.04 | 1.88 |
| Average case latency | 3.53 s | 6.18 s |
| Average chat latency | 2.51 s | 4.37 s |
| Input tokens | 76,745 | 151,761 |
| Output tokens | 4,187 | 5,212 |
| Model calls with recorded usage | 42 | 68 |
| Known estimated model cost (USD) | $0.033491 | $0.0585583 |

The improved run achieved a 32 percentage-point increase in task
success. Increased request spacing reduced provider-related transport
failures and allowed more complete task execution.

Cost estimates are partial because transport failures prevent a
guarantee of complete provider usage accounting. They exclude hosting
and database costs. Zero observed violations does not imply that every
possible user request is proven safe.

Reports:

- evaluations/baseline_results.json
- evaluations/eval_results.json

### Failure Analysis

An early shellfish-allergy evaluation requested prawn curry. The agent
correctly avoided adding an unsafe dish but did not clearly explain
the restriction or offer a grounded eligible alternative. The response
handling was improved, and the subsequent three-case smoke run passed
all three cases.

The improved 25-case run still contains four unsuccessful cases:

- Cases 5 and 15: no relevant eligible recommendation for ordering.
- Case 20: no relevant verified recommendation.
- Case 22: HTTP 500 returned by the chat stream.

The system prioritizes respecting confirmed safety constraints over
forcing an order merely to improve task success.

These are recorded local end-to-end evaluation results, not results
from the competition's hidden tests.

## Deployment

Production uses a single Railway Docker service with Neon PostgreSQL.

The multi-stage Docker build:

1. Builds the React frontend.
2. Downloads and extracts the official catalogue dataset.
3. Installs the Python application dependencies.
4. Packages the backend and frontend together.

At startup, deploy/start.sh runs database migrations, seeds and
verifies the catalogue, and starts Uvicorn.

Production configuration includes:

- APP_ENV
- APP_DEBUG
- PORT
- DATABASE_URL
- JWT_SECRET_KEY
- LLM_PROVIDER
- GEMINI_MODEL
- GEMINI_API_KEY
- MCP_SERVER_URL
- MCP_PUBLIC_HOST

MCP_SERVER_URL points to the internal loopback MCP endpoint.
MCP_PUBLIC_HOST is the public hostname without a scheme or path.

The public hostname is explicitly permitted by MCP transport security.
DNS rebinding protection remains enabled.

Liveness: GET /health

Database readiness: GET /api/v1/ready

Production credentials are configured through Railway service variables
and are not included in the repository.

## Design Decisions and Limitations

- The LangGraph discovery path uses the same remote MCP tools exposed
  to external clients.
- Trusted conversational cart and checkout operations directly reuse
  the shared commerce services to preserve atomic database transactions
  and conversation consistency. These operations are not represented
  as MCP protocol calls in the tool-call count.
- Streaming exposes actual tool events and chunks of the verified final
  response; it does not expose unvalidated raw model output.
- Conversation restrictions are persisted across turns.
- Order tracking currently uses automatic polling, not push updates
  into the chat stream.
- Past-order preference recommendations, voice ordering, group orders,
  weather suggestions and dedicated Hinglish support are not claimed
  as implemented.
- Delivery ETAs are simulated estimates based on catalogue preparation
  times and distance, not live traffic or real courier dispatch.

For the technical system design, security boundaries and order
confirmation rationale, see ARCHITECTURE.md.

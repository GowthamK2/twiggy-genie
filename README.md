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

Final enhanced release, verified locally on 27 December 2026.

| Metric | Result |
|---|---:|
| Backend automated tests | 922 passed |
| Official sample intents evaluated | 25 |
| Successful tasks | 22 / 25 |
| Task success rate | 88% |
| Improvement over baseline | 36 percentage points |
| Observed constraint violations | 0 |
| Transport errors | 0 |
| Average MCP calls per case | 1.76 |
| Average case latency | 10.67 seconds |
| Average chat latency | 7.00 seconds |
| Estimated model cost | $0.0609928 |

Backend Ruff, frontend ESLint and TypeScript production build passed.
Group ordering was manually verified with three authenticated participants.

These are local evaluation results, not hidden competition results.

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

### Bonus Features

- Personalized recommendations using previous order history.
- Authenticated server-sent order status notifications in chat.
- Browser voice input with editable transcripts and speech playback.
- English and common Roman-script Hinglish commands.
- Time- and weather-aware recommendations using Open-Meteo.
- Authenticated group ordering with shareable invitations.
- Explicit cart reset and saved conversation restoration.

Group ordering supports up to 10 participants and 24-hour invitations.
Members share their cart selections. The host merges eligible guest
selections before reviewing the normal checkout confirmation.
Neither merging nor previewing automatically places an order.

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

Latest recorded full backend suite: 922 passed.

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
python .\evaluations\run_evals.py --base-url http://127.0.0.1:8001 --provider gemini --limit 25 --delay 12 --output evaluations/rerun_results.json
```

Supported evaluation limit: 1 to 40 intents.

### Recorded Results

| Metric | Baseline | Improved | Final |
|---|---:|---:|---:|
| Attempts | 25 | 25 | 25 |
| Successful tasks | 13 | 21 | 22 |
| Task success rate | 52% | 84% | 88% |
| Observed constraint violations | 0 | 0 | 0 |
| Transport errors | 8 | 1 | 0 |
| Average MCP calls per case | 1.04 | 1.88 | 1.76 |
| Average case latency | 3.53 s | 6.18 s | 10.67 s |
| Average chat latency | 2.51 s | 4.37 s | 7.00 s |
| Input tokens | 76,745 | 151,761 | 159,076 |
| Output tokens | 4,187 | 5,212 | 5,308 |
| Model calls with recorded usage | 42 | 68 | 67 |
| Estimated model cost (USD) | $0.033491 | $0.0585583 | $0.0609928 |

The final evaluation used Gemini with 12-second spacing.
Evaluated source revision: 9bf7680.

All attempted cases, including failures, are retained.
Cost estimates exclude hosting and database costs.

Reports:

- [Baseline results](evaluations/baseline_results.json)
- [Improved results](evaluations/eval_results.json)
- [Final results](evaluations/final_results.json)

### Failure Analysis

Cases 5 and 15 failed relevant eligible recommendation requirements.
Case 20 failed verified recommendation relevance.
Case 15 also took 127.65 seconds.

A separate attempt obtained 14 successful tasks and nine transport
failures because the backend was using Groq while the evaluation was
labelled Gemini. It is not a valid Gemini comparison, and its cost
metadata is unreliable.

The provider was corrected before executing the final evaluation.
The evaluator provider flag does not switch the backend provider.

Zero observed violations does not prove safety for every possible
request. Eligibility and explicit approval take priority over forcing
task completion.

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

- LangGraph discovery uses the authenticated MCP tools available to
  external clients.
- Trusted cart and checkout handlers directly reuse shared commerce
  services to maintain transactional consistency.
- Streaming exposes actual tool events and verified final responses,
  not unvalidated raw model output.
- Saved profile restrictions remain applicable when an active cart
  is explicitly reset.
- Catalogue allergen records cannot guarantee the absence of
  undeclared ingredients or cross-contamination.
- Delivery times, fulfilment and payment are simulated.
- Order tracking uses polling alongside authenticated chat SSE updates.
- Browser voice features depend on browser availability.
- Hinglish support covers common Roman-script commands and does not
  claim comprehensive multilingual understanding.
- Weather estimates use Open-Meteo, licensed under CC BY 4.0.
  The demo uses its non-commercial service. Time context remains
  available when weather data is unavailable.
- Group selections use snapshots and manual refresh. Participants
  must reshare after changing their carts. Split payment is not supported.
- Recommendation relevance, provider availability and latency
  remain limitations.
- Hosting availability depends on active infrastructure and model quota.

See [ARCHITECTURE.md](ARCHITECTURE.md) for system design details.

## Test Login

Public reviewer account:

- Email: twiggy.demo2026@example.com
- Password: TwiggyDemo2026!
- City: Bengaluru

This is an intentionally public, non-privileged demo account.
Reviewers can also register a fresh account.

Configuration template: [.env.example](.env.example).

## Feature Status

| Feature | Status |
|---|---|
| Authentication and profiles | Implemented |
| Catalogue search and discovery | Implemented |
| Eight remote MCP tools | Implemented |
| LangGraph conversational agent | Implemented |
| Dietary, allergen and budget validation | Implemented |
| Checkout confirmation | Implemented |
| Order tracking and cancellation | Implemented |
| Saved conversations | Implemented |
| Streaming responses | Implemented |
| Personalized recommendations | Implemented |
| Live order notifications | Implemented |
| Voice input and playback | Browser-dependent |
| Roman-script Hinglish | Supported common commands |
| Time and weather recommendations | Implemented |
| Multi-user group ordering | Implemented |
| Backend tests | 922 passed |
| Official sample intent evaluation | 22/25 passed (88%) |

## AI Usage Log

ChatGPT was used as an AI-assisted development partner for architecture
planning, implementation guidance, code generation, debugging,
regression tests and documentation.

I executed the implementation, tested application behavior,
reviewed evaluation outcomes, verified multi-user workflows,
and deployed the system using GitHub and Railway.

All reported test and evaluation results come from recorded
execution rather than generated or hypothetical results.

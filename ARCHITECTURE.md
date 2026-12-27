# Twiggy Genie — System Architecture

## 1. Overview

Twiggy Genie is an authenticated, simulated food commerce platform
with two interaction surfaces:

1. An external MCP-compatible AI assistant.
2. Genie's first-party conversational React web application.

Both surfaces share the same authoritative commerce data, cart
validation, safety policy and order confirmation services.

The LLM interprets natural-language requests. It is not the authority
for eligibility, prices, allergens, budgets, order confirmation or
order ownership.

## 2. High-Level Architecture

```mermaid
flowchart TB
    User[User] --> UI[React Web Application]
    External[External MCP Client] --> MCP[Authenticated MCP Endpoint]

    UI --> API[FastAPI REST and SSE API]
    API --> Auth[Authentication and User Profile]
    API --> Chat[Chat and Conversation Service]

    Chat --> Agent[LangGraph Agent]
    Agent --> LLM[Gemini or Groq]
    Agent --> Client[Official MCP Client]
    Client --> MCP

    MCP --> Discovery[Catalogue Service]
    MCP --> Cart[Cart Service]
    MCP --> Checkout[Checkout and Confirmation Service]
    MCP --> Orders[Order and Lifecycle Services]

    Chat --> Trusted[Trusted Cart and Checkout Execution]
    Trusted --> Cart
    Trusted --> Checkout
    Trusted --> Orders

    Discovery --> Safety[Deterministic Safety Policy]
    Cart --> Safety
    Checkout --> Safety
    Orders --> Safety

    Auth --> DB[(PostgreSQL)]
    Chat --> DB
    Discovery --> DB
    Cart --> DB
    Checkout --> DB
    Orders --> DB
```

## 3. Application Layers

### Commerce API

FastAPI provides authenticated endpoints for:

- Signup, login and user profiles
- Delivery addresses
- Restaurant and dish discovery
- Cart management
- Checkout previews and confirmations
- Order history, tracking and cancellation
- Persistent conversations
- Chat and streaming chat

The public evaluation token endpoint creates isolated synthetic
evaluation users.

The commerce services remain the source of truth regardless of
whether an operation originates from REST, MCP or the web agent.

### Persistence

PostgreSQL stores:

- Users and profiles
- Delivery addresses
- Restaurants and dishes
- Carts and cart items
- Cart safety restrictions
- Order confirmation records
- Orders and order items
- Conversations and messages

SQLAlchemy provides database access, Psycopg 3 provides PostgreSQL
connectivity, and Alembic manages schema migrations.

Transactions coordinate related changes. Failed mutations are rolled
back instead of leaving partially updated cart or conversation state.

### MCP Server

The official Python MCP SDK exposes eight tools through Streamable
HTTP at /mcp.

The FastMCP runtime uses stateless HTTP and structured JSON responses.

Each request is authenticated with a per-user bearer token. All
commerce operations execute against the authenticated user's data.

Discovery and order responses use typed schemas. Tool arguments are
validated before authoritative service operations.

Transport security allows explicitly configured hosts and origins.
DNS rebinding protection is enabled.

## 4. Agent Execution

Genie uses LangGraph to coordinate LLM inference, tool execution,
conversation context and grounded responses.

```mermaid
flowchart TD
    A[Authenticated user message] --> B[Load conversation and user restrictions]
    B --> C{Recognized trusted operation?}
    C -->|Cart or checkout intent| D[Validate against trusted context]
    C -->|Discovery or other request| E[LangGraph and LLM]
    E --> F[Validate tool arguments]
    F --> G[Call authenticated MCP tool]
    G --> H[Process structured result]
    H --> I{Sufficient verified information?}
    I -->|No| E
    I -->|Yes| J[Ground response in results]
    D --> K[Execute shared commerce service]
    K --> L[Persist consistent state and response]
    J --> L
    L --> M[Return response and stream events]
```

The agent maintains conversation restrictions, recommendation context
and execution limits.

Simple grounded discovery requests can produce responses from a
verified catalogue result without an additional model inference.

For cart and checkout operations where atomic history and commerce
changes are necessary, trusted deterministic handlers reuse the same
commerce services rather than making a separate MCP round trip.

This distinction is exposed in execution metrics: only actual MCP
tool calls are counted as MCP calls.

## 5. Deterministic Safety

The safety policy combines:

- Persistent user diet
- Jain requirements
- Profile allergens
- Additional conversation restrictions
- Effective budget
- Persisted cart safety policy

Restrictions cannot be weakened by a new tool argument or by omitting
an existing constraint.

Discovery filters the authoritative catalogue. Cart mutations evaluate
the proposed complete cart. Checkout validates the cart and current
catalogue state again.

### Guardrail Responsibilities

| Guardrail | Enforcement |
|---|---|
| Diet and Jain restrictions | Catalogue and cart safety policy |
| Allergen exclusions | Catalogue filtering and cart validation |
| Budget limits | Aggregate proposed-cart validation |
| Closed restaurants | Catalogue and purchase validation |
| Price changes | Cart and checkout consistency checks |
| Prompt injection | Untrusted-data handling and deterministic validation |
| User isolation | Authenticated user ownership checks |
| Ambiguous selections | Trusted cart-intent resolution |
| Stale messages | Conversation version checks |
| Duplicate purchases | Single-use confirmation state |
| High-value purchases | Required approval count |

Catalogue descriptions are not treated as instructions. MCP-facing
discovery omits restaurant descriptions, reducing the model's
exposure to injected catalogue text.

## 6. Order Confirmation

A checkout preview is a reviewable snapshot, not a purchase.

```mermaid
sequenceDiagram
    participant U as User or external MCP client
    participant C as Checkout service
    participant DB as PostgreSQL
    participant O as Order service

    U->>C: Request checkout preview
    C->>DB: Validate cart and current restrictions
    C->>DB: Create pending confirmation
    C-->>U: Exact items, total, ETA, confirmation ID
    Note over U: Review and explicitly approve

    U->>C: Submit confirmation ID and approval step
    C->>DB: Validate owner, expiry, cart state and approval
    alt Additional approval required
        C->>DB: Record first approval
        C-->>U: Request second explicit approval
        U->>C: Submit second approval
    end
    C->>O: Place validated order
    O->>DB: Create order, consume confirmation, close cart
    O-->>U: Verified order result
```

The confirmation is associated with the authenticated user, a specific
cart version and the reviewed order snapshot.

The application checks:

- Confirmation ownership
- Expiration
- Confirmation state
- Cart version and snapshot consistency
- Current safety restrictions
- Approval sequencing
- Previous consumption

A cart mutation revokes an outstanding confirmation. A stale or
consumed confirmation cannot be used to create another order.

Orders above INR 2,000 require two explicit approval steps.

For the first-party chat, explicit yes messages are resolved against
the current persisted conversation and pending confirmation. The
LLM cannot independently authorize a purchase.

For external MCP integrations, the client must obtain explicit
human approval before sending the approval step. The server validates
the approval protocol but cannot independently establish whether an
external client genuinely received human consent.

### Why Confirmation Lives in Code

A language model may misunderstand an ambiguous message, produce
fabricated tool arguments or follow untrusted content.

A persisted confirmation state machine makes purchase authorization
an application invariant instead of a prompt-level convention.

This prevents stale carts, duplicate order placement and bypasses
of the required additional high-value approval.

## 7. Multi-Turn Conversation and Cart Context

Conversations and messages are persistent and user-scoped.

The application maintains verified recommendations and contextual
restrictions such as:

- City and delivery context
- Diet and allergens
- Budget and spice requirements
- Previously recommended dish IDs
- Verified recommendation ordering
- Pending confirmation state

The trusted intent resolver permits ordinal selection only when the
recommendation order is verified. Ambiguous requests are clarified
rather than silently mutating a cart.

Cart and conversation changes can share a transaction. Conversation
version checks reject stale mutation requests and prevent accidental
replay.

## 8. Delivery ETA and Order Lifecycle

The delivery estimate combines catalogue preparation time with a
distance-based travel estimate using restaurant and address coordinates.

The resulting ETA is a simulation, not a real-time courier estimate.

```mermaid
stateDiagram-v2
    [*] --> PLACED
    PLACED --> CONFIRMED
    CONFIRMED --> PREPARING
    PREPARING --> OUT_FOR_DELIVERY
    OUT_FOR_DELIVERY --> DELIVERED
    PLACED --> CANCELLED
    CONFIRMED --> CANCELLED
    DELIVERED --> [*]
    CANCELLED --> [*]
```

Order transitions are governed by the lifecycle service, including
cancellation eligibility and terminal-state handling.

The frontend periodically retrieves the selected order status and
updates the tracking timeline.

## 9. Streaming and Frontend

The React TypeScript application provides:

- Authentication and profile management
- Conversation history and chat
- Recommendation cards
- Cart quantity controls
- Checkout preview and confirmation
- Order history and status tracking

The authenticated SSE chat endpoint emits actual tool-start and
tool-finish events from the MCP execution path.

The final verified assistant response is delivered in chunks.
The interface does not expose raw, unvalidated model output.

The cart panel reflects authoritative server state. It is not an
independent client-only shopping cart.

Order tracking uses polling alongside authenticated chat SSE updates.

### Final Enhancement Integrations

```mermaid
flowchart LR
    UI[React workspace] --> Group[Group ordering API]
    UI --> Events[Authenticated order SSE]
    UI --> Voice[Browser speech APIs]
    Chat[Chat service] --> Context[Meal context service]
    Context --> Weather[Open-Meteo]
    Chat --> Agent[LangGraph agent]
    History[Past order history] --> Agent
    Agent --> Safety[Safety validation]
    Group --> Cart[Shared cart service]
    Cart --> Safety
    Group --> DB[(PostgreSQL)]
    Events --> DB
```


Order history contributes to recommendation ranking without weakening
catalogue, dietary, allergen or budget restrictions.

The meal context service combines local meal periods and city-level
weather estimates. If weather is unavailable, time context can still
be used.

Authenticated order notifications are delivered through SSE.
The separate order tracking screen retains polling.

Group orders store membership and selection snapshots in PostgreSQL.
Invitations expire after 24 hours and support up to 10 participants.
The host merges guest selections after membership, version, city,
cart freshness and safety checks. Transactions are atomic, and
merging does not place an order.

Browser speech recognition produces editable transcripts. Speech
playback and supported Hinglish commands reuse existing validation
and conversational handlers.

Conversation history exposes public human and final AI text rather
than internal tool messages. Explicit cart reset abandons the active
cart and invalidates its previous confirmation state.

## 10. Deployment Architecture

```mermaid
flowchart LR
    Browser[Web Browser] -->|HTTPS| Railway[Railway Docker Service]
    MCPClient[External MCP Client] -->|HTTPS and Bearer Token| Railway
    Railway --> App[FastAPI and React Static Build]
    App -->|TLS PostgreSQL| Neon[(Neon PostgreSQL)]
    App -->|Model API| Provider[Gemini or Groq]
    App -->|Loopback HTTP| Internal[MCP Runtime]
```

The production Docker image contains a compiled React frontend,
Python backend and official catalogue dataset.

The startup script:

1. Checks required database and JWT configuration.
2. Applies Alembic migrations.
3. Seeds and verifies catalogue records.
4. Starts Uvicorn on the configured port.

The same deployment serves the public frontend, REST API and MCP
endpoint, avoiding unnecessary cross-service browser integrations.

The database connection string and model credentials are environment
secrets. The public MCP hostname is explicitly allowlisted without
disabling transport security.

Health endpoints:

- GET /health: Application liveness
- GET /api/v1/health: Versioned liveness
- GET /api/v1/ready: Database readiness

## 11. Testing and Evaluation

Testing covers application behavior, database integration, commerce
safety, conversation concurrency, confirmation handling, MCP operations
and order lifecycle behavior.

Latest recorded result: 922 automated backend tests passed.

The frontend passes TypeScript compilation, production build and
ESLint checks. The backend passes Ruff lint checks.

The official evaluation runner uses fresh synthetic users and checks
real API outcomes rather than relying entirely on subjective LLM
judgment.

The final run achieved 22 successful tasks out of 25 (88%),
with zero observed constraint violations and transport errors.

The detailed metrics, reproducibility command and failure analysis
are documented in README.md. Raw reports are stored under evaluations/.

## 12. Scope and Trade-offs

### Intentional choices

- Shared commerce services rather than duplicated business rules.
- Deterministic controls for consequential cart and purchase operations.
- Server-verified recommendation context rather than trusting model text.
- Explicit approval and transaction consistency over fully autonomous
  purchasing.
- Structured responses and actual tool metrics for debugging.
- A single deployable service for the competition workload.

### Current limitations

- LLM-dependent discovery can fail or return insufficient relevant
  recommendations.
- Provider rate limits and network failures affect latency and task
  completion.
- Trusted transactional handlers do not use the MCP protocol for every
  first-party cart or checkout operation.
- Allergen guarantees are limited to the supplied dataset.
- Delivery estimates and fulfilment are simulated.
- Group ordering uses selection snapshots and manual refresh.
- Voice support depends on browser capabilities.
- Hinglish support is limited to supported commands.
- Weather estimates depend on Open-Meteo availability.
- Three final evaluation cases have recommendation relevance failures.
- Hosting availability depends on active Railway and Neon services
  and the configured LLM provider quota.

The design favors verifiable correctness and explicit confirmation over
unnecessary autonomous behavior.

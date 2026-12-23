# Technical Learning Notes
## FastAPI Application Foundation

### Concepts Learned

1. FastAPI
   Python framework for building typed REST APIs.

2. Uvicorn
   ASGI server responsible for running FastAPI.

3. Pydantic Settings
   Loads and validates environment configuration.

4. LRU Cache
   Reuses application settings without repeatedly
   reading and validating configuration.

5. API Router
   Organizes endpoints into independent modules.

6. Middleware
   Processes requests and responses across endpoints.

7. CORS
   Controls browser access to cross-origin responses.
   It does not replace authentication.

8. Application Lifespan
   Manages startup and shutdown operations.

9. Global Exception Handling
   Converts exceptions into consistent API responses.

10. TestClient
    Tests ASGI applications without requiring a
    separately running HTTP server.

11. Liveness vs Readiness
    Liveness checks whether the application is running.
    Readiness checks whether required dependencies
    are available.

12. OpenAPI
    Machine-readable API contract used to generate
    interactive documentation.
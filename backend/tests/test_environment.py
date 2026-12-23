
from argon2 import PasswordHasher
from fastapi import FastAPI
from fastapi.testclient import TestClient
from langgraph.graph import StateGraph, START, END
from mcp.server.fastmcp import FastMCP
from pydantic import BaseModel
from sqlalchemy import create_engine, text
from typing import TypedDict

import jwt


def test_fastapi():
    app = FastAPI()

    @app.get("/health")
    def health():
        return {"status": "healthy"}

    client = TestClient(app)
    response = client.get("/health")

    assert response.status_code == 200
    assert response.json() == {"status": "healthy"}


def test_pydantic():
    class Dish(BaseModel):
        name: str
        price: int

    dish = Dish(name="Masala Dosa", price=120)

    assert dish.name == "Masala Dosa"
    assert dish.price == 120


def test_sqlalchemy():
    engine = create_engine("sqlite:///:memory:")

    with engine.connect() as connection:
        result = connection.execute(text("SELECT 1"))

        assert result.scalar() == 1

    engine.dispose()


def test_password_hashing():
    hasher = PasswordHasher()
    password = "test-password-only"

    hashed_password = hasher.hash(password)

    assert hashed_password != password
    assert hasher.verify(hashed_password, password)


def test_jwt():
    secret = "test-only-secret-not-for-production-123"

    token = jwt.encode(
        {"sub": "test-user"},
        secret,
        algorithm="HS256",
    )

    payload = jwt.decode(
        token,
        secret,
        algorithms=["HS256"],
    )

    assert payload["sub"] == "test-user"


def test_mcp_initialization():
    server = FastMCP("Twiggy Genie Test")

    @server.tool()
    def health_check() -> str:
        return "healthy"

    assert health_check() == "healthy"


def test_langgraph():
    class State(TypedDict):
        status: str

    def check_status(state: State):
        return {"status": "ready"}

    builder = StateGraph(State)

    builder.add_node("check", check_status)
    builder.add_edge(START, "check")
    builder.add_edge("check", END)

    graph = builder.compile()

    result = graph.invoke({"status": "pending"})

    assert result["status"] == "ready"

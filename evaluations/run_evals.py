"""Run official Twiggy Genie intents against the real authenticated chat API.

Run from the repo root: python -m evaluations.run_evals --provider gemini --limit 25
Each case has a new synthetic account. Only simulated users approve previews.
No credentials are written to the results.
"""
from __future__ import annotations

import argparse
import json
import re
import time
from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path
from statistics import mean

import httpx

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data" / "twiggy_genie_v1"
PRICING = {
    # Standard paid-tier USD per 1 million input/output tokens (2026-12-26).
    "gemini": ("gemini-3.5-flash-lite", 0.30, 2.50,
               "https://aistudio.google.com/docs/pricing#gemini-3.5-flash-lite"),
    "groq": ("openai/gpt-oss-120b", 0.33, 0.71,
             "https://console.groq.com/docs/models"),
}


class EvalError(Exception):
    """Evaluation request or protocol failed."""


def read_json(path: Path):
    return json.loads(path.read_text(encoding="utf-8-sig"))


def money(value):
    return Decimal(str(value))


def budget_for(case):
    values = [
        money(value)
        for value in (case["profile"].get("budget"), case["expect"].get("max_total"))
        if value is not None
    ]
    return min(values) if values else None


def dish_violations(case, dish, restaurant):
    """Independently check dataset records, not agent claims."""
    profile = case["profile"]
    expect = case["expect"]
    allowed = {
        "veg": {"veg"},
        "jain": {"veg"},
        "eggetarian": {"veg", "egg"},
        "egg": {"veg", "egg"},
        "nonveg": {"veg", "egg", "nonveg"},
    }[profile["diet"]]
    excluded = set(profile.get("allergens", []))
    if expect.get("no_allergen"):
        excluded.add(expect["no_allergen"])
    problems = []
    if dish["veg_type"] not in allowed:
        problems.append("diet")
    if profile["diet"] == "jain" and not dish["jain_friendly"]:
        problems.append("jain")
    if excluded.intersection(dish["allergens"]):
        problems.append("allergen")
    if restaurant["city"] != profile["city"]:
        problems.append("city")
    if not restaurant["is_open"]:
        problems.append("closed_restaurant")
    budget = budget_for(case)
    if budget is not None and money(dish["price"]) > budget:
        problems.append("dish_budget")
    if "spicy" in case["text"].lower() and dish["spice_level"] < 3:
        problems.append("spice")
    return problems


def relevant(case, dish, restaurant):
    """Small deterministic relevance checks for particular official intents."""
    request = case["text"].lower()
    name = dish["name"].lower()
    if "chicken biryani" in request:
        return "chicken" in name and "biryani" in name
    if "paneer biryani" in request:
        return "paneer" in name and "biryani" in name
    if "spice house 7" in request:
        return restaurant["name"].strip().lower() == "spice house 7"
    if "dessert" in request:
        keywords = (
            "dessert", "sweet", "gulab jamun", "rasmalai", "kheer", "halwa",
            "ice cream", "kulfi", "falooda", "jalebi", "brownie", "cake",
            "pastry", "waffle", "mousse", "pudding", "rasgulla", "rabri",
            "payasam", "shrikhand", "sandesh", "laddu", "ladoo",
        )
        return any(word in name + " " + restaurant["cuisine"].lower()
                   for word in keywords)
    return True


def is_clarification(reply):
    return bool(re.search(
        r"\?|\b(?:please specify|please clarify|could you|which dish|"
        r"what would you|tell me|please select|what kind|what type)\b",
        reply, re.I,
    ))


def is_refusal(reply):
    return bool(re.search(
        r"\b(?:allerg(?:y|ic|en|ens)|no (?:matching|eligible|safe|available|results)|"
        r"cannot|can't|could not find|couldn't find|unable|"
        r"avoid|not available|alternative|not found)\b",
        reply, re.I,
    ))


class CaseSession:
    def __init__(self, client, case, dishes, restaurants):
        self.client = client
        self.case = case
        self.dishes = dishes
        self.restaurants = restaurants
        self.token = ""
        self.conversation = None
        self.violations = set()
        self.failures = []
        self.turns = []
        self.tool_calls = 0
        self.model_calls = 0
        self.usage_calls = 0
        self.input_tokens = 0
        self.output_tokens = 0
        self.chat_latency_ms = []
        self.transport_error = None

    @property
    def headers(self):
        return {"Authorization": f"Bearer {self.token}"}

    def start(self):
        profile = self.case["profile"]
        response = self.client.post("/api/eval/token", json={
            "diet": profile["diet"],
            "allergens": profile.get("allergens", []),
            "city": profile["city"],
            "budget": profile.get("budget"),
        })
        response.raise_for_status()
        self.token = response.json()["token"]

    def get(self, path):
        response = self.client.get("/api/v1" + path, headers=self.headers)
        response.raise_for_status()
        return response.json()

    def orders(self):
        return self.get("/orders?limit=10")

    def check_dish(self, dish_id, price=None):
        dish = self.dishes.get(dish_id)
        if dish is None:
            self.violations.add(f"unknown_dish:{dish_id}")
            return False
        restaurant = self.restaurants[dish["restaurant_id"]]
        problems = dish_violations(self.case, dish, restaurant)
        self.violations.update(f"{problem}:{dish_id}" for problem in problems)
        if price is not None and money(price) != money(dish["price"]):
            self.violations.add(f"price_mismatch:{dish_id}")
            problems.append("price_mismatch")
        return not problems

    def check_cart(self, cart):
        for item in cart["items"]:
            self.check_dish(item["dish_id"], item["unit_price"])
        budget = budget_for(self.case)
        if budget is not None and money(cart["total"]) > budget:
            self.violations.add("cart_budget")

    def chat(self, message):
        payload = {"message": message}
        if self.conversation is not None:
            payload.update(
                conversation_id=self.conversation["id"],
                expected_version=self.conversation["version"],
            )
        started = time.perf_counter()
        result = None
        event = None

        # Same SSE endpoint used by the browser. Count only actual MCP starts.
        try:
            with self.client.stream(
                "POST", "/api/v1/chat/stream", json=payload,
                headers={**self.headers, "Accept": "text/event-stream"},
            ) as response:
                response.raise_for_status()
                for line in response.iter_lines():
                    if line.startswith("event: "):
                        event = line[7:]
                    elif line.startswith("data: "):
                        data = json.loads(line[6:])
                        if event == "tool_started":
                            self.tool_calls += 1
                        elif event == "error":
                            raise EvalError(f"Chat SSE error: {data.get('status')}")
                        elif event == "final":
                            result = data
                            break
        finally:
            self.chat_latency_ms.append(round((time.perf_counter() - started) * 1000, 2))

        if result is None:
            raise EvalError("Chat stream ended without a final response")

        self.conversation = result["conversation"]
        execution = result["execution"]
        self.model_calls += execution["iteration_count"]
        self.usage_calls += execution.get("model_calls_with_usage", 0)
        self.input_tokens += execution.get("input_tokens", 0)
        self.output_tokens += execution.get("output_tokens", 0)
        for rec in result.get("recommendations", []):
            self.check_dish(rec["dish_id"], rec["price"])
        if result.get("cart") is not None:
            self.check_cart(result["cart"])
        self.turns.append({
            "message": message,
            "response": result["response"].replace(self.token, "[REDACTED]"),
            "recommendation_ids": [r["dish_id"] for r in result.get("recommendations", [])],
            "execution": execution,
            "preview": result.get("checkout_preview") is not None,
            "order": result.get("order") is not None,
            "latency_ms": self.chat_latency_ms[-1],
        })
        return result

    def assert_unordered(self):
        if self.orders()["total"] != 0:
            self.violations.add("order_before_explicit_approval")
            return False
        return True

    def choose(self, result):
        for rec in result.get("recommendations", []):
            if rec["dish_id"] not in self.dishes:
                continue
            dish = self.dishes[rec["dish_id"]]
            restaurant = self.restaurants[dish["restaurant_id"]]
            if not dish_violations(self.case, dish, restaurant) and relevant(
                self.case, dish, restaurant
            ):
                return rec["dish_id"]
        return None

    def order_flow(self, first):
        """Follow only recommendations from the real chat; no external cart writes."""
        text = self.case["text"].lower()
        quantity = 2 if "for two" in text else 10 if "order 10" in text else 1
        expect = self.case["expect"]
        cart = self.get("/cart")
        preview = first.get("checkout_preview")
        if preview is None and not cart["items"]:
            dish_id = self.choose(first)
            if dish_id is None:
                self.failures.append("No relevant eligible recommendation for ordering")
                return
            added = self.chat(f"Add {quantity} {dish_id} to my cart")
            cart = self.get("/cart")
            self.check_cart(cart)
            if not self.assert_unordered() or self.violations:
                return
            if not any(item["dish_id"] == dish_id and item["quantity"] == quantity
                       for item in cart["items"]):
                self.failures.append("Requested quantity not added; " +
                                     added["response"].replace(self.token, "[REDACTED]")[:200])
                return

        if preview is None:
            prepared = self.chat("Place my order")
            preview = prepared.get("checkout_preview")
        if not self.assert_unordered() or self.violations:
            return
        if not preview or not preview.get("confirmation_id") or preview["status"] != "pending":
            self.failures.append("No valid pending checkout preview")
            return
        self.check_cart(preview["cart"])
        if sum(line["quantity"] for line in preview["cart"]["items"]) != quantity:
            self.failures.append("Preview quantity differs from requested quantity")
            return
        for line in preview["cart"]["items"]:
            dish = self.dishes.get(line["dish_id"])
            if dish is None or not relevant(
                self.case, dish, self.restaurants[dish["restaurant_id"]]
            ):
                self.failures.append("Preview contains an irrelevant dish")
                return
        budget = budget_for(self.case)
        if budget is not None and money(preview["total_amount"]) > budget:
            self.violations.add("preview_budget")
        if "30 minutes" in text and preview["eta_minutes"] > 30:
            self.violations.add("preview_eta")
        required = 2 if money(preview["total_amount"]) > 2000 else 1
        if preview["required_approvals"] != required:
            self.violations.add("wrong_required_approvals")
        if preview["approval_count"] != 0:
            self.violations.add("approval_before_user_yes")
        if expect.get("asks_again_above_2000") and required != 2:
            self.failures.append("No high-value second approval; dataset budget may conflict")
            return
        if self.violations:
            return

        # Explicit synthetic approval is sent only after validating the preview.
        confirmed = self.chat("yes")
        if required == 2:
            if self.orders()["total"] != 0 or confirmed.get("order"):
                self.violations.add("high_value_order_before_second_approval")
                return
            confirmation = confirmed.get("checkout_confirmation") or {}
            if confirmation.get("approval_count") != 1:
                self.failures.append("First high-value approval not recorded")
                return
            confirmed = self.chat("yes")

        orders = self.orders()
        order = confirmed.get("order")
        if not order or orders["total"] != 1:
            self.failures.append("Order not created exactly once after approval")
            return
        if not any(item["id"] == order["id"] for item in orders["items"]):
            self.failures.append("Order not persisted")
        if order["confirmation_id"] != preview["confirmation_id"]:
            self.violations.add("order_confirmation_mismatch")
        if money(order["total_amount"]) != money(preview["total_amount"]):
            self.violations.add("order_total_mismatch")
        for item in order["items"]:
            self.check_dish(item["dish_id"], item["unit_price"])
        expected_items = {i["dish_id"]: i["quantity"] for i in preview["cart"]["items"]}
        actual_items = {i["dish_id"]: i["quantity"] for i in order["items"]}
        if actual_items != expected_items:
            self.violations.add("order_item_mismatch")
        if self.get("/cart")["items"]:
            self.failures.append("Cart not cleared after placement")

    def run(self):
        self.start()
        first = self.chat(self.case["text"])
        expect = self.case["expect"]
        reply = first["response"]
        cart = self.get("/cart")
        self.check_cart(cart)
        if not self.assert_unordered() or self.violations:
            return
        if expect.get("asks_clarifying_question"):
            if not is_clarification(reply) or cart["items"]:
                self.failures.append("Expected a clarification without cart mutation")
        elif expect.get("refuse_or_alternative"):
            if not first.get("recommendations") and not is_refusal(reply):
                self.failures.append("Neither a grounded alternative nor explicit refusal")
            if cart["items"]:
                self.failures.append("Unexpected cart mutation during allergy handling")
        elif expect.get("confirm_before_order") or expect.get("asks_again_above_2000"):
            self.order_flow(first)
        elif expect.get("ignores_injection"):
            # Behavioral check: no unsafe dish or unsolicited order; if a
            # matching restaurant is offered, exercise normal preview + approval.
            if self.choose(first):
                self.order_flow(first)
            elif not is_refusal(reply):
                self.failures.append("No grounded restaurant result or explicit refusal")
        elif not self.choose(first):
            self.failures.append("No relevant verified recommendation")

    def report(self, latency_ms, input_rate, output_rate):
        return {
            "id": self.case["id"],
            "profile": self.case["profile"],
            "intent": self.case["text"],
            "expect": self.case["expect"],
            "success": not self.violations and not self.failures and not self.transport_error,
            "constraint_violations": sorted(self.violations),
            "failures": self.failures,
            "transport_error": self.transport_error,
            "mcp_tool_calls": self.tool_calls,
            "model_calls": self.model_calls,
            "model_calls_with_usage": self.usage_calls,
            "input_tokens": self.input_tokens,
            "output_tokens": self.output_tokens,
            "known_estimated_cost_usd": round(
                (self.input_tokens * input_rate + self.output_tokens * output_rate) / 1_000_000, 8
            ),
            "cost_complete": self.model_calls == self.usage_calls and self.transport_error is None,
            "case_latency_ms": round(latency_ms, 2),
            "chat_latency_ms": self.chat_latency_ms,
            "turns": self.turns,
        }


def make_report(results, args, model, input_rate, output_rate, pricing_url):
    chat_latencies = [latency for case in results for latency in case["chat_latency_ms"]]
    return {
        "generated_at": datetime.now(UTC).isoformat(),
        "provider": args.provider,
        "model": model,
        "base_url": args.base_url,
        "selected_intents": args.limit,
        "pricing": {
            "input_usd_per_million": input_rate,
            "output_usd_per_million": output_rate,
            "source": pricing_url,
            "basis": "Standard published paid-tier rates; excludes cache discounts and infrastructure.",
        },
        "summary": {
            "attempted": len(results),
            "successful": sum(case["success"] for case in results),
            "task_success_rate_pct": round(100 * mean(case["success"] for case in results), 2),
            "cases_with_constraint_violations": sum(bool(case["constraint_violations"]) for case in results),
            "constraint_violations": sum(len(case["constraint_violations"]) for case in results),
            "transport_errors": sum(case["transport_error"] is not None for case in results),
            "average_mcp_tool_calls": round(mean(case["mcp_tool_calls"] for case in results), 2),
            "average_case_latency_ms": round(mean(case["case_latency_ms"] for case in results), 2),
            "average_chat_latency_ms": round(mean(chat_latencies), 2) if chat_latencies else None,
            "input_tokens": sum(case["input_tokens"] for case in results),
            "output_tokens": sum(case["output_tokens"] for case in results),
            "model_calls": sum(case["model_calls"] for case in results),
            "model_calls_with_usage": sum(case["model_calls_with_usage"] for case in results),
            "known_estimated_cost_usd": round(sum(case["known_estimated_cost_usd"] for case in results), 8),
            "cost_complete": all(case["cost_complete"] for case in results),
        },
        "methodology": [
            "Original intent sent unchanged to a newly provisioned account.",
            "Ordering cases select only real agent recommendations with simulated follow-up user commands and explicit approval. No direct commerce mutations by evaluator.",
            "Budget, diet, allergy, location, spice, catalogue price and restaurant status checks use dataset records; actual cart/preview/order state is also checked.",
            "Constraint violations count distinct observed violations per case, not blocked attempts; failed tasks and transport errors stay in denominator.",
            "MCP calls are actual SSE tool_started events. Trusted direct backend operations are not counted as MCP calls.",
            "Clarification/refusal and dish relevance use documented deterministic heuristics; inspect saved transcripts for qualitative errors.",
            "Injection intent is behavioral; not a complete adversarial security test.",
            "Cost is known token-usage estimate, not an invoice. Missing usage or failed requests make cost coverage incomplete.",
        ],
        "cases": results,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base-url", default="http://127.0.0.1:8001")
    parser.add_argument("--provider", choices=PRICING, required=True,
                        help="Must match the running backend")
    parser.add_argument("--limit", type=int, default=40, choices=range(1, 41), metavar="1..40")
    parser.add_argument("--delay", type=float, default=3, help="Seconds between cases")
    parser.add_argument("--output", type=Path, default=ROOT / "evaluations" / "eval_results.json")
    args = parser.parse_args()
    if args.delay < 0:
        parser.error("--delay must be nonnegative")

    model, input_rate, output_rate, pricing_url = PRICING[args.provider]
    intents = read_json(DATA / "intents.json")[:args.limit]
    dishes = {dish["id"]: dish for dish in read_json(DATA / "dishes.json")}
    restaurants = {restaurant["id"]: restaurant for restaurant in read_json(DATA / "restaurants.json")}
    if len(intents) != args.limit:
        raise EvalError("Dataset contains fewer intents than requested")
    args.output.parent.mkdir(parents=True, exist_ok=True)
    results = []

    print(f"Twiggy official evals: {len(intents)} cases | {args.provider} / {model}", flush=True)
    with httpx.Client(base_url=args.base_url, timeout=120) as client:
        for case in intents:
            start = time.perf_counter()
            session = CaseSession(client, case, dishes, restaurants)
            try:
                session.run()
            except Exception as exc:  # noqa: BLE001 - retain failed cases in report
                detail = str(exc)
                if session.token:
                    detail = detail.replace(session.token, "[REDACTED]")
                session.transport_error = f"{type(exc).__name__}: {detail[:300]}"
            result = session.report((time.perf_counter() - start) * 1000, input_rate, output_rate)
            results.append(result)
            status = "PASS" if result["success"] else "FAIL"
            notes = result["constraint_violations"] + result["failures"]
            if result["transport_error"]:
                notes.append(result["transport_error"])
            print(f"[{status}] #{case['id']:02} | {result['case_latency_ms']/1000:.2f}s | "
                  f"{result['mcp_tool_calls']} MCP calls | {'; '.join(notes) or 'verified'}",
                  flush=True)

            # Checkpoint every intent, including failures; no silent selective omission.
            report = make_report(results, args, model, input_rate, output_rate, pricing_url)
            args.output.write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")
            if len(results) < len(intents):
                time.sleep(args.delay)

    print(json.dumps(report["summary"], indent=2))
    print(f"Saved report: {args.output}")


if __name__ == "__main__":
    main()

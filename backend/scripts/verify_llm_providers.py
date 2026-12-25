
import httpx
from google import genai
from google.genai.errors import APIError as GeminiAPIError
from groq import APIError as GroqAPIError
from groq import Groq

from backend.app.core.config import get_settings


def verify_groq() -> bool:
    settings = get_settings()

    api_key = (
        settings.groq_api_key
        .get_secret_value()
        .strip()
    )

    print("\nGROQ PROVIDER")
    print("-" * 50)

    if not api_key or api_key == "CHANGE_ME":
        print("[FAIL] Groq API key missing")
        return False

    try:
        with Groq(
            api_key=api_key,
            timeout=30.0,
            max_retries=0,
        ) as client:

            response = client.models.list()

            models = sorted(
                model.id
                for model in response.data
            )

            print("[PASS] Groq authentication")

            print(
                f"Available models: {len(models)}"
            )

            for model in models:
                print(f" - {model}")

            return bool(models)

    except (GroqAPIError, httpx.HTTPError) as exc:
        print(
            "[FAIL] Groq verification:",
            type(exc).__name__,
        )

        status = getattr(
            exc,
            "status_code",
            None,
        )

        if status is not None:
            print("HTTP status:", status)

        return False


def verify_gemini() -> bool:
    settings = get_settings()

    api_key = (
        settings.gemini_api_key
        .get_secret_value()
        .strip()
    )

    print("\nGEMINI PROVIDER")
    print("-" * 50)

    if not api_key or api_key == "CHANGE_ME":
        print("[FAIL] Gemini API key missing")
        return False

    try:
        with genai.Client(
            api_key=api_key,
        ) as client:

            models = []

            for model in client.models.list():

                actions = (
                    model.supported_actions
                    or []
                )

                if "generateContent" in actions:
                    models.append(model.name)

            models = sorted(
                name
                for name in models
                if name
            )

            print("[PASS] Gemini authentication")

            print(
                "Available generation models:",
                len(models),
            )

            for name in models:
                print(f" - {name}")

            return bool(models)

    except (GeminiAPIError, httpx.HTTPError) as exc:
        print(
            "[FAIL] Gemini verification:",
            type(exc).__name__,
        )

        status = getattr(
            exc,
            "code",
            None,
        )

        if status is not None:
            print("Status:", status)

        return False


def main() -> None:
    settings = get_settings()

    print(
        "\nTWIGGY GENIE — LLM PROVIDER DISCOVERY"
    )

    print(
        "\nSelected provider:",
        settings.llm_provider,
    )

    print(
        "MCP endpoint:",
        settings.effective_mcp_server_url,
    )

    print(
        "Agent iteration limit:",
        settings.agent_max_iterations,
    )

    groq_ok = verify_groq()
    gemini_ok = verify_gemini()

    print("\nVERIFICATION SUMMARY")
    print("-" * 50)

    print(
        "Groq:",
        "PASS" if groq_ok else "FAIL",
    )

    print(
        "Gemini:",
        "PASS" if gemini_ok else "FAIL",
    )

    if groq_ok and gemini_ok:
        print(
            "\nDUAL PROVIDER DISCOVERY VERIFIED"
        )

    elif groq_ok or gemini_ok:
        print(
            "\nONE PROVIDER AVAILABLE"
        )

        print(
            "Agent development can continue "
            "with the available provider."
        )

    else:
        print(
            "\nNO PROVIDER VERIFIED"
        )

        raise SystemExit(1)


if __name__ == "__main__":
    main()

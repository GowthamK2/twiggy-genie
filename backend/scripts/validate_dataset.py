
import json
import sys
from collections import Counter
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[2]
DATA_DIR = PROJECT_ROOT / "data" / "twiggy_genie_v1"

EXPECTED_CITIES = {
    "Bengaluru",
    "Mumbai",
    "Delhi",
    "Hyderabad",
    "Chennai",
    "Pune",
}

VALID_DIETS = {"veg", "egg", "nonveg"}


def load_json(filename: str) -> list:
    path = DATA_DIR / filename

    with path.open("r", encoding="utf-8") as file:
        records = json.load(file)

    if not isinstance(records, list):
        raise TypeError(f"{filename} must contain a list.")

    return records


def validate_dataset() -> bool:
    restaurants = load_json("restaurants.json")
    dishes = load_json("dishes.json")
    intents = load_json("intents.json")

    errors = []

    def check(condition: bool, message: str):
        if not condition:
            errors.append(message)

    # 1. Validate record counts
    check(len(restaurants) == 120, "Invalid restaurant count")
    check(len(dishes) == 3000, "Invalid dish count")
    check(len(intents) == 40, "Invalid intent count")

    # 2. Validate unique identifiers
    restaurant_ids = {r["id"] for r in restaurants}
    dish_ids = {d["id"] for d in dishes}
    intent_ids = {i["id"] for i in intents}

    check(
        len(restaurant_ids) == len(restaurants),
        "Duplicate restaurant IDs",
    )

    check(
        len(dish_ids) == len(dishes),
        "Duplicate dish IDs",
    )

    check(
        len(intent_ids) == len(intents),
        "Duplicate intent IDs",
    )

    check(
        restaurant_ids == {
            f"R{i:03d}" for i in range(1, 121)
        },
        "Original restaurant IDs do not match",
    )

    check(
        dish_ids == {
            f"D{i:04d}" for i in range(1, 3001)
        },
        "Original dish IDs do not match",
    )

    # 3. Validate restaurant fields
    for restaurant in restaurants:
        rid = restaurant["id"]

        check(
            restaurant["city"] in EXPECTED_CITIES,
            f"{rid}: Invalid city",
        )

        check(
            -90 <= restaurant["lat"] <= 90,
            f"{rid}: Invalid latitude",
        )

        check(
            -180 <= restaurant["lng"] <= 180,
            f"{rid}: Invalid longitude",
        )

        check(
            0 <= restaurant["rating"] <= 5,
            f"{rid}: Invalid rating",
        )

        check(
            type(restaurant["is_open"]) is bool,
            f"{rid}: Invalid availability type",
        )

        check(
            restaurant["price_band"] in {1, 2, 3, 4},
            f"{rid}: Invalid price band",
        )

    # 4. Validate dishes and foreign keys
    for dish in dishes:
        did = dish["id"]

        check(
            dish["restaurant_id"] in restaurant_ids,
            f"{did}: Restaurant does not exist",
        )

        check(
            dish["veg_type"] in VALID_DIETS,
            f"{did}: Invalid dietary type",
        )

        check(
            type(dish["jain_friendly"]) is bool,
            f"{did}: Invalid Jain-friendly type",
        )

        check(
        type(dish["spice_level"]) is int
        and 0 <= dish["spice_level"] <= 5,
        f"{did}: Invalid spice level",
        )
       

        check(
            isinstance(dish["allergens"], list)
            and all(
                isinstance(a, str)
                for a in dish["allergens"]
            ),
            f"{did}: Invalid allergens",
        )

        check(
            dish["price"] > 0,
            f"{did}: Invalid price",
        )

        check(
            dish["prep_minutes"] > 0,
            f"{did}: Invalid preparation time",
        )

        check(
            0 <= dish["rating"] <= 5,
            f"{did}: Invalid rating",
        )

    # 5. Validate relationships
    city_counts = Counter(
        r["city"] for r in restaurants
    )

    dish_counts = Counter(
        d["restaurant_id"] for d in dishes
    )

    for city in EXPECTED_CITIES:
        check(
            city_counts[city] == 20,
            f"{city}: Expected 20 restaurants",
        )

    for rid in restaurant_ids:
        check(
            dish_counts[rid] == 25,
            f"{rid}: Expected 25 dishes",
        )

    # 6. Validate evaluation intents
    for intent in intents:
        iid = intent["id"]

        check(
            isinstance(intent.get("profile"), dict),
            f"Intent {iid}: Invalid profile",
        )

        check(
            isinstance(intent.get("text"), str)
            and bool(intent["text"].strip()),
            f"Intent {iid}: Invalid request text",
        )

        check(
            isinstance(intent.get("expect"), dict),
            f"Intent {iid}: Invalid expectations",
        )

    # 7. Generate statistics
    diet_counts = Counter(
        d["veg_type"] for d in dishes
    )

    allergen_counts = Counter(
        allergen
        for dish in dishes
        for allergen in dish["allergens"]
    )

    open_count = sum(
        r["is_open"] for r in restaurants
    )

    print("=" * 60)
    print("TWIGGY GENIE - DATASET VALIDATION")
    print("=" * 60)

    print(f"Restaurants: {len(restaurants)}")
    print(f"Dishes: {len(dishes)}")
    print(f"Evaluation intents: {len(intents)}")
    print(f"Open restaurants: {open_count}")
    print(f"Closed restaurants: {len(restaurants) - open_count}")

    print("\nCITY DISTRIBUTION")

    for city, count in sorted(city_counts.items()):
        print(f"  {city:<15} {count}")

    print("\nDIETARY DISTRIBUTION")

    for diet, count in diet_counts.most_common():
        print(f"  {diet:<15} {count}")

    print("\nALLERGEN DISTRIBUTION")

    for allergen, count in allergen_counts.most_common():
        print(f"  {allergen:<15} {count}")

    print("\n" + "-" * 60)
    print(f"Validation errors: {len(errors)}")

    if errors:
        for error in errors:
            print(f"[FAIL] {error}")

        print("DATASET VALIDATION FAILED.")
        return False

    print("DATASET VALIDATION PASSED.")
    return True


if __name__ == "__main__":
    try:
        sys.exit(0 if validate_dataset() else 1)

    except (OSError, ValueError, KeyError, TypeError) as error:
        print(f"[ERROR] {error}")
        sys.exit(1)

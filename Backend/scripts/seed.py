import asyncio
import json
from pathlib import Path

from dotenv import load_dotenv
from pymongo import ReplaceOne

BASE_DIR = Path(__file__).resolve().parent.parent
load_dotenv(BASE_DIR / ".env")

from app.db.mongo import close_db, connect_db, ensure_indexes  # noqa: E402
from app.schemas.catalog import DishDoc, RestaurantDoc  # noqa: E402


def resolve_data_file(filename: str) -> Path:
    """Locate a dataset file in data/ or data/twiggy_genie_v1/."""
    candidates = [
        BASE_DIR / "data" / filename,
        BASE_DIR / "data" / "twiggy_genie_v1" / filename,
    ]
    for path in candidates:
        if path.is_file():
            return path
    searched = ", ".join(str(p) for p in candidates)
    raise FileNotFoundError(f"Could not find {filename}. Checked: {searched}")


def load_and_validate_catalog() -> tuple[list[dict], list[dict], list[str]]:
    """Read, validate, and serialize restaurants and dishes from JSON files."""
    restaurants_path = resolve_data_file("restaurants.json")
    dishes_path = resolve_data_file("dishes.json")

    with restaurants_path.open("r", encoding="utf-8") as f:
        raw_restaurants = json.load(f)
    with dishes_path.open("r", encoding="utf-8") as f:
        raw_dishes = json.load(f)

    restaurant_docs = [
        RestaurantDoc.model_validate(item).model_dump(by_alias=True)
        for item in raw_restaurants
    ]

    dish_docs: list[dict] = []
    distinct_allergens: set[str] = set()
    for item in raw_dishes:
        dish = DishDoc.model_validate(item)
        distinct_allergens.update(dish.allergens)
        dish_docs.append(dish.model_dump(by_alias=True))

    return restaurant_docs, dish_docs, sorted(distinct_allergens)


async def seed() -> None:
    """Idempotently seed restaurants and dishes into MongoDB and ensure indexes."""
    restaurant_docs, dish_docs, distinct_allergens = load_and_validate_catalog()

    db = await connect_db()
    try:
        await db.command("ping")

        restaurant_ops = [
            ReplaceOne({"_id": doc["_id"]}, doc, upsert=True)
            for doc in restaurant_docs
        ]
        dish_ops = [
            ReplaceOne({"_id": doc["_id"]}, doc, upsert=True)
            for doc in dish_docs
        ]

        restaurant_res = await db["restaurants"].bulk_write(restaurant_ops, ordered=False)
        dish_res = await db["dishes"].bulk_write(dish_ops, ordered=False)

        await ensure_indexes(db)

        total_restaurants = await db["restaurants"].count_documents({})
        total_dishes = await db["dishes"].count_documents({})

        print(
            f"Restaurants processed: {len(restaurant_docs)} "
            f"(upserted={restaurant_res.upserted_count}, "
            f"modified={restaurant_res.modified_count}, "
            f"matched={restaurant_res.matched_count}, "
            f"total_in_db={total_restaurants})"
        )
        print(
            f"Dishes processed: {len(dish_docs)} "
            f"(upserted={dish_res.upserted_count}, "
            f"modified={dish_res.modified_count}, "
            f"matched={dish_res.matched_count}, "
            f"total_in_db={total_dishes})"
        )
        print(f"Distinct allergens ({len(distinct_allergens)}): {distinct_allergens}")
    finally:
        await close_db()


if __name__ == "__main__":
    asyncio.run(seed())

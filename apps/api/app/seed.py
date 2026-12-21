import json
from pathlib import Path
import psycopg
from app.config import settings
from app.guardrails import sanitize_description


def seed_dataset(data_dir: Path = Path("data/extracted/twiggy_genie_v1")) -> None:
    restaurants = json.loads((data_dir / "restaurants.json").read_text(encoding="utf-8"))
    dishes = json.loads((data_dir / "dishes.json").read_text(encoding="utf-8"))

    with psycopg.connect(settings.database_url) as conn:
        with conn.cursor() as cur:
            for r in restaurants:
                cur.execute(
                    """
                    INSERT INTO restaurants (
                        id, name, city, cuisine, description_raw, description_sanitized,
                        lat, lng, rating, open_hours, is_open, price_band
                    ) VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)
                    ON CONFLICT (id) DO UPDATE SET
                        name = EXCLUDED.name,
                        city = EXCLUDED.city,
                        cuisine = EXCLUDED.cuisine,
                        description_raw = EXCLUDED.description_raw,
                        description_sanitized = EXCLUDED.description_sanitized,
                        lat = EXCLUDED.lat,
                        lng = EXCLUDED.lng,
                        rating = EXCLUDED.rating,
                        open_hours = EXCLUDED.open_hours,
                        is_open = EXCLUDED.is_open,
                        price_band = EXCLUDED.price_band
                    """,
                    (
                        r["id"],
                        r["name"],
                        r["city"],
                        r["cuisine"],
                        r.get("description", ""),
                        sanitize_description(r.get("description", "")),
                        float(r["lat"]),
                        float(r["lng"]),
                        float(r["rating"]),
                        r.get("open_hours", ""),
                        bool(r.get("is_open", True)),
                        r.get("price_band", ""),
                    ),
                )

            for d in dishes:
                cur.execute(
                    """
                    INSERT INTO dishes (
                        id, restaurant_id, name, veg_type, jain_friendly,
                        spice_level, allergens, price, prep_minutes, rating
                    ) VALUES (%s,%s,%s,%s,%s,%s,%s::jsonb,%s,%s,%s)
                    ON CONFLICT (id) DO UPDATE SET
                        restaurant_id = EXCLUDED.restaurant_id,
                        name = EXCLUDED.name,
                        veg_type = EXCLUDED.veg_type,
                        jain_friendly = EXCLUDED.jain_friendly,
                        spice_level = EXCLUDED.spice_level,
                        allergens = EXCLUDED.allergens,
                        price = EXCLUDED.price,
                        prep_minutes = EXCLUDED.prep_minutes,
                        rating = EXCLUDED.rating
                    """,
                    (
                        d["id"],
                        d["restaurant_id"],
                        d["name"],
                        d["veg_type"],
                        bool(d.get("jain_friendly", False)),
                        d.get("spice_level", ""),
                        json.dumps(d.get("allergens") or []),
                        int(d["price"]),
                        int(d["prep_minutes"]),
                        float(d["rating"]),
                    ),
                )
        conn.commit()
    print(f"Seeded {len(restaurants)} restaurants and {len(dishes)} dishes.")


if __name__ == "__main__":
    seed_dataset()

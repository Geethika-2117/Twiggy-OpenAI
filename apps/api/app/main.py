import hashlib
import json
import math
import uuid
from datetime import datetime, timedelta, timezone
from typing import Literal
import psycopg
from fastapi import Depends, FastAPI, HTTPException
from pydantic import BaseModel, Field
from app.auth import get_current_user, hash_password, issue_bearer_token, verify_password
from app.config import settings
from app.guardrails import check_dish_compliance

app = FastAPI(title="Twiggy Commerce API")

LIFECYCLE = ["PLACED", "ACCEPTED", "PREPARING", "OUT_FOR_DELIVERY", "DELIVERED"]


class EvalTokenRequest(BaseModel):
    diet: Literal["veg", "jain", "eggetarian", "nonveg"] = "veg"
    allergens: list[str] = Field(default_factory=list)
    city: str = "Bengaluru"
    budget: int = 500


class SignupRequest(BaseModel):
    email: str
    password: str
    city: str = "Bengaluru"
    address: str = ""
    diet: Literal["veg", "jain", "eggetarian", "nonveg"] = "veg"
    allergens: list[str] = Field(default_factory=list)
    budget_inr: int = 500


class LoginRequest(BaseModel):
    email: str
    password: str


class CartAddRequest(BaseModel):
    dish_id: str
    quantity: int = Field(ge=1, le=20)


class PlaceOrderRequest(BaseModel):
    confirmation_id: str
    ack_high_value: bool = False


def estimate_eta_minutes(prep_minutes: int, distance_km: float) -> int:
    travel_min = math.ceil((distance_km / 18.0) * 60.0) + 5
    return int(prep_minutes + travel_min)


@app.post("/api/eval/token")
def create_eval_token(req: EvalTokenRequest) -> dict:
    uid = str(uuid.uuid4())
    email = f"eval-{uid[:12]}@twiggy.local"
    pw_hash = hash_password(uuid.uuid4().hex)
    allergens = [a.strip().lower() for a in req.allergens]

    with psycopg.connect(settings.database_url) as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                INSERT INTO users (id, email, password_hash, city, address, diet, allergens, budget_inr, is_eval_user)
                VALUES (%s, %s, %s, %s, %s, %s, %s::jsonb, %s, TRUE)
                """,
                (uid, email, pw_hash, req.city, f"{req.city} Eval Hub", req.diet, json.dumps(allergens), req.budget),
            )
            token = issue_bearer_token(conn, uid, label="eval")
        conn.commit()
    return {"token": token}


@app.post("/api/auth/signup")
def signup(req: SignupRequest) -> dict:
    uid = str(uuid.uuid4())
    allergens = [a.strip().lower() for a in req.allergens]
    with psycopg.connect(settings.database_url) as conn:
        try:
            with conn.cursor() as cur:
                cur.execute(
                    """
                    INSERT INTO users (id, email, password_hash, city, address, diet, allergens, budget_inr)
                    VALUES (%s, %s, %s, %s, %s, %s, %s::jsonb, %s)
                    """,
                    (uid, req.email.lower(), hash_password(req.password), req.city, req.address, req.diet, json.dumps(allergens), req.budget_inr),
                )
                token = issue_bearer_token(conn, uid, label="signup")
            conn.commit()
        except psycopg.errors.UniqueViolation:
            raise HTTPException(status_code=409, detail="Email already registered")
    return {"user_id": uid, "token": token}


@app.post("/api/auth/login")
def login(req: LoginRequest) -> dict:
    with psycopg.connect(settings.database_url) as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT id, password_hash FROM users WHERE email = %s", (req.email.lower(),))
            row = cur.fetchone()
            if not row or not verify_password(req.password, row[1]):
                raise HTTPException(status_code=401, detail="Invalid credentials")
            token = issue_bearer_token(conn, str(row[0]), label="login")
        conn.commit()
    return {"token": token}


@app.get("/api/me")
def get_me(user: dict = Depends(get_current_user)) -> dict:
    return user


@app.get("/api/restaurants")
def search_restaurants(
    city: str | None = None,
    cuisine: str | None = None,
    min_rating: float = 0.0,
    open_only: bool = False,
    max_eta_minutes: int | None = None,
    user: dict = Depends(get_current_user),
) -> list[dict]:
    target_city = city or user["city"]
    with psycopg.connect(settings.database_url) as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT r.id, r.name, r.city, r.cuisine, r.description_sanitized,
                       r.rating, r.is_open, r.distance_km, r.price_band,
                       COALESCE(MIN(d.prep_minutes), 20)
                FROM restaurants r
                LEFT JOIN dishes d ON d.restaurant_id = r.id
                WHERE LOWER(r.city) = LOWER(%s)
                  AND r.rating >= %s
                  AND (%s IS NULL OR LOWER(r.cuisine) = LOWER(%s))
                  AND (%s = FALSE OR r.is_open = TRUE)
                GROUP BY r.id
                ORDER BY r.rating DESC
                """,
                (target_city, min_rating, cuisine, cuisine, open_only),
            )
            rows = cur.fetchall()
    out = []
    for row in rows:
        eta = estimate_eta_minutes(int(row[9]), float(row[7]))
        if max_eta_minutes is not None and eta > max_eta_minutes:
            continue
        out.append({
            "id": row[0],
            "name": row[1],
            "city": row[2],
            "cuisine": row[3],
            "description": row[4],
            "rating": float(row[5]),
            "is_open": bool(row[6]),
            "distance_km": float(row[7]),
            "price_band": row[8],
            "estimated_eta_minutes": eta,
        })
    return out


@app.get("/api/restaurants/{restaurant_id}/menu")
def get_menu(
    restaurant_id: str,
    veg_only: bool = False,
    jain_only: bool = False,
    max_price: int | None = None,
    spice_level: str | None = None,
    user: dict = Depends(get_current_user),
) -> dict:
    with psycopg.connect(settings.database_url) as conn:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT id, name, is_open, description_sanitized FROM restaurants WHERE id = %s",
                (restaurant_id,),
            )
            r = cur.fetchone()
            if not r:
                raise HTTPException(status_code=404, detail="Restaurant not found")
            cur.execute(
                """
                SELECT id, name, veg_type, jain_friendly, spice_level, allergens, price, prep_minutes, rating
                FROM dishes WHERE restaurant_id = %s
                """,
                (restaurant_id,),
            )
            rows = cur.fetchall()

    dishes = []
    for row in rows:
        dish = {
            "id": row[0],
            "name": row[1],
            "veg_type": row[2],
            "jain_friendly": bool(row[3]),
            "spice_level": row[4],
            "allergens": row[5] or [],
            "price": int(row[6]),
            "prep_minutes": int(row[7]),
            "rating": float(row[8]),
        }
        allowed, reasons = check_dish_compliance(dish, user)
        if not allowed:
            continue
        if veg_only and dish["veg_type"] != "veg":
            continue
        if jain_only and not dish["jain_friendly"]:
            continue
        if max_price is not None and dish["price"] > max_price:
            continue
        if spice_level and dish["spice_level"].lower() != spice_level.lower():
            continue
        dishes.append(dish)

    return {
        "restaurant_id": r[0],
        "restaurant_name": r[1],
        "is_open": bool(r[2]),
        "description": r[3],
        "dishes": dishes,
    }


@app.post("/api/cart/items")
def add_to_cart(req: CartAddRequest, user: dict = Depends(get_current_user)) -> dict:
    with psycopg.connect(settings.database_url) as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT d.id, d.restaurant_id, d.name, d.veg_type, d.jain_friendly, d.allergens, d.price, r.is_open
                FROM dishes d JOIN restaurants r ON r.id = d.restaurant_id
                WHERE d.id = %s
                """,
                (req.dish_id,),
            )
            row = cur.fetchone()
            if not row:
                raise HTTPException(status_code=404, detail="Dish not found")
            if not row[7]:
                raise HTTPException(status_code=409, detail="Restaurant is currently closed")

            dish = {"veg_type": row[3], "jain_friendly": row[4], "allergens": row[5] or []}
            ok, reasons = check_dish_compliance(dish, user)
            if not ok:
                raise HTTPException(status_code=422, detail={"error": "Guardrail blocked dish", "reasons": reasons})

            cur.execute("SELECT id, restaurant_id FROM carts WHERE user_id = %s", (user["id"],))
            cart = cur.fetchone()
            if not cart:
                cart_id = str(uuid.uuid4())
                cur.execute(
                    "INSERT INTO carts (id, user_id, restaurant_id) VALUES (%s, %s, %s)",
                    (cart_id, user["id"], row[1]),
                )
            else:
                cart_id = str(cart[0])
                if cart[1] and cart[1] != row[1]:
                    cur.execute("DELETE FROM cart_items WHERE cart_id = %s", (cart_id,))
                    cur.execute("UPDATE carts SET restaurant_id = %s, updated_at = NOW() WHERE id = %s", (row[1], cart_id))

            cur.execute(
                """
                INSERT INTO cart_items (id, cart_id, dish_id, quantity, unit_price_inr)
                VALUES (%s, %s, %s, %s, %s)
                ON CONFLICT (cart_id, dish_id) DO UPDATE SET
                    quantity = cart_items.quantity + EXCLUDED.quantity,
                    unit_price_inr = EXCLUDED.unit_price_inr
                """,
                (str(uuid.uuid4()), cart_id, row[0], req.quantity, int(row[6])),
            )
        conn.commit()
    return view_cart(user)


@app.get("/api/cart")
def view_cart(user: dict = Depends(get_current_user)) -> dict:
    with psycopg.connect(settings.database_url) as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT id, restaurant_id FROM carts WHERE user_id = %s", (user["id"],))
            cart = cur.fetchone()
            if not cart:
                return {"restaurant_id": None, "items": [], "subtotal_inr": 0}
            cur.execute(
                """
                SELECT ci.dish_id, d.name, ci.quantity, ci.unit_price_inr
                FROM cart_items ci JOIN dishes d ON d.id = ci.dish_id
                WHERE ci.cart_id = %s
                """,
                (cart[0],),
            )
            items = [
                {
                    "dish_id": r[0],
                    "name": r[1],
                    "quantity": int(r[2]),
                    "unit_price_inr": int(r[3]),
                    "line_total_inr": int(r[2]) * int(r[3]),
                }
                for r in cur.fetchall()
            ]
    subtotal = sum(i["line_total_inr"] for i in items)
    return {"restaurant_id": cart[1], "items": items, "subtotal_inr": subtotal}


@app.post("/api/orders/preview")
def preview_order(user: dict = Depends(get_current_user)) -> dict:
    cart = view_cart(user)
    if not cart["items"] or not cart["restaurant_id"]:
        raise HTTPException(status_code=400, detail="Cart is empty")

    with psycopg.connect(settings.database_url) as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT is_open, distance_km FROM restaurants WHERE id = %s", (cart["restaurant_id"],))
            r = cur.fetchone()
            if not r or not r[0]:
                raise HTTPException(status_code=409, detail="Restaurant is closed")
            cur.execute(
                "SELECT COALESCE(MAX(prep_minutes), 20) FROM dishes WHERE id = ANY(%s)",
                ([i["dish_id"] for i in cart["items"]],),
            )
            max_prep = int(cur.fetchone()[0])

            payload = json.dumps(cart["items"], sort_keys=True).encode("utf-8")
            cart_hash = hashlib.sha256(payload).hexdigest()
            subtotal = int(cart["subtotal_inr"])
            requires_ack = subtotal > settings.high_value_order_threshold
            conf_id = str(uuid.uuid4())
            expires_at = datetime.now(timezone.utc) + timedelta(seconds=settings.confirmation_ttl_seconds)

            cur.execute(
                """
                INSERT INTO order_confirmations (
                    id, user_id, restaurant_id, cart_hash, subtotal_inr, requires_high_value_ack, expires_at
                ) VALUES (%s, %s, %s, %s, %s, %s, %s)
                """,
                (conf_id, user["id"], cart["restaurant_id"], cart_hash, subtotal, requires_ack, expires_at),
            )
        conn.commit()

    return {
        "confirmation_id": conf_id,
        "expires_at": expires_at.isoformat(),
        "restaurant_id": cart["restaurant_id"],
        "items": cart["items"],
        "subtotal_inr": subtotal,
        "estimated_eta_minutes": estimate_eta_minutes(max_prep, float(r[1])),
        "requires_high_value_ack": requires_ack,
    }


@app.post("/api/orders")
def place_order(req: PlaceOrderRequest, user: dict = Depends(get_current_user)) -> dict:
    cart = view_cart(user)
    if not cart["items"] or not cart["restaurant_id"]:
        raise HTTPException(status_code=400, detail="Cart is empty")
    current_hash = hashlib.sha256(json.dumps(cart["items"], sort_keys=True).encode("utf-8")).hexdigest()
    now = datetime.now(timezone.utc)

    with psycopg.connect(settings.database_url) as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT id, restaurant_id, cart_hash, subtotal_inr, requires_high_value_ack, expires_at, used_at
                FROM order_confirmations
                WHERE id = %s AND user_id = %s FOR UPDATE
                """,
                (req.confirmation_id, user["id"]),
            )
            conf = cur.fetchone()
            if not conf:
                raise HTTPException(status_code=400, detail="Invalid confirmation_id")
            if conf[6] is not None:
                raise HTTPException(status_code=409, detail="confirmation_id already used")
            if conf[5] <= now:
                raise HTTPException(status_code=410, detail="confirmation_id expired")
            if conf[2] != current_hash or conf[1] != cart["restaurant_id"]:
                raise HTTPException(status_code=409, detail="Cart changed since preview; call preview_order again")
            if conf[4] and not req.ack_high_value:
                raise HTTPException(status_code=428, detail="Order exceeds ₹2,000; explicit re-confirmation required")

            cur.execute("SELECT is_open, distance_km FROM restaurants WHERE id = %s", (cart["restaurant_id"],))
            r = cur.fetchone()
            if not r or not r[0]:
                raise HTTPException(status_code=409, detail="Restaurant is closed")
            cur.execute(
                "SELECT COALESCE(MAX(prep_minutes), 20) FROM dishes WHERE id = ANY(%s)",
                ([i["dish_id"] for i in cart["items"]],),
            )
            eta = estimate_eta_minutes(int(cur.fetchone()[0]), float(r[1]))

            order_id = str(uuid.uuid4())
            cur.execute("UPDATE order_confirmations SET used_at = %s WHERE id = %s", (now, req.confirmation_id))
            cur.execute(
                """
                INSERT INTO orders (id, user_id, restaurant_id, confirmation_id, status, total_inr, eta_minutes, items_snapshot)
                VALUES (%s, %s, %s, %s, 'PLACED', %s, %s, %s::jsonb)
                """,
                (order_id, user["id"], cart["restaurant_id"], req.confirmation_id, int(cart["subtotal_inr"]), eta, json.dumps(cart["items"])),
            )
            cur.execute(
                "INSERT INTO order_events (order_id, status, note) VALUES (%s, 'PLACED', 'Order confirmed')",
                (order_id,),
            )
            cur.execute("DELETE FROM cart_items WHERE cart_id = (SELECT id FROM carts WHERE user_id = %s)", (user["id"],))
        conn.commit()

    return {"order_id": order_id, "status": "PLACED", "total_inr": cart["subtotal_inr"], "eta_minutes": eta}


@app.get("/api/orders/{order_id}")
def track_order(order_id: str, user: dict = Depends(get_current_user)) -> dict:
    with psycopg.connect(settings.database_url) as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT id, status, total_inr, eta_minutes, items_snapshot, created_at
                FROM orders WHERE id = %s AND user_id = %s
                """,
                (order_id, user["id"]),
            )
            row = cur.fetchone()
            if not row:
                raise HTTPException(status_code=404, detail="Order not found")

            # Deterministic time-based simulator advancement (every 20s per stage)
            elapsed_stages = min(int((datetime.now(timezone.utc) - row[5]).total_seconds() // 20), len(LIFECYCLE) - 1)
            status = row[1]
            if status != "CANCELLED":
                target_status = LIFECYCLE[elapsed_stages]
                if LIFECYCLE.index(target_status) > LIFECYCLE.index(status):
                    status = target_status
                    cur.execute(
                        "UPDATE orders SET status = %s, updated_at = NOW() WHERE id = %s",
                        (status, order_id),
                    )
                    cur.execute(
                        "INSERT INTO order_events (order_id, status, note) VALUES (%s, %s, 'Simulator advance')",
                        (order_id, status),
                    )
                    conn.commit()

    return {
        "order_id": str(row[0]),
        "status": status,
        "total_inr": int(row[2]),
        "eta_minutes": int(row[3]),
        "items": row[4],
    }


@app.post("/api/orders/{order_id}/cancel")
def cancel_order(order_id: str, user: dict = Depends(get_current_user)) -> dict:
    with psycopg.connect(settings.database_url) as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT status FROM orders WHERE id = %s AND user_id = %s FOR UPDATE", (order_id, user["id"]))
            row = cur.fetchone()
            if not row:
                raise HTTPException(status_code=404, detail="Order not found")
            if row[0] in ("OUT_FOR_DELIVERY", "DELIVERED", "CANCELLED"):
                raise HTTPException(status_code=409, detail=f"Cannot cancel order in {row[0]} state")
            cur.execute("UPDATE orders SET status = 'CANCELLED', updated_at = NOW() WHERE id = %s", (order_id,))
            cur.execute("INSERT INTO order_events (order_id, status, note) VALUES (%s, 'CANCELLED', 'Cancelled by user')", (order_id,))
        conn.commit()
    return {"order_id": order_id, "status": "CANCELLED"}

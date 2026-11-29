import os
import json
import sqlite3
import secrets
import hashlib
import hmac
import time
import math
import re
import smtplib
import ssl
import base64
import binascii
from datetime import date, datetime
from zoneinfo import ZoneInfo
from http.server import ThreadingHTTPServer, SimpleHTTPRequestHandler
from pathlib import Path
from email.message import EmailMessage
from html import escape

ROOT = Path(__file__).parent
COOKIE_SECURE = os.environ.get(
    "SHOPSENSE_COOKIE_SECURE", "true" if os.environ.get("VERCEL") else ""
).strip().lower() in ("1", "true", "yes")


# Optional private local configuration. Existing process environment takes precedence.
def load_local_env():
    path = ROOT / ".env"
    if not path.exists():
        return
    try:
        path.chmod(0o600)
    except OSError:
        pass
    for line in path.read_text().splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        key = key.strip()
        value = value.strip().strip('"').strip("'")
        if (
            key in ("SHOPSENSE_GMAIL_USER", "SHOPSENSE_GMAIL_APP_PASSWORD")
            and value
            and key not in os.environ
        ):
            os.environ[key] = value


load_local_env()


def campaign_email_html(shop, area, body, product, old_price, new_price, logo_data=""):
    shop_name = escape(shop)
    location = escape(area) if area else "Your neighbourhood"
    product_name = escape(product)
    logo_markup = (
        '<img src="cid:shopsense-logo" alt="'
        + shop_name
        + ' logo" width="64" height="64" style="display:block;object-fit:contain;margin:0 0 14px;background:#f2efe8;padding:5px">'
        if logo_data
        else ""
    )
    paragraphs = "".join(
        '<p style="margin:0 0 16px;line-height:1.75;color:#263c46;font-size:16px">'
        + escape(line)
        + "</p>"
        for line in body.splitlines()
        if line.strip()
    )

    def rupees(value):
        return "₹" + format(value, ",.2f").rstrip("0").rstrip(".")

    old_text = rupees(old_price)
    new_text = rupees(new_price)
    saving = max(0, round((old_price - new_price) / old_price * 100))
    return (
        '<!doctype html><html><body style="margin:0;padding:0;background:#e9e5dc;color:#182c42;font-family:Arial,Helvetica,sans-serif">'
        '<div style="display:none;max-height:0;overflow:hidden;opacity:0">'
        + product_name
        + " now "
        + new_text
        + " at "
        + shop_name
        + ". A good local find, close to home.</div>"
        '<table role="presentation" width="100%" cellspacing="0" cellpadding="0" style="background:#e9e5dc;padding:30px 12px"><tr><td align="center">'
        '<table role="presentation" width="600" cellspacing="0" cellpadding="0" style="max-width:600px;width:100%;background:#f6f3ec;border-collapse:collapse">'
        '<tr><td style="background:#182c42;padding:27px 34px;border-left:6px solid #1ba995;color:#f6f3ec">'
        + logo_markup
        + '<div style="font-size:11px;letter-spacing:2px;text-transform:uppercase;color:#72d2c1">A GOOD FIND, CLOSE TO HOME</div>'
        '<div style="font-size:24px;font-weight:bold;margin-top:8px">'
        + shop_name
        + "</div>"
        '<div style="font-size:13px;color:#c5d3d4;margin-top:5px">'
        + location
        + "</div></td></tr>"
        '<tr><td style="padding:30px 34px 16px"><div style="font-size:11px;font-weight:bold;letter-spacing:1.6px;color:#ad401e;text-transform:uppercase;margin-bottom:12px">A LOCAL PRICE DROP</div>'
        '<div style="font-family:Georgia,serif;font-size:28px;line-height:1.2;color:#182c42">'
        + product_name
        + "</div>"
        '<table role="presentation" cellspacing="0" cellpadding="0" style="margin-top:20px;background:#e7e5dc;border-left:4px solid #1ba995;width:100%"><tr><td style="padding:20px 22px">'
        '<span style="font-size:14px;color:#52606b;text-decoration:line-through;margin-right:12px">'
        + old_text
        + "</span>"
        '<strong style="font-size:34px;letter-spacing:-1px;color:#182c42">'
        + new_text
        + "</strong>"
        '<span style="display:inline-block;background:#ad401e;color:#fff7ef;font-size:12px;font-weight:bold;padding:7px 10px;margin-left:12px;vertical-align:5px">SAVE '
        + str(saving)
        + "%</span>"
        "</td></tr></table>"
        '<div style="font-size:13px;line-height:1.6;color:#52606b;margin-top:14px">Ask for this offer at '
        + location
        + ". Available while current stock lasts.</div>"
        '<div style="margin:23px 0 26px;background:#182c42;color:#f6f3ec;padding:15px 18px;font-size:12px;letter-spacing:.7px;text-align:center">GOOD LOCAL FINDS, STRAIGHT FROM THE SHOP AROUND YOUR CORNER</div>'
        + paragraphs
        + '<div style="border-top:1px solid #c9c8c0;margin-top:24px;padding-top:16px;font-size:12px;line-height:1.65;color:#52606b">You received this offer because you opted in to updates from '
        + shop_name
        + ". To stop future offers, reply and ask the shop to remove you.</div>"
        '</td></tr><tr><td style="background:#e2ded5;padding:17px 34px;font-size:11px;letter-spacing:.5px;color:#52606b">SHOP LOCAL · '
        + shop_name.upper()
        + "</td></tr>"
        "</table></td></tr></table></body></html>"
    )


DATABASE_URL = os.environ.get("DATABASE_URL") or os.environ.get("POSTGRES_URL")
if DATABASE_URL:
    import psycopg
    from psycopg import IntegrityError as PGIntegrityError

    class HybridRow(dict):
        def __getitem__(self, key):
            return (
                tuple(self.values())[key]
                if isinstance(key, int)
                else super().__getitem__(key)
            )

    def hybrid_row(cursor):
        names = (
            [column.name for column in cursor.description] if cursor.description else []
        )
        return lambda values: HybridRow(zip(names, values))

    class PGConnection:
        def __init__(self):
            self.connection = psycopg.connect(DATABASE_URL, row_factory=hybrid_row)

        def __enter__(self):
            return self

        def __exit__(self, kind, value, traceback):
            try:
                self.connection.rollback() if kind else self.connection.commit()
            finally:
                self.connection.close()
            return False

        def execute(self, query, params=()):
            if query.strip().upper() == "BEGIN IMMEDIATE":
                query = "BEGIN"
            return self.connection.execute(query.replace("?", "%s"), params)

    def db():
        return PGConnection()

    DB_ERRORS = (sqlite3.Error, psycopg.Error)
    DB_INTEGRITY_ERRORS = (sqlite3.IntegrityError, PGIntegrityError)
    with db() as c:
        if not all(
            c.execute(
                "SELECT to_regclass('public.users'), to_regclass('public.sessions'), to_regclass('public.records')"
            )
            .fetchone()
            .values()
        ):
            c.execute("SELECT pg_advisory_xact_lock(hashtext('shopsense_schema'))")
            c.execute(
                """CREATE TABLE IF NOT EXISTS users(id BIGSERIAL PRIMARY KEY,email TEXT NOT NULL UNIQUE,password TEXT NOT NULL,salt TEXT NOT NULL,shop TEXT NOT NULL,area TEXT NOT NULL,onboarded BOOLEAN NOT NULL DEFAULT FALSE,owner_name TEXT NOT NULL DEFAULT '',phone TEXT NOT NULL DEFAULT '',logo_data TEXT)"""
            )
            c.execute(
                """CREATE TABLE IF NOT EXISTS sessions(token TEXT PRIMARY KEY,user_id BIGINT NOT NULL REFERENCES users(id) ON DELETE CASCADE,expires DOUBLE PRECISION NOT NULL)"""
            )
            c.execute(
                """CREATE TABLE IF NOT EXISTS records(user_id BIGINT PRIMARY KEY REFERENCES users(id) ON DELETE CASCADE,items TEXT NOT NULL DEFAULT '[]',ledger TEXT NOT NULL DEFAULT '[]',khata TEXT NOT NULL DEFAULT '[]',suppliers TEXT NOT NULL DEFAULT '[]',contacts TEXT NOT NULL DEFAULT '[]',campaigns TEXT NOT NULL DEFAULT '[]',sales TEXT NOT NULL DEFAULT '[]')"""
            )
else:
    DB = Path(os.environ.get("SHOPSENSE_DB", str(ROOT / "data" / "shopsense.db")))
    DB.parent.mkdir(parents=True, exist_ok=True)

    def db():
        c = sqlite3.connect(DB)
        c.row_factory = sqlite3.Row
        return c

    DB_ERRORS = (sqlite3.Error,)
    DB_INTEGRITY_ERRORS = (sqlite3.IntegrityError,)
    with db() as c:
        c.executescript(
            """CREATE TABLE IF NOT EXISTS users(id INTEGER PRIMARY KEY,email TEXT UNIQUE,password TEXT,salt TEXT,shop TEXT,area TEXT); CREATE TABLE IF NOT EXISTS sessions(token TEXT PRIMARY KEY,user_id INTEGER,expires REAL); CREATE TABLE IF NOT EXISTS records(user_id INTEGER PRIMARY KEY,items TEXT DEFAULT '[]',ledger TEXT DEFAULT '[]');"""
        )
    with db() as c:
        if "onboarded" not in [r[1] for r in c.execute("PRAGMA table_info(users)")]:
            c.execute("ALTER TABLE users ADD COLUMN onboarded INTEGER DEFAULT 0")
        for column, definition in (
            ("owner_name", "TEXT NOT NULL DEFAULT ''"),
            ("phone", "TEXT NOT NULL DEFAULT ''"),
            ("logo_data", "TEXT"),
        ):
            if column not in [r[1] for r in c.execute("PRAGMA table_info(users)")]:
                c.execute(f"ALTER TABLE users ADD COLUMN {column} {definition}")
    with db() as c:
        for column in ("khata", "suppliers", "contacts", "campaigns", "sales"):
            if column not in [r[1] for r in c.execute("PRAGMA table_info(records)")]:
                c.execute(f"ALTER TABLE records ADD COLUMN {column} TEXT DEFAULT '[]'")
with db() as c:
    c.execute(
        "CREATE TABLE IF NOT EXISTS login_limits(limit_key TEXT PRIMARY KEY,window_start DOUBLE PRECISION NOT NULL,attempts INTEGER NOT NULL)"
    )


def status_date_expired(expiry):
    try:
        return (
            date.fromisoformat(expiry) < datetime.now(ZoneInfo("Asia/Kolkata")).date()
        )
    except (ValueError, TypeError):
        return True


class Handler(SimpleHTTPRequestHandler):
    def __init__(self, *a, **k):
        super().__init__(*a, directory=str(ROOT / "dist"), **k)

    def end_headers(self):
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("X-Frame-Options", "DENY")
        self.send_header("Referrer-Policy", "strict-origin-when-cross-origin")
        self.send_header(
            "Permissions-Policy", "camera=(), microphone=(), geolocation=()"
        )
        self.send_header(
            "Content-Security-Policy",
            "default-src 'self'; base-uri 'self'; form-action 'self'; frame-ancestors 'none'; object-src 'none'; script-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data: blob:; connect-src 'self'",
        )
        if os.environ.get("VERCEL") or COOKIE_SECURE:
            self.send_header(
                "Strict-Transport-Security", "max-age=31536000; includeSubDomains"
            )
        super().end_headers()

    def reply(self, status, data, cookie=None):
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Cache-Control", "no-store")
        if cookie:
            self.send_header("Set-Cookie", cookie)
        self.end_headers()
        self.wfile.write(json.dumps(data).encode())

    def user(self, c):
        cookies = dict(
            p.strip().split("=", 1)
            for p in self.headers.get("Cookie", "").split(";")
            if "=" in p
        )
        return c.execute(
            "SELECT users.* FROM sessions JOIN users ON users.id=sessions.user_id WHERE token=? AND expires>?",
            (cookies.get("session", ""), time.time()),
        ).fetchone()

    def login_limit_keys(self, email):
        forwarded = self.headers.get("X-Forwarded-For", "").split(",", 1)[0].strip()
        address = forwarded or (
            self.client_address[0] if self.client_address else "unknown"
        )
        return [
            hashlib.sha256(("account\0" + email + "\0" + address).encode()).hexdigest(),
            hashlib.sha256(("address\0" + address).encode()).hexdigest(),
        ]

    def login_is_limited(self, c, keys, now):
        for index, key in enumerate(keys):
            row = c.execute(
                "SELECT window_start,attempts FROM login_limits WHERE limit_key=?",
                (key,),
            ).fetchone()
            if (
                row
                and now - row["window_start"] < 900
                and row["attempts"] >= (8 if index == 0 else 40)
            ):
                return True
        return False

    def record_login_failure(self, c, keys, now):
        c.execute("DELETE FROM login_limits WHERE window_start<?", (now - 900,))
        for key in keys:
            row = c.execute(
                "SELECT window_start,attempts FROM login_limits WHERE limit_key=?",
                (key,),
            ).fetchone()
            start, count = (
                (row["window_start"], row["attempts"] + 1)
                if row and now - row["window_start"] < 900
                else (now, 1)
            )
            c.execute(
                "INSERT INTO login_limits(limit_key,window_start,attempts) VALUES(?,?,?) ON CONFLICT(limit_key) DO UPDATE SET window_start=excluded.window_start,attempts=excluded.attempts",
                (key, start, count),
            )

    def clear_login_limits(self, c, keys):
        for key in keys:
            c.execute("DELETE FROM login_limits WHERE limit_key=?", (key,))

    def do_GET(self):
        path = self.path.split("?", 1)[0]
        if path in ("/healthz", "/api/healthz"):
            try:
                with db() as c:
                    c.execute("SELECT 1").fetchone()
                self.send_response(200)
                self.send_header("Content-Type", "text/plain; charset=utf-8")
                self.send_header("Cache-Control", "no-store")
                self.end_headers()
                self.wfile.write(b"ok\n")
            except DB_ERRORS:
                self.send_response(503)
                self.send_header("Content-Type", "text/plain; charset=utf-8")
                self.end_headers()
                self.wfile.write(b"database unavailable\n")
            return
        if not path.startswith("/api/"):
            return super().do_GET()
        if path != "/api/workspace":
            return self.reply(404, {"error": "Not found"})
        with db() as c:
            u = self.user(c)
            if not u:
                return self.reply(401, {"error": "Please sign in."})
            r = c.execute(
                "SELECT * FROM records WHERE user_id=?", (u["id"],)
            ).fetchone()
            return self.reply(
                200,
                {
                    "email": u["email"],
                    "owner_name": u["owner_name"],
                    "phone": u["phone"],
                    "logo_data": u["logo_data"] or "",
                    "shop": u["shop"],
                    "area": u["area"],
                    "onboarded": bool(u["onboarded"]),
                    "items": json.loads(r["items"]),
                    "ledger": json.loads(r["ledger"]),
                    "khata": json.loads(r["khata"]),
                    "suppliers": json.loads(r["suppliers"]),
                    "contacts": json.loads(r["contacts"]),
                    "campaigns": json.loads(r["campaigns"]),
                    "sales": json.loads(r["sales"]),
                    "email_configured": bool(
                        os.environ.get("SHOPSENSE_GMAIL_USER", "").strip()
                        and os.environ.get("SHOPSENSE_GMAIL_APP_PASSWORD", "").strip()
                    ),
                },
            )

    def do_POST(self):
        if self.headers.get("Origin") and self.headers["Origin"] not in (
            "http://" + self.headers.get("Host", ""),
            "https://" + self.headers.get("Host", ""),
        ):
            return self.reply(403, {"error": "Invalid origin"})
        try:
            size = int(self.headers.get("Content-Length", 0))
            if not 0 < size <= 1000000:
                raise ValueError("Request too large")
            d = json.loads(self.rfile.read(size))
            if not isinstance(d, dict):
                raise ValueError("Expected a JSON object")
            with db() as c:
                c.execute("BEGIN IMMEDIATE")
                if self.path in ("/api/signup", "/api/login"):
                    email = str(d.get("email", "")).strip().lower()
                    pw = str(d.get("password", ""))
                    if (
                        not re.fullmatch(r"[^\s@]+@[^\s@]+\.[^\s@]+", email)
                        or len(email) > 254
                        or not 10 <= len(pw) <= 200
                    ):
                        raise ValueError(
                            "Use a valid email and a password of 10–200 characters."
                        )
                    if self.path.endswith("signup"):
                        shop = str(d.get("shop", "")).strip()
                        area = str(d.get("area", "")).strip()
                        if not shop or len(shop) > 80 or len(area) > 80:
                            raise ValueError(
                                "Enter your shop name and neighborhood (up to 80 characters)."
                            )
                        salt = secrets.token_hex(16)
                        hashed = hashlib.scrypt(
                            pw.encode(), salt=salt.encode(), n=16384, r=8, p=1
                        ).hex()
                        try:
                            uid = c.execute(
                                "INSERT INTO users(email,password,salt,shop,area) VALUES(?,?,?,?,?) RETURNING id",
                                (email, hashed, salt, shop, area),
                            ).fetchone()["id"]
                        except DB_INTEGRITY_ERRORS:
                            raise ValueError(
                                "An account already exists for this email. Please sign in."
                            )
                        c.execute("INSERT INTO records(user_id) VALUES(?)", (uid,))
                    else:
                        limit_keys = self.login_limit_keys(email)
                        now = time.time()
                        if self.login_is_limited(c, limit_keys, now):
                            return self.reply(
                                429,
                                {
                                    "error": "Too many sign-in attempts. Wait 15 minutes and try again."
                                },
                            )
                        u = c.execute(
                            "SELECT * FROM users WHERE email=?", (email,)
                        ).fetchone()
                        salt = u["salt"] if u else "shopsense-login-check"
                        password_hash = hashlib.scrypt(
                            pw.encode(), salt=salt.encode(), n=16384, r=8, p=1
                        ).hex()
                        if not u or not hmac.compare_digest(
                            u["password"], password_hash
                        ):
                            self.record_login_failure(c, limit_keys, now)
                            return self.reply(
                                401, {"error": "Email or password is incorrect."}
                            )
                        self.clear_login_limits(c, limit_keys)
                        uid = u["id"]
                    token = secrets.token_urlsafe(32)
                    c.execute(
                        "INSERT INTO sessions VALUES(?,?,?)",
                        (token, uid, time.time() + 86400),
                    )
                    secure = "; Secure" if COOKIE_SECURE else ""
                    return self.reply(
                        200,
                        {"ok": True},
                        f"session={token}; HttpOnly; SameSite=Strict; Path=/; Max-Age=86400{secure}",
                    )
                u = self.user(c)
                if not u:
                    return self.reply(401, {"error": "Please sign in."})
                if self.path == "/api/logout":
                    c.execute("DELETE FROM sessions WHERE user_id=?", (u["id"],))
                    secure = "; Secure" if COOKIE_SECURE else ""
                    return self.reply(
                        200,
                        {"ok": True},
                        "session=; HttpOnly; SameSite=Strict; Path=/; Max-Age=0"
                        + secure,
                    )
                if self.path == "/api/onboarding":
                    c.execute(
                        "UPDATE users SET onboarded=? WHERE id=?",
                        (True if DATABASE_URL else 1, u["id"]),
                    )
                elif self.path == "/api/profile":
                    owner_name = str(d.get("owner_name", "")).strip()
                    shop = str(d.get("shop", "")).strip()
                    area = str(d.get("area", "")).strip()
                    phone = re.sub(r"[\s()-]", "", str(d.get("phone", "")).strip())
                    email = str(d.get("email", "")).strip().lower()
                    if (
                        not re.fullmatch(r"[^\s@]+@[^\s@]+\.[^\s@]+", email)
                        or len(email) > 254
                    ):
                        raise ValueError("Enter a valid sign-in email address.")
                    if (
                        not shop
                        or len(shop) > 80
                        or len(area) > 80
                        or len(owner_name) > 80
                    ):
                        raise ValueError(
                            "Shop name is required. Names and neighborhood must be 80 characters or fewer."
                        )
                    if phone and not re.fullmatch(r"(?:\+91)?[6-9][0-9]{9}", phone):
                        raise ValueError(
                            "Enter a valid 10-digit Indian mobile number, or leave it blank."
                        )
                    if phone.startswith("+91"):
                        phone = phone[3:]
                    logo = d.get("logo_data", "")
                    if logo is not None and logo != "":
                        match = re.fullmatch(
                            r"data:(image/png|image/jpeg|image/webp);base64,([A-Za-z0-9+/]+={0,2})",
                            str(logo),
                        )
                        if not match:
                            raise ValueError("Use a PNG, JPEG, or WebP logo image.")
                        try:
                            raw = base64.b64decode(match.group(2), validate=True)
                        except (ValueError, binascii.Error):
                            raise ValueError("The logo image could not be read.")
                        if not raw or len(raw) > 400000:
                            raise ValueError("Logo images must be 400 KB or smaller.")
                        mime = match.group(1)
                        valid = (
                            (
                                mime == "image/png"
                                and raw.startswith(b"\x89PNG\r\n\x1a\n")
                            )
                            or (
                                mime == "image/jpeg" and raw.startswith(b"\xff\xd8\xff")
                            )
                            or (
                                mime == "image/webp"
                                and len(raw) >= 12
                                and raw[:4] == b"RIFF"
                                and raw[8:12] == b"WEBP"
                            )
                        )
                        if not valid:
                            raise ValueError(
                                "The file contents do not match its image type."
                            )
                        logo = "data:" + mime + ";base64," + match.group(2)
                    else:
                        logo = ""
                    try:
                        c.execute(
                            "UPDATE users SET email=?,owner_name=?,shop=?,area=?,phone=?,logo_data=? WHERE id=?",
                            (
                                email,
                                owner_name,
                                shop,
                                area,
                                phone,
                                logo or None,
                                u["id"],
                            ),
                        )
                    except DB_INTEGRITY_ERRORS:
                        raise ValueError(
                            "That sign-in email is already used by another account."
                        )
                elif self.path == "/api/items":
                    items = d.get("items")
                    if not isinstance(items, list) or len(items) > 5000:
                        raise ValueError("Invalid inventory")
                    seen = set()
                    for p in items:
                        if (
                            not isinstance(p, dict)
                            or not isinstance(p.get("name"), str)
                            or not 1 <= len(p["name"]) <= 80
                        ):
                            raise ValueError("Invalid product name")
                        if (
                            type(p.get("id")) is not int
                            or not 0 < p["id"] <= 9007199254740991
                            or p["id"] in seen
                        ):
                            raise ValueError("Invalid or duplicate product ID")
                        seen.add(p["id"])
                        try:
                            date.fromisoformat(p.get("expiry", ""))
                        except (ValueError, TypeError):
                            raise ValueError("Enter a valid expiry date")
                        if not p["name"].strip():
                            raise ValueError("Enter a product name")
                        for key in ("qty", "price", "cost", "daily"):
                            if (
                                type(p.get(key)) not in (int, float)
                                or not math.isfinite(p[key])
                                or not 0 <= p[key] <= 1e9
                            ):
                                raise ValueError("Invalid product amount")
                        if p["qty"] != int(p["qty"]) or p["price"] <= 0:
                            raise ValueError(
                                "Stock must be whole units and selling price must be positive"
                            )
                    c.execute(
                        "UPDATE records SET items=? WHERE user_id=?",
                        (json.dumps(items), u["id"]),
                    )
                elif self.path == "/api/contact-preference":
                    contact_id = d.get("id")
                    opted = d.get("opted_in")
                    if not isinstance(contact_id, str) or type(opted) is not bool:
                        raise ValueError("Invalid customer email preference.")
                    rows = json.loads(
                        c.execute(
                            "SELECT contacts FROM records WHERE user_id=?", (u["id"],)
                        ).fetchone()[0]
                    )
                    contact = next((x for x in rows if x["id"] == contact_id), None)
                    if not contact:
                        raise ValueError("Customer not found.")
                    contact["opted_in"] = opted
                    contact["preference_updated"] = (
                        datetime.now(ZoneInfo("Asia/Kolkata")).date().isoformat()
                    )
                    c.execute(
                        "UPDATE records SET contacts=? WHERE user_id=?",
                        (json.dumps(rows), u["id"]),
                    )
                elif self.path == "/api/sale":
                    item_id = d.get("item_id")
                    qty = d.get("qty")
                    customer = str(d.get("customer", "")).strip()
                    method = d.get("method")
                    if (
                        type(item_id) is not int
                        or type(qty) is not int
                        or not 1 <= qty <= 100000
                        or not customer
                        or len(customer) > 80
                        or method not in ("cash", "upi", "card", "bank", "khata")
                    ):
                        raise ValueError(
                            "Enter a customer, product, whole quantity, and payment method."
                        )
                    items = json.loads(
                        c.execute(
                            "SELECT items FROM records WHERE user_id=?", (u["id"],)
                        ).fetchone()[0]
                    )
                    product = next((x for x in items if x["id"] == item_id), None)
                    if (
                        not product
                        or product["qty"] < qty
                        or status_date_expired(product["expiry"])
                    ):
                        raise ValueError(
                            "Product unavailable, expired, or insufficient stock."
                        )
                    total = round(product["price"] * qty, 2)
                    product["qty"] -= qty
                    stamp = datetime.now(ZoneInfo("Asia/Kolkata")).date().isoformat()
                    sid = secrets.token_hex(8)
                    sales = json.loads(
                        c.execute(
                            "SELECT sales FROM records WHERE user_id=?", (u["id"],)
                        ).fetchone()[0]
                    )
                    sales.insert(
                        0,
                        {
                            "id": sid,
                            "date": stamp,
                            "customer": customer,
                            "item_id": item_id,
                            "product": product["name"],
                            "qty": qty,
                            "unit_price": product["price"],
                            "total": total,
                            "method": method,
                        },
                    )
                    c.execute(
                        "UPDATE records SET items=?,sales=? WHERE user_id=?",
                        (json.dumps(items), json.dumps(sales), u["id"]),
                    )
                    if method == "khata":
                        khata = json.loads(
                            c.execute(
                                "SELECT khata FROM records WHERE user_id=?", (u["id"],)
                            ).fetchone()[0]
                        )
                        khata.append(
                            {
                                "id": sid,
                                "customer": customer,
                                "amount": total,
                                "kind": "credit",
                                "note": f"{qty} × {product['name']}",
                                "due": "",
                                "method": "",
                                "date": stamp,
                            }
                        )
                        c.execute(
                            "UPDATE records SET khata=? WHERE user_id=?",
                            (json.dumps(khata), u["id"]),
                        )
                    else:
                        ledger = json.loads(
                            c.execute(
                                "SELECT ledger FROM records WHERE user_id=?", (u["id"],)
                            ).fetchone()[0]
                        )
                        ledger.insert(
                            0,
                            {
                                "id": sid,
                                "amount": total,
                                "kind": "payment",
                                "method": method,
                                "note": f"Sale: {qty} × {product['name']} to {customer}",
                                "date": stamp,
                            },
                        )
                        c.execute(
                            "UPDATE records SET ledger=? WHERE user_id=?",
                            (json.dumps(ledger), u["id"]),
                        )
                    return self.reply(200, {"ok": True, "sale": sales[0]})
                elif self.path == "/api/contacts":
                    contact = str(d.get("name", "")).strip()
                    email = str(d.get("email", "")).strip().lower()
                    if (
                        not contact
                        or len(contact) > 80
                        or not re.fullmatch(r"[^\s@]+@[^\s@]+\.[^\s@]+", email)
                        or len(email) > 254
                    ):
                        raise ValueError("Enter a name and valid email address.")
                    if d.get("consent") is not True:
                        raise ValueError(
                            "Confirm that this customer agreed to receive email offers."
                        )
                    rows = json.loads(
                        c.execute(
                            "SELECT contacts FROM records WHERE user_id=?", (u["id"],)
                        ).fetchone()[0]
                    )
                    if any(x["email"] == email for x in rows):
                        raise ValueError("This email is already in your customer list.")
                    consent_at = datetime.now(ZoneInfo("Asia/Kolkata")).isoformat()
                    rows.append(
                        {
                            "id": secrets.token_hex(8),
                            "name": contact,
                            "email": email,
                            "opted_in": True,
                            "added": consent_at[:10],
                            "consent_at": consent_at,
                        }
                    )
                    c.execute(
                        "UPDATE records SET contacts=? WHERE user_id=?",
                        (json.dumps(rows), u["id"]),
                    )
                elif self.path == "/api/campaign":
                    item_id = d.get("item_id")
                    subject = str(d.get("subject", "")).strip()
                    body = str(d.get("body", "")).strip()
                    ids = d.get("contact_ids")
                    old_price = d.get("old_price")
                    new_price = d.get("new_price")
                    if (
                        type(item_id) is not int
                        or not subject
                        or len(subject) > 180
                        or any(ord(ch) < 32 or ord(ch) == 127 for ch in subject)
                        or not body
                        or len(body) > 5000
                        or not isinstance(ids, list)
                        or not 1 <= len(ids) <= 50
                    ):
                        raise ValueError(
                            "Choose a product, add a single-line subject and message, and select 1 to 50 opted-in customers."
                        )
                    if (
                        isinstance(old_price, bool)
                        or not isinstance(old_price, (int, float))
                        or isinstance(new_price, bool)
                        or not isinstance(new_price, (int, float))
                        or not math.isfinite(old_price)
                        or not math.isfinite(new_price)
                        or not 0.01 <= new_price < old_price <= 1e9
                    ):
                        raise ValueError(
                            "Enter valid prices. The offer price must be lower than the previous price."
                        )
                    rows = json.loads(
                        c.execute(
                            "SELECT contacts FROM records WHERE user_id=?", (u["id"],)
                        ).fetchone()[0]
                    )
                    chosen = [x for x in rows if x["id"] in ids and x["opted_in"]]
                    if len(chosen) != len(set(ids)):
                        raise ValueError(
                            "Recipients must be opted-in customers in your list."
                        )
                    item = next(
                        (
                            x
                            for x in json.loads(
                                c.execute(
                                    "SELECT items FROM records WHERE user_id=?",
                                    (u["id"],),
                                ).fetchone()[0]
                            )
                            if x["id"] == item_id
                        ),
                        None,
                    )
                    if not item:
                        raise ValueError("Product not found in your inventory.")
                    if item["qty"] < 1 or status_date_expired(item["expiry"]):
                        raise ValueError(
                            "This product is out of stock or expired and cannot be promoted."
                        )
                    sender = os.environ.get("SHOPSENSE_GMAIL_USER", "").strip()
                    password = os.environ.get(
                        "SHOPSENSE_GMAIL_APP_PASSWORD", ""
                    ).replace(" ", "")
                    if not sender or not password:
                        return self.reply(
                            503,
                            {
                                "error": "Email sending is not configured on this server. Campaigns are not sent."
                            },
                        )
                    sent = []
                    failed = []
                    try:
                        with smtplib.SMTP_SSL(
                            "smtp.gmail.com",
                            465,
                            context=ssl.create_default_context(),
                            timeout=15,
                        ) as server:
                            server.login(sender, password)
                            for recipient in chosen:
                                try:
                                    mail = EmailMessage()
                                    mail["Subject"] = subject
                                    mail["From"] = sender
                                    mail["To"] = recipient["email"]
                                    old_text = "₹" + format(old_price, ",.2f").rstrip(
                                        "0"
                                    ).rstrip(".")
                                    new_text = "₹" + format(new_price, ",.2f").rstrip(
                                        "0"
                                    ).rstrip(".")
                                    mail.set_content(
                                        item["name"]
                                        + ": "
                                        + new_text
                                        + " (earlier "
                                        + old_text
                                        + ").\n\n"
                                        + body
                                        + "\n\nYou received this because you opted in to offers from "
                                        + u["shop"]
                                        + ". Reply and ask the shop to remove you from future offers."
                                    )
                                    mail.add_alternative(
                                        campaign_email_html(
                                            u["shop"],
                                            u["area"],
                                            body,
                                            item["name"],
                                            old_price,
                                            new_price,
                                            u["logo_data"] or "",
                                        ),
                                        subtype="html",
                                    )
                                    if u["logo_data"]:
                                        mime, encoded = u["logo_data"].split(",", 1)
                                        subtype = mime.split("/", 1)[1]
                                        ext = "jpg" if subtype == "jpeg" else subtype
                                        html_part = mail.get_body(
                                            preferencelist=("html",)
                                        )
                                        html_part.add_related(
                                            base64.b64decode(encoded),
                                            maintype="image",
                                            subtype=subtype,
                                            cid="<shopsense-logo>",
                                            filename="shop-logo." + ext,
                                            disposition="inline",
                                        )
                                    server.send_message(mail)
                                    sent.append(recipient["id"])
                                except Exception:
                                    failed.append(recipient["id"])
                    except Exception:
                        failed.extend(
                            recipient["id"]
                            for recipient in chosen
                            if recipient["id"] not in sent
                            and recipient["id"] not in failed
                        )
                    summary = {
                        "id": secrets.token_hex(8),
                        "subject": subject,
                        "item": item["name"],
                        "sent": len(sent),
                        "failed": len(failed),
                        "date": datetime.now(ZoneInfo("Asia/Kolkata")).isoformat(),
                        "status": "sent"
                        if not failed
                        else ("partial" if sent else "failed"),
                    }
                    campaigns = json.loads(
                        c.execute(
                            "SELECT campaigns FROM records WHERE user_id=?", (u["id"],)
                        ).fetchone()[0]
                    )
                    campaigns.insert(0, summary)
                    c.execute(
                        "UPDATE records SET campaigns=? WHERE user_id=?",
                        (json.dumps(campaigns), u["id"]),
                    )
                    return self.reply(200, {"ok": True, "campaign": summary})
                elif self.path == "/api/suppliers":
                    name = str(d.get("name", "")).strip()
                    phone = str(d.get("phone", "")).strip()
                    category = str(d.get("category", "")).strip()
                    if (
                        not name
                        or len(name) > 80
                        or len(category) > 80
                        or (phone and not re.fullmatch(r"[6-9][0-9]{9}", phone))
                    ):
                        raise ValueError(
                            "Enter a supplier name and a valid 10-digit Indian mobile number, or leave the number blank."
                        )
                    rows = json.loads(
                        c.execute(
                            "SELECT suppliers FROM records WHERE user_id=?", (u["id"],)
                        ).fetchone()[0]
                    )
                    rows.append(
                        {
                            "id": secrets.token_hex(8),
                            "name": name,
                            "phone": phone,
                            "category": category,
                        }
                    )
                    c.execute(
                        "UPDATE records SET suppliers=? WHERE user_id=?",
                        (json.dumps(rows), u["id"]),
                    )
                elif self.path == "/api/khata":
                    customer = str(d.get("customer", "")).strip()
                    amount = float(d.get("amount", 0))
                    kind = d.get("kind")
                    note = str(d.get("note", "")).strip()
                    due = str(d.get("due", "")).strip()
                    method = d.get("method", "cash")
                    if (
                        not customer
                        or len(customer) > 80
                        or not math.isfinite(amount)
                        or not 0.01 <= amount <= 1e9
                        or kind not in ("credit", "repayment")
                        or not note
                        or len(note) > 200
                        or method not in ("cash", "upi", "card", "bank")
                    ):
                        raise ValueError(
                            "Enter a customer, valid amount, entry type and description."
                        )
                    if due:
                        if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", due):
                            raise ValueError("Enter a valid due date")
                        date.fromisoformat(due)
                    rows = json.loads(
                        c.execute(
                            "SELECT khata FROM records WHERE user_id=?", (u["id"],)
                        ).fetchone()[0]
                    )
                    key = customer.casefold()
                    existing = next(
                        (
                            r["customer"]
                            for r in rows
                            if r["customer"].casefold() == key
                        ),
                        None,
                    )
                    if existing:
                        customer = existing
                    balance = sum(
                        round(r["amount"] * 100) * (1 if r["kind"] == "credit" else -1)
                        for r in rows
                        if r["customer"].casefold() == key
                    )
                    if kind == "repayment" and round(amount * 100) > balance:
                        raise ValueError(
                            "Repayment cannot exceed the outstanding balance."
                        )
                    stamp = datetime.now(ZoneInfo("Asia/Kolkata")).date().isoformat()
                    entry_id = secrets.token_hex(8)
                    rows.append(
                        {
                            "id": entry_id,
                            "customer": customer,
                            "amount": round(amount, 2),
                            "kind": kind,
                            "note": note,
                            "due": due if kind == "credit" else "",
                            "method": method if kind == "repayment" else "",
                            "date": stamp,
                        }
                    )
                    c.execute(
                        "UPDATE records SET khata=? WHERE user_id=?",
                        (json.dumps(rows), u["id"]),
                    )
                    if kind == "repayment":
                        ledger = json.loads(
                            c.execute(
                                "SELECT ledger FROM records WHERE user_id=?", (u["id"],)
                            ).fetchone()[0]
                        )
                        ledger.insert(
                            0,
                            {
                                "id": entry_id,
                                "amount": round(amount, 2),
                                "kind": "payment",
                                "method": method,
                                "note": "Khata repayment: " + customer,
                                "date": stamp,
                            },
                        )
                        c.execute(
                            "UPDATE records SET ledger=? WHERE user_id=?",
                            (json.dumps(ledger), u["id"]),
                        )
                elif self.path == "/api/ledger":
                    amount = float(d.get("amount", 0))
                    kind = d.get("kind")
                    note = str(d.get("note", "")).strip()
                    method = d.get("method", "cash")
                    if method not in ("cash", "upi", "card", "bank"):
                        raise ValueError("Select a valid payment method")
                    if (
                        not math.isfinite(amount)
                        or not 0.01 <= amount <= 1e9
                        or kind not in ("payment", "withdrawal", "expense")
                        or not note
                        or len(note) > 200
                    ):
                        raise ValueError("Enter a valid amount and description.")
                    rows = json.loads(
                        c.execute(
                            "SELECT ledger FROM records WHERE user_id=?", (u["id"],)
                        ).fetchone()[0]
                    )
                    rows.insert(
                        0,
                        {
                            "id": secrets.token_hex(8),
                            "amount": round(amount, 2),
                            "kind": kind,
                            "method": method,
                            "note": note,
                            "date": datetime.now(ZoneInfo("Asia/Kolkata"))
                            .date()
                            .isoformat(),
                        },
                    )
                    c.execute(
                        "UPDATE records SET ledger=? WHERE user_id=?",
                        (json.dumps(rows), u["id"]),
                    )
                else:
                    return self.reply(404, {"error": "Not found"})
                return self.reply(200, {"ok": True})
        except (ValueError, TypeError, KeyError, UnicodeDecodeError) as e:
            return self.reply(400, {"error": str(e)})


if __name__ == "__main__":
    port = int(os.environ.get("PORT", "8081"))
    host = os.environ.get("HOST", "127.0.0.1")
    print(f"ShopSense running at http://{host}:{port}", flush=True)
    ThreadingHTTPServer((host, port), Handler).serve_forever()

import unittest
import tempfile
import subprocess
import os
import sys
import time
import json
import urllib.request
import urllib.error
import http.cookiejar
import socket
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


class API(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temp = tempfile.TemporaryDirectory()
        sock = socket.socket()
        sock.bind(("127.0.0.1", 0))
        cls.port = sock.getsockname()[1]
        sock.close()
        cls.proc = subprocess.Popen(
            [sys.executable, str(ROOT / "server.py")],
            env={
                **os.environ,
                "PORT": str(cls.port),
                "SHOPSENSE_DB": cls.temp.name + "/test.db",
            },
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        for _ in range(100):
            try:
                urllib.request.urlopen(f"http://localhost:{cls.port}")
                break
            except OSError:
                time.sleep(0.05)

    @classmethod
    def tearDownClass(cls):
        cls.proc.terminate()
        cls.proc.wait()
        cls.temp.cleanup()

    def setUp(self):
        self.client = urllib.request.build_opener(
            urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar())
        )

    def call(self, path, data=None, expected=200, client=None):
        req = urllib.request.Request(
            f"http://localhost:{self.port}/api/" + path,
            data=json.dumps(data).encode() if data is not None else None,
            headers={"Content-Type": "application/json"},
        )
        try:
            r = (client or self.client).open(req)
        except urllib.error.HTTPError as e:
            r = e
        try:
            self.assertEqual(r.status, expected)
            return json.load(r)
        finally:
            r.close()

    def signup(self, suffix):
        self.call(
            "signup",
            {
                "email": suffix + "@example.test",
                "password": "Testing-pass-123",
                "shop": "Test shop",
                "area": "Test area",
            },
        )

    def test_health_endpoint(self):
        for path in ("/healthz", "/api/healthz"):
            with urllib.request.urlopen(
                f"http://localhost:{self.port}{path}"
            ) as response:
                self.assertEqual(response.status, 200)
                self.assertEqual(response.read().strip(), b"ok")

    def test_security_headers(self):
        with urllib.request.urlopen(f"http://localhost:{self.port}/") as response:
            self.assertEqual(response.headers["X-Content-Type-Options"], "nosniff")
            self.assertEqual(response.headers["X-Frame-Options"], "DENY")
            self.assertEqual(
                response.headers["Referrer-Policy"], "strict-origin-when-cross-origin"
            )
            self.assertIn(
                "script-src 'self'", response.headers["Content-Security-Policy"]
            )

    def test_auth_onboarding_persistence(self):
        self.call("workspace", expected=401)
        self.signup("auth")
        self.assertFalse(self.call("workspace")["onboarded"])
        self.call("onboarding", {})
        self.call("logout", {})
        self.call("workspace", expected=401)
        self.call(
            "login",
            {"email": "auth@example.test", "password": "Wrong-password-123"},
            401,
        )
        self.call(
            "login", {"email": "auth@example.test", "password": "Testing-pass-123"}
        )
        self.assertTrue(self.call("workspace")["onboarded"])

    def test_login_throttle(self):
        self.signup("throttle")
        for _ in range(8):
            self.call(
                "login",
                {"email": "throttle@example.test", "password": "Wrong-password-123"},
                401,
            )
        self.call(
            "login",
            {"email": "throttle@example.test", "password": "Testing-pass-123"},
            429,
        )

    def test_inventory_validation_and_isolation(self):
        self.signup("inventory")
        item = {
            "id": 1,
            "name": "Bread <test>",
            "qty": 10,
            "price": 10.75,
            "cost": 8,
            "daily": 2,
            "expiry": "2030-01-01",
        }
        self.call("items", {"items": [item]})
        self.assertEqual(self.call("workspace")["items"], [item])
        for field, value in [
            ("qty", -1),
            ("qty", 1.5),
            ("price", 0),
            ("cost", float("nan")),
            ("id", '1" onclick="alert(1)'),
            ("expiry", "invalid"),
            ("name", " "),
        ]:
            self.call("items", {"items": [{**item, field: value}]}, 400)
        self.call("items", {"items": [item, item]}, 400)
        other = urllib.request.build_opener(
            urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar())
        )
        self.call(
            "signup",
            {
                "email": "other@example.test",
                "password": "Testing-pass-123",
                "shop": "Other",
                "area": "Other",
            },
            client=other,
        )
        self.assertEqual(self.call("workspace", client=other)["items"], [])
        self.assertEqual(self.call("workspace")["items"], [item])
        self.call("items", {"items": []})

    def test_ledger_and_invalid_requests(self):
        self.signup("ledger")
        for kind, amount in [
            ("payment", 100.25),
            ("expense", 20.10),
            ("withdrawal", 10),
        ]:
            self.call("ledger", {"kind": kind, "amount": amount, "note": "Entry"})
        rows = self.call("workspace")["ledger"]
        self.assertEqual(len(rows), 3)
        self.assertAlmostEqual(
            sum(r["amount"] * (1 if r["kind"] == "payment" else -1) for r in rows),
            70.15,
        )
        for amount in [0, -1, float("nan"), float("inf"), 0.001]:
            self.call(
                "ledger", {"kind": "payment", "amount": amount, "note": "Entry"}, 400
            )
        self.call("ledger", {"kind": "transfer", "amount": 10, "note": "Entry"}, 400)
        self.call("ledger", [], 400)
        self.call("missing", expected=404)

    def test_khata_repayments_and_suppliers(self):
        self.signup("khata")
        self.call(
            "khata",
            {
                "customer": "Asha",
                "kind": "credit",
                "amount": 150.50,
                "note": "Groceries",
                "due": "2026-11-01",
            },
        )
        self.call(
            "khata",
            {
                "customer": "asha",
                "kind": "repayment",
                "amount": 50.25,
                "note": "Partial payment",
                "method": "upi",
            },
        )
        state = self.call("workspace")
        self.assertEqual(len(state["khata"]), 2)
        self.assertEqual(state["khata"][1]["customer"], "Asha")
        self.assertEqual(len(state["ledger"]), 1)
        self.assertEqual(state["ledger"][0]["amount"], 50.25)
        self.assertEqual(state["ledger"][0]["method"], "upi")
        self.call(
            "khata",
            {
                "customer": "Asha",
                "kind": "repayment",
                "amount": 101,
                "note": "Too much",
                "method": "cash",
            },
            400,
        )
        self.assertEqual(len(self.call("workspace")["ledger"]), 1)
        self.call(
            "khata",
            {
                "customer": "Asha",
                "kind": "repayment",
                "amount": 100.25,
                "note": "Final payment",
                "method": "cash",
            },
        )
        self.call(
            "khata",
            {
                "customer": "Asha",
                "kind": "repayment",
                "amount": 1,
                "note": "Extra",
                "method": "cash",
            },
            400,
        )
        self.call(
            "suppliers",
            {"name": "Test dairy", "phone": "9876543210", "category": "Dairy"},
        )
        self.call("suppliers", {"name": "Bad number", "phone": "123"}, 400)
        self.assertEqual(len(self.call("workspace")["suppliers"]), 1)
        other = urllib.request.build_opener(
            urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar())
        )
        self.call(
            "signup",
            {
                "email": "khata-other@example.test",
                "password": "Testing-pass-123",
                "shop": "Other",
                "area": "Other",
            },
            client=other,
        )
        clean = self.call("workspace", client=other)
        self.assertEqual(clean["khata"], [])
        self.assertEqual(clean["suppliers"], [])

    def test_sales_history_and_campaign_optout(self):
        self.signup("sales")
        self.call(
            "items",
            {
                "items": [
                    {
                        "id": 7,
                        "name": "Tea",
                        "qty": 5,
                        "price": 20.5,
                        "cost": 10,
                        "daily": 1,
                        "expiry": "2030-01-01",
                    }
                ]
            },
        )
        self.call("contacts", {"name": "Asha", "email": "asha@example.test"}, 400)
        self.call(
            "contacts",
            {"name": "Asha", "email": "asha@example.test", "consent": False},
            400,
        )
        self.call(
            "contacts", {"name": "Asha", "email": "asha@example.test", "consent": True}
        )
        state = self.call("workspace")
        cid = state["contacts"][0]["id"]
        self.assertTrue(state["contacts"][0]["opted_in"])
        self.assertIn("consent_at", state["contacts"][0])
        self.call("sale", {"customer": "Asha", "item_id": 7, "qty": 2, "method": "upi"})
        state = self.call("workspace")
        self.assertEqual(state["sales"][0]["total"], 41)
        self.assertEqual(state["sales"][0]["customer"], "Asha")
        self.assertEqual(state["items"][0]["qty"], 3)
        self.assertEqual(state["ledger"][0]["method"], "upi")
        self.call("contact-preference", {"id": cid, "opted_in": False})
        self.assertFalse(self.call("workspace")["contacts"][0]["opted_in"])
        self.call(
            "sale", {"customer": "Asha", "item_id": 7, "qty": 4, "method": "cash"}, 400
        )

    def test_campaign_rejects_invalid_price_or_unavailable_product(self):
        self.signup("campaign-validation")
        product = {
            "id": 13,
            "name": "Fresh Milk",
            "qty": 5,
            "price": 50,
            "cost": 40,
            "daily": 2,
            "expiry": "2030-01-01",
        }
        self.call("items", {"items": [product]})
        self.call(
            "contacts",
            {"name": "Customer", "email": "customer@example.test", "consent": True},
        )
        cid = self.call("workspace")["contacts"][0]["id"]
        base = {
            "item_id": 13,
            "subject": "Local offer",
            "body": "Visit the shop",
            "contact_ids": [cid],
        }
        self.call(
            "campaign",
            {
                **base,
                "subject": "Offer\r\nBcc: attacker@example.test",
                "old_price": 50,
                "new_price": 45,
            },
            400,
        )
        self.call("campaign", {**base, "old_price": 50, "new_price": 50}, 400)
        self.call("campaign", {**base, "old_price": 50, "new_price": 0}, 400)
        self.call("items", {"items": [{**product, "qty": 0}]})
        self.call("campaign", {**base, "old_price": 50, "new_price": 45}, 400)

    def test_profile_edit_logo_and_account_isolation(self):
        self.signup("profile")
        logo = "data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR4nGOQ9rX6DwACywGin9qhYAAAAABJRU5ErkJggg=="
        self.call(
            "profile",
            {
                "email": "owner-new@example.test",
                "owner_name": "Asha",
                "shop": "Asha General Store",
                "area": "Pune Camp",
                "phone": "9876543210",
                "logo_data": logo,
            },
        )
        state = self.call("workspace")
        self.assertEqual(
            (
                state["email"],
                state["owner_name"],
                state["shop"],
                state["area"],
                state["phone"],
                state["logo_data"],
            ),
            (
                "owner-new@example.test",
                "Asha",
                "Asha General Store",
                "Pune Camp",
                "9876543210",
                logo,
            ),
        )
        for bad in [
            {"phone": "123"},
            {"logo_data": "data:image/svg+xml;base64,PHN2Zz4="},
            {"logo_data": "data:image/png;base64,AAAA"},
        ]:
            self.call(
                "profile",
                {
                    "email": "owner-new@example.test",
                    "owner_name": "Asha",
                    "shop": "Asha General Store",
                    "area": "Pune Camp",
                    "phone": "9876543210",
                    "logo_data": logo,
                    **bad,
                },
                400,
            )
        self.assertEqual(self.call("workspace")["logo_data"], logo)
        self.call(
            "profile",
            {
                "email": "owner-new@example.test",
                "owner_name": "",
                "shop": "Asha General Store",
                "area": "Pune Camp",
                "phone": "",
                "logo_data": "",
            },
        )
        state = self.call("workspace")
        self.assertEqual(state["logo_data"], "")
        self.assertEqual(state["phone"], "")
        other = urllib.request.build_opener(
            urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar())
        )
        self.call(
            "signup",
            {
                "email": "profile-other@example.test",
                "password": "Testing-pass-123",
                "shop": "Other",
                "area": "Other",
            },
            client=other,
        )
        clean = self.call("workspace", client=other)
        self.assertEqual(clean["shop"], "Other")
        self.assertEqual(clean["logo_data"], "")
        self.call(
            "login", {"email": "owner-new@example.test", "password": "Testing-pass-123"}
        )
        self.assertEqual(self.call("workspace")["shop"], "Asha General Store")


if __name__ == "__main__":
    unittest.main(verbosity=2)

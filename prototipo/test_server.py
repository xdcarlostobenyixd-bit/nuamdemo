import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

import server as app
from fastapi.testclient import TestClient


def rut_for(body):
    total = 0
    multiplier = 2
    for digit in reversed(str(body)):
        total += int(digit) * multiplier
        multiplier = 2 if multiplier == 7 else multiplier + 1
    remainder = 11 - total % 11
    verifier = "0" if remainder == 11 else "K" if remainder == 10 else str(remainder)
    return f"{body}-{verifier}"


class ApplicationApiTests(unittest.TestCase):
    def setUp(self):
        self.tempdir = tempfile.TemporaryDirectory()
        app.DB_PATH = Path(self.tempdir.name) / "test.sqlite"
        app.seed()
        self.client = TestClient(app.app)
        self.client.__enter__()

    def tearDown(self):
        self.client.__exit__(None, None, None)
        self.tempdir.cleanup()

    def request(self, path, method="GET", payload=None, client=None, headers=None):
        response = (client or self.client).request(
            method,
            path,
            json=payload,
            headers=headers,
        )
        return response.status_code, response.json() if response.content else None

    def login(self, username="analista"):
        status, body = self.request(
            "/api/login",
            "POST",
            {"username": username, "password": "NUAM2026"},
        )
        self.assertEqual(status, 200)
        return body

    def test_vercel_entrypoint_serves_frontend_without_exposing_python_sources(self):
        response = self.client.get("/")
        self.assertEqual(response.status_code, 200)
        self.assertIn("NUAM", response.text)

        response = self.client.get("/app.js")
        self.assertEqual(response.status_code, 200)
        self.assertIn("fetch(", response.text)

        self.assertEqual(self.client.get("/server.py").status_code, 404)

    def test_application_startup_migrates_an_empty_database(self):
        previous_path = app.DB_PATH
        app.DB_PATH = Path(self.tempdir.name) / "startup.sqlite"
        try:
            with TestClient(app.app):
                with app.connect() as db:
                    tables = {
                        row["name"]
                        for row in db.execute(
                            "SELECT name FROM sqlite_master WHERE type='table'"
                        ).fetchall()
                    }
            self.assertTrue({
                "users",
                "sessions",
                "declarations",
                "validation_batches",
                "audit_events",
            }.issubset(tables))
        finally:
            app.DB_PATH = previous_path

    def test_postgres_bulk_insert_converts_parameter_placeholders(self):
        connection = Mock()
        rows = [("one", 1), ("two", 2)]
        with patch.object(app, "DATABASE_URL", "postgresql://example/db"):
            app.executemany(connection, "INSERT INTO items VALUES(?,?)", rows)
        connection.cursor.return_value.executemany.assert_called_once_with(
            "INSERT INTO items VALUES(%s,%s)",
            rows,
        )

    def test_password_reset_updates_only_selected_profile(self):
        new_password = "new-test-password-2026"
        with app.connect() as db:
            app.reset_demo_password(db, "analista", new_password)

        status, _ = self.request(
            "/api/login",
            "POST",
            {"username": "analista", "password": new_password},
        )
        self.assertEqual(status, 200)

        status, _ = self.request(
            "/api/login",
            "POST",
            {"username": "analista", "password": "NUAM2026"},
        )
        self.assertEqual(status, 401)

        for username in ("admin", "auditor"):
            status, _ = self.request(
                "/api/login",
                "POST",
                {"username": username, "password": "NUAM2026"},
            )
            self.assertEqual(status, 200)

    def test_requires_authentication_and_rejects_bad_credentials(self):
        status, _ = self.request("/api/dashboard")
        self.assertEqual(status, 401)

        status, body = self.request(
            "/api/login",
            "POST",
            {"username": "analista", "password": "incorrecta"},
        )
        self.assertEqual(status, 401)
        self.assertIn("error", body)

    def test_validated_batch_persists_records_and_detects_existing_duplicates(self):
        self.login()
        first_rut = rut_for(12345670)
        warning_rut = rut_for(12345671)
        invalid_rut = rut_for(12345672)[:-1] + ("0" if rut_for(12345672)[-1] != "0" else "1")
        amount_rut = rut_for(12345673)
        period_rut = rut_for(12345674)
        rows = [
            ["rut", "periodo", "monto"],
            [first_rut, "2028", "12500000"],
            [first_rut, "2028", "13000000"],
            [invalid_rut, "2028", "1000"],
            [warning_rut, "2027", "120.000.001"],
            [amount_rut, "2026", "no-es-monto"],
            [period_rut, "20XX", "1000"],
        ]

        status, result = self.request(
            "/api/validate",
            "POST",
            {"filename": "carga.csv", "rows": rows},
        )
        self.assertEqual(status, 200)
        self.assertEqual(result["validRows"], 1)
        self.assertEqual(result["warnedRows"], 1)
        self.assertEqual(result["rejectedRows"], 4)
        self.assertEqual(len(result["details"]), 6)

        status, listing = self.request("/api/declarations")
        self.assertEqual(status, 200)
        batch_records = [
            item for item in listing["items"]
            if f"-{result['batchId']:06d}-" in item["id"]
        ]
        self.assertEqual(len(batch_records), 6)
        self.assertEqual(
            {item["estado"] for item in batch_records},
            {"Valido", "Rechazado", "Advertencia"},
        )

        status, repeated = self.request(
            "/api/validate",
            "POST",
            {
                "filename": "repetido.csv",
                "rows": [["rut", "periodo", "monto"], [first_rut, "2028", "12500000"]],
            },
        )
        self.assertEqual(status, 200)
        self.assertEqual(repeated["rejectedRows"], 1)
        self.assertEqual(repeated["details"][0]["codigo"], "DUP")

    def test_role_permissions_and_expired_sessions(self):
        self.assertEqual(self.login("auditor")["profile"], "Auditor")
        self.assertEqual(self.request("/api/dashboard")[0], 200)
        self.assertEqual(self.request("/api/declarations")[0], 200)
        self.assertEqual(self.request("/api/audit")[0], 200)
        self.assertEqual(self.request("/api/users")[0], 403)
        self.assertEqual(
            self.request(
                "/api/validate",
                "POST",
                {"filename": "no.csv", "rows": [["rut", "periodo", "monto"]]},
            )[0],
            403,
        )

        self.login("analista")
        self.assertEqual(self.request("/api/audit")[0], 403)
        self.assertEqual(self.request("/api/users")[0], 403)

        token = "expired-test-session"
        with app.connect() as db:
            user_id = db.execute("SELECT id FROM users WHERE username='analista'").fetchone()[0]
            db.execute(
                "INSERT INTO sessions(token,user_id,expires_at) VALUES(?,?,datetime('now','-1 hour'))",
                (token, user_id),
            )
        status, body = self.request(
            "/api/session",
            headers={"Cookie": f"nuam_session={token}"},
            client=TestClient(app.app),
        )
        self.assertEqual(status, 200)
        self.assertFalse(body["authenticated"])

    def test_admin_can_manage_users_without_losing_admin_access(self):
        self.login("admin")
        status, users = self.request("/api/users")
        self.assertEqual(status, 200)
        self.assertTrue(all("password_hash" not in item for item in users["items"]))

        status, created = self.request(
            "/api/users",
            "POST",
            {
                "username": "nuevo.analista",
                "profile": "Analista tributario",
                "password": "initial-user-password",
            },
        )
        self.assertEqual(status, 201)
        self.assertEqual(created["profile"], "Analista tributario")
        user_client = TestClient(app.app)
        status, user_session = self.request(
            "/api/login",
            "POST",
            {"username": "nuevo.analista", "password": "initial-user-password"},
            client=user_client,
        )
        self.assertEqual(status, 200)
        self.assertEqual(user_session["profile"], "Analista tributario")

        self.assertEqual(
            self.request(
                "/api/users",
                "POST",
                {
                    "username": "nuevo.analista",
                    "profile": "Analista tributario",
                    "password": "initial-user-password",
                },
            )[0],
            409,
        )

        status, _ = self.request(
            "/api/users/nuevo.analista",
            "PATCH",
            {"profile": "Auditor"},
        )
        self.assertEqual(status, 200)
        status, user_session = self.request("/api/session", client=user_client)
        self.assertEqual(status, 200)
        self.assertFalse(user_session["authenticated"])
        status, user_session = self.request(
            "/api/login",
            "POST",
            {"username": "nuevo.analista", "password": "initial-user-password"},
            client=user_client,
        )
        self.assertEqual(status, 200)
        self.assertEqual(user_session["profile"], "Auditor")

        status, _ = self.request(
            "/api/users/nuevo.analista",
            "PATCH",
            {"active": False},
        )
        self.assertEqual(status, 200)
        self.assertEqual(
            self.request(
                "/api/login",
                "POST",
                {"username": "nuevo.analista", "password": "initial-user-password"},
                client=user_client,
            )[0],
            401,
        )

        status, _ = self.request(
            "/api/users/nuevo.analista",
            "PATCH",
            {"active": True, "password": "replacement-user-password"},
        )
        self.assertEqual(status, 200)
        status, session = self.request(
            "/api/login",
            "POST",
            {"username": "nuevo.analista", "password": "replacement-user-password"},
            client=user_client,
        )
        self.assertEqual(status, 200)
        self.assertEqual(session["profile"], "Auditor")

        self.assertEqual(
            self.request(
                "/api/users/admin",
                "PATCH",
                {"profile": "Auditor"},
            )[0],
            409,
        )
        status, events = self.request("/api/audit")
        self.assertEqual(status, 200)
        self.assertIn("Usuario creado", {item["action"] for item in events["items"]})
        self.assertIn("Usuario actualizado", {item["action"] for item in events["items"]})

    def test_invalid_headers_are_rejected_without_writing_a_batch(self):
        self.login()
        status, body = self.request(
            "/api/validate",
            "POST",
            {"filename": "mal.csv", "rows": [["rut", "periodo"], ["12.345.678-5", "2026"]]},
        )
        self.assertEqual(status, 422)
        self.assertIn("monto", body["errors"][0])
        with app.connect() as db:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM validation_batches").fetchone()[0], 0)

    def test_bom_headers_and_empty_data_are_handled(self):
        self.login()
        status, result = self.request(
            "/api/validate",
            "POST",
            {"filename": "bom.csv", "rows": [["\ufeffrut", "periodo", "monto"], [rut_for(12345675), "2028", "100"]]},
        )
        self.assertEqual(status, 200)
        self.assertEqual(result["validRows"], 1)

        status, result = self.request(
            "/api/validate",
            "POST",
            {"filename": "empty.csv", "rows": [["rut", "periodo", "monto"]]},
        )
        self.assertEqual(status, 422)
        self.assertIn("no contiene registros", result["errors"][0])

    def test_logout_invalidates_session_and_records_the_event(self):
        self.login()
        status, body = self.request("/api/logout", "POST", {})
        self.assertEqual(status, 200)
        self.assertTrue(body["loggedOut"])
        status, session = self.request("/api/session")
        self.assertEqual(status, 200)
        self.assertFalse(session["authenticated"])
        with app.connect() as db:
            event = db.execute(
                "SELECT action FROM audit_events WHERE action='Cierre de sesión'"
            ).fetchone()
        self.assertIsNotNone(event)


if __name__ == "__main__":
    unittest.main()

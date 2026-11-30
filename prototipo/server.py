import hashlib
import hmac
import json
import re
import secrets
import sqlite3
import sys
from contextlib import contextmanager
from datetime import datetime, timezone
import urllib.parse
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parent
DB_PATH = ROOT / "nuam.db"
STATIC_TYPES = {
    ".html": "text/html; charset=utf-8",
    ".css": "text/css; charset=utf-8",
    ".js": "text/javascript; charset=utf-8",
    ".json": "application/json; charset=utf-8",
    ".svg": "image/svg+xml",
    ".png": "image/png",
}


@contextmanager
def connect():
    connection = sqlite3.connect(DB_PATH)
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA foreign_keys = ON")
    try:
        yield connection
        connection.commit()
    except Exception:
        connection.rollback()
        raise
    finally:
        connection.close()


def password_hash(password, salt=None):
    salt = salt or secrets.token_hex(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode(), salt.encode(), 120000).hex()
    return salt, digest


def migrate():
    with connect() as db:
        db.executescript("""
            CREATE TABLE IF NOT EXISTS users (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                username TEXT UNIQUE NOT NULL,
                password_salt TEXT NOT NULL,
                password_hash TEXT NOT NULL,
                profile TEXT NOT NULL,
                active INTEGER NOT NULL DEFAULT 1
            );
            CREATE TABLE IF NOT EXISTS sessions (
                token TEXT PRIMARY KEY,
                user_id INTEGER NOT NULL,
                expires_at TEXT NOT NULL,
                FOREIGN KEY(user_id) REFERENCES users(id) ON DELETE CASCADE
            );
            CREATE TABLE IF NOT EXISTS declarations (
                id TEXT PRIMARY KEY,
                rut TEXT NOT NULL,
                periodo TEXT NOT NULL,
                monto TEXT NOT NULL,
                monto_numero REAL NOT NULL,
                estado TEXT NOT NULL,
                codigo TEXT NOT NULL,
                lote TEXT NOT NULL,
                fecha TEXT NOT NULL,
                observacion TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS validation_batches (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                filename TEXT NOT NULL,
                valid_rows INTEGER NOT NULL,
                warned_rows INTEGER NOT NULL,
                rejected_rows INTEGER NOT NULL,
                user_id INTEGER NOT NULL,
                created_at TEXT NOT NULL,
                FOREIGN KEY(user_id) REFERENCES users(id)
            );
            CREATE TABLE IF NOT EXISTS audit_events (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                action TEXT NOT NULL,
                detail TEXT NOT NULL,
                user_id INTEGER,
                created_at TEXT NOT NULL,
                FOREIGN KEY(user_id) REFERENCES users(id)
            );
        """)


def seed():
    migrate()
    with connect() as db:
        users = [
            ("admin", "Administrador"),
            ("analista", "Analista tributario"),
            ("auditor", "Auditor"),
        ]
        for username, profile in users:
            if db.execute("SELECT id FROM users WHERE username=?", (username,)).fetchone():
                continue
            salt, digest = password_hash("NUAM2026")
            db.execute(
                "INSERT INTO users(username,password_salt,password_hash,profile) VALUES(?,?,?,?)",
                (username, salt, digest, profile),
            )

        if db.execute("SELECT COUNT(*) FROM declarations").fetchone()[0] == 0:
            rows = [
                ("DJ-2026-001504", "12.345.678-5", "2026", "$ 12.450.000", 12450000,
                 "Valido", "A1", "declaracion_2026_v2.csv",
                 "22 oct 2026 · 15:42", "Sin observaciones"),
                ("DJ-2026-001503", "98.765.432-5", "2026", "$ 4.850.000", 4850000,
                 "Advertencia", "B2", "declaracion_2026_v2.csv",
                 "22 oct 2026 · 15:42", "Credito de impuesto requiere revision"),
                ("DJ-2026-001502", "11.111.111-1", "2025", "$ 7.120.000", 7120000,
                 "Rechazado", "DUP", "cierre_2025.xlsx",
                 "21 oct 2026 · 11:18", "Registro duplicado en el periodo tributario"),
                ("DJ-2025-000983", "17.999.111-K", "2025", "$ 3.900.000", 3900000,
                 "Valido", "A1", "cierre_2025.xlsx",
                 "21 oct 2026 · 11:18", "Sin observaciones"),
                ("DJ-2025-000981", "11.111.111-1", "2025", "$ 7.120.000", 7120000,
                 "Valido", "A1", "cierre_2025.xlsx",
                 "21 oct 2026 · 11:17", "Registro original del período"),
            ]
            db.executemany(
                "INSERT INTO declarations VALUES(?,?,?,?,?,?,?,?,?,?)", rows
            )
        else:
            db.execute(
                "UPDATE declarations SET rut='98.765.432-5' WHERE id='DJ-2026-001503'"
            )
            db.execute(
                "UPDATE declarations SET rut='17.999.111-K' WHERE id='DJ-2025-000983'"
            )
            db.execute(
                "UPDATE declarations SET rut='11.111.111-1' WHERE id='DJ-2026-001502'"
            )
            db.execute("""
                INSERT OR IGNORE INTO declarations
                VALUES(?,?,?,?,?,?,?,?,?,?)
            """, (
                "DJ-2025-000981", "11.111.111-1", "2025", "$ 7.120.000", 7120000,
                "Valido", "A1", "cierre_2025.xlsx", "21 oct 2026 · 11:17",
                "Registro original del período",
            ))


def normalize_rut(rut):
    return "".join(ch for ch in str(rut).upper() if ch not in ". -")


def valid_rut(rut):
    normalized = normalize_rut(rut)
    if not re.fullmatch(r"[0-9]{7,8}[0-9K]", normalized):
        return False
    body = normalized[:-1]
    verifier = normalized[-1]
    total = 0
    multiplier = 2
    for char in reversed(body):
        total += int(char) * multiplier
        multiplier = 2 if multiplier == 7 else multiplier + 1
    remainder = 11 - (total % 11)
    calculated = "0" if remainder == 11 else "K" if remainder == 10 else str(remainder)
    return verifier == calculated


def normalize_money(value):
    raw = str(value).strip().replace("$", "").replace(" ", "")
    if not re.fullmatch(r"\d[\d.,]*", raw):
        return None

    last_dot = raw.rfind(".")
    last_comma = raw.rfind(",")
    if last_comma >= 0 and last_dot < 0:
        normalized = raw.replace(",", ".")
    elif last_dot >= 0 and last_comma < 0:
        dot_count = raw.count(".")
        decimals = len(raw) - last_dot - 1
        normalized = raw if dot_count == 1 and decimals <= 2 else raw.replace(".", "")
    elif last_comma > last_dot:
        normalized = raw.replace(".", "").replace(",", ".")
    else:
        normalized = raw.replace(",", "").replace(".", "")

    try:
        amount = float(normalized)
    except ValueError:
        return None
    return amount if amount >= 0 else None


def validate_rows(rows, existing_keys=None):
    if not isinstance(rows, list) or not rows:
        return None, {"valid": False, "errors": ["El archivo está vacío"]}

    if not isinstance(rows[0], list):
        return None, {"valid": False, "errors": ["La fila de encabezados no tiene un formato válido"]}

    headers = [str(value).strip().lower() for value in rows[0]]
    headers[0] = headers[0].lstrip("\ufeff")
    if len(set(headers)) != len(headers):
        return None, {"valid": False, "errors": ["El archivo contiene encabezados duplicados"]}
    required = ("rut", "periodo", "monto")
    missing = [name for name in required if name not in headers]
    if missing:
        return None, {"valid": False, "errors": [f"Faltan columnas obligatorias: {', '.join(missing)}"]}

    if len(rows) > 100001:
        return None, {"valid": False, "errors": ["El archivo supera el máximo de 100000 registros"]}

    indexes = {name: headers.index(name) for name in required}
    seen = set(existing_keys or ())
    results = []
    counts = {"validRows": 0, "warnedRows": 0, "rejectedRows": 0}
    for row_number, values in enumerate(rows[1:], start=2):
        if not isinstance(values, list):
            return None, {"valid": False, "errors": [f"La fila {row_number} no tiene un formato válido"]}
        if not any(str(value).strip() for value in values):
            continue

        def cell(name):
            index = indexes[name]
            return str(values[index]).strip() if index < len(values) else ""

        rut = cell("rut")
        period = cell("periodo")
        amount_text = cell("monto")
        amount = normalize_money(amount_text)
        key = (normalize_rut(rut), period)
        status = "Valido"
        code = "A1"
        observation = "Sin observaciones"

        if not valid_rut(rut):
            status, code, observation = "Rechazado", "RUT", "RUT o dígito verificador inválido"
        elif not re.fullmatch(r"\d{4}", period):
            status, code, observation = "Rechazado", "PER", "Período debe tener cuatro dígitos"
        elif amount is None:
            status, code, observation = "Rechazado", "MON", "Monto inválido"
        elif key in seen:
            status, code, observation = "Rechazado", "DUP", "Registro duplicado para RUT y período"
        elif amount > 100000000:
            status, code, observation = "Advertencia", "B2", "Monto supera el umbral de revisión"

        if status == "Valido":
            counts["validRows"] += 1
        elif status == "Advertencia":
            counts["warnedRows"] += 1
        else:
            counts["rejectedRows"] += 1

        if status in ("Valido", "Advertencia"):
            seen.add(key)
        results.append({
            "rowNumber": row_number,
            "rut": rut,
            "periodo": period,
            "monto": amount_text,
            "montoNumero": amount if amount is not None else 0,
            "estado": status,
            "codigo": code,
            "observacion": observation,
        })

    if not results:
        return None, {"valid": False, "errors": ["El archivo no contiene registros"]}

    return results, {"valid": True, **counts}


PROFILE_ACCESS = {
    "Administrador": {"dashboard", "carga", "mantenedor", "auditoria"},
    "Analista tributario": {"dashboard", "carga", "mantenedor"},
    "Auditor": {"dashboard", "mantenedor", "auditoria"},
}


class NuamHandler(BaseHTTPRequestHandler):
    server_version = "NUAM/1.0"

    def log_message(self, format_string, *args):
        print("%s - %s" % (self.address_string(), format_string % args))

    def send_json(self, status, payload):
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def read_json(self):
        length = int(self.headers.get("Content-Length", "0"))
        if not length:
            return {}
        if length > 60 * 1024 * 1024:
            return None
        try:
            body = json.loads(self.rfile.read(length).decode("utf-8"))
        except (json.JSONDecodeError, UnicodeDecodeError):
            return None
        return body if isinstance(body, dict) else None

    def session(self):
        cookie = self.headers.get("Cookie", "")
        token = None
        for item in cookie.split(";"):
            name, _, value = item.strip().partition("=")
            if name == "nuam_session":
                token = value
        if not token:
            return None
        with connect() as db:
            row = db.execute("""
                SELECT u.id,u.username,u.profile,s.expires_at
                FROM sessions s JOIN users u ON u.id=s.user_id
                WHERE s.token=? AND u.active=1 AND s.expires_at > datetime('now')
            """, (token,)).fetchone()
        return dict(row) if row else None

    def require_login(self):
        user = self.session()
        if not user:
            self.send_json(HTTPStatus.UNAUTHORIZED, {"error": "Autenticacion requerida"})
            return None
        return user

    def audit(self, user, action, detail):
        with connect() as db:
            db.execute(
                "INSERT INTO audit_events(action,detail,user_id,created_at) VALUES(?,?,?,datetime('now'))",
                (action, detail, user["id"] if user else None),
            )

    def do_GET(self):
        parsed = urllib.parse.urlparse(self.path)
        path = parsed.path
        if path.startswith("/api/"):
            self.handle_api_get(path, parsed)
            return

        relative = "index.html" if path == "/" else path.lstrip("/")
        file_path = (ROOT / relative).resolve()
        if ROOT not in file_path.parents and file_path != ROOT:
            self.send_error(HTTPStatus.FORBIDDEN)
            return
        if not file_path.is_file():
            self.send_error(HTTPStatus.NOT_FOUND)
            return
        content = file_path.read_bytes()
        self.send_response(HTTPStatus.OK)
        self.send_header("Content-Type", STATIC_TYPES.get(file_path.suffix, "application/octet-stream"))
        self.send_header("Content-Length", str(len(content)))
        self.end_headers()
        self.wfile.write(content)

    def handle_api_get(self, path, parsed):
        if path == "/api/health":
            self.send_json(200, {"status": "ok", "database": "connected"})
            return

        if path == "/api/session":
            user = self.session()
            self.send_json(200, {"authenticated": bool(user), "user": user})
            return

        user = self.require_login()
        if not user:
            return

        if path == "/api/dashboard":
            if "dashboard" not in PROFILE_ACCESS[user["profile"]]:
                self.send_json(403, {"error": "Permiso insuficiente"})
                return
            with connect() as db:
                declarations = db.execute("SELECT COUNT(*) AS total FROM declarations").fetchone()[0]
                rejected = db.execute("SELECT COUNT(*) FROM declarations WHERE estado='Rechazado'").fetchone()[0]
                warned = db.execute("SELECT COUNT(*) FROM declarations WHERE estado='Advertencia'").fetchone()[0]
                batches = db.execute("SELECT COUNT(*) FROM validation_batches").fetchone()[0]
            self.send_json(200, {
                "declarations": declarations,
                "batches": batches,
                "rejected": rejected,
                "warnings": warned,
            })
            return

        if path == "/api/declarations":
            if "mantenedor" not in PROFILE_ACCESS[user["profile"]]:
                self.send_json(403, {"error": "Permiso insuficiente"})
                return
            query = urllib.parse.parse_qs(parsed.query)
            search = query.get("search", [""])[0].lower()
            periodo = query.get("periodo", [""])[0]
            estado = query.get("estado", [""])[0]
            sql = "SELECT * FROM declarations WHERE 1=1"
            params = []
            if search:
                sql += " AND (lower(id) LIKE ? OR lower(rut) LIKE ?)"
                params += [f"%{search}%", f"%{search}%"]
            if periodo:
                sql += " AND periodo=?"
                params.append(periodo)
            if estado:
                sql += " AND estado=?"
                params.append(estado)
            sql += " ORDER BY rowid DESC"
            with connect() as db:
                rows = [dict(row) for row in db.execute(sql, params).fetchall()]
            self.send_json(200, {"items": rows})
            return

        if path.startswith("/api/declarations/"):
            if "mantenedor" not in PROFILE_ACCESS[user["profile"]]:
                self.send_json(403, {"error": "Permiso insuficiente"})
                return
            declaration_id = path.split("/")[-1]
            with connect() as db:
                row = db.execute("SELECT * FROM declarations WHERE id=?", (declaration_id,)).fetchone()
            if not row:
                self.send_json(404, {"error": "Declaracion no encontrada"})
                return
            self.audit(user, "Detalle consultado", f"Declaracion {declaration_id}")
            self.send_json(200, dict(row))
            return

        if path == "/api/audit":
            if "auditoria" not in PROFILE_ACCESS[user["profile"]]:
                self.send_json(403, {"error": "Permiso insuficiente"})
                return
            with connect() as db:
                rows = [dict(row) for row in db.execute("""
                    SELECT e.*, u.username, u.profile
                    FROM audit_events e LEFT JOIN users u ON u.id=e.user_id
                    ORDER BY e.id DESC LIMIT 200
                """).fetchall()]
            self.send_json(200, {"items": rows})
            return

        self.send_json(404, {"error": "Recurso no encontrado"})

    def do_POST(self):
        parsed = urllib.parse.urlparse(self.path)
        path = parsed.path

        if path == "/api/login":
            body = self.read_json()
            if body is None:
                self.send_json(400, {"error": "JSON invalido"})
                return
            username = str(body.get("username", "")).strip().lower()
            password = str(body.get("password", ""))
            with connect() as db:
                user = db.execute(
                    "SELECT * FROM users WHERE username=? AND active=1", (username,)
                ).fetchone()
            if not user:
                self.send_json(401, {"error": "Credenciales invalidas"})
                return
            calculated = hashlib.pbkdf2_hmac(
                "sha256", password.encode(), user["password_salt"].encode(), 120000
            ).hex()
            if not hmac.compare_digest(calculated, user["password_hash"]):
                self.send_json(401, {"error": "Credenciales invalidas"})
                return

            token = secrets.token_urlsafe(32)
            with connect() as db:
                db.execute(
                    "INSERT INTO sessions(token,user_id,expires_at) VALUES(?,?,datetime('now','+8 hours'))",
                    (token, user["id"]),
                )
            self.audit(dict(user), "Inicio de sesion", f"Perfil {user['profile']}")
            self.send_response(200)
            body = json.dumps({"profile": user["profile"], "username": user["username"]}).encode()
            self.send_header("Set-Cookie", f"nuam_session={token}; HttpOnly; SameSite=Strict; Path=/")
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
            return

        if path == "/api/logout":
            user = self.session()
            cookie = self.headers.get("Cookie", "")
            token = next((
                item.strip().partition("=")[2]
                for item in cookie.split(";")
                if item.strip().partition("=")[0] == "nuam_session"
            ), "")
            if user:
                self.audit(user, "Cierre de sesión", "Sesión finalizada")
            with connect() as db:
                db.execute("DELETE FROM sessions WHERE token=?", (token,))
            self.send_response(200)
            self.send_header("Set-Cookie", "nuam_session=; HttpOnly; SameSite=Strict; Max-Age=0; Path=/")
            body = json.dumps({"loggedOut": True}).encode("utf-8")
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
            return

        user = self.require_login()
        if not user:
            return

        if path == "/api/validate":
            if "carga" not in PROFILE_ACCESS[user["profile"]]:
                self.send_json(403, {"error": "Permiso insuficiente"})
                return
            body = self.read_json()
            if body is None:
                self.send_json(400, {"error": "JSON invalido"})
                return
            filename = str(body.get("filename", "archivo.csv"))[:200]
            rows = body.get("rows", [])
            filename = Path(filename).name
            with connect() as db:
                existing = {
                    (normalize_rut(row["rut"]), row["periodo"])
                    for row in db.execute(
                        "SELECT rut,periodo FROM declarations WHERE estado IN ('Valido','Advertencia')"
                    ).fetchall()
                }
                details, result = validate_rows(rows, existing)
                if details is None:
                    self.send_json(422, result)
                    return
                batch = db.execute(
                    "INSERT INTO validation_batches(filename,valid_rows,warned_rows,rejected_rows,user_id,created_at) VALUES(?,?,?,?,?,datetime('now'))",
                    (filename, result["validRows"], result["warnedRows"], result["rejectedRows"], user["id"]),
                )
                batch_id = batch.lastrowid
                timestamp = datetime.now(timezone.utc).isoformat(timespec="seconds")
                for item in details:
                    year = item["periodo"] if re.fullmatch(r"\d{4}", item["periodo"]) else "0000"
                    declaration_id = f"DJ-{year}-{batch_id:06d}-{item['rowNumber']:04d}"
                    item["id"] = declaration_id
                    item["lote"] = filename
                    item["fecha"] = timestamp
                    db.execute("""
                        INSERT INTO declarations
                        (id,rut,periodo,monto,monto_numero,estado,codigo,lote,fecha,observacion)
                        VALUES(?,?,?,?,?,?,?,?,?,?)
                    """, (
                        declaration_id, item["rut"], item["periodo"], item["monto"],
                        item["montoNumero"], item["estado"], item["codigo"], filename,
                        timestamp, item["observacion"],
                    ))
            self.audit(
                user,
                "Validación ejecutada",
                f"{filename}: {result['validRows']} válidos, {result['warnedRows']} advertencias, {result['rejectedRows']} rechazados",
            )
            self.send_json(200, {
                "valid": True,
                "batchId": batch_id,
                **result,
                "details": details,
            })
            return

        if path == "/api/audit":
            allowed_actions = {
                "Plantilla descargada",
                "Archivo seleccionado",
                "Exportación CSV",
                "Reporte impreso",
                "Bitácora exportada",
            }
            body = self.read_json()
            if body is None:
                self.send_json(400, {"error": "JSON inválido"})
                return
            action = str(body.get("action", ""))
            detail = str(body.get("detail", ""))[:500]
            if action not in allowed_actions:
                self.send_json(422, {"error": "Acción de auditoría no permitida"})
                return
            self.audit(user, action, detail)
            self.send_json(201, {"recorded": True})
            return

        self.send_json(404, {"error": "Recurso no encontrado"})


def main():
    migrate()
    if "--seed" in sys.argv:
        seed()
        print(f"Base de datos inicializada: {DB_PATH}")
        return
    if "--migrate" in sys.argv:
        migrate()
        print(f"Migracion completada: {DB_PATH}")
        return
    seed()
    server = ThreadingHTTPServer(("127.0.0.1", 3000), NuamHandler)
    print("NUAM disponible en http://127.0.0.1:3000")
    print("Usuarios iniciales: admin, analista, auditor / contraseña: NUAM2026")
    server.serve_forever()


if __name__ == "__main__":
    main()

from dotenv import load_dotenv
load_dotenv()  # Load environment variables from .env file if present
import ipaddress, json, os, socket, sqlite3
from urllib.parse import urlsplit
from pathlib import Path
from flask import Flask, request, jsonify, render_template, send_file, session, redirect, url_for, render_template_string
import openai
from flask_talisman import Talisman
from flask_limiter import Limiter
from flask_limiter.util import get_remote_address
from excel_db_manager import (
    auto_seed_from_excel,
    ensure_excel_synced,
    sync_taxonomy_from_kurikulum,
    get_excel_status,
    import_excel_file,
    add_kurikulum_row,
    update_kurikulum_row,
    delete_kurikulum_row,
    sync_excel_sheets,
)

ROOT = Path(__file__).resolve().parent
DB_PATH = ROOT / "soal_ai.db"
EXCEL_WORKBOOK_PATH = ROOT / "final kurikulum merdeka.xlsx"
app = Flask(__name__)
app.config["TEMPLATES_AUTO_RELOAD"] = True
app.secret_key = os.environ.get("SECRET_KEY") or os.urandom(24)

# ===== SECURITY: Talisman (CSP, HSTS, security headers) =====
csp = {
    "default-src": "'self'",
    "script-src": "'self' 'unsafe-inline' https://cdn.jsdelivr.net",
    "style-src": "'self' 'unsafe-inline' https://cdn.jsdelivr.net",
    "font-src": "'self'",
    "img-src": "'self' data:",
    "connect-src": "'self'",
}
Talisman(
    app,
    content_security_policy=csp,
    force_https=False,  # Set True in production behind TLS proxy
    session_cookie_secure=False,  # Set True in production
    strict_transport_security=False,  # Set True in production
    referrer_policy="strict-origin-when-cross-origin",
    feature_policy={
        "geolocation": "'none'",
        "camera": "'none'",
        "microphone": "'none'",
    },
)

# ===== SECURITY: Rate Limiter =====
limiter = Limiter(
    get_remote_address,
    app=app,
    default_limits=["5000 per day", "500 per hour"],
    storage_uri="memory://",
)

LOGIN_HTML = """<!doctype html>
<html lang="id"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>Masuk | PENGEN</title>
<style>body{font-family:"Segoe UI",Inter,Arial,sans-serif;background:#f8fafc;display:flex;align-items:center;justify-content:center;height:100vh;margin:0}.card{background:#fff;padding:28px;border-radius:12px;box-shadow:0 10px 25px rgba(15,23,42,0.1);width:100%;max-width:400px;box-sizing:border-box}.card h2{margin:0 0 16px;font-size:1.25rem}.input{width:100%;padding:10px 12px;margin:8px 0;border:1.5px solid #cbd5e1;border-radius:8px;background:#fff;box-sizing:border-box;font-size:0.9rem}.input:focus{border-color:#2563eb;outline:none}.btn{width:100%;padding:10px;background:#1e3a8a;color:#fff;border:none;border-radius:8px;cursor:pointer;font-weight:700;font-size:0.95rem}.btn:hover{background:#1d4ed8}.err{color:#b91c1c;font-size:0.85rem;margin-top:10px;min-height:20px}.hint{margin-top:14px;font-size:0.82rem;color:#64748b}.hint code{background:#f1f5f9;padding:1px 6px;border-radius:4px}</style></head>
<body><div class="card"><h2>Masuk ke PENGEN</h2><form id="loginForm"><input type="text" id="username" class="input" placeholder="Username" autocomplete="username" required /><input type="password" id="password" class="input" placeholder="Password" autocomplete="current-password" required /><div id="loginErr" class="err"></div><button type="submit" class="btn">Masuk</button></form><p class="hint">Admin default: <code>admin</code> / password: <code>admin</code></p></div>
<script>document.getElementById("loginForm").onsubmit=async(e)=>{e.preventDefault();const u=document.getElementById("username").value;const p=document.getElementById("password").value;const r=await fetch("/api/login",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({username:u,password:p})});const d=await r.json();if(r.ok){window.location.href="/";}else{document.getElementById("loginErr").textContent=d.error||"Gagal masuk";}};</script></body></html>"""

@app.before_request
def require_auth_and_log():
    public_paths = {"/login"}
    api_public = {"/api/login", "/api/logout"}
    if request.path in public_paths or request.path.startswith("/static") or request.path in api_public:
        pass
    elif request.path == "/":
        if not session.get("user_id"):
            return redirect(url_for("login_page"))
    elif request.path in ("/pengaturan", "/database"):
        if not session.get("user_id"):
            return redirect(url_for("login_page"))
        if session.get("role") != "admin":
            return redirect(url_for("home"))
    if not request.path.startswith("/static") and not request.path.startswith("/api/"):
        try:
            ip = request.remote_addr or "-"
            uid = session.get("user_id")
            with connect() as db:
                db.execute(
                    "INSERT INTO access_logs(user_id, ip_address, path) VALUES(?, ?, ?)",
                    (uid, ip, request.path),
                )
        except Exception:
            pass

@app.get("/login")
def login_page():
    return render_template_string(LOGIN_HTML)

@app.post("/api/login")
def login():
    p = request.get_json(force=True) or {}
    username = str(p.get("username", "")).strip()
    password = str(p.get("password", "")).strip()
    with connect() as db:
        user = db.execute("SELECT id, username, role FROM users WHERE username=? AND password=?", (username, password)).fetchone()
    if not user:
        return jsonify(error="Username atau password salah."), 401
    session.clear()
    session["user_id"] = user["id"]
    session["username"] = user["username"]
    session["role"] = user["role"]
    return jsonify(ok=True, username=user["username"], role=user["role"])

@app.get("/logout")
def logout_page():
    session.clear()
    return redirect(url_for("login_page"))


@app.get("/api/me")
def api_me():
    if not session.get("user_id"):
        return jsonify(authenticated=False), 401
    return jsonify(
        authenticated=True,
        user_id=session["user_id"],
        username=session["username"],
        role=session["role"],
    )

SEED = {
    "materi": ["Matematika", "Bahasa Indonesia", "IPA", "IPS", "Informatika"],
    "submateri": ["Bilangan", "Aljabar", "Geometri", "Statistika"],
    "kompetensi": ["Pengetahuan konseptual", "Pemecahan masalah", "Penalaran", "Komunikasi"],
    "subkompetensi": ["Mengidentifikasi", "Menjelaskan", "Menerapkan", "Menganalisis", "Mengevaluasi", "Mencipta"],
    "level_kognitif": ["C1 - Mengingat", "C2 - Memahami", "C3 - Menerapkan", "C4 - Menganalisis", "C5 - Mengevaluasi", "C6 - Mencipta"],
    "konteks": ["Kehidupan sehari-hari", "Sekolah", "Lingkungan", "Sains dan teknologi"],
    "jenis_soal": ["Pilihan ganda", "Benar/Salah", "Isian singkat", "Uraian"],
    "tipe_soal": ["Konseptual", "Prosedural", "Kontekstual", "HOTS"]
}

FORM_DROPDOWN_DEFAULTS = {
    "answer": ["A", "B", "C", "D"],
    "distractors": ["1", "2", "3", "4"],
}

def connect():
    db = sqlite3.connect(DB_PATH)
    db.row_factory = sqlite3.Row
    return db

def init_db():
    with connect() as db:
        db.execute("""CREATE TABLE IF NOT EXISTS taxonomy (
            id INTEGER PRIMARY KEY AUTOINCREMENT, category TEXT NOT NULL,
            name TEXT NOT NULL, parent_id INTEGER, created_at TEXT DEFAULT CURRENT_TIMESTAMP,
            UNIQUE(category, name, parent_id))""")
        db.execute("""CREATE TABLE IF NOT EXISTS questions (
            id INTEGER PRIMARY KEY AUTOINCREMENT, created_at TEXT DEFAULT CURRENT_TIMESTAMP,
            materi TEXT, submateri TEXT, kompetensi TEXT, subkompetensi TEXT,
            level_kognitif TEXT, konteks TEXT, jenis_soal TEXT, tipe_soal TEXT,
            indikator TEXT, stimulus TEXT, pokok_soal TEXT, options_json TEXT,
            answer TEXT, distractors INTEGER, explanation TEXT, body TEXT)""")
        db.execute("""CREATE TABLE IF NOT EXISTS form_dropdown_options (
            field TEXT PRIMARY KEY, choices_json TEXT NOT NULL)""")
        for field, choices in FORM_DROPDOWN_DEFAULTS.items():
            db.execute(
                "INSERT OR IGNORE INTO form_dropdown_options(field, choices_json) VALUES (?, ?)",
                (field, json.dumps(choices)),
            )
        existing = {row[1] for row in db.execute("PRAGMA table_info(questions)").fetchall()}
        for column in ("jenjang", "mata_pelajaran", "kelas", "kurikulum"):
            if column not in existing:
                db.execute(f"ALTER TABLE questions ADD COLUMN {column} TEXT")
        for category, names in SEED.items():
            for name in names:
                db.execute("INSERT OR IGNORE INTO taxonomy(category,name,parent_id) VALUES(?,?,NULL)", (category, name))

        # Sinkronkan data Excel daftar_kko (jika tabel sudah di-seed) ke taxonomy subkompetensi
        tables = {r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()}
        if "daftar_kko" in tables:
            kko_rows = db.execute("SELECT DISTINCT level, kko FROM daftar_kko WHERE level != 'Level' AND kko IS NOT NULL").fetchall()
            for r in kko_rows:
                db.execute(
                    "INSERT OR IGNORE INTO taxonomy(category, name, parent_id) VALUES(?, ?, NULL)",
                    ("subkompetensi", f"{r['kko']} ({r['level']})")
                )

        # Tabel pengguna dan log akses untuk panel admin
        db.execute("""CREATE TABLE IF NOT EXISTS users (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            username TEXT NOT NULL UNIQUE,
            password TEXT NOT NULL DEFAULT '',
            role TEXT NOT NULL DEFAULT 'user',
            created_at TEXT DEFAULT CURRENT_TIMESTAMP,
            last_access TEXT
        )""")
        cols = {r[1] for r in db.execute("PRAGMA table_info(users)").fetchall()}
        if "password" not in cols:
            db.execute("ALTER TABLE users ADD COLUMN password TEXT NOT NULL DEFAULT ''")
        if "last_access" not in cols:
            db.execute("ALTER TABLE users ADD COLUMN last_access TEXT")
        if "email" not in cols:
            db.execute("ALTER TABLE users ADD COLUMN email TEXT")
        if "nama_lengkap" not in cols:
            db.execute("ALTER TABLE users ADD COLUMN nama_lengkap TEXT")
        if "is_active" not in cols:
            db.execute("ALTER TABLE users ADD COLUMN is_active INTEGER DEFAULT 1")
        if "updated_at" not in cols:
            db.execute("ALTER TABLE users ADD COLUMN updated_at TEXT")
        if "nomor_telepon" not in cols:
            db.execute("ALTER TABLE users ADD COLUMN nomor_telepon TEXT")
        db.execute("""CREATE TABLE IF NOT EXISTS access_logs (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER,
            ip_address TEXT,
            path TEXT,
            accessed_at TEXT DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY(user_id) REFERENCES users(id)
        )""")
        db.execute("""CREATE TABLE IF NOT EXISTS database_transactions (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            event TEXT NOT NULL,
            table_name TEXT NOT NULL,
            record_id TEXT,
            details TEXT NOT NULL DEFAULT '',
            actor TEXT NOT NULL DEFAULT '',
            created_at TEXT DEFAULT CURRENT_TIMESTAMP
        )""")
        admin = db.execute("SELECT id FROM users WHERE username = 'admin'").fetchone()
        if not admin:
            db.execute("INSERT INTO users(username, password, role) VALUES(?, ?, ?)", ("admin", "admin", "admin"))
        else:
            db.execute("UPDATE users SET password = COALESCE(NULLIF(password, ''), 'admin'), role = 'admin' WHERE username = 'admin'")

auto_seed_from_excel(DB_PATH)
init_db()
sync_taxonomy_from_kurikulum(DB_PATH)

@app.get("/")
def home():
    return render_template("index.html")

@app.get("/database")
def database_page():
    return render_template("Database.html")

@app.get("/pengaturan")
def settings_page():
    return render_template("Pengaturan.html")

@app.get("/bank-soal")
def question_bank_page():
    return render_template("BankSoal.html")

@app.get("/api/settings")
def get_settings():
    provider = os.getenv("AI_PROVIDER", "openai").strip().lower()
    model = os.getenv("AI_MODEL", "").strip()
    if not model:
        model = "gemini-3.8-flash" if provider == "gemini" else "gpt-4.1-mini"
    # Hanya kembalikan info non-sensitif; JANGAN expose base_url
    return jsonify(
        ai_configured=bool(os.getenv("AI_API_KEY", "").strip()),
        provider=provider,
        model=model,
    )

def get_config():
    return {
        "api_key": os.getenv("AI_API_KEY", "").strip(),
        "provider": os.getenv("AI_PROVIDER", "openai").strip().lower(),
        "base_url": os.getenv("AI_BASE_URL", "https://api.openai.com/v1").strip(),
        "model": os.getenv("AI_MODEL", "").strip(),
    }

def _is_local_computer_request():
    remote_addr = request.remote_addr
    if not remote_addr:
        return False
    try:
        remote_ip = ipaddress.ip_address(remote_addr.split("%", 1)[0])
    except ValueError:
        return False
    if isinstance(remote_ip, ipaddress.IPv6Address) and remote_ip.ipv4_mapped:
        remote_ip = remote_ip.ipv4_mapped
    if remote_ip.is_loopback:
        return True

    try:
        local_ips = set()
        for result in socket.getaddrinfo(socket.gethostname(), None):
            sockaddr = result[4]
            if not isinstance(sockaddr, tuple) or not sockaddr or not isinstance(sockaddr[0], str):
                continue
            address = ipaddress.ip_address(sockaddr[0].split("%", 1)[0])
            if isinstance(address, ipaddress.IPv6Address) and address.ipv4_mapped:
                address = address.ipv4_mapped
            local_ips.add(address)
    except (OSError, ValueError):
        return False
    return remote_ip in local_ips

@app.post("/api/settings")
def update_settings():
    if not _is_local_computer_request():
        return jsonify(error="Pengaturan hanya dapat diubah dari komputer lokal."), 403
    payload = request.get_json(silent=True)
    if not isinstance(payload, dict):
        return jsonify(error="Data pengaturan tidak valid."), 400
    if payload.get("clear_key") is True:
        # Clear key hanya bisa via env var restart, tapi kita allow clear di memori
        os.environ.pop("AI_API_KEY", None)
        return jsonify(ai_configured=False)

    provider = str(payload.get("provider", "openai")).strip().lower()
    model = str(payload.get("model", "")).strip()
    base_url = str(payload.get("base_url", "")).strip().rstrip("/")
    parsed_url = urlsplit(base_url)
    if provider == "openai" and parsed_url.hostname == "platform.openai.com":
        return jsonify(error="Base URL salah. Gunakan https://api.openai.com/v1; platform.openai.com/api-keys hanya halaman pengelolaan key."), 400
    local_http = parsed_url.scheme == "http" and parsed_url.hostname in {"localhost", "127.0.0.1", "::1"}
    if provider not in {"openai", "gemini", "compatible"}:
        return jsonify(error="Provider tidak didukung."), 400
    if not model or len(model) > 120 or len(base_url) > 300:
        return jsonify(error="Model atau Base URL tidak valid."), 400
    if parsed_url.scheme != "https" and not local_http:
        return jsonify(error="Base URL harus menggunakan HTTPS."), 400
    if not parsed_url.hostname or parsed_url.username or parsed_url.password or parsed_url.query or parsed_url.fragment:
        return jsonify(error="Base URL tidak valid."), 400

    # SECURITY: JANGAN terima api_key dari client. Key hanya via environment variable.
    # if api_key: os.environ["AI_API_KEY"] = api_key  # DISABLED
    os.environ["AI_PROVIDER"] = provider
    os.environ["AI_BASE_URL"] = base_url
    os.environ["AI_MODEL"] = model
    return jsonify(
        ai_configured=bool(os.getenv("AI_API_KEY", "").strip()),
        provider=provider,
        base_url=base_url,
        model=model,
    )

@app.get("/api/taxonomy")
def get_taxonomy():
    with connect() as db:
        rows = db.execute(
            """SELECT t.id, t.category, t.name, t.parent_id
               FROM taxonomy AS t
               JOIN (
                   SELECT MIN(id) AS id
                   FROM taxonomy
                   GROUP BY category, name
               ) AS unique_items ON unique_items.id = t.id
               ORDER BY t.category, t.name"""
        ).fetchall()
    data = {}
    for row in rows:
        data.setdefault(row["category"], []).append(dict(row))
    return jsonify(data)

@app.post("/api/taxonomy")
@limiter.limit("30 per minute")
def add_taxonomy():
    payload = request.get_json(force=True)
    if not isinstance(payload, dict):
        return jsonify(error="Body harus JSON object."), 400
    category = str(payload.get("category", "")).strip()
    name = str(payload.get("name", "")).strip()
    parent_id = payload.get("parent_id")
    allowed = set(SEED) | {"indikator"}
    if category not in allowed or not name:
        return jsonify(error="Kategori atau nama tidak valid."), 400
    if len(name) > 120:
        return jsonify(error="Nama terlalu panjang (maks 120 karakter)."), 400
    # Validasi parent_id
    if parent_id is not None:
        try:
            parent_id = int(parent_id)
            if parent_id <= 0:
                return jsonify(error="parent_id harus integer positif."), 400
            with connect() as db:
                exists = db.execute("SELECT 1 FROM taxonomy WHERE id=?", (parent_id,)).fetchone()
                if not exists:
                    return jsonify(error="parent_id tidak ditemukan."), 400
        except (ValueError, TypeError):
            return jsonify(error="parent_id harus integer."), 400
    try:
        with connect() as db:
            cur = db.execute("INSERT INTO taxonomy(category,name,parent_id) VALUES(?,?,?)",
                             (category, name, parent_id))
            item = {"id": cur.lastrowid, "category": category, "name": name, "parent_id": parent_id}
        _record_database_transaction("Tambah", category, item["id"], name)
        if category in DATABASE_REFERENCE_CATEGORIES:
            _sync_management_workbook({DATABASE_REFERENCE_CATEGORIES[category][1], "Transaksi"})
        return jsonify(item), 201
    except sqlite3.IntegrityError:
        return jsonify(error="Item tersebut sudah ada."), 409

@app.delete("/api/taxonomy/<int:item_id>")
@limiter.limit("30 per minute")
def delete_taxonomy(item_id):
    with connect() as db:
        row = db.execute("SELECT id FROM taxonomy WHERE id=?", (item_id,)).fetchone()
        if not row:
            return jsonify(error="Item tidak ditemukan."), 404
        db.execute("DELETE FROM taxonomy WHERE id=?", (item_id,))
    _record_database_transaction("Hapus", "taxonomy", item_id, f"Item taksonomi #{item_id}")
    _sync_management_workbook({"Konteks", "Jenis Soal", "Transaksi"})
    return jsonify(ok=True)


DATABASE_REFERENCE_CATEGORIES = {
    "konteks": ("konteks", "Konteks"),
    "jenis_soal": ("jenis_soal", "Jenis Soal"),
}


def _database_admin_error():
    if not session.get("user_id"):
        return jsonify(error="Login diperlukan."), 401
    if session.get("role") != "admin":
        return jsonify(error="Akses admin diperlukan."), 403
    return None


def _management_sheet_data():
    with connect() as db:
        materials = db.execute(
            """SELECT TRIM(elemen) AS materi, COUNT(*) AS cp_count
               FROM kurikulum_merdeka
               WHERE elemen IS NOT NULL AND TRIM(elemen) != '' AND TRIM(elemen) != '-'
               GROUP BY TRIM(elemen) ORDER BY TRIM(elemen)"""
        ).fetchall()
        kko = db.execute(
            """SELECT id, level, tingkatan_kognitif, kko
               FROM daftar_kko WHERE level != 'Level' ORDER BY level, kko"""
        ).fetchall()
        contexts = db.execute(
            "SELECT DISTINCT name FROM taxonomy WHERE category='konteks' AND TRIM(name) != '' ORDER BY name"
        ).fetchall()
        question_types = db.execute(
            "SELECT DISTINCT name FROM taxonomy WHERE category='jenis_soal' AND TRIM(name) != '' ORDER BY name"
        ).fetchall()
        dropdown_options = {
            row["field"]: json.loads(row["choices_json"])
            for row in db.execute(
                "SELECT field, choices_json FROM form_dropdown_options ORDER BY field"
            ).fetchall()
        }
        questions = db.execute(
            """SELECT id, created_at, jenjang, mata_pelajaran, kelas, kurikulum, materi, submateri, kompetensi, subkompetensi, level_kognitif, konteks, jenis_soal, tipe_soal, indikator, stimulus, pokok_soal, options_json, answer, distractors, explanation, body
               FROM questions ORDER BY id DESC"""
        ).fetchall()
        transactions = db.execute(
            """SELECT event, table_name, record_id, details, actor, created_at
               FROM database_transactions ORDER BY id DESC LIMIT 300"""
        ).fetchall()

    options_keys = []
    saved_question_transactions = []
    for row in questions:
        item = dict(row)
        item["options"] = json.loads(item.pop("options_json") or "[]")
        options_keys.append(item)
        # Build full transaksi details for saved questions matching Excel columns
        transaksi_details = {
            "kurikulum": item.get("kurikulum", ""),
            "jenjang": item.get("jenjang", ""),
            "kelas_fase": item.get("kelas", ""),
            "mata_pelajaran": item.get("mata_pelajaran", ""),
            "elemen": item.get("materi", ""),
            "sub_elemen": item.get("submateri", ""),
            "capaian_pembelajaran": item.get("kompetensi", ""),
            "level_kognitif": item.get("level_kognitif", ""),
            "kko": item.get("kko", ""),
            "konteks": item.get("konteks", ""),
            "jenis_soal": item.get("jenis_soal", ""),
            "stimulus": item.get("stimulus", ""),
            "gambar_grafik_tabel": "",
            "jumlah_kata": "",
            "pokok_soal": item.get("pokok_soal", ""),
            "kunci": item.get("answer", ""),
            "pengecoh": item.get("distractors", 3),
            "penjelasan": item.get("explanation", ""),
            "indikator": item.get("indikator", "")
        }
        saved_question_transactions.append({
            "event": "Simpan soal",
            "table_name": "questions",
            "record_id": str(item["id"]),
            "details": json.dumps(transaksi_details, ensure_ascii=False),
            "actor": "",
            "created_at": item["created_at"] or "",
        })

    combined_transactions = [dict(row) for row in transactions] + saved_question_transactions
    combined_transactions.sort(key=lambda row: row["created_at"], reverse=True)

    return {
        "materi": [dict(row) for row in materials],
        "kko": [dict(row) for row in kko],
        "konteks": [dict(row) for row in contexts],
        "jenis_soal": [dict(row) for row in question_types],
        "dropdown_options": dropdown_options,
        "opsi_kunci": options_keys,
        "transaksi": combined_transactions[:500],
    }


def _parse_transaksi_details(details):
    """Parse transaksi details JSON, return empty dict on failure."""
    if not details or not details.startswith("{"):
        return {}
    try:
        return json.loads(details)
    except json.JSONDecodeError:
        return {}


def _sync_management_workbook(sheet_names=None):
    data = _management_sheet_data()
    sheets = {
        "Materi": (
            ["Materi / Elemen", "Jumlah Capaian Pembelajaran"],
            [[row["materi"], row["cp_count"]] for row in data["materi"]],
        ),
        "Level Kognitif & KKO": (
            ["ID", "Level", "Tingkatan Kognitif", "KKO"],
            [[row["id"], row["level"], row["tingkatan_kognitif"], row["kko"]] for row in data["kko"]],
        ),
        "Konteks": (["Konteks"], [[row["name"]] for row in data["konteks"]]),
        "Jenis Soal": (["Jenis Soal"], [[row["name"]] for row in data["jenis_soal"]]),
        "Opsi & Kunci": (
            ["ID Soal", "Opsi (JSON)", "Kunci", "Pengecoh"],
            [[row["id"], json.dumps(row["options"], ensure_ascii=False), row["answer"], row["distractors"]]
             for row in data["opsi_kunci"]],
        ),
        "Transaksi": (
            [
                "Jenis", "Kurikulum", "Jenjang", "Kelas/Fase", "Mata Pelajaran",
                "Elemen", "Sub Elemen", "Capaian Pembelajaran (CP)", "Level Kognitif",
                "KKO", "Konteks", "Jenis Soal", "Stimulus", "Gambar/Grafik/Tabel",
                "Jumlah Kata", "Pokok Soal", "Kunci", "Pengecoh", "Penjelasan",
                "Indikator", "Pengguna", "Waktu"
            ],
            [
                [
                    row["event"],
                    d.get("kurikulum", ""),
                    d.get("jenjang", ""),
                    d.get("kelas_fase", ""),
                    d.get("mata_pelajaran", ""),
                    d.get("elemen", ""),
                    d.get("sub_elemen", ""),
                    d.get("capaian_pembelajaran", ""),
                    d.get("level_kognitif", ""),
                    d.get("kko", ""),
                    d.get("konteks", ""),
                    d.get("jenis_soal", ""),
                    d.get("stimulus", ""),
                    d.get("gambar_grafik_tabel", ""),
                    d.get("jumlah_kata", ""),
                    d.get("pokok_soal", ""),
                    d.get("kunci", ""),
                    d.get("pengecoh", ""),
                    d.get("penjelasan", ""),
                    d.get("indikator", ""),
                    row["actor"],
                    row["created_at"]
                ]
                for row in data["transaksi"]
                for d in [_parse_transaksi_details(row["details"])]
            ],
        ),
    }
    if sheet_names is not None:
        sheets = {name: sheet for name, sheet in sheets.items() if name in sheet_names}
    # Try to sync to Excel, but don't fail the API if Excel is corrupt/missing
    try:
        sync_excel_sheets(sheets, EXCEL_WORKBOOK_PATH)
    except Exception as e:
        app.logger.warning(f"Excel sync skipped (file may be corrupt/missing): {e}")
    return data


def _record_database_transaction(event, table_name, record_id, details):
    with connect() as db:
        db.execute(
            """INSERT INTO database_transactions(event, table_name, record_id, details, actor)
               VALUES (?, ?, ?, ?, ?)""",
            (event, table_name, str(record_id or ""), str(details or ""),
             session.get("username", "")),
        )


@app.get("/api/database/tables")
def get_database_tables():
    auth_error = _database_admin_error()
    if auth_error:
        return auth_error
    try:
        data = _sync_management_workbook()
        return jsonify(data)
    except (OSError, sqlite3.Error, json.JSONDecodeError) as e:
        app.logger.exception("Failed to load integrated database tables")
        return jsonify(error=f"Gagal memuat tabel terintegrasi: {e}"), 500


@app.get("/api/form-dropdown-options")
def get_form_dropdown_options():
    try:
        with connect() as db:
            options = {
                row["field"]: json.loads(row["choices_json"])
                for row in db.execute(
                    "SELECT field, choices_json FROM form_dropdown_options"
                ).fetchall()
            }
        return jsonify(options)
    except (sqlite3.Error, json.JSONDecodeError) as e:
        app.logger.exception("Failed to load form dropdown options")
        return jsonify(error=f"Gagal memuat pilihan dropdown: {e}"), 500


@app.put("/api/database/form-dropdown-options/<field>")
def update_form_dropdown_options(field):
    auth_error = _database_admin_error()
    if auth_error:
        return auth_error
    if field not in FORM_DROPDOWN_DEFAULTS:
        return jsonify(error="Dropdown tidak dikenal."), 404

    payload = request.get_json(silent=True)
    choices = payload.get("values") if isinstance(payload, dict) else None
    allowed_choices = set(FORM_DROPDOWN_DEFAULTS[field])
    if (
        not isinstance(choices, list)
        or not choices
        or any(not isinstance(value, str) or value not in allowed_choices for value in choices)
        or len(set(choices)) != len(choices)
    ):
        allowed = ", ".join(FORM_DROPDOWN_DEFAULTS[field])
        return jsonify(error=f"Pilihan harus unik dan berasal dari nilai yang didukung: {allowed}."), 400

    try:
        with connect() as db:
            db.execute(
                "UPDATE form_dropdown_options SET choices_json=? WHERE field=?",
                (json.dumps(choices), field),
            )
        _record_database_transaction(
            "Edit pilihan dropdown",
            "form_dropdown_options",
            field,
            ", ".join(choices),
        )
        return jsonify(ok=True, field=field, values=choices)
    except sqlite3.Error as e:
        app.logger.exception("Failed to update form dropdown options")
        return jsonify(error=f"Gagal menyimpan pilihan dropdown: {e}"), 500


@app.post("/api/database/reference/<category>")
def add_database_reference(category):
    auth_error = _database_admin_error()
    if auth_error:
        return auth_error
    if category not in DATABASE_REFERENCE_CATEGORIES:
        return jsonify(error="Kategori tabel tidak valid."), 400
    payload = request.get_json(silent=True)
    name = str(payload.get("name", "") if isinstance(payload, dict) else "").strip()
    if not name or len(name) > 120:
        return jsonify(error="Nama wajib diisi dan maksimal 120 karakter."), 400
    taxonomy_category, sheet_name = DATABASE_REFERENCE_CATEGORIES[category]
    try:
        with connect() as db:
            if db.execute(
                "SELECT 1 FROM taxonomy WHERE category=? AND name=? LIMIT 1",
                (taxonomy_category, name),
            ).fetchone():
                return jsonify(error="Item tersebut sudah ada."), 409
            cursor = db.execute(
                "INSERT INTO taxonomy(category, name, parent_id) VALUES (?, ?, NULL)",
                (taxonomy_category, name),
            )
            item_id = cursor.lastrowid
        _record_database_transaction("Tambah", taxonomy_category, item_id, name)
        _sync_management_workbook({sheet_name, "Transaksi"})
        return jsonify(id=item_id, name=name), 201
    except (OSError, sqlite3.Error) as e:
        app.logger.exception("Failed to add integrated reference")
        return jsonify(error=f"Gagal menyimpan item: {e}"), 500


@app.put("/api/database/reference/<category>")
def update_database_reference(category):
    auth_error = _database_admin_error()
    if auth_error:
        return auth_error
    if category not in DATABASE_REFERENCE_CATEGORIES:
        return jsonify(error="Kategori tabel tidak valid."), 400
    payload = request.get_json(silent=True)
    old_name = str(payload.get("old_name", "") if isinstance(payload, dict) else "").strip()
    name = str(payload.get("name", "") if isinstance(payload, dict) else "").strip()
    if not old_name or not name or len(name) > 120:
        return jsonify(error="Nama lama dan nama baru wajib diisi (maksimal 120 karakter)."), 400
    taxonomy_category, sheet_name = DATABASE_REFERENCE_CATEGORIES[category]
    try:
        with connect() as db:
            if not db.execute(
                "SELECT 1 FROM taxonomy WHERE category=? AND name=? LIMIT 1",
                (taxonomy_category, old_name),
            ).fetchone():
                return jsonify(error="Item tidak ditemukan."), 404
            if name != old_name and db.execute(
                "SELECT 1 FROM taxonomy WHERE category=? AND name=? LIMIT 1",
                (taxonomy_category, name),
            ).fetchone():
                return jsonify(error="Item dengan nama tersebut sudah ada."), 409
            db.execute(
                "UPDATE taxonomy SET name=? WHERE category=? AND name=?",
                (name, taxonomy_category, old_name),
            )
        _record_database_transaction("Edit", taxonomy_category, old_name, f"{old_name} -> {name}")
        _sync_management_workbook({sheet_name, "Transaksi"})
        return jsonify(ok=True, name=name)
    except (OSError, sqlite3.Error) as e:
        app.logger.exception("Failed to update integrated reference")
        return jsonify(error=f"Gagal memperbarui item: {e}"), 500


@app.delete("/api/database/reference/<category>")
def delete_database_reference(category):
    auth_error = _database_admin_error()
    if auth_error:
        return auth_error
    if category not in DATABASE_REFERENCE_CATEGORIES:
        return jsonify(error="Kategori tabel tidak valid."), 400
    payload = request.get_json(silent=True)
    name = str(payload.get("name", "") if isinstance(payload, dict) else "").strip()
    if not name:
        return jsonify(error="Nama item wajib diisi."), 400
    taxonomy_category, sheet_name = DATABASE_REFERENCE_CATEGORIES[category]
    try:
        with connect() as db:
            cursor = db.execute(
                "DELETE FROM taxonomy WHERE category=? AND name=?",
                (taxonomy_category, name),
            )
            if not cursor.rowcount:
                return jsonify(error="Item tidak ditemukan."), 404
        _record_database_transaction("Hapus", taxonomy_category, name, name)
        _sync_management_workbook({sheet_name, "Transaksi"})
        return jsonify(ok=True)
    except (OSError, sqlite3.Error) as e:
        app.logger.exception("Failed to delete integrated reference")
        return jsonify(error=f"Gagal menghapus item: {e}"), 500


@app.post("/api/database/kko")
def add_database_kko():
    auth_error = _database_admin_error()
    if auth_error:
        return auth_error
    payload = request.get_json(silent=True)
    item = payload if isinstance(payload, dict) else {}
    level = str(item.get("level", "")).strip().upper()
    tingkatan = str(item.get("tingkatan_kognitif", "")).strip()
    kko = str(item.get("kko", "")).strip()
    if level not in {f"C{i}" for i in range(1, 7)} or not tingkatan or not kko:
        return jsonify(error="Level C1–C6, tingkatan kognitif, dan KKO wajib diisi."), 400
    try:
        with connect() as db:
            cursor = db.execute(
                "INSERT INTO daftar_kko(level, tingkatan_kognitif, kko) VALUES (?, ?, ?)",
                (level, tingkatan, kko),
            )
            item_id = cursor.lastrowid
        _record_database_transaction("Tambah", "daftar_kko", item_id, f"{level}: {kko}")
        _sync_management_workbook({"Level Kognitif & KKO", "Transaksi"})
        return jsonify(id=item_id, level=level, tingkatan_kognitif=tingkatan, kko=kko), 201
    except (OSError, sqlite3.Error) as e:
        app.logger.exception("Failed to add integrated KKO")
        return jsonify(error=f"Gagal menyimpan KKO: {e}"), 500


@app.put("/api/database/kko/<int:item_id>")
def update_database_kko(item_id):
    auth_error = _database_admin_error()
    if auth_error:
        return auth_error
    payload = request.get_json(silent=True)
    item = payload if isinstance(payload, dict) else {}
    level = str(item.get("level", "")).strip().upper()
    tingkatan = str(item.get("tingkatan_kognitif", "")).strip()
    kko = str(item.get("kko", "")).strip()
    if level not in {f"C{i}" for i in range(1, 7)} or not tingkatan or not kko:
        return jsonify(error="Level C1–C6, tingkatan kognitif, dan KKO wajib diisi."), 400
    try:
        with connect() as db:
            cursor = db.execute(
                """UPDATE daftar_kko SET level=?, tingkatan_kognitif=?, kko=?
                   WHERE id=?""",
                (level, tingkatan, kko, item_id),
            )
            if not cursor.rowcount:
                return jsonify(error="Item KKO tidak ditemukan."), 404
        _record_database_transaction("Edit", "daftar_kko", item_id, f"{level}: {kko}")
        _sync_management_workbook({"Level Kognitif & KKO", "Transaksi"})
        return jsonify(ok=True)
    except (OSError, sqlite3.Error) as e:
        app.logger.exception("Failed to update integrated KKO")
        return jsonify(error=f"Gagal memperbarui KKO: {e}"), 500


@app.delete("/api/database/kko/<int:item_id>")
def delete_database_kko(item_id):
    auth_error = _database_admin_error()
    if auth_error:
        return auth_error
    try:
        with connect() as db:
            item = db.execute("SELECT level, kko FROM daftar_kko WHERE id=?", (item_id,)).fetchone()
            if not item:
                return jsonify(error="Item KKO tidak ditemukan."), 404
            db.execute("DELETE FROM daftar_kko WHERE id=?", (item_id,))
        _record_database_transaction("Hapus", "daftar_kko", item_id, f"{item['level']}: {item['kko']}")
        _sync_management_workbook({"Level Kognitif & KKO", "Transaksi"})
        return jsonify(ok=True)
    except (OSError, sqlite3.Error) as e:
        app.logger.exception("Failed to delete integrated KKO")
        return jsonify(error=f"Gagal menghapus KKO: {e}"), 500


@app.put("/api/database/questions/<int:question_id>/options")
def update_database_question_options(question_id):
    auth_error = _database_admin_error()
    if auth_error:
        return auth_error
    payload = request.get_json(silent=True)
    item = payload if isinstance(payload, dict) else {}
    options = item.get("options")
    answer = str(item.get("answer", "")).strip().upper()
    distractors = item.get("distractors")
    if (
        not isinstance(options, list)
        or len(options) > 4
        or any(not isinstance(option, str) or not option.strip() for option in options)
    ):
        return jsonify(error="Opsi harus berupa maksimal 4 teks yang tidak kosong."), 400
    if isinstance(distractors, bool) or not isinstance(distractors, int) or distractors not in {1, 2, 3, 4}:
        return jsonify(error="Jumlah pengecoh harus berupa angka antara 1 dan 4."), 400
    if answer and (answer not in "ABCD" or ord(answer) - ord("A") >= len(options)):
        return jsonify(error="Kunci harus menunjuk opsi yang tersedia (A–D)."), 400
    try:
        with connect() as db:
            cursor = db.execute(
                "UPDATE questions SET options_json=?, answer=?, distractors=? WHERE id=?",
                (json.dumps([option.strip() for option in options], ensure_ascii=False), answer, distractors, question_id),
            )
            if not cursor.rowcount:
                return jsonify(error="Soal tidak ditemukan."), 404
        _record_database_transaction(
            "Edit opsi/kunci/pengecoh",
            "questions",
            question_id,
            f"{len(options)} opsi; kunci {answer or 'kosong'}; pengecoh {distractors}",
        )
        _sync_management_workbook({"Opsi & Kunci", "Transaksi"})
        return jsonify(ok=True)
    except (OSError, sqlite3.Error, json.JSONDecodeError) as e:
        app.logger.exception("Failed to update integrated question options and distractors")
        return jsonify(error=f"Gagal memperbarui opsi, kunci, dan pengecoh: {e}"), 500


# ==========================================================
# ENDPOINT DATA KURIKULUM MERDEKA & TAKSONOMI BLOOM (EXCEL)
# ==========================================================
@app.get("/api/kurikulum/list")
def get_kurikulum_list():
    ensure_excel_synced(DB_PATH)
    with connect() as db:
        rows = db.execute(
            "SELECT DISTINCT COALESCE(NULLIF(TRIM(kurikulum), ''), 'merdeka belajar') AS kurikulum FROM kurikulum_merdeka ORDER BY kurikulum"
        ).fetchall()
    return jsonify([r["kurikulum"] for r in rows])

@app.get("/api/kurikulum/jenjang")
def get_kurikulum_jenjang():
    kurikulum = request.args.get("kurikulum", "").strip()
    with connect() as db:
        if kurikulum:
            rows = db.execute(
                """SELECT DISTINCT jenjang FROM kurikulum_merdeka
                   WHERE COALESCE(kurikulum, 'merdeka belajar') = ?
                   ORDER BY CASE jenjang
                       WHEN 'SD/MI' THEN 0 WHEN 'SMP/MTs' THEN 1
                       WHEN 'SMA/MA' THEN 2 WHEN 'SMK/MAK' THEN 3
                       ELSE 4 END, jenjang""",
                (kurikulum,),
            ).fetchall()
        else:
            rows = db.execute(
                """SELECT DISTINCT jenjang FROM kurikulum_merdeka
                   ORDER BY CASE jenjang
                       WHEN 'SD/MI' THEN 0 WHEN 'SMP/MTs' THEN 1
                       WHEN 'SMA/MA' THEN 2 WHEN 'SMK/MAK' THEN 3
                       ELSE 4 END, jenjang"""
            ).fetchall()
    return jsonify([r["jenjang"] for r in rows])

@app.get("/api/kurikulum/kelas")
def get_kurikulum_kelas():
    kurikulum = request.args.get("kurikulum", "").strip()
    jenjang = request.args.get("jenjang", "").strip()
    with connect() as db:
        if kurikulum:
            rows = db.execute(
                "SELECT DISTINCT kelas_fase FROM kurikulum_merdeka WHERE COALESCE(kurikulum, 'merdeka belajar') = ? AND jenjang = ? ORDER BY id",
                (kurikulum, jenjang),
            ).fetchall()
        else:
            rows = db.execute(
                "SELECT DISTINCT kelas_fase FROM kurikulum_merdeka WHERE jenjang = ? ORDER BY id",
                (jenjang,),
            ).fetchall()
    return jsonify([r["kelas_fase"] for r in rows])

@app.get("/api/kurikulum/mapel")
def get_kurikulum_mapel():
    kurikulum = request.args.get("kurikulum", "").strip()
    jenjang = request.args.get("jenjang", "").strip()
    kelas = request.args.get("kelas", "").strip()
    with connect() as db:
        if kurikulum:
            rows = db.execute(
                "SELECT DISTINCT mata_pelajaran FROM kurikulum_merdeka WHERE COALESCE(kurikulum, 'merdeka belajar') = ? AND jenjang = ? AND kelas_fase = ? ORDER BY mata_pelajaran",
                (kurikulum, jenjang, kelas),
            ).fetchall()
        else:
            rows = db.execute(
                "SELECT DISTINCT mata_pelajaran FROM kurikulum_merdeka WHERE jenjang = ? AND kelas_fase = ? ORDER BY mata_pelajaran",
                (jenjang, kelas),
            ).fetchall()
    return jsonify([r["mata_pelajaran"] for r in rows])

@app.get("/api/kurikulum/cp")
def get_kurikulum_cp():
    kurikulum = request.args.get("kurikulum", "").strip()
    jenjang = request.args.get("jenjang", "").strip()
    kelas = request.args.get("kelas", "").strip()
    mapel = request.args.get("mapel", "").strip()
    if not jenjang:
        return jsonify(error="Jenjang wajib dipilih."), 400

    filters = ["jenjang = ?"]
    params = [jenjang]
    if kurikulum:
        filters.append("COALESCE(kurikulum, 'merdeka belajar') = ?")
        params.append(kurikulum)
    if kelas:
        filters.append("kelas_fase = ?")
        params.append(kelas)
    if mapel:
        filters.append("mata_pelajaran = ?")
        params.append(mapel)

    with connect() as db:
        rows = db.execute(
            """SELECT id, elemen, sub_elemen, capaian_pembelajaran,
                      COALESCE(sub_cp_kompetensi, '') AS sub_cp_kompetensi
               FROM kurikulum_merdeka
               WHERE """ + " AND ".join(filters),
            params,
        ).fetchall()
    return jsonify([dict(r) for r in rows])

@app.get("/api/kurikulum/kko")
def get_kurikulum_kko():
    level = request.args.get("level", "").strip()
    with connect() as db:
        if level:
            rows = db.execute(
                "SELECT id, level, tingkatan_kognitif, kko FROM daftar_kko WHERE level = ? AND level != 'Level' ORDER BY kko",
                (level,)
            ).fetchall()
        else:
            rows = db.execute(
                "SELECT id, level, tingkatan_kognitif, kko FROM daftar_kko WHERE level != 'Level' ORDER BY level, kko"
            ).fetchall()
    return jsonify([dict(r) for r in rows])


@app.get("/api/kurikulum/rows")
def list_kurikulum_rows():
    ensure_excel_synced(DB_PATH)
    q = request.args.get("q", "").strip()
    jenjang = request.args.get("jenjang", "").strip()
    kelas = request.args.get("kelas", "").strip()
    mapel = request.args.get("mapel", "").strip()
    try:
        page = max(1, int(request.args.get("page", 1)))
    except ValueError:
        page = 1
    try:
        per_page = min(200, max(10, int(request.args.get("per_page", 50))))
    except ValueError:
        per_page = 50

    where = []
    params = []
    if jenjang:
        where.append("jenjang = ?")
        params.append(jenjang)
    if kelas:
        where.append("kelas_fase = ?")
        params.append(kelas)
    if mapel:
        where.append("mata_pelajaran = ?")
        params.append(mapel)
    if q:
        like_q = f"%{q}%"
        where.append(
            "(kurikulum LIKE ? OR jenjang LIKE ? OR kelas_fase LIKE ? OR mata_pelajaran LIKE ? OR elemen LIKE ? OR sub_elemen LIKE ? OR capaian_pembelajaran LIKE ? OR sub_cp_kompetensi LIKE ?)"
        )
        params.extend([like_q] * 8)

    where_sql = f"WHERE {' AND '.join(where)}" if where else ""
    offset = (page - 1) * per_page

    with connect() as db:
        total = db.execute(
            f"SELECT COUNT(*) FROM kurikulum_merdeka {where_sql}",
            params,
        ).fetchone()[0]
        rows = db.execute(
            f"""SELECT id, COALESCE(kurikulum, 'merdeka belajar') AS kurikulum,
                       jenjang, kelas_fase, mata_pelajaran, elemen, sub_elemen,
                       capaian_pembelajaran, COALESCE(sub_cp_kompetensi, '') AS sub_cp_kompetensi
                FROM kurikulum_merdeka
                {where_sql}
                ORDER BY id ASC
                LIMIT ? OFFSET ?""",
            params + [per_page, offset],
        ).fetchall()

    total_pages = max(1, (total + per_page - 1) // per_page)
    return jsonify(
        rows=[dict(r) for r in rows],
        total=total,
        page=page,
        per_page=per_page,
        total_pages=total_pages,
    )


@app.post("/api/kurikulum/rows")
def create_kurikulum_row():
    data = request.get_json(silent=True) or {}
    if not str(data.get("jenjang", "")).strip() or not str(data.get("mata_pelajaran", "")).strip():
        return jsonify(error="Jenjang dan Mata Pelajaran wajib diisi."), 400
    try:
        item = add_kurikulum_row(data, db_path=DB_PATH)
        sync_taxonomy_from_kurikulum(DB_PATH)
        _record_database_transaction("Tambah", "kurikulum_merdeka", item["id"], item["elemen"])
        _sync_management_workbook({"Materi", "Transaksi"})
        return jsonify(ok=True, item=item), 201
    except Exception as e:
        return jsonify(error=f"Gagal menambah data: {str(e)}"), 500


@app.put("/api/kurikulum/rows/<int:row_id>")
def edit_kurikulum_row(row_id):
    data = request.get_json(silent=True) or {}
    if not str(data.get("jenjang", "")).strip() or not str(data.get("mata_pelajaran", "")).strip():
        return jsonify(error="Jenjang dan Mata Pelajaran wajib diisi."), 400
    try:
        item = update_kurikulum_row(row_id, data, db_path=DB_PATH)
        if item is None:
            return jsonify(error="Data tidak ditemukan."), 404
        sync_taxonomy_from_kurikulum(DB_PATH)
        _record_database_transaction("Edit", "kurikulum_merdeka", row_id, item["elemen"])
        _sync_management_workbook({"Materi", "Transaksi"})
        return jsonify(ok=True, item=item)
    except Exception as e:
        return jsonify(error=f"Gagal memperbarui data: {str(e)}"), 500


@app.delete("/api/kurikulum/rows/<int:row_id>")
def remove_kurikulum_row(row_id):
    try:
        deleted = delete_kurikulum_row(row_id, db_path=DB_PATH)
        if not deleted:
            return jsonify(error="Data tidak ditemukan."), 404
        sync_taxonomy_from_kurikulum(DB_PATH)
        _record_database_transaction("Hapus", "kurikulum_merdeka", row_id, "Baris kurikulum")
        _sync_management_workbook({"Materi", "Transaksi"})
        return jsonify(ok=True)
    except Exception as e:
        return jsonify(error=f"Gagal menghapus data: {str(e)}"), 500


# ==========================================================
# ENDPOINT STATUS & IMPORT EXCEL (DATABASE INTEGRASI)
# ==========================================================
@app.get("/api/excel-status")
def excel_status():
    return jsonify(get_excel_status(DB_PATH))


@app.post("/api/import-excel")
@limiter.limit("10 per minute")
def import_excel():
    if "file" not in request.files:
        return jsonify(error="Tidak ada file yang diunggah."), 400
    file = request.files["file"]
    filename = file.filename or ""
    if filename == "":
        return jsonify(error="Nama file kosong."), 400
    if not (filename.lower().endswith(".xlsx") or filename.lower().endswith(".xls")):
        return jsonify(error="Format file tidak didukung. Gunakan .xlsx atau .xls."), 400

    target_type = request.form.get("target_type", "auto").strip().lower()
    if target_type not in ("auto", "kurikulum", "kko", "questions"):
        return jsonify(error="target_type tidak valid."), 400

    try:
        ok, message = import_excel_file(file, target_type=target_type, db_path=DB_PATH)
        if not ok:
            return jsonify(error=message), 400
        sync_taxonomy_from_kurikulum(DB_PATH)
        _record_database_transaction("Impor", "Excel", filename, message)
        _sync_management_workbook()
        return jsonify(ok=True, message=message)
    except Exception as e:
        return jsonify(error=f"Gagal mengimpor Excel: {str(e)}"), 500


def fallback_generate(p):
    stem = p.get("pokok_soal") or f"Bagaimana penerapan konsep {p.get('submateri') or p.get('materi') or 'materi'} dalam situasi yang diberikan?"
    opts = [
        "Pilihan A: jawaban yang paling tepat sesuai konsep",
        "Pilihan B: jawaban yang kurang tepat karena salah menerapkan konsep",
        "Pilihan C: jawaban yang tidak sesuai dengan informasi",
        "Pilihan D: jawaban yang tampak masuk akal tetapi keliru"
    ]
    return {
        "stimulus": p.get("stimulus") or f"Perhatikan konteks berikut yang berkaitan dengan {p.get('materi') or 'materi pembelajaran'}.",
        "pokok_soal": stem,
        "options": opts if p.get("jenis_soal", "Pilihan ganda") == "Pilihan ganda" else [],
        "answer": "A" if p.get("jenis_soal", "Pilihan ganda") == "Pilihan ganda" else "",
        "explanation": f"Contoh awal untuk level {p.get('level_kognitif') or 'kognitif'}. Periksa dan sesuaikan dengan tujuan pembelajaran serta indikator sebelum digunakan.",
        "body": "Draf demonstrasi. Hubungkan API model AI pada Pengaturan / variabel lingkungan untuk menghasilkan soal substantif."
    }

def parse_ai_json(content):
    if isinstance(content, dict):
        generated = content
    else:
        if isinstance(content, list):
            content = "".join(
                part.get("text", "") if isinstance(part, dict) else part
                for part in content
                if isinstance(part, (dict, str))
            )
        if not isinstance(content, str) or not content.strip():
            raise RuntimeError("Provider tidak mengembalikan konten teks untuk soal.")

        text = content.strip()
        if text.startswith("```"):
            text = text.split("\n", 1)[-1].removesuffix("```").strip()
        try:
            generated = json.loads(text)
        except json.JSONDecodeError as original_error:
            start = text.find("{")
            end = text.rfind("}")
            if start < 0 or end <= start:
                raise RuntimeError("Provider mengembalikan teks non-JSON. Coba lagi atau gunakan model lain.") from original_error
            try:
                generated = json.loads(text[start:end + 1])
            except json.JSONDecodeError as parse_error:
                raise RuntimeError("Respons JSON dari provider terpotong atau tidak valid. Coba lagi.") from parse_error

    if not isinstance(generated, dict):
        raise RuntimeError("Provider mengembalikan JSON, tetapi bukan objek soal.")
    return generated

def call_ai(p, client, model):
    jumlah_kata = p.get("jumlah_kata", 200)
    level_kognitif = p.get("level_kognitif", "")
    prompt = f"""Anda adalah ahli asesmen pendidikan dan penyusun instrumen evaluasi pembelajaran di Indonesia.
Tugas Anda adalah menyusun satu butir soal berkualitas tinggi, valid, jelas, orisinal, serta mematuhi kaidah penulisan instrumen soal berikut:

1. STIMULUS:
   - Sesuaikan secara presisi dengan level kognitif ({level_kognitif}) dan konteks yang diberikan.
   - Ambil atau formulasikan dengan gaya dan akurasi berbasis data/isu riil seperti dari jurnal ilmiah, laporan riset, atau sumber resmi media cetak/terpercaya.
   - Panjang stimulus tepat atau sedekat mungkin {jumlah_kata} kata (dihitung berdasarkan pemisahan spasi).
   - Jika stimulus tidak relevan atau kosong, berikan string kosong.

2. INDIKATOR:
   - Rumuskan indikator pencapaian dengan format yang jelas: "Siswa mampu [kata kerja operasional sesuai level kognitif {level_kognitif}] ...".

3. POKOK SOAL (STEM):
   - Dirumuskan dengan jelas, tegas, dan ringkas.
   - Tidak memberi petunjuk ke arah kunci jawaban yang benar.
   - Hindari penggunaan pernyataan atau kata yang bernegatif ganda (misal: "bukan tidak").

4. PILIHAN JAWABAN (OPSI) & KUNCI:
   - Harus homogen dan logis secara substansi materi.
   - Hanya ada 1 (satu) pilihan jawaban yang benar dan tak terbantahkan. Pengecoh harus berfungsi secara masuk akal.
   - Panjang kalimat atau pernyataan pada setiap opsi harus relatif sama/seimbang.
   - Jika pilihan jawaban berupa angka/nilai/kronologis waktu, susun secara berurutan dari nilai kecil ke besar atau terurut secara kronologis.

Metadata rujukan:
{json.dumps(p, ensure_ascii=False)}

Format Keluaran:
Wajib mengembalikan JSON valid saja tanpa teks tambahan atau blok markdown dengan keys:
- "stimulus": string teks stimulus
- "pokok_soal": string teks rumusan pokok soal
- "options": array berisi 4 opsi jawaban (misal ["A. ...", "B. ...", "C. ...", "D. ..."] atau teks opsinya)
- "answer": huruf kunci jawaban ("A", "B", "C", atau "D")
- "explanation": penjelasan logis dan komprehensif mengapa kunci tersebut benar dan mengapa opsi lain salah
- "body": ringkasan butir soal lengkap"""
    completion = client.chat.completions.create(
        model=model,
        messages=[
            {"role": "system", "content": "Keluarkan JSON valid saja tanpa markdown."},
            {"role": "user", "content": prompt},
        ],
        response_format={"type": "json_object"},
        temperature=0.7,
        timeout=60,
    )
    if not completion.choices:
        raise RuntimeError("Provider tidak mengembalikan pilihan soal.")
    return parse_ai_json(completion.choices[0].message.content)

@app.post("/api/generate")
@limiter.limit("10 per minute")
def generate():
    if not session.get("user_id"):
        return jsonify(error="Login diperlukan untuk generate soal."), 401
    # Validate content length limit (50 KB max)
    if request.content_length and request.content_length > 50 * 1024:
        return jsonify(error="Payload terlalu besar (maks 50 KB)."), 413

    p = request.get_json(force=True)
    if not isinstance(p, dict):
        return jsonify(error="Body harus JSON object."), 400

    try:
        jumlah_kata = int(p.get("jumlah_kata", 200))
    except (TypeError, ValueError):
        return jsonify(error="Jumlah kata harus berupa angka antara 1 dan 5000."), 400
    if isinstance(p.get("jumlah_kata", 200), bool) or not 1 <= jumlah_kata <= 5000:
        return jsonify(error="Jumlah kata harus berupa angka antara 1 dan 5000."), 400
    p["jumlah_kata"] = jumlah_kata

    required = ["materi", "kompetensi", "subkompetensi", "level_kognitif", "indikator"]
    missing = [x for x in required if not str(p.get(x, "")).strip()]
    if missing:
        return jsonify(error="Lengkapi bidang wajib: " + ", ".join(missing)), 400

    # Record transaction for generate attempt with input parameters (before AI call)
    # This captures the user's activity on the homepage regardless of AI success/failure
    transaksi_details = {
        "kurikulum": p.get("kurikulum", ""),
        "jenjang": p.get("jenjang", ""),
        "kelas_fase": p.get("kelas", ""),
        "mata_pelajaran": p.get("mata_pelajaran", ""),
        "elemen": p.get("materi", ""),
        "sub_elemen": p.get("submateri", ""),
        "capaian_pembelajaran": p.get("kompetensi", ""),
        "level_kognitif": p.get("level_kognitif", ""),
        "kko": p.get("kko", ""),
        "konteks": p.get("konteks", ""),
        "jenis_soal": p.get("jenis_soal", ""),
        "stimulus": "",  # Will be filled after AI generation
        "gambar_grafik_tabel": ", ".join(filter(None, [
            "Gambar" if p.get("hasImage") else "",
            "Grafik" if p.get("hasGraph") else "",
            "Tabel" if p.get("hasTable") else ""
        ])),
        "jumlah_kata": p.get("jumlah_kata", 200),
        "pokok_soal": "",  # Will be filled after AI generation
        "kunci": "",       # Will be filled after AI generation
        "pengecoh": p.get("distractors", 3),
        "penjelasan": "",  # Will be filled after AI generation
        "indikator": p.get("indikator", "")
    }
    _record_database_transaction("Generate Attempt", "questions", 0, json.dumps(transaksi_details, ensure_ascii=False))
    _sync_management_workbook({"Transaksi"})

    config = get_config()
    api_key = config["api_key"]
    if not api_key:
        result = fallback_generate(p)
        result["generation_mode"] = "demo"
        return jsonify(result)

    provider = config["provider"]
    base_url = config["base_url"]
    if provider == "gemini" or "generativelanguage" in base_url.lower():
        base_url = "https://generativelanguage.googleapis.com/v1beta/openai/"
    elif base_url and not base_url.endswith("/"):
        base_url += "/"
    model = str(p.get("model", config["model"] or "gemini-3.8-flash")).strip()
    p["model"] = model

    try:
        client = openai.OpenAI(api_key=api_key, base_url=base_url)
        result = call_ai(p, client, model)
        result["generation_mode"] = "ai"
        return jsonify(result)
    except openai.APIStatusError as e:
        app.logger.error(f"AI API status error: {e.status_code}: {e}")
        if e.status_code == 404:
            return jsonify(error="Model tidak ditemukan. Periksa nama model di pengaturan."), 502
        messages = {
            400: "Provider menolak permintaan. Periksa model dan konfigurasi provider.",
            401: "API key ditolak. Periksa key di environment variable.",
            403: "Akses ditolak. Periksa izin akun atau akses ke model.",
            429: "Kuota atau batas permintaan tercapai. Periksa billing dan limit akun.",
        }
        message = messages.get(e.status_code, "Provider AI tidak tersedia. Coba lagi nanti.")
        return jsonify(error=message), 502
    except openai.APIConnectionError:
        app.logger.error("AI connection error")
        return jsonify(error="Tidak dapat terhubung ke provider AI. Periksa Base URL dan koneksi internet."), 502
    except json.JSONDecodeError as e:
        app.logger.error(f"JSON decode error: {e}")
        return jsonify(error="Respons provider tidak valid. Coba lagi."), 502
    except (KeyError, IndexError, TypeError) as e:
        app.logger.error(f"Response structure error: {type(e).__name__}: {e}")
        return jsonify(error="Struktur respons provider tidak lengkap. Coba lagi."), 502
    except openai.OpenAIError as e:
        app.logger.error(f"OpenAI error: {e}")
        return jsonify(error="Permintaan ke provider AI gagal. Periksa konfigurasi."), 502
    except RuntimeError as e:
        app.logger.error(f"Runtime error: {e}")
        return jsonify(error=f"Gagal memproses respons AI: {str(e)[:200]}"), 502
    except Exception as e:
        app.logger.exception("Unexpected error in generate")
        return jsonify(error="Terjadi kesalahan internal. Coba lagi nanti."), 500

@app.get("/api/questions")
@limiter.limit("60 per minute")
def list_questions():
    with connect() as db:
        rows = db.execute("SELECT * FROM questions ORDER BY id DESC LIMIT 200").fetchall()
    out = []
    for r in rows:
        item = dict(r)
        item["options"] = json.loads(item.pop("options_json") or "[]")
        out.append(item)
    return jsonify(out)

@app.post("/api/questions")
def save_question():
    if not session.get("user_id"):
        return jsonify(error="Login diperlukan untuk menyimpan soal."), 401
    p = request.get_json(force=True)
    fields = ["jenjang","mata_pelajaran","kelas","kurikulum","materi","submateri","kompetensi","subkompetensi","level_kognitif","konteks","jenis_soal","tipe_soal","indikator","stimulus","pokok_soal","answer","explanation","body"]
    vals = [p.get(k, "") for k in fields]
    opts = json.dumps(p.get("options", []), ensure_ascii=False)
    with connect() as db:
        cur = db.execute("""INSERT INTO questions
        (jenjang,mata_pelajaran,kelas,kurikulum,materi,submateri,kompetensi,subkompetensi,level_kognitif,konteks,jenis_soal,tipe_soal,indikator,stimulus,pokok_soal,answer,explanation,body,options_json,distractors)
        VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""", (*vals, opts, int(p.get("distractors", 3) or 3)))

    # Record transaction with full form data matching Excel columns
    transaksi_details = {
        "kurikulum": p.get("kurikulum", ""),
        "jenjang": p.get("jenjang", ""),
        "kelas_fase": p.get("kelas", ""),
        "mata_pelajaran": p.get("mata_pelajaran", ""),
        "elemen": p.get("materi", ""),
        "sub_elemen": p.get("submateri", ""),
        "capaian_pembelajaran": p.get("kompetensi", ""),
        "level_kognitif": p.get("level_kognitif", ""),
        "kko": p.get("kko", ""),
        "konteks": p.get("konteks", ""),
        "jenis_soal": p.get("jenis_soal", ""),
        "stimulus": p.get("stimulus", ""),
        "gambar_grafik_tabel": ", ".join(filter(None, [
            "Gambar" if p.get("hasImage") else "",
            "Grafik" if p.get("hasGraph") else "",
            "Tabel" if p.get("hasTable") else ""
        ])),
        "jumlah_kata": p.get("jumlah_kata", 200),
        "pokok_soal": p.get("pokok_soal", ""),
        "kunci": p.get("answer", ""),
        "pengecoh": p.get("distractors", 3),
        "penjelasan": p.get("explanation", ""),
        "indikator": p.get("indikator", "")
    }
    _record_database_transaction("Simpan soal", "questions", cur.lastrowid, json.dumps(transaksi_details, ensure_ascii=False))
    _sync_management_workbook({"Opsi & Kunci", "Transaksi"})
    return jsonify(id=cur.lastrowid, ok=True), 201


# ==========================================================
# ENDPOINT KELOLA PENGGUNA (ADMIN PANEL)
# ==========================================================
@app.get("/api/users")
def list_users():
    if not session.get("user_id"):
        return jsonify(error="Login diperlukan."), 401
    with connect() as db:
        rows = db.execute(
            "SELECT id, username, email, nama_lengkap, nomor_telepon, role, is_active, created_at, last_access, updated_at FROM users ORDER BY id DESC"
        ).fetchall()
    return jsonify([dict(r) for r in rows])


@app.post("/api/users")
def create_user():
    if not session.get("user_id") or session.get("role") != "admin":
        return jsonify(error="Akses admin diperlukan."), 403
    p = request.get_json(force=True)
    if not isinstance(p, dict):
        return jsonify(error="Body harus JSON object."), 400
    username = str(p.get("username", "")).strip()
    password = str(p.get("password", "")).strip()
    role = str(p.get("role", "user")).strip()
    email = str(p.get("email", "")).strip()
    nama_lengkap = str(p.get("nama_lengkap", "")).strip()
    nomor_telepon = str(p.get("nomor_telepon", "")).strip()
    is_active = int(p.get("is_active", 1))
    if not username:
        return jsonify(error="Username wajib diisi."), 400
    if not password:
        return jsonify(error="Password wajib diisi."), 400
    if role not in ("admin", "user"):
        role = "user"
    if is_active not in (0, 1):
        is_active = 1
    try:
        with connect() as db:
            cur = db.execute(
                "INSERT INTO users(username, password, role, email, nama_lengkap, nomor_telepon, is_active, updated_at) VALUES(?, ?, ?, ?, ?, ?, ?, datetime('now'))",
                (username, password, role, email, nama_lengkap, nomor_telepon, is_active),
            )
        return jsonify(
            id=cur.lastrowid, username=username, role=role, email=email,
            nama_lengkap=nama_lengkap, nomor_telepon=nomor_telepon, is_active=is_active,
        ), 201
    except sqlite3.IntegrityError:
        return jsonify(error="Username sudah terdaftar."), 409


@app.delete("/api/users/<int:user_id>")
def delete_user(user_id):
    if not session.get("user_id") or session.get("role") != "admin":
        return jsonify(error="Akses admin diperlukan."), 403
    with connect() as db:
        cur = db.execute("DELETE FROM users WHERE id=?", (user_id,))
        if cur.rowcount == 0:
            return jsonify(error="User tidak ditemukan."), 404
    return jsonify(ok=True)


@app.get("/api/access-logs")
def list_access_logs():
    if not session.get("user_id") or session.get("role") != "admin":
        return jsonify(error="Akses admin diperlukan."), 403
    with connect() as db:
        rows = db.execute(
            """SELECT al.id, al.ip_address, al.path, al.accessed_at, u.username
               FROM access_logs al
               LEFT JOIN users u ON al.user_id = u.id
               ORDER BY al.id DESC LIMIT 100"""
        ).fetchall()
    return jsonify([dict(r) for r in rows])


@app.get("/api/export")
def export_questions():
    with connect() as db:
        rows = db.execute("SELECT * FROM questions ORDER BY id").fetchall()
    data = []
    for r in rows:
        item = dict(r)
        item["options"] = json.loads(item.pop("options_json") or "[]")
        data.append(item)
    return jsonify(data)

@app.get("/api/export/docx")
def export_docx():
    try:
        from docx import Document
    except ImportError:
        return jsonify(error="Paket python-docx belum terpasang. Jalankan: pip install python-docx"), 500
    document = Document()
    document.add_heading("Bank Soal - Pengembangan Instrumen (Pengen)", 0)
    with connect() as db:
        rows = db.execute("SELECT * FROM questions ORDER BY id").fetchall()
    if not rows:
        document.add_paragraph("Belum ada soal yang tersimpan.")
    for index, row in enumerate(rows, 1):
        q = dict(row)
        document.add_heading(f"Soal {index}", level=1)
        meta = [f"Jenjang: {q.get('jenjang') or '-'}", f"Mata Pelajaran: {q.get('mata_pelajaran') or '-'}", f"Kelas: {q.get('kelas') or '-'}", f"Kurikulum: {q.get('kurikulum') or '-'}", f"Materi: {q.get('materi') or '-'}", f"Level Kognitif: {q.get('level_kognitif') or '-'}", f"Indikator: {q.get('indikator') or '-'}"]
        document.add_paragraph(" | ".join(meta))
        if q.get("stimulus"): document.add_paragraph("Stimulus: " + q["stimulus"])
        document.add_paragraph("Pokok Soal: " + (q.get("pokok_soal") or ""))
        options = json.loads(q.get("options_json") or "[]")
        for option in options: document.add_paragraph(str(option), style="List Bullet")
        document.add_paragraph("Kunci Jawaban: " + (q.get("answer") or "-"))
        if q.get("explanation"): document.add_paragraph("Penjelasan: " + q["explanation"])
    output = ROOT / "bank-soal-pengen.docx"
    document.save(str(output))
    return send_file(output, as_attachment=True, download_name="bank-soal-pengen.docx", mimetype="application/vnd.openxmlformats-officedocument.wordprocessingml.document")

if __name__ == "__main__":
    import os
    port = int(os.environ.get("PORT", 5000))
    app.run(host="0.0.0.0", port=port, debug=False, use_reloader=False)
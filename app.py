import ipaddress, json, os, socket, sqlite3
from urllib.parse import urlsplit
from pathlib import Path
from flask import Flask, request, jsonify, render_template, send_file
import openai

ROOT = Path(__file__).resolve().parent
DB_PATH = ROOT / "soal_ai.db"
app = Flask(__name__)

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

init_db()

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
    base_url = os.getenv("AI_BASE_URL", "https://api.openai.com/v1").strip()
    if base_url and not base_url.endswith("/"):
        base_url = base_url + "/"
    return jsonify(
        ai_configured=bool(os.getenv("AI_API_KEY", "").strip()),
        provider=provider,
        base_url=base_url,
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

    api_key = str(payload.get("api_key", "")).strip()
    if api_key:
        os.environ["AI_API_KEY"] = api_key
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
        rows = db.execute("SELECT id,category,name,parent_id FROM taxonomy ORDER BY category,name").fetchall()
    data = {}
    for row in rows:
        data.setdefault(row["category"], []).append(dict(row))
    return jsonify(data)

@app.post("/api/taxonomy")
def add_taxonomy():
    payload = request.get_json(force=True)
    category = str(payload.get("category", "")).strip()
    name = str(payload.get("name", "")).strip()
    parent_id = payload.get("parent_id")
    allowed = set(SEED) | {"indikator"}
    if category not in allowed or not name:
        return jsonify(error="Kategori atau nama tidak valid."), 400
    try:
        with connect() as db:
            cur = db.execute("INSERT INTO taxonomy(category,name,parent_id) VALUES(?,?,?)",
                             (category, name, parent_id))
            item = {"id": cur.lastrowid, "category": category, "name": name, "parent_id": parent_id}
        return jsonify(item), 201
    except sqlite3.IntegrityError:
        return jsonify(error="Item tersebut sudah ada."), 409

@app.delete("/api/taxonomy/<int:item_id>")
def delete_taxonomy(item_id):
    with connect() as db:
        row = db.execute("SELECT id FROM taxonomy WHERE id=?", (item_id,)).fetchone()
        if not row:
            return jsonify(error="Item tidak ditemukan."), 404
        db.execute("DELETE FROM taxonomy WHERE id=?", (item_id,))
    return jsonify(ok=True)

# ==========================================================
# ENDPOINT DATA KURIKULUM MERDEKA & TAKSONOMI BLOOM (EXCEL)
# ==========================================================
@app.get("/api/kurikulum/jenjang")
def get_kurikulum_jenjang():
    with connect() as db:
        rows = db.execute("SELECT DISTINCT jenjang FROM kurikulum_merdeka ORDER BY jenjang").fetchall()
    return jsonify([r["jenjang"] for r in rows])

@app.get("/api/kurikulum/kelas")
def get_kurikulum_kelas():
    jenjang = request.args.get("jenjang", "").strip()
    with connect() as db:
        rows = db.execute(
            "SELECT DISTINCT kelas_fase FROM kurikulum_merdeka WHERE jenjang = ? ORDER BY id",
            (jenjang,)
        ).fetchall()
    return jsonify([r["kelas_fase"] for r in rows])

@app.get("/api/kurikulum/mapel")
def get_kurikulum_mapel():
    jenjang = request.args.get("jenjang", "").strip()
    kelas = request.args.get("kelas", "").strip()
    with connect() as db:
        rows = db.execute(
            "SELECT DISTINCT mata_pelajaran FROM kurikulum_merdeka WHERE jenjang = ? AND kelas_fase = ? ORDER BY mata_pelajaran",
            (jenjang, kelas)
        ).fetchall()
    return jsonify([r["mata_pelajaran"] for r in rows])

@app.get("/api/kurikulum/cp")
def get_kurikulum_cp():
    jenjang = request.args.get("jenjang", "").strip()
    kelas = request.args.get("kelas", "").strip()
    mapel = request.args.get("mapel", "").strip()
    with connect() as db:
        rows = db.execute(
            "SELECT id, elemen, sub_elemen, capaian_pembelajaran FROM kurikulum_merdeka WHERE jenjang = ? AND kelas_fase = ? AND mata_pelajaran = ?",
            (jenjang, kelas, mapel)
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
def generate():
    p = request.get_json(force=True)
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
        if e.status_code == 404:
            detail = e.body
            if isinstance(detail, dict):
                detail = detail.get("error", detail)
                if isinstance(detail, dict):
                    detail = detail.get("message", detail)
            detail = str(detail or e.message)[:600]
            label = "Gemini" if provider == "gemini" or "generativelanguage" in base_url.lower() else "Provider AI"
            return jsonify(error=f"{label} mengembalikan HTTP 404: {detail}"), 502
        messages = {
            400: "Provider menolak permintaan. Periksa model dan konfigurasi provider.",
            401: "API key ditolak (HTTP 401). Periksa key yang dimasukkan.",
            403: "Akses ditolak (HTTP 403). Periksa izin akun atau akses ke model.",
            429: "Kuota atau batas permintaan tercapai (HTTP 429). Periksa billing dan limit akun.",
        }
        message = messages.get(e.status_code, f"Provider AI merespons HTTP {e.status_code}. Periksa konfigurasi dan coba lagi.")
        return jsonify(error=message), 502
    except openai.APIConnectionError:
        return jsonify(error="Tidak dapat terhubung ke provider AI. Periksa Base URL dan koneksi internet."), 502
    except json.JSONDecodeError as e:
        excerpt = e.doc[max(0, e.pos - 80):e.pos + 180].replace(api_key, "[redacted]").strip()
        detail = f"{e.msg} pada posisi {e.pos}"
        if excerpt:
            detail += f"; cuplikan respons: {excerpt}"
        return jsonify(error=f"Body respons provider bukan JSON: {detail}"), 502
    except (KeyError, IndexError, TypeError) as e:
        return jsonify(error=f"Struktur respons provider tidak lengkap ({type(e).__name__})."), 502
    except openai.OpenAIError:
        return jsonify(error="Permintaan ke provider AI gagal. Periksa provider, model, dan konfigurasi."), 502
    except RuntimeError as e:
        detail = str(e).replace(api_key, "[redacted]")[:500]
        return jsonify(error=detail), 502
    except Exception as e:
        detail = str(e).replace(api_key, "[redacted]")[:500]
        return jsonify(error=f"AI gagal ({type(e).__name__}): {detail}"), 502

@app.get("/api/questions")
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
    p = request.get_json(force=True)
    fields = ["jenjang","mata_pelajaran","kelas","kurikulum","materi","submateri","kompetensi","subkompetensi","level_kognitif","konteks","jenis_soal","tipe_soal","indikator","stimulus","pokok_soal","answer","explanation","body"]
    vals = [p.get(k, "") for k in fields]
    opts = json.dumps(p.get("options", []), ensure_ascii=False)
    with connect() as db:
        cur = db.execute("""INSERT INTO questions
        (jenjang,mata_pelajaran,kelas,kurikulum,materi,submateri,kompetensi,subkompetensi,level_kognitif,konteks,jenis_soal,tipe_soal,indikator,stimulus,pokok_soal,answer,explanation,body,options_json,distractors)
        VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""", (*vals, opts, int(p.get("distractors", 3) or 3)))
    return jsonify(id=cur.lastrowid, ok=True), 201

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
    app.run(host="0.0.0.0", port=5000, debug=False)
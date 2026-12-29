"""
Excel Database Manager Module for Generator Soal AI (PENGEN)
Integrates Excel files (.xlsx) directly as a database for the web application.
"""

import os
import sqlite3
import json
from pathlib import Path
from datetime import datetime
import pandas as pd
import openpyxl

ROOT = Path(__file__).resolve().parent
DB_PATH = ROOT / "soal_ai.db"
EXCEL_KM_PATH = ROOT / "final kurikulum merdeka.xlsx"
EXCEL_KKO_PATH = ROOT / "level kognitif.xlsx"
EXCEL_BANK_SOAL_PATH = ROOT / "bank_soal_database.xlsx"
_LAST_KM_MTIME = None


def ensure_excel_synced(db_path=DB_PATH):
    """Re-sync SQLite from final kurikulum merdeka.xlsx if the workbook changed on disk."""
    global _LAST_KM_MTIME
    if not os.path.exists(EXCEL_KM_PATH):
        return
    mtime = os.path.getmtime(EXCEL_KM_PATH)
    if _LAST_KM_MTIME is None or mtime != _LAST_KM_MTIME:
        auto_seed_from_excel(db_path)

def auto_seed_from_excel(db_path=DB_PATH):
    """
    Synchronizes curriculum and cognitive-level tables from Excel when needed.
    """
    if not os.path.exists(db_path):
        conn = sqlite3.connect(db_path)
        conn.close()

    conn = sqlite3.connect(db_path)
    cursor = conn.cursor()

    # Keep curriculum rows and IDs aligned with the source workbook.
    cursor.execute("SELECT name FROM sqlite_master WHERE type='table' AND name='kurikulum_merdeka'")
    km_table_exists = cursor.fetchone() is not None

    if os.path.exists(EXCEL_KM_PATH):
        print(f"[Excel Database] Auto-seeding kurikulum_merdeka from {EXCEL_KM_PATH.name}...")
        df_raw = pd.read_excel(
            EXCEL_KM_PATH,
            sheet_name='Kelas Terpisah'
        )
        df_km = _normalize_km_dataframe(df_raw)
        df_km.index.name = 'id'

        current_df = None
        if km_table_exists:
            cols_info = {
                r[1] for r in cursor.execute("PRAGMA table_info(kurikulum_merdeka)").fetchall()
            }
            if {'kurikulum', 'sub_cp_kompetensi'}.issubset(cols_info):
                current_df = pd.read_sql_query(
                    """SELECT id, kurikulum, jenjang, kelas_fase, mata_pelajaran, elemen,
                              sub_elemen, capaian_pembelajaran, sub_cp_kompetensi
                       FROM kurikulum_merdeka ORDER BY id""",
                    conn
                )
        if current_df is None or not df_km.reset_index().equals(current_df):
            df_km.to_sql('kurikulum_merdeka', conn, if_exists='replace', index=True, index_label='id')
            print(f"[Excel Database] Synchronized {len(df_km)} rows into 'kurikulum_merdeka'.")
        else:
            print(f"[Excel Database] 'kurikulum_merdeka' already matches the workbook ({len(df_km)} rows).")
        cursor.execute("CREATE INDEX IF NOT EXISTS idx_km_filter ON kurikulum_merdeka (jenjang, kelas_fase, mata_pelajaran);")
        conn.commit()
        global _LAST_KM_MTIME
        _LAST_KM_MTIME = os.path.getmtime(EXCEL_KM_PATH)

    # Check if daftar_kko table exists and has data
    cursor.execute("SELECT name FROM sqlite_master WHERE type='table' AND name='daftar_kko'")
    kko_table_exists = cursor.fetchone()
    kko_count = 0
    if kko_table_exists:
        cursor.execute("SELECT COUNT(*) FROM daftar_kko")
        kko_count = cursor.fetchone()[0]

    if (not kko_table_exists or kko_count == 0) and os.path.exists(EXCEL_KKO_PATH):
        print(f"[Excel Database] Auto-seeding level kognitif from {EXCEL_KKO_PATH.name}...")
        df_kko = pd.read_excel(EXCEL_KKO_PATH, sheet_name='Lembar3')
        df_kko = df_kko.dropna(how='all', axis=1).dropna(how='all', axis=0)
        df_kko.columns = ['level', 'tingkatan_kognitif', 'kko']
        df_kko.to_sql('daftar_kko', conn, if_exists='replace', index=True, index_label='id')

        df_lk = pd.read_excel(EXCEL_KKO_PATH, sheet_name='Lembar1', header=1)
        df_lk = df_lk.dropna(how='all', axis=1).dropna(how='all', axis=0)
        df_lk.columns = ['no', 'level', 'kategori_kognitif', 'kko_gabungan', 'contoh_indikator']
        df_lk.to_sql('taksonomi_bloom', conn, if_exists='replace', index=False)

        cursor.execute("CREATE INDEX IF NOT EXISTS idx_kko_level ON daftar_kko (level);")
        conn.commit()
        print("[Excel Database] Successfully imported level kognitif data.")

    conn.close()

def sync_taxonomy_from_kurikulum(db_path=DB_PATH):
    """
    Menarik nilai unik dari tabel kurikulum_merdeka (yang berasal dari Excel)
    dan menyisipkannya ke tabel taxonomy agar dropdown taksonomi (materi,
    submateri, mata_pelajaran, jenis_soal, dll.) terpopulasi dari data Excel,
    bukan hanya dari SEED hardcoded.
    """
    if not os.path.exists(db_path):
        return False, "Database tidak ditemukan."

    conn = sqlite3.connect(db_path)
    cursor = conn.cursor()

    # Pastikan tabel kurikulum_merdeka ada dan berisi data
    cursor.execute("SELECT name FROM sqlite_master WHERE type='table' AND name='kurikulum_merdeka'")
    if cursor.fetchone() is None:
        conn.close()
        return False, "Tabel kurikulum_merdeka tidak ditemukan. Jalankan auto_seed_from_excel terlebih dahulu."

    cursor.execute("SELECT COUNT(*) FROM kurikulum_merdeka")
    km_count = cursor.fetchone()[0]
    if km_count == 0:
        conn.close()
        return False, "Tabel kurikulum_merdeka kosong."

    # Ambil nilai unik dari kolom-kolom yang relevan untuk taksonomi
    extracted = {}

    # jenjang
    rows = cursor.execute("SELECT DISTINCT jenjang FROM kurikulum_merdeka WHERE jenjang IS NOT NULL AND jenjang != '' ORDER BY jenjang").fetchall()
    extracted["jenjang"] = [r[0] for r in rows]

    # kelas (kelas_fase)
    rows = cursor.execute("SELECT DISTINCT kelas_fase FROM kurikulum_merdeka WHERE kelas_fase IS NOT NULL AND kelas_fase != '' ORDER BY kelas_fase").fetchall()
    extracted["kelas"] = [r[0] for r in rows]

    # mata_pelajaran
    rows = cursor.execute("SELECT DISTINCT mata_pelajaran FROM kurikulum_merdeka WHERE mata_pelajaran IS NOT NULL AND mata_pelajaran != '' ORDER BY mata_pelajaran").fetchall()
    extracted["mata_pelajaran"] = [r[0] for r in rows]

    # materi (elemen)
    rows = cursor.execute("SELECT DISTINCT elemen FROM kurikulum_merdeka WHERE elemen IS NOT NULL AND elemen != '' AND elemen != '-' ORDER BY elemen").fetchall()
    extracted["materi"] = [r[0] for r in rows]

    # submateri (sub_elemen)
    rows = cursor.execute("SELECT DISTINCT sub_elemen FROM kurikulum_merdeka WHERE sub_elemen IS NOT NULL AND sub_elemen != '' AND sub_elemen != '-' ORDER BY sub_elemen").fetchall()
    extracted["submateri"] = [r[0] for r in rows]

    # Sisipkan ke tabel taxonomy (INSERT OR IGNORE agar tidak duplikat)
    for category, names in extracted.items():
        for name in names:
            cursor.execute(
                "INSERT OR IGNORE INTO taxonomy(category, name, parent_id) VALUES(?, ?, NULL)",
                (category, name),
            )

    conn.commit()
    conn.close()
    total = sum(len(v) for v in extracted.values())
    return True, f"Disinkronkan {total} item taksonomi dari data kurikulum Excel ke tabel taxonomy."


def sync_excel_sheets(sheets, workbook_path=EXCEL_KM_PATH):
    """Write managed database views to named sheets without changing other sheets."""
    if not os.path.exists(workbook_path):
        raise FileNotFoundError(f"Workbook Excel tidak ditemukan: {workbook_path}")

    workbook = openpyxl.load_workbook(workbook_path)
    for sheet_name, (headers, rows) in sheets.items():
        worksheet = workbook[sheet_name] if sheet_name in workbook.sheetnames else workbook.create_sheet(sheet_name)
        if worksheet.max_row:
            worksheet.delete_rows(1, worksheet.max_row)
        worksheet.append(headers)
        for row in rows:
            worksheet.append(row)
        worksheet.freeze_panes = "A2"
        worksheet.auto_filter.ref = worksheet.dimensions
        for cell in worksheet[1]:
            cell.font = openpyxl.styles.Font(bold=True)

    workbook.save(workbook_path)


def get_excel_status(db_path=DB_PATH):
    """
    Returns statistics and metadata about the connected Excel database.
    """
    km_exists = os.path.exists(EXCEL_KM_PATH)
    km_size = f"{os.path.getsize(EXCEL_KM_PATH) / (1024*1024):.2f} MB" if km_exists else "0 MB"
    km_mtime = datetime.fromtimestamp(os.path.getmtime(EXCEL_KM_PATH)).strftime("%Y-%m-%d %H:%M:%S") if km_exists else "-"

    bank_soal_excel_exists = os.path.exists(EXCEL_BANK_SOAL_PATH)
    bank_soal_size = f"{os.path.getsize(EXCEL_BANK_SOAL_PATH) / 1024:.1f} KB" if bank_soal_excel_exists else "0 KB"

    km_rows = 0
    kko_rows = 0
    questions_rows = 0

    if os.path.exists(db_path):
        conn = sqlite3.connect(db_path)
        try:
            cursor = conn.cursor()
            tables = {
                r[0]
                for r in cursor.execute(
                    "SELECT name FROM sqlite_master WHERE type='table'"
                ).fetchall()
            }
            if "kurikulum_merdeka" in tables:
                km_rows = cursor.execute(
                    "SELECT COUNT(*) FROM kurikulum_merdeka"
                ).fetchone()[0]
            if "daftar_kko" in tables:
                kko_rows = cursor.execute("SELECT COUNT(*) FROM daftar_kko").fetchone()[0]
            if "questions" in tables:
                questions_rows = cursor.execute("SELECT COUNT(*) FROM questions").fetchone()[0]
        finally:
            conn.close()

    return {
        "km_excel_file": EXCEL_KM_PATH.name,
        "km_excel_exists": km_exists,
        "km_excel_size": km_size,
        "km_excel_mtime": km_mtime,
        "bank_soal_excel_exists": bank_soal_excel_exists,
        "bank_soal_excel_size": bank_soal_size,
        "kurikulum_rows": km_rows,
        "kko_rows": kko_rows,
        "questions_rows": questions_rows,
        "database_type": "Excel + SQLite Hybrid Engine"
    }

def import_excel_file(file_path_or_stream, target_type='auto', db_path=DB_PATH):
    """
    Imports an uploaded Excel file (.xlsx) into the database.
    Supports auto-detecting or target_type = 'kurikulum' | 'kko' | 'questions'
    """
    excel_file = pd.ExcelFile(file_path_or_stream)
    sheet_names = excel_file.sheet_names

    conn = sqlite3.connect(db_path)
    cursor = conn.cursor()
    imported_summary = []

    for sheet in sheet_names:
        df = pd.read_excel(excel_file, sheet_name=sheet)
        df = df.dropna(how='all')
        if df.empty:
            continue

        cols_lower = [str(c).strip().lower() for c in df.columns]

        # Detect Kurikulum Merdeka
        is_km = target_type == 'kurikulum' or any('capaian' in c or 'elemen' in c or 'kelas_fase' in c for c in cols_lower)
        # Detect KKO
        is_kko = target_type == 'kko' or ('kko' in cols_lower and 'level' in cols_lower)
        # Detect Questions
        is_questions = target_type == 'questions' or ('pokok_soal' in cols_lower or ('materi' in cols_lower and 'jawaban' in cols_lower))

        if is_km:
            if len(df.columns) >= 6:
                df_km = df.iloc[:, :6].copy()
                df_km.columns = [
                    'jenjang',
                    'kelas_fase',
                    'mata_pelajaran',
                    'elemen',
                    'sub_elemen',
                    'capaian_pembelajaran'
                ]
                df_km.to_sql('kurikulum_merdeka', conn, if_exists='replace', index=True, index_label='id')
                cursor.execute("CREATE INDEX IF NOT EXISTS idx_km_filter ON kurikulum_merdeka (jenjang, kelas_fase, mata_pelajaran);")
                conn.commit()
                imported_summary.append(f"Berhasil mengimpor {len(df_km)} baris ke 'kurikulum_merdeka' dari sheet '{sheet}'")

        elif is_kko:
            df_kko = df.dropna(how='all', axis=1)
            if len(df_kko.columns) >= 3:
                df_kko = df_kko.iloc[:, :3]
                df_kko.columns = ['level', 'tingkatan_kognitif', 'kko']
                df_kko.to_sql('daftar_kko', conn, if_exists='replace', index=True, index_label='id')
                cursor.execute("CREATE INDEX IF NOT EXISTS idx_kko_level ON daftar_kko (level);")
                conn.commit()
                imported_summary.append(f"Berhasil mengimpor {len(df_kko)} baris ke 'daftar_kko' dari sheet '{sheet}'")

        elif is_questions:
            count = 0
            for _, row in df.iterrows():
                materi = str(row.get('materi', row.get('Materi', '')) or '')
                submateri = str(row.get('submateri', row.get('Sub Materi', '')) or '')
                pokok_soal = str(row.get('pokok_soal', row.get('Pokok Soal', '')) or '')
                if not pokok_soal and not materi:
                    continue

                opts = []
                for opt_key in ['opsi_a', 'opsi_b', 'opsi_c', 'opsi_d', 'Opsi A', 'Opsi B', 'Opsi C', 'Opsi D']:
                    if opt_key in row and pd.notna(row[opt_key]):
                        opts.append(str(row[opt_key]))

                opts_json = json.dumps(opts, ensure_ascii=False) if opts else str(row.get('options_json', '[]'))

                cursor.execute("""
                    INSERT INTO questions (
                        jenjang, mata_pelajaran, kelas, kurikulum, materi, submateri,
                        kompetensi, subkompetensi, level_kognitif, konteks, jenis_soal,
                        tipe_soal, indikator, stimulus, pokok_soal, answer, explanation, body, options_json
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """, (
                    str(row.get('jenjang', '') or ''),
                    str(row.get('mata_pelajaran', '') or ''),
                    str(row.get('kelas', '') or ''),
                    str(row.get('kurikulum', '') or ''),
                    materi,
                    submateri,
                    str(row.get('kompetensi', '') or ''),
                    str(row.get('subkompetensi', '') or ''),
                    str(row.get('level_kognitif', '') or ''),
                    str(row.get('konteks', '') or ''),
                    str(row.get('jenis_soal', 'Pilihan ganda') or ''),
                    str(row.get('tipe_soal', '') or ''),
                    str(row.get('indikator', '') or ''),
                    str(row.get('stimulus', '') or ''),
                    pokok_soal,
                    str(row.get('answer', row.get('kunci_jawaban', '')) or ''),
                    str(row.get('explanation', row.get('penjelasan', '')) or ''),
                    str(row.get('body', '') or ''),
                    opts_json
                ))
                count += 1
            conn.commit()
            if count > 0:
                imported_summary.append(f"Berhasil mengimpor {count} soal ke tabel 'questions' dari sheet '{sheet}'")

    conn.close()
    if not imported_summary:
        return False, "Tidak ada data yang dikenali dari file Excel. Pastikan format kolom sesuai."
    return True, "; ".join(imported_summary)


def _normalize_km_dataframe(df_raw):
    """Normalize a curriculum DataFrame to include kurikulum and sub_cp_kompetensi."""
    if len(df_raw.columns) < 6:
        raise ValueError("Sheet 'Kelas Terpisah' must contain at least 6 columns.")

    col_map = {str(c).strip().lower(): c for c in df_raw.columns}
    base_cols = df_raw.iloc[:, :6]
    df_out = pd.DataFrame(
        {
            'jenjang': base_cols.iloc[:, 0].fillna('').astype(str),
            'kelas_fase': base_cols.iloc[:, 1].fillna('').astype(str),
            'mata_pelajaran': base_cols.iloc[:, 2].fillna('').astype(str),
            'elemen': base_cols.iloc[:, 3].fillna('').astype(str),
            'sub_elemen': base_cols.iloc[:, 4].fillna('').astype(str),
            'capaian_pembelajaran': base_cols.iloc[:, 5].fillna('').astype(str),
        }
    )

    if 'kurikulum' in col_map:
        df_out.insert(
            0,
            'kurikulum',
            df_raw[col_map['kurikulum']].fillna('merdeka belajar').astype(str).replace('', 'merdeka belajar'),
        )
    else:
        df_out.insert(0, 'kurikulum', 'merdeka belajar')

    sub_cp_col = next(
        (col_map[k] for k in col_map if 'sub-capaian' in k or 'sub_cp' in k or 'kompetensi' in k),
        None
    )
    if sub_cp_col is not None:
        df_out['sub_cp_kompetensi'] = df_raw[sub_cp_col].fillna('').astype(str)
    else:
        df_out['sub_cp_kompetensi'] = ''

    return df_out


def _sync_km_row_to_excel(action, row_id=None, data=None):
    """Sync add/update/delete operation on kurikulum_merdeka back to final kurikulum merdeka.xlsx."""
    if not os.path.exists(EXCEL_KM_PATH):
        return

    wb = openpyxl.load_workbook(EXCEL_KM_PATH)
    active_sheet = wb.active
    sheet_name = (
        'Kelas Terpisah'
        if 'Kelas Terpisah' in wb.sheetnames
        else active_sheet.title if active_sheet is not None else wb.sheetnames[0]
    )
    ws = wb[sheet_name]

    headers = [str(ws.cell(1, c).value or '').strip().lower() for c in range(1, ws.max_column + 1)]
    kurikulum_col = next((i + 1 for i, h in enumerate(headers) if h == 'kurikulum'), None)
    sub_cp_col = next(
        (i + 1 for i, h in enumerate(headers) if 'sub-capaian' in h or 'sub_cp' in h or 'kompetensi' in h),
        None
    )

    if action in ('add', 'update'):
        if kurikulum_col is None:
            kurikulum_col = ws.max_column + 1
            ws.cell(1, kurikulum_col, 'Kurikulum')
        if sub_cp_col is None:
            sub_cp_col = ws.max_column + 1
            ws.cell(1, sub_cp_col, 'sub-Capaian Pembelajaran (CP)-kompetensi')

    if action == 'add' and data is not None:
        assert kurikulum_col is not None and sub_cp_col is not None
        target_row = ws.max_row + 1
        ws.cell(target_row, 1, data['jenjang'])
        ws.cell(target_row, 2, data['kelas_fase'])
        ws.cell(target_row, 3, data['mata_pelajaran'])
        ws.cell(target_row, 4, data['elemen'])
        ws.cell(target_row, 5, data['sub_elemen'])
        ws.cell(target_row, 6, data['capaian_pembelajaran'])
        ws.cell(target_row, kurikulum_col, data['kurikulum'])
        ws.cell(target_row, sub_cp_col, data['sub_cp_kompetensi'])
    elif action == 'update' and data is not None and row_id is not None:
        assert kurikulum_col is not None and sub_cp_col is not None
        excel_row = int(row_id) + 2
        if 2 <= excel_row <= ws.max_row:
            ws.cell(excel_row, 1, data['jenjang'])
            ws.cell(excel_row, 2, data['kelas_fase'])
            ws.cell(excel_row, 3, data['mata_pelajaran'])
            ws.cell(excel_row, 4, data['elemen'])
            ws.cell(excel_row, 5, data['sub_elemen'])
            ws.cell(excel_row, 6, data['capaian_pembelajaran'])
            ws.cell(excel_row, kurikulum_col, data['kurikulum'])
            ws.cell(excel_row, sub_cp_col, data['sub_cp_kompetensi'])
    elif action == 'delete' and row_id is not None:
        excel_row = int(row_id) + 2
        if 2 <= excel_row <= ws.max_row:
            ws.delete_rows(excel_row, 1)

    wb.save(EXCEL_KM_PATH)
    global _LAST_KM_MTIME
    _LAST_KM_MTIME = os.path.getmtime(EXCEL_KM_PATH)


def add_kurikulum_row(payload, db_path=DB_PATH):
    """Insert a new curriculum row into SQLite and final kurikulum merdeka.xlsx."""
    data = {
        'kurikulum': str(payload.get('kurikulum') or 'merdeka belajar').strip() or 'merdeka belajar',
        'jenjang': str(payload.get('jenjang') or '').strip(),
        'kelas_fase': str(payload.get('kelas_fase') or '').strip(),
        'mata_pelajaran': str(payload.get('mata_pelajaran') or '').strip(),
        'elemen': str(payload.get('elemen') or '').strip(),
        'sub_elemen': str(payload.get('sub_elemen') or '-').strip() or '-',
        'capaian_pembelajaran': str(payload.get('capaian_pembelajaran') or '').strip(),
        'sub_cp_kompetensi': str(payload.get('sub_cp_kompetensi') or '').strip(),
    }
    conn = sqlite3.connect(db_path)
    try:
        cursor = conn.cursor()
        max_id_row = cursor.execute("SELECT COALESCE(MAX(id), -1) FROM kurikulum_merdeka").fetchone()
        new_id = int(max_id_row[0]) + 1
        cursor.execute(
            """INSERT INTO kurikulum_merdeka
               (id, kurikulum, jenjang, kelas_fase, mata_pelajaran, elemen, sub_elemen, capaian_pembelajaran, sub_cp_kompetensi)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            (
                new_id,
                data['kurikulum'],
                data['jenjang'],
                data['kelas_fase'],
                data['mata_pelajaran'],
                data['elemen'],
                data['sub_elemen'],
                data['capaian_pembelajaran'],
                data['sub_cp_kompetensi'],
            ),
        )
        conn.commit()
    finally:
        conn.close()

    _sync_km_row_to_excel('add', data=data)
    return {'id': new_id, **data}


def update_kurikulum_row(row_id, payload, db_path=DB_PATH):
    """Update an existing curriculum row in SQLite and final kurikulum merdeka.xlsx."""
    data = {
        'kurikulum': str(payload.get('kurikulum') or 'merdeka belajar').strip() or 'merdeka belajar',
        'jenjang': str(payload.get('jenjang') or '').strip(),
        'kelas_fase': str(payload.get('kelas_fase') or '').strip(),
        'mata_pelajaran': str(payload.get('mata_pelajaran') or '').strip(),
        'elemen': str(payload.get('elemen') or '').strip(),
        'sub_elemen': str(payload.get('sub_elemen') or '-').strip() or '-',
        'capaian_pembelajaran': str(payload.get('capaian_pembelajaran') or '').strip(),
        'sub_cp_kompetensi': str(payload.get('sub_cp_kompetensi') or '').strip(),
    }
    conn = sqlite3.connect(db_path)
    try:
        cursor = conn.cursor()
        cursor.execute(
            """UPDATE kurikulum_merdeka
               SET kurikulum = ?, jenjang = ?, kelas_fase = ?, mata_pelajaran = ?,
                   elemen = ?, sub_elemen = ?, capaian_pembelajaran = ?, sub_cp_kompetensi = ?
               WHERE id = ?""",
            (
                data['kurikulum'],
                data['jenjang'],
                data['kelas_fase'],
                data['mata_pelajaran'],
                data['elemen'],
                data['sub_elemen'],
                data['capaian_pembelajaran'],
                data['sub_cp_kompetensi'],
                row_id,
            ),
        )
        if cursor.rowcount == 0:
            return None
        conn.commit()
    finally:
        conn.close()

    _sync_km_row_to_excel('update', row_id=row_id, data=data)
    return {'id': row_id, **data}


def delete_kurikulum_row(row_id, db_path=DB_PATH):
    """Delete a curriculum row from SQLite and final kurikulum merdeka.xlsx."""
    conn = sqlite3.connect(db_path)
    try:
        cursor = conn.cursor()
        cursor.execute("DELETE FROM kurikulum_merdeka WHERE id = ?", (row_id,))
        if cursor.rowcount == 0:
            return False
        cursor.execute("UPDATE kurikulum_merdeka SET id = id - 1 WHERE id > ?", (row_id,))
        conn.commit()
    finally:
        conn.close()

    _sync_km_row_to_excel('delete', row_id=row_id)
    return True

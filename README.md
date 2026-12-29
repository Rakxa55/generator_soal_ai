# Generator Butir Soal Berbantuan AI

Aplikasi web lokal untuk mengelola database taksonomi pembelajaran dan menyusun draf butir soal berdasarkan materi, submateri, kompetensi, subkompetensi, level kognitif, indikator, konteks, jenis, dan tipe soal.

## Fitur
- Database SQLite otomatis dibuat saat aplikasi pertama kali dijalankan.
- Pilihan awal untuk materi, kompetensi, level kognitif, konteks, jenis soal, dan tipe soal.
- Tambah/hapus item taksonomi melalui **Kelola database pilihan**.
- Generasi soal melalui API model AI yang kompatibel dengan endpoint Chat Completions.
- Mode demo jika API key belum disetel.
- Editor stimulus, pokok soal, opsi, kunci, penjelasan, dan badan soal.
- Simpan soal ke database dan ekspor bank soal ke JSON.

## Menjalankan di Windows
1. Instal Python 3.10 atau lebih baru dari python.org.
2. Ekstrak ZIP ini ke sebuah folder.
3. Buka Command Prompt/PowerShell di folder tersebut.
4. Jalankan:

   ```powershell
   py -m venv .venv
   .venv\Scripts\activate
   pip install -r requirements.txt
   python app.py
   ```

5. Buka `http://127.0.0.1:5000` di browser.

> **VS Code:** jalankan task **Run Flask app** dengan `Ctrl+Shift+B`, lalu buka `http://127.0.0.1:5000`. Jangan gunakan **Go Live / Live Server**: itu hanya server file statis di port `5500` dan tidak menyediakan route Flask seperti `/logout` atau `/api/...`.

## Mengaktifkan generasi AI sungguhan
Atur environment variable sebelum menjalankan aplikasi. Contoh PowerShell:

```powershell
$env:AI_API_KEY="API_KEY_ANDA"
$env:AI_BASE_URL="https://api.openai.com/v1"
$env:AI_MODEL="gpt-4.1-mini"
python app.py
```

Gunakan API key milik Anda sendiri dan simpan di environment komputer/server, bukan di HTML atau repositori publik. Pemakaian API dapat dikenai biaya. Endpoint AI harus mendukung format Chat Completions dan keluaran JSON. Model dapat menghasilkan kesalahan; guru/penyusun tetap perlu memeriksa validitas materi, kunci, dan pengecoh.

## Catatan struktur data
Saat ini item taksonomi disimpan berdasarkan kategori. `parent_id` disediakan untuk relasi induk-anak tahap berikutnya; antarmuka awal belum menerapkan filter submateri berdasarkan materi induknya. Untuk penggunaan institusi/multiuser, tambahkan autentikasi, otorisasi, backup, validasi lanjutan, serta pencatatan audit sebelum dipublikasikan ke internet.

PENGEMBANGAN INSTRUMEN (PENGEN) - VERSI PEMBARUAN

Perubahan:
- Menambahkan pilihan Kurikulum.
- Memindahkan Indikator ke baris tersendiri selebar area formulir.
- Menyesuaikan tata letak menjadi 4 pilihan utama dan 8 pilihan metadata.
- Menambahkan ekspor Bank Soal ke Word (.docx).
- Menyimpan Jenjang, Mata Pelajaran, Kelas, dan Kurikulum pada setiap soal.
- Migrasi database otomatis menambahkan kolom metadata yang belum ada; data lama tidak dihapus.

Cara memasang:
1. Hentikan aplikasi lama dengan CTRL+C pada CMD.
2. Buat salinan/cadangan folder aplikasi lama terlebih dahulu.
3. Ekstrak ZIP ini.
4. Salin app.py, requirements.txt, dan folder templates ke folder aplikasi lama, pilih replace jika diminta.
5. Jangan hapus atau timpa file soal_ai.db yang ada di folder aplikasi lama.
6. Aktifkan virtual environment, lalu jalankan:
   pip install -r requirements.txt
7. Jalankan:
   python app.py
8. Buka http://127.0.0.1:5000/

Catatan database:
- ZIP ini tidak menyertakan database agar database milik Anda tidak tertimpa.
- Kode tidak memasukkan contoh soal ke tabel questions secara otomatis.
- Data taxonomy awal (pilihan materi/kompetensi) tetap tersedia sebagai pilihan awal, bukan contoh soal.

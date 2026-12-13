# DESIGN.md — Sistem Desain & Arah Visual (Tema Biru Pendidikan • Anti-Slop)

> **Arah Estetika (*Aesthetic Direction*):** **Academic Blueprint & Precision Code Lab** — Memadukan kewibawaan palet biru akademik klasik (*Oxford Navy*, *Royal Cobalt*, dan aksen *Amber Gold* / *Sky Cyan* di atas kertas *Ice Slate* lembut) dengan ketajaman laboratorium kode modern.
> **Prinsip Utama Anti-Slop:** Dilarang membuat antarmuka polos serba-putih dengan kartu kotak yang identik dan membosankan. Setiap bagian halaman wajib memiliki hierarki visual yang kontras, ritme tekstur, dan struktur tata letak yang bervariasi sesuai fungsi datanya.

---

## 1. Aturan Anti-Monoton (*Anti-Slop Rules*)

1. **Hindari Kartu Seragam Berulang (*Card Fatigue*):**
   - Jangan membungkus semua elemen dengan gaya kartu yang sama persis.
   - Bedakan karakter visual antar-zona: **Header & Ringkasan Skor** menggunakan permukaan gelap penuh (*Oxford Navy* `#0F294A` ke `#08182E`), **Area Soal & Konfigurasi** menggunakan permukaan kertas putih-biru sejuk (`#FAFCFF`) beraksen pita atas `3px`, sedangkan **Editor Kode** menggunakan blok terminal malam gelap (`#0B1526`).
2. **Permukaan Bertekstur & Kedalaman (*Tactile Depth*):**
   - Gunakan kanvas dasar biru es lembut (`#EBF2FA`) dengan gradien radial lembut (`radial-gradient`), bukan latar putih `#FFFFFF` datar.
   - Gunakan garis pemisah putus-putus (`border-dashed`) di dalam kartu untuk memisahkan metadata soal dengan area jawaban secara rapi.
3. **Tipografi Kontras Tinggi (Display Serif + Sans + Monospace):**
   - Wajib memadukan 3 karakter huruf yang kontras agar halaman terasa seperti platform evaluasi akademik bergengsi, bukan template generik.
4. **Interaksi Bermakna Tanpa Clutter:**
   - Elemen pilihan (file, tipe soal, opsi jawaban) harus merespons secara taktil melalui perubahan warna latar menjadi biru langit lembut (`#DBEAFE`), bingkai biru kobalt (`#1D4ED8`), dan indikator status yang tegas.

---

## 2. Sistem Token Warna (*Color Tokens — Biru Pendidikan*)

### A. Latar & Permukaan (*Surfaces*)
| Token | Nilai Hex | Class Tailwind | Fungsi |
| :--- | :--- | :--- | :--- |
| `canvas-base` | `#EBF2FA` | `bg-[#EBF2FA]` | Latar dasar halaman biru es lembut dengan efek radial cahaya tengah |
| `surface-paper` | `#FAFCFF` | `bg-[#FAFCFF]` | Permukaan kartu utama, tabel, dan kontainer soal |
| `surface-tint` | `#F1F6FD` | `bg-[#F1F6FD]` | Panel petunjuk, kotak pratinjau kode, dan ringkasan |
| `surface-ice` | `#E2ECFA` | `bg-[#E2ECFA]` | Header tabel, tombol sekunder, dan badge kode inline |
| `surface-active` | `#DBEAFE` | `bg-[#DBEAFE]` | Kartu/opsi yang sedang dipilih atau dicentang |
| `surface-code` | `#0B1526` | `bg-[#0B1526]` | Editor Live Coding & blok kode referensi gelap |

### B. Warna Merek & Aksen (*Brand & Accents*)
| Token | Nilai Hex | Class Tailwind | Fungsi |
| :--- | :--- | :--- | :--- |
| `brand-cobalt` | `#1D4ED8` | `bg-[#1D4ED8]` / `text-[#1D4ED8]` | Aksi utama, tombol submit, nomor soal aktif, dan judul utama |
| `brand-oxford` | `#0F294A` | `from-[#0F294A]` / `text-[#0F294A]` | Header utama, subjudul tegas, dan gradasi latar akademik |
| `brand-midnight` | `#08182E` | `to-[#08182E]` | Gradasi gelap header, tombol utama, dan kartu skor |
| `accent-amber` | `#D97706` | `border-[#D97706]` / `ring-[#D97706]` | Garis aksen atas kartu (`3px`), fokus, dan sorotan aktif |
| `accent-sky` | `#7DD3FC` | `text-[#7DD3FC]` | Ikon dekoratif dan teks sorotan di atas latar biru gelap |

### C. Warna Semantik (*Feedback States*)
* **Benar / Lulus:** Latar `bg-[#E6F4EA]` • Teks `text-[#14532D]` • Bingkai `border-[#86EFAC]`
* **Salah / Galat:** Latar `bg-[#FEF2F2]` • Teks `text-[#991B1B]` • Bingkai `border-[#FCA5A5]`
* **Ragu-ragu / Peringatan:** Latar `bg-[#FFFBEB]` • Teks `text-[#92400E]` • Bingkai `border-[#FCD34D]`

---

## 3. Sistem Tipografi (*Typography Scale*)

1. **Display & Skor (`Playfair Display`):**
   - Class: `font-['Playfair_Display',Georgia,serif]`
   - Penggunaan: Judul utama platform (`22px–28px`), angka skor evaluasi (`36px–48px`), dan judul setiap langkah konfigurasi (`20px–23px`).
2. **Teks Antarmuka & Soal (`Plus Jakarta Sans`):**
   - Class: `font-['Plus_Jakarta_Sans',Arial,sans-serif]`
   - Penggunaan: Teks pertanyaan (`16px–18px`), opsi jawaban (`14px–15px`), label formulir (`13.5px`), dan keterangan (`12px`).
3. **Kode & Sintaks (`Fira Code`):**
   - Class: `font-['Fira_Code',monospace]`
   - Penggunaan: Editor kode, cuplikan kode sumber, nama file (`.html`, `.py`, `.js`, `.css`), serta badge kode inline (`.inline-code`).

---

## 4. Arsitektur Tata Letak & Ritme Halaman

### A. Header Akademik dengan Pita Aksen Presisi
- Bagian paling atas halaman memiliki pita garis geometris `5px` (`bg-[repeating-linear-gradient(-45deg,#1D4ED8_0px,#1D4ED8_12px,#FAFCFF_12px,#FAFCFF_24px,#0F294A_24px,#0F294A_36px)]`) dengan `aria-hidden="true"`.
- Badan header memakai gradasi biru akademik `bg-gradient-to-br from-[#0F294A] via-[#163A6B] to-[#08182E]` dengan garis bawah emas akademik `border-b-[3px] border-[#D97706]`.

### B. Variasi Proporsi Grid (*Asymmetric & Responsive Rhythm*)
- **Layar Konfigurasi:**
  - Pemilihan File: `grid-cols-1 md:grid-cols-2 gap-4`
  - Pemilihan Tipe Soal (PG / Essai / Live Coding): `grid-cols-1 md:grid-cols-3 gap-4`
  - Pengaturan Jumlah (1–150) & Mode Ujian: `grid-cols-1 lg:grid-cols-2 gap-5`
- **Ruang Pengerjaan Soal:**
  - Bilah progres biru kobalt & peta nomor soal terintegrasi di bagian atas.
  - Mode **Live Coding** memakai tata letak belah dua (`grid-cols-1 xl:grid-cols-2 gap-4`): Editor gelap di kiri dan *Live Iframe Preview* di kanan.
- **Laporan Hasil Evaluasi:**
  - Kartu skor utama tampil tegas dengan latar gradien radial biru akademik (`radial-gradient(circle_at_top_right,#1E40AF_0%,#0F294A_55%,#08182E_100%)`), diikuti rincian per bahasa/file dan bedah pembahasan yang dapat difilter.

---

## 5. Spesifikasi Komponen & Aksesibilitas

1. **Target Sentuh Minimum:** Semua tombol, opsi pilihan ganda, dan kontrol filter wajib memiliki tinggi minimal `min-h-[44px]` hingga `min-h-[48px]`.
2. **Indikator Fokus Jelas:** Seluruh elemen interaktif wajib menggunakan `focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#1D4ED8]`.
3. **Preferensi Gerak Minimal:** Sertakan blok `@media (prefers-reduced-motion: reduce)` untuk mematikan transisi/animasi bagi pengguna sensitif gerak.
4. **Isolasi Pratinjau Kode:** Pratinjau HTML/Tailwind berjalan di dalam `<iframe sandbox="allow-scripts">` dengan sanitasi tag `<script>` mentah agar aman dan tidak merusak halaman induk.
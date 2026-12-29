# Panduan Membuat Filter TikTok "Api Piksel di Kepala" (Opsi B: Procedural Shader + Particle VFX)

Paket ini berisi semua aset ringan (**total hanya ~122 KB**) dan arsitektur node lengkap untuk membuat efek **Api Piksel Real-Time** di **TikTok Effect House** yang:
- Mendeteksi wajah & kepala secara otomatis (*Head Tracker*)
- Berbentuk blok piksel kotak tegas dengan inti putih-kuning menyala hingga jingga transparan
- Memiliki percikan kotak piksel terpisah (*Particle VFX*) yang bereaksi terhadap goyangan kepala (fisika/inersia)
- Memancarkan cahaya hangat di dahi/wajah (*Face Light Spill*) + pendaran sinematik (*Bloom*)

---

## 0. Aset yang Sudah Disiapkan (`textures/`)

Import keempat file ini ke panel **Assets** di TikTok Effect House:

| File | Ukuran | Fungsi |
|---|---|---|
| `fire_noise_seamless.png` | 256×256 | Noise 3-channel *tileable* (tanpa sambungan): **R** = turbulensi api utama, **G** = *curl warp* horizontal, **B** = detail *flicker* cepat |
| `flame_mask_head_arch.png` | 256×256 | Masking bentuk api melengkung mengikuti kontur ubun-ubun kepala |
| `pixel_spark_square.png` | 32×32 | Tekstur kotak piksel tajam untuk partikel percikan di *VFX Graph* |
| `face_glow_forehead.png` | 256×256 | Gradien pendaran cahaya hangat untuk bagian dahi/rambut atas |

> **Penting di Effect House:** Setelah import `fire_noise_seamless.png`, klik file-nya di panel **Assets** → pastikan **Wrap Mode = Repeat** (agar bisa di-scroll ke atas terus-menerus tanpa putus). Untuk `pixel_spark_square.png`, set **Filter Mode = Nearest / Point** agar pinggiran kotaknya tetap tajam.

---

## 1. Susunan Hierarchy (Deteksi Wajah & Kepala)

Buka **TikTok Effect House** → **New Project**, lalu susun panel **Hierarchy** seperti ini:

```text
Camera (tambahkan Post Process -> Bloom)
├── Head Tracker  (+ Add -> AR Tracking -> Head Tracker)
│   ├── Head Occluder        (bawaan Head Tracker, pastikan aktif agar bagian belakang api tertutup kepala)
│   ├── PixelFire_Plane      (+ Add -> 3D -> Plane, diposisikan di atas kepala)
│   └── PixelSparks_VFX      (+ Add -> Visual Effects -> Basic Particles)
└── FaceGlow_Mesh            (+ Add -> Face Effects -> Face Mesh, untuk cahaya pantulan di dahi)
```

### Posisi Transform `PixelFire_Plane` (child dari `Head Tracker`)
- **Position:** `X = 0`, `Y = 14` s/d `18` *(geser sampai dasar api tepat menyentuh garis rambut/ubun-ubun)*, `Z = -2` *(sedikit di belakang dahi agar natural bersama Head Occluder)*
- **Scale:** `X = 28`, `Y = 28`, `Z = 1` *(sesuaikan proporsi lebar kepala di Preview)*
- **Tip Realisme:** Jika ingin api terlihat bervolume dari sudut miring (saat kepala menoleh kiri/kanan), duplikat `PixelFire_Plane` lalu putar duplikatnya **Rotation Y = `35°`** dan **`-35°`** (teknik *crossed cards*), atau tambahkan komponen **Look At Camera** pada sumbu Y saja!

---

## 2. Membuat Material Shader Api Piksel (Material Editor)

1. Di panel **Assets**, klik **+ → Material → Unlit** (atau **Custom Material**), beri nama `Mat_PixelFire`.
2. Di **Inspector** material:
   - **Blend Mode:** `Transparent` (atau `Add` jika ingin lebih menyala terang)
   - **Cull Mode:** `Off` / `Double Sided`
   - **Depth Write:** `Off` *(supaya tidak memotong partikel percikan)*
3. Buka **Material Editor** (Shader Graph) dan rangkai node berikut:

### A. Kuantisasi UV ke Grid Piksel (Inti Efek Piksel)
```text
[Texture Coord (UV0)] ──► [Multiply (x GridSize = 36.0)] ──► [Floor] ──► [Divide (/ GridSize = 36.0)]
                                                                               │
                                                                    (Output: PixelUV)
```
> Nilai `GridSize = 36.0` menghasilkan kotak piksel chunky seperti video referensi. Kecilkan (`24.0`) untuk piksel lebih besar, atau besarkan (`48.0`) untuk piksel lebih halus.

### B. Masking Bentuk Lengkungan Kepala
```text
[PixelUV] ──► [Sample Texture 2D: flame_mask_head_arch.png] ──► (Output: BaseMask, ambil channel R)
```

### C. Scrolling Noise Api ke Atas + Domain Warp
```text
[Time] ──► [Multiply (x -1.4)] ──► [Combine (X=0, Y=hasil)] ──► [Add dengan PixelUV] ──► (ScrollUV_Main)

[ScrollUV_Main] ──► [Sample Texture 2D: fire_noise_seamless.png]
                      ├── R = MainTurb  (turbulensi lidah api)
                      ├── G = WarpNoise (goyangan kiri-kanan)
                      └── B = DetailFlicker
```
*(Opsional untuk goyangan lebih hidup)*: Sebelum masuk ke `Sample Texture 2D` utama, tambahkan `WarpNoise * 0.12 * (1.0 - BaseMask)` ke sumbu X dari `ScrollUV_Main` sehingga ujung atas api melambai lebih kuat daripada dasarnya.

### D. Menghitung Nilai Panas (`Heat`)
```text
Heat = (BaseMask * 1.25) + ((MainTurb - 0.45) * 0.95 * BaseMask) + ((DetailFlicker - 0.5) * 0.25 * BaseMask)
```
- Gunakan node **Step** atau **Smoothstep** (`Edge0 = 0.18`, `Edge1 = 0.20`) pada `Heat` sebagai **`AlphaMask`** agar pinggiran kotak piksel terpotong tajam (*crisp blocky edge*), bukan blur!

### E. Color Ramp Api (Sesuai Palet Video Referensi)
Gunakan 3 node **Lerp** berurutan berdasarkan `Heat`:
1. **Outer Amber → Mid Gold:**
   - `Color A (Jingga Hangat):` `#E85A0A` (`RGB 0.91, 0.35, 0.04`)
   - `Color B (Kuning Emas):` `#FFD42E` (`RGB 1.00, 0.83, 0.18`)
   - `Factor:` `Smoothstep(0.18, 0.55, Heat)`
2. **Mid Gold → Core Putih-Kuning Menyala (HDR):**
   - `Color A:` hasil Lerp 1
   - `Color B (Putih Krem Sangat Terang):` `#FFFCE0` dikali **`2.2`** (supaya memicu *Bloom* di Camera!)
   - `Factor:` `Smoothstep(0.58, 0.88, Heat)`
3. Hubungkan:
   - **Color / Emissive Output** ← Hasil Lerp 2
   - **Opacity / Alpha Output** ← `AlphaMask * Clamp(Heat * 2.2, 0.35, 1.0)` *(ujung terluar sedikit semi-transparan seperti referensi!)*

Pasang `Mat_PixelFire` ke `PixelFire_Plane`.

---

## 3. Membuat Percikan Piksel Terpisah (VFX Graph — Bereaksi ke Gerakan Kepala)

1. Pilih `PixelSparks_VFX` (di bawah `Head Tracker`), lalu buka **VFX Editor**.
2. Di pengaturan sistem partikel:
   - **Simulation Space:** pilih **`World`** *(INI KUNCINYA! Karena World Space, saat pengguna menggoyangkan kepala kiri/kanan, percikan piksel akan tertinggal alami mengikuti inersia fisika!)*.
   - **Capacity:** `120` (ringan di semua HP).
3. Atur tiap konteks di VFX Graph:
   - **Spawn Context:** `Spawn Rate = 35` particles/sec.
   - **Init Context:**
     - `Set Lifetime`: Random `0.35` – `0.85` detik.
     - `Set Position (Box/Arc)`: `X = [-10, 10]`, `Y = [14, 22]`, `Z = [-2, 2]` (sesuaikan di atas garis rambut).
     - `Set Velocity`: Random `X = [-6, 6]`, `Y = [18, 36]` *(naik ke atas)*, `Z = [-2, 2]`.
     - `Set Size`: Random `0.8` – `1.5` *(menyamai ukuran 1 kotak piksel di shader)*.
   - **Update Context:**
     - `Turbulence / Curl Noise`: Intensity `4.0`, Frequency `1.2` (agar percikan melayang zig-zag halus).
     - `Gravity / Force`: `Y = +12` (gaya apung panas ke atas).
   - **Output Context (Quad / Sprite Renderer):**
     - **Texture:** `pixel_spark_square.png`
     - **Blend Mode:** `Additive`
     - **Color Over Life:** Kuning terang (`#FFE855`) → Jingga (`#FF7A12`) → Transparan (`Alpha = 0`).
     - **Size Over Life:** `1.0` → `0.7` (sedikit mengecil sebelum padam).

---

## 4. Cahaya Pantulan di Dahi (*Light Spill*) & *Bloom* Sinematik

1. **Face Light Spill:**
   - Pada `FaceGlow_Mesh`, buat Material `Unlit` dengan **Blend Mode = `Add`** (atau `Screen`), masukkan tekstur `face_glow_forehead.png`.
   - Atur **Opacity** sekitar `0.30` – `0.45`.
   - *(Opsional keren)*: Di **Visual Scripting**, hubungkan `Time → Sin(Time * 18) * 0.08 + 0.35` ke Opacity material ini supaya cahaya oranye di dahi ikut berkedip (*flicker*) selaras dengan api!
2. **Camera Bloom (Pendaran Cahaya Seperti Video Referensi):**
   - Pilih objek **Camera** di Hierarchy → **+ Add Component → Post Effect → Post Process → Bloom**.
   - Setting rekomendasi:
     - **Threshold:** `0.85` *(hanya bagian inti api & percikan terang yang berpendar, wajah normal tidak ikut blur)*
     - **Intensity:** `0.55` – `0.75`
     - **Radius / Size:** `0.65`

---

## 5. Testing & Publish ke TikTok

1. Uji di panel **Preview** dengan beberapa model wajah (coba gerakan menoleh, mendongak, dan mengangguk untuk mengecek `Head Occluder` serta inersia partikel *World Space*).
2. Klik **Preview in TikTok** (scan QR pakai aplikasi TikTok di HP) untuk cek FPS dan warna di kamera asli.
3. Jika sudah pas, klik **Submit** dari Effect House untuk mempublikasikan filter ke akun TikTok-mu!

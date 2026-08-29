BACKGROUND MUSIC (BGM)
======================

Taruh file musik di folder ini (.mp3 / .wav / .m4a / .ogg / .flac).

CARA TERBAIK: PISAHKAN PER MOOD
-------------------------------
    assets/music/tenang/    assets/music/hangat/    assets/music/tegang/
    assets/music/gelap/     assets/music/netral/

Kalau disusun begitu, program memilih folder yang cocok dengan topik tiap klip
(mood ditentukan AI dari judul & hook), lalu MEMUTAR varian di dalamnya - jadi
klip 1, 2, dan 3 dalam satu batch dapat lagu yang BERBEDA.

Isi minimal 3 lagu per mood sudah cukup menghilangkan kesan berulang.

Kalau file ditaruh langsung di sini tanpa subfolder, semuanya tetap kebaca -
tapi urutannya cuma abjad, sehingga SETIAP klip memakai lagu yang sama persis.
Itu penyebab paling sering hasil terdengar "template". Status pustakamu bisa
dilihat di panel "Asset health" pada tab Settings.

Mood apa artinya
----------------
    tenang   ngobrol santai, reflektif, nasihat
    hangat   cerita personal, nostalgia, sesuatu yang menyenangkan
    tegang   perdebatan, kritik, pengungkapan, angka yang mengagetkan
    gelap    topik berat, serius, muram
    netral   apa saja yang tidak jelas masuk mana

Punya langganan Google AI Pro?
------------------------------
Flow Music bisa dipakai untuk membuat trek instrumental sendiri, lalu diunduh
dan ditaruh di folder mood di atas. Ini pemakaian langganan yang paling langsung
terasa di hasil akhir - jauh lebih berpengaruh daripada memoles grading.

Minta yang INSTRUMENTAL, tanpa vokal, tanpa melodi menonjol, dan tanpa perubahan
dinamika mendadak: BGM di sini duduk di -22 dB di bawah suara bicara, jadi lagu
yang "menarik perhatian" justru merusak.

Kenapa tidak diunduh otomatis oleh setup_assets.py
--------------------------------------------------
Musik "bebas royalti" tetap punya syarat berbeda-beda (ada yang wajib atribusi,
ada yang melarang monetisasi, ada yang hanya gratis untuk penggunaan pribadi).
Mengunduh otomatis akan menyembunyikan kewajiban itu darimu, padahal video ini
untuk diposting dan dimonetisasi. Jadi pilih sendiri, dan simpan bukti lisensinya.

Sumber yang umum dipakai
------------------------
- Google Flow Music        (ikut langganan Google AI Pro)
- YouTube Audio Library    (studio.youtube.com -> Audio Library)
- Pixabay Music            (pixabay.com/music)
- Free Music Archive       (freemusicarchive.org, cek lisensi per lagu)
- Uppbeat / Epidemic Sound (berlangganan, lisensi jelas untuk monetisasi)

Tips level
----------
Default `bgm_gain_db` = -22 dB, dan ducking otomatis menurunkan musik saat ada
suara bicara. Angka itu pas untuk lagu yang sudah ter-master normal (~-14 LUFS).
Kalau lagumu terdengar terlalu pelan, naikkan ke -18 atau -16; kalau menutupi
suara, turunkan ke -26.

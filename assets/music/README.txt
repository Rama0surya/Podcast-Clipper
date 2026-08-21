BACKGROUND MUSIC (BGM)
======================

Taruh file musik di folder ini (.mp3 / .wav / .m4a / .ogg / .flac).

Program memakai file PERTAMA (urut abjad) kalau `bgm_path` di setelan kosong.
Kalau folder ini kosong, BGM otomatis dilewati tanpa error - render tetap jalan.

Kenapa tidak diunduh otomatis oleh setup_assets.py
--------------------------------------------------
Musik "bebas royalti" tetap punya syarat berbeda-beda (ada yang wajib atribusi,
ada yang melarang monetisasi, ada yang hanya gratis untuk penggunaan pribadi).
Mengunduh otomatis akan menyembunyikan kewajiban itu darimu, padahal video ini
untuk diposting dan dimonetisasi. Jadi pilih sendiri, dan simpan bukti lisensinya.

Sumber yang umum dipakai
------------------------
- YouTube Audio Library  (studio.youtube.com -> Audio Library)
- Pixabay Music          (pixabay.com/music)
- Free Music Archive     (freemusicarchive.org, cek lisensi per lagu)
- Uppbeat / Epidemic Sound (berlangganan, lisensi jelas untuk monetisasi)

Tips level
----------
Default `bgm_gain_db` = -22 dB, dan ducking otomatis menurunkan musik saat ada
suara bicara. Angka itu pas untuk lagu yang sudah ter-master normal (~-14 LUFS).
Kalau lagumu terdengar terlalu pelan, naikkan ke -18 atau -16; kalau menutupi
suara, turunkan ke -26.

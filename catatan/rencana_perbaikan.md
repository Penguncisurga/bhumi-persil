# Rencana Perbaikan BHUMI Persil (fork Penguncisurga)

Diperbarui: 12 Desember 2026

- Fork: https://github.com/Penguncisurga/bhumi-persil (branch `main`, v1.0.6)
- Upstream: https://github.com/meowtret/bhumi-persil (Alfian, GPL-2), masih v1.0.4
- Plugin lain yang mirip (kode berbeda): https://github.com/rssyid/qgis-bhumi-persil

## Selesai: v1.0.5–1.0.6 (di `main`, merge `6208802`; diuji di QGIS 3.44.10)

- [x] Tile kosong (transparan penuh) tidak disimpan di cache
- [x] Cache lebih dari 24 jam dihapus otomatis saat plugin menyala
- [x] Pesan di message bar bila sertifikat BHUMI gagal diverifikasi (cadangan)
- [x] Sertifikat perantara DigiCert Global G2 TLS RSA SHA256 2020 CA1 disertakan
      (`bhumi_persil/certs/`, berlaku sampai 29 Mar 2031); verifikasi SSL tetap aktif
- [x] Jeda 90 detik setelah 3x HTTP 401/403 berturut-turut, plus pesan di message bar
- [x] Layer persil baru langsung tampil dengan opasitas 70%
- [x] Tidak ada lagi traceback `ConnectionAbortedError` saat QGIS membatalkan permintaan tile
- [x] README.md dan BACA_DULU.txt diperbarui

## Temuan saat uji (12 Des 2026)

- **SSL:** server BHUMI tidak mengirim sertifikat perantara. Sekarang sudah diatasi dengan sertifikat bawaan plugin.
  Kalau BHUMI mengganti sertifikat (sertifikat situs berlaku sampai 12 Mar 2027), cek apakah penerbitnya masih sama.
- **Tile kosong:** saat sibuk, BHUMI kadang membalas PNG transparan dengan HTTP 200. Diminta ulang, area yang sama terisi 89–94%.
- **403 Forbidden:** muncul setelah banyak permintaan dalam waktu singkat. Pulih sendiri setelah beberapa waktu.
- **Lambat:** respons BHUMI kadang sekitar 25 detik per tile.

## Rencana berikutnya

- [x] Ikuti pengaturan proxy QGIS (`QgsSettings` `proxy/*`) untuk koneksi urllib (`build_proxy_url` di `tile_server.py` + `_qgis_proxy_url` di `plugin.py`, diuji unit test; uji jaringan ber-proxy nyata tetap disarankan saat ada proxy).
- [x] Tes otomatis (pytest) untuk `tile_server.py` (`tests/test_tile_server.py`, 10 passed): tile kosong tidak di-cache,
      prune cache, peringatan SSL hanya sekali, jeda 403, server diam saat klien putus, geometri, endpoint HTTP, & proxy QGIS.
- [ ] (Opsional) Pull request ke upstream meowtret/bhumi-persil. Tanya dulu sebelum dikirim.

### Pertimbangkan dulu

- [x] Legenda warna persil lewat WMS `GetLegendGraphic` (`GET /legend.png` di `tile_server.py` + menu "Legenda warna persil..." di `plugin.py`, terverifikasi HTTP 200 PNG 1.265 byte).
- [ ] Klik bidang (GetFeatureInfo) atau ekspor ke Shapefile. **Belum disarankan:** data jadi jauh lebih rinci
      lewat jalur tidak resmi, dan plugin asli sengaja dibatasi sebagai alat bantu visual.

## Catatan teknis

- Folder plugin terpasang: `%APPDATA%\QGIS\QGIS3\profiles\default\python\plugins\bhumi_persil`
  (salinan manual dari repo; setelah mengubah kode, salin ulang lalu reload plugin).
- Uji ke BHUMI secukupnya: terlalu banyak permintaan memicu 403.

# Strategi: EMA crossover + momentum dengan kontrol drawdown

Bot ini trading ETH, SOL, dan RAY terhadap BTC di candle 15 menit. Ia
memulai dengan 1 BTC kertas dan hanya memakai sinyal tren plus penjaga
risiko yang ketat, karena skor akhir bukan cuma saldo akhir.

## Kenapa drawdown jadi prioritas utama

Skor = saldo akhir dikali (1 - drawdown terburuk). Setiap penurunan dari
puncak ekuitas memotong skor secara proporsional, berapa pun saldo
akhirnya. Jadi melindungi puncak ekuitas sama pentingnya dengan mencari
untung: satu penurunan dalam 5% menghapus 5% skor, dan penurunan itu
tidak bisa ditebus oleh profit sesudahnya. Karena itu semua aturan di
bawah dirancang agar bot keluar cepat saat tren berbalik dan tidak
membuka posisi baru saat ekuitas sedang tertekan.

## Sinyal masuk

Untuk tiap aset bot memelihara dua rata-rata bergerak eksponensial dari
harga penutup: EMA cepat span 12 dan EMA lambat span 48. EMA cepat
bereaksi lebih dulu pada perubahan harga, EMA lambat menggambarkan tren
yang lebih panjang. Bot hanya membeli bila semuanya terpenuhi:

- EMA cepat berada di atas EMA lambat, dan harga penutup di atas EMA
  lambat: tren sedang naik, bukan sekadar pantulan.
- Momentum 12 candle terakhir di atas +1,0%: harga benar-benar sudah
  bergerak naik, bukan datar di atas rata-rata. Ambang ini dinaikkan
  dari +0,5% setelah simulasi practice window menunjukkan ambang
  +0,5% meloloskan entry lemah yang kemudian kena stop: dengan +1,0%
  jumlah trade terisi turun 21 ke 11, drawdown terburuk turun 2,58%
  ke 1,49%, dan saldo akhir naik 1,0291 ke 1,0392 BTC.
- Drawdown ekuitas saat ini di bawah 3%: tidak menambah risiko saat
  portofolio sedang turun.
- Total nilai posisi yang sudah dimiliki di bawah 60% total holdings:
  selalu ada kas BTC tersisa untuk peluang berikutnya.
- Masih jauh dari akhir replay: tidak membeli di beberapa langkah
  terakhir, karena order di sana tidak sempat terisi.

Setiap pembelian memakai 25% dari total holdings, jadi satu trade yang
buruk tidak pernah menghancurkan ekuitas, dan bot bisa masuk bertahap
ke beberapa aset.

## Sinyal keluar

Sekali masuk, bot menjual seluruh posisi bila salah satu terjadi:

- Trailing stop 3%: harga penutup turun di bawah 97% dari harga puncak
  sejak masuk. Puncak hanya bergerak naik, jadi stop ini mengunci
  keuntungan yang sudah tercapai dan memotong kerugian lebih awal.
- Crossover turun: EMA cepat jatuh di bawah EMA lambat, tanda tren
  naik sudah berakhir.
- Penjaga drawdown global: bila total holdings jatuh di bawah 95% dari
  puncak ekuitas, bot menjual seluruh posisi di aset itu dan tidak
  membuka posisi baru sampai ekuitas pulih di atas 97% puncak.

## Mekanika eksekusi

Bot menyimpan buku kasnya sendiri: saldo BTC, posisi tiap aset, harga
masuk, harga puncak sejak masuk, dan order yang masih menunggu isi.
Order terisi di harga buka candle berikutnya aset itu, dengan fee 0,3%
per trade, dan order di langkah terakhir tidak terisi. Semua hitungan
uang memakai bilangan bulat; EMA memakai float dengan operasi yang sama
di setiap run, sehingga bot sepenuhnya deterministik: input yang sama
selalu menghasilkan jawaban yang sama.

## Ringkasan

Beli hanya saat tren naik terkonfirmasi momentum, dalam ukuran kecil
(25%), dengan total eksposur dibatasi 60%. Keluar cepat lewat trailing
stop 3% atau crossover turun, dan berhenti total saat drawdown menyentuh
5%. Keuntungan dicari pelan-pelan; yang dijaga mati-matian adalah skor
yang terpotong drawdown.

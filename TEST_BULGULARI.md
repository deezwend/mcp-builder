# Lüks restoran testinde bulunan hatalar

Test yapılan sürüm: commit 916a761 (mod 0.4.0). Bloklar 30 Kasım 2026'da, inşa **sürerken** okundu; yapı
sonradan değişmiş olabilir. İnşayı yapan session'a bu bulgular söylenmedi.

## 1. Giriş kemerindeki cam boşlukları (kullanıcı buldu)

![Kemer](test_bulgulari/1-giris-kemeri.png)

- **Yer:** alt giriş, x -7139375..-7139372, y 141..142, z 28663619
- **Dizilim:** y=141: ters basamak, turuncu cam paneli, turuncu cam paneli, ters basamak.
  y=142: tam blok, ters basamak, ters basamak, tam blok.
- **Sorun:** paneller basamaklara bağlanmıyor (soldakinde `west=false`, sağdakinde `east=false`);
  basamakların boş köşelerinin arkasında cam yok. Açıklık kapanmıyor.
- **Denetim:** `check_support` sorun bildirmedi.
- **Eksik:** camlı açıklığın önden bakışta tamamen kapalı olup olmadığını denetleyen kural yok.
- **Denenecek çözüm:** camı bir blok içeride (z 28663620) ikinci katman olarak koymak (oyunda denenmedi).

## 2. Masa düzeninin ortasından geçen direk (kullanıcı buldu)

![Masa](test_bulgulari/2-masa-direk.png)

- **Yer:** direk (-7139381, 145..147, 28663623); aynı düzenin ikincisi (-7139388, 145..147, 28663623)
- **Dizilim (y=145):** ortada koyu meşe çit; kuzey ve güneyinde **üst** yarım blok (`type=top`);
  batı ve doğusunda alt basamak. Kuzeydeki yarım bloğun üstünde iki mum.
- **Üstü:** çit y=147'ye kadar çıkıyor, y=148'de 3x3 alt yarım blok var (biri kuvars, öteki kırmızı nether
  tuğlası).
- **Okumam (tasarım niyeti doğrulanmadı):** şemsiyeli veya gölgelikli oturma grubu yapılmak istenmiş
  olabilir. Sonuçta ortada masa tablası yok, tablanın yerinden direk geçiyor; hangi parçanın masa, hangisinin
  sandalye olduğu anlaşılmıyor.
- **Ayrıca:** üst yarım blokların altında, bloklara göre yarım blokluk boşluk var. Boşluk kuralı zemin
  üstündeki üst yarım bloğu bilerek yapılmış masa sayıp dokunmuyor.
- **Eksik:** bu bir blok yerleşimi kuralı hatasından çok **mobilya tasarımı** hatası; mevcut denetimler
  mobilyanın anlamlı olup olmadığına bakmıyor.

## İnşa bittikten sonra kontrol (session'a mesaj gönderilmedi)

![Giriş sonrası](test_bulgulari/3-giris-sonrasi.png)

- **Kapı (bulgu 1):** düzeltilmiş. y 141..142, z 28663619'daki basamaklar tam bloğa dönmüş, camlar iki yana
  bağlanıyor; kemer görünümü bir blok öndeki (z 28663618) koyu taş çerçeveye taşınmış. Bloklarda ve tek açıdan
  alınan karede açıklık görülmedi.
- **Bu düzeltme bağımsız sayılamaz:** session, sohbet satırları gördüğünü rapor ediyor; kapı düzeltmesi bu
  satırlardan sonraki taramadan da sonra yapılmış. 30 Kasım'da alınan bir ekran görüntüsünde `hide_gui` açıkken
  sohbet görünüyordu ve satırlar arasında kapıdaki camdan ve session'a söylenmemesinden söz ediliyordu.
  Session'ın tam olarak hangi satırları gördüğü kayıttan doğrulanamadı.
- **Masa (bulgu 2):** değişmemiş; raporda direk sorunu yok.
- **Yarım blok düzeltmesi:** raporlanan `gap_fix` sayısı sıfır, yani bu özellik testte hiç devreye girmedi.

### Session raporundan çıkan işler (ayrıca doğrulanmadı)

- Görüntüde sohbet gizlenmiyor (sohbet penceresi açıkken doğrulandı); başka oyuncuların yazdıkları da görüntüye
  giriyor.
- `walk` varsayılan 3 blok düşüşe izin veriyor; üst kattaki 2x6 boşluk varken "her yere ulaşılıyor" dedi.
- Camlı açıklığı denetleyen kural yok (`check` ve `support` görmedi).
- `check`: kubbe süs basamaklarında yanlış baş boşluğu uyarısı ve yanlış karanlık hücre tahmini.
- `verify`: dosyada `size` istiyor, büyük bölgeyi parçalamıyor, boş hücreye eklenen bloğu görmüyor.
- `scan save_blueprint`: 2 karakterli kod yazabiliyor, `verify` tek karakter okuyor.
- `fence post_interval`: köşede çift direk. `stairs`: genişliğin hangi yana gittiği açıklamada yok.
- Geri alma geçmişi 30 işlem; büyük yapının gövdesi artık geri alınamıyor.

## 3. Aşırı fener (kullanıcı buldu)

- **Neden:** modun talimatları, tasarım rehberi ve `check` "her yerde 8 ışık, 6 blokta bir fener" istiyordu.
  Oyunda üst dünyada canavarlar yalnızca **blok ışığı 0** olan yerde doğuyor.
- **Ölçüm (yapının okunan kopyası, tahmin):** 168 fener/meşale; yaklaşık 143'ü yeni bir karanlık hücre
  oluşturmadan kaldırılabilir (kapalı ve açık zemin birlikte). Süs bütçesi 54. Hesap basamak ve yarım blokların
  ışığı geçirdiğini varsayar, bu yüzden iyimser olabilir. Dünyadaki fenerlere dokunulmadı.

## Düzeltme durumu (mod 0.5.0, oyunda henüz denenmedi)

| Bulgu | Durum |
|---|---|
| Camlı açıklıktaki delik | `see-through` denetimi; restoranın bozuk girişini yakalıyor, gerçek kopyada yanlış uyarı yok |
| Görüntüde sohbet | Görüntü arayüz çizilmeden alınıyor; eski modda sunucu görüntü almayı reddediyor |
| Aşırı fener | Kural, rehber ve denetim değişti; gerçek ışık okunuyor, fazlalık bildiriliyor |
| Yürüyüş çukurları görmüyor | Düşüş sınırı 1 blok; korumasız boşluklar listeleniyor |
| `verify`, `scan`, `fence`, `stairs` açıklaması | Düzeltildi |
| Sürüm numarası | Üç yer de 0.5.0; test uyumu denetliyor |
| Masa düzeni (mobilya tasarımı) | **Çözülmedi** |
| Kubbe süs basamaklarında baş boşluğu uyarısı | Yalnızca uyarı metni açıklandı |
| Geri alma sınırı 30 işlem | **Değişmedi** (oyun içi ayar: `undoHistory`) |

## 4. Çift kapılar ters (kütüphane testi, kullanıcı buldu)

- **Ölçüm:** kütüphanedeki 5 çift kapıdan 2'sinin menteşeleri ters (koyu meşe y=142, ladin y=154). Açılınca iki
  kanat ortaya geliyor.
- **Neden:** menteşe elle yazılmış; komutlar, oyuncunun kapı koyarkenki otomatik eşleştirmesini yapmıyor.
- **Düzeltme (mod 0.5.1):** yan yana aynı yöne bakan iki kapının menteşesi oyunun kuralıyla eşleniyor
  (`door_fixes`); `support` dünyadaki ters çiftleri bildiriyor. Tek kapı, üçlü sıra ve `auto_connect=false`
  değişmiyor. Oyunda henüz denenmedi; kütüphanedeki kapılara dokunulmadı.

## İnşa bitince

- [ ] İnşa eden session'ın raporunda bu iki hata var mı?
- [ ] Merdivenler, kapılar, direk tepeleri, asılı fenerler ve camlar elle gezildi mi?
- [ ] Yeni bulgular buraya eklendi mi?

# MCP Builder geliştirme planı

Tarih: 29 Kasım 2026

## Uygulama durumu (29 Kasım 2026)

Altı aşamanın **kodu yazıldı**. Oyun açılmadan yapılan testler geçiyor. **Oyun içinde henüz hiçbir yeni özellik
denenmedi**, çünkü yeni mod yüklenmeden denenemiyor.

| Aşama | Kod | Oyun dışı test | Oyun içi |
|---|---|---|---|
| 1 Güvenli zemin | tamam | derlenen 0.3.0, kurulu jar ile birebir aynı | — |
| 2 Bağlantılar, kuru çalıştırma | tamam | 20.000 rastgele inşa ve geri alma planla aynı | bekliyor |
| 3 Geçilebilirlik | tamam | alçak tavan, kapıda blok, merdiven senaryoları | bekliyor |
| 4 Şekil denetimi, tuzak kapısı | tamam | süsler dört yönde gerçek şekillerle | bekliyor |
| 5 Şekil derleyici | tamam | öngörülen basamak şekilleri oyun koduyla aynı | bekliyor |
| 6 Kamera, yapı denemesi | kod ve örnek yapı hazır | örnek salon sanal oyuncuyla gezildi | bekliyor |

**30 Kasım 2026 ek:** Aşama 4'teki yarım blok maddesi ilk teslimde eksikti (yalnızca çit, duvar, kapı ve dik
meşale için uyarı). Artık iki yöndeki boşluk gerçek şekillerle bulunup kesin olanlar düzeltiliyor
(`GapRules.java`). Oyun dışında: oyundaki 101 yarım blok türü, 81 direk türü, zemine oturan 1192 blokluk tarama ve
kafenin 4245 blokluk tasarımı sınandı. Oyun içinde henüz denenmedi.

Aşama 6'nın "gerçek yapı" şartı henüz **tamamlanmadı**: örnek salon özgün bir tasarım. Gerçek bir yapı,
referans fotoğrafları ve senin görsel onayın gerekiyor.

Oyun dışı testlerdeki komut çalıştırma, oyunun kaynak kodundan okunarak taklit edildi; sunucudaki eklentiler
farklı davranabilir.

## Hedefler

1. Çit, duvar, cam paneli, basamak ve tuzak kapıları doğru yerleşsin ve doğru bağlansın.
2. Merdiven, kapı ve koridorlardan gerçekten geçilebilsin.
3. Gerçek dünyadan bir yapı istendiğinde, oranları korunarak Minecraft tarzına uygun inşa edilsin.

## Başlangıç durumu

Bu bölüm kod okumaya dayanıyor. Hiçbiri oyunda test edilmedi, mod da yeniden derlenmedi.

| Konu | Durum |
|---|---|
| Otomatik bağlantı | `AutoConnector.java`: çit, duvar, cam paneli, demir parmaklık, basamak köşesi ve çit kapısı hesaplanıyor |
| Komutlar | `CommandPlanner.java`: düz `setblock` ve `fill` gönderiliyor |
| Filtreli inşa | `replace_filter` veya `keep` varken mevcut komşular güncellenmiyor |
| Komşu güncelleme | Yalnızca yeni bloklara doğrudan değen komşular hesaplanıyor |
| Tasarım denetimi | `design.py`: blokları çoğunlukla adlarından tanıyor; tuzak kapısına özel kontrol görülmedi |
| Merdiven denetimi | Basamağın üstünde 2 bloğa bakıyor ve yalnızca tam blokları sayıyor |
| Merdiven aracı | Varsayılan olarak 3 blok boşluk açıyor (ayarlanabilir: 0–6) |
| Kuru çalıştırma | Mod tarafında yok. `preview` oyun olmadan çalışıyor ve modun bağlantı hesabını kullanmıyor |
| Sunucu kopyaları | `C:/Users/remix/mcp-servers/mcpbuilder/` (kullanılan) ve `mcpbuilder-share/mcp-server/`; `server.py` ile `design.py` aynı |
| Sürüm | Mod 0.3.0, NeoForge 26.3.0.94, Java 25 |

## Temel kurallar

- **Hazır bina şablonu yok.** Her yapı baştan tasarlanır. Şekil derleyici yalnızca o yapı için tarif edilen şekli bloklara çevirir.
- **Gerçek oyun kuralları esas alınır.** Şekil, destek ve bağlantı kontrollerinde blok adından tahmin yerine oyunun blok bilgisi kullanılır.
- **Engel sessizce silinmez.** Mod sorunu koordinatıyla bildirir, tasarım düzeltilir.
- **Denemeler ayrı bir yaratıcı test dünyasında yapılır.** Mevcut yapılar risk altına girmez.

---

## Aşama 1: Güvenli zemin

**Yapılacaklar**
- Projeyi git'e al. Büyük çıktı dosyalarını, `build/` ve `.gradle/` klasörlerini dışarıda bırak.
- Modun mevcut kaynaktan derlendiğini doğrula ve sonucu çalışan 0.3.0 sürümüyle karşılaştır.
- MCP sunucusu için tek bir ana kaynak belirle. Kullanılan ve paylaşılan kopyalar ondan üretilsin.

**Bitti sayılır:** mod derleniyor, oyunda açılıyor, temel bir inşa ve geri alma çalışıyor.

## Aşama 2: Bağlantılar ve kuru çalıştırma

**Yapılacaklar**
- `dry_run` ekle: mod dünyaya dokunmadan blokların son hâlini ve değişecek komşuları döndürsün. Bu özellik için oyunun açık olması gerekir.
- `setblock` ve `fill` komutlarının `strict` seçeneğini bu sürümde dene. Uygunsa hesaplanan bloklar bu seçenekle gönderilsin ve gerekli komşu güncellemelerini mod üstlensin. Geri alma işlemi de aynı şekilde test edilsin.
- Filtreli inşada mevcut komşuların bağlantılarını güncelle. Filtre, bloğun değiştirilmesini engellemeye devam etsin; yalnızca bağlantı durumu güncellensin.
- Bir komşu değiştiğinde ondan etkilenen sonraki blokları da yeniden hesapla.
- Merdiven denetimini 3 blok boşluğa çıkar ve tam olmayan blokların gerçek şeklini hesaba kat. Üçüncü blokta alttaki 0,8 boş olmalı: üst yarım blok bile engel, yalnızca üste kapalı tuzak kapısı gibi ince parçalar geçer.
- Oyunda otomatik karşılaştırma yapan bir test alanı kur: düz hat, köşe, T birleşimi, üst üste duvar, iç ve dış köşe basamak, çit kapısı, dört yön.

**Bitti sayılır:** test alanındaki tüm durumlarda kuru çalıştırma sonucu ile inşadan sonraki dünya aynı.

## Aşama 3: Geçilebilirlik

**Yapılacaklar**
- **Korunan geçiş alanı:** merdiven, kapı ve koridor boşlukları işaretlensin ve sonraki çağrılarda da hatırlansın. Bu alanı kapatan işlem uygulanmadan reddedilsin.
- **Sanal oyuncu testi:** oyuncunun boyutu, basamak çıkışı, zıplaması ve düşmesi gerçek çarpışma şekilleriyle hesaplansın. Normal geçişler zıplamadan yürünebilsin.
- **Hedef listesi:** her tasarımda ulaşılması gereken yerler yazılsın (giriş → her oda, kat, balkon ve çatı çıkışı).
- Merdivenler iki yönde de denensin. Giriş basamağının önü ve üst sahanlık da kontrole girsin.
- Hata raporu engelin koordinatını, bloğunu ve nedenini versin.
- Test hem kuru çalıştırmada hem de inşadan sonra gerçek dünyada çalışsın.

`command` aracıyla veya doğrudan gönderilen ham komutlar korunan alan denetimini atlayabilir. Bunları inşa sonrası test yakalar.

**Bitti sayılır:** bilerek hatalı yapılan örnekler (alçak tavan, kapı önünde blok, merdiveni kesen kat döşemesi) yakalanıyor, sağlam örnekler geçiyor ve elle yürüyerek yapılan deneme aynı sonucu veriyor. Bir hedefe ulaşılamayan yapı tamamlandı sayılmıyor.

## Aşama 4: Şekil denetimleri ve tuzak kapısı araçları

**Yapılacaklar**
- Boşluk, desteksiz parça ve havada kalan blok kontrollerini gerçek blok şekline ve oyunun destek kurallarına geçir. Bilerek havada bırakılan süslemeler hata değil uyarı olsun.
- Tuzak kapısı için niyet bazlı araçlar ekle: pencere kepengi, masa kenarı, korniş, saksı kenarı. `facing`, `half` ve `open` değerlerini araç hesaplasın.
- Yarım blok yerleşiminde üst, alt ve çift seçimini çevresine göre denetle.

**Bitti sayılır:** her araç dört yönde doğru sonuç veriyor ve bilinen yanlış pozitifler test örnekleriyle kapatılmış.

## Aşama 5: Şekil derleyici

**Yapılacaklar**
- Geometri kütüphanesi: taban çizgisi yükseltme, kemer, kubbe, eğri, eğimli çatı, tekrar ve simetri. Parçalar "duvar", "çatı", "süs" diye etiketlensin.
- Her bloğu 2×2×2 örnekle ve dolu parçaların **konumuna** en çok uyan bloğu seç:

  | Dolu parça | Blok |
  |---|---|
  | 8/8 | tam blok |
  | 7/8 | iç köşe basamak |
  | 6/8 | düz basamak |
  | 5/8 | dış köşe basamak |
  | 4/8, alt veya üst yarı | yarım blok |

- Basamak köşe şeklinin komşulardan nasıl türediğini hesaba kat. Seçilen şekil oyunda geçerli değilse en yakın geçerli seçeneği kullan.
- İnce detayları (korkuluk, sütun, kepenk) ayrı kurallarla duvar, çit, parmaklık ve tuzak kapısına çevir.
- Malzemeyi renge ve dokuya göre seç. Gerektiğinde basamağı ve yarım bloğu olan aileler tercih edilsin.
- `*_gen.py` dosyalarında tekrar eden yardımcıları (`put`, `box`, `rpc` vb.) bu kütüphanede topla. Eski dosyaları değiştirmek zorunlu değil.

**Bitti sayılır:** kemer, kubbe ve eğimli çatı örnekleri elle yön düzeltmesi gerekmeden derleniyor; Aşama 2 ve 3 testlerinden geçiyor.

## Aşama 6: Kamera ve gerçek yapı denemesi

**Yapılacaklar**
- İstenen konum ve açıdan görüntü alan bir kamera ekle.
- Küçük ama kemeri, kubbesi ve içine girilebilen bir bölümü olan bir yapı seç ve akışı baştan sona uygula.

**Gerçek yapı iş akışı**
1. **Referans:** fotoğraflardan ve ölçülerden oranları çıkar.
2. **Ölçek:** korunacak en küçük önemli detaya göre bir bloğun kaç metre olacağını seç.
3. **Ana şekil:** dış kütleyi ve iç mekânı kodla tarif et.
4. **Geçiş planı:** hedef listesini ve korunan alanları belirle.
5. **Derleme:** şekli bloklara çevir.
6. **Minecraft dokunuşu:** pencere derinliği, süsleme, ışık ve doku çeşitliliği ekle.
7. **Kontrol:** kuru çalıştırma, bağlantı ve geçiş testleri.
8. **İnşa ve karşılaştırma:** inşa et, testleri tekrarla, referansla aynı açıdan görüntü al ve farkları düzelt.

**Bitti sayılır:** bütün hedeflere ulaşılıyor, bağlantı hatası yok ve görsel sonucu sen onaylıyorsun.

---

## Sıra ve bağımlılıklar

| Sıra | Aşama | Dayandığı aşama |
|---|---|---|
| 1 | Güvenli zemin | — |
| 2 | Bağlantılar ve kuru çalıştırma | 1 |
| 3 | Geçilebilirlik | 2 |
| 4 | Şekil denetimleri ve tuzak kapısı | 2 |
| 5 | Şekil derleyici | 2, 3, 4 |
| 6 | Kamera ve gerçek yapı denemesi | 5 |

İlk hedef 1–3. aşamalar. Bunlar bitince mevcut inşa yöntemi de belirgin biçimde daha güvenilir olmalı.

## Riskler ve açık sorular

- `strict` oyun kaynağında doğrulandı (komşu ve şekil güncellemesi yapmıyor), ama oyunda denenmedi. Sunucu sunmuyorsa mod eski yöntemle gönderir.
- Merdiven kuralı (2 boş blok + üçüncünün alttaki 0,8'i) hesaba ve sanal oyuncuya dayanıyor; oyunda elle doğrulanmalı.
- 2×2×2 yöntemi her şekli veremez. Dikey yarım blok yok, ince detaylar ayrı kural ister.
- Büyük yapılarda yol araması ve kuru çalıştırma yavaşlayabilir; yapıyı bölümlere ayırmak gerekebilir.
- Kamera yalnızca istemcide yaşayan bir nesneyle yapıldı; görüntü alınırken (birkaç saniye) oyuncu yönlendirilemez. Uzak açılarda parçaların yüklenmesi için `wait_ticks` artırılabilir.

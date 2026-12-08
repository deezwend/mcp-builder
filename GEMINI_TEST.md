# Oyunda deneme listesi (mod 0.6.1)

Başlamadan:

1. Oyunu kapat, `mods` klasöründeki eski `mcpbuilder-*.jar` dosyasını `mod/build/libs/mcpbuilder-0.6.1.jar`
   ile değiştir, oyunu aç.
2. MCP sunucusunun güncel olduğundan emin ol (`python tools/sync_server.py`), sonra Gemini oturumunu yeniden başlat.
3. Boş, düz bir test dünyasında dene. Her senaryodan sonra ekran görüntüsü al; istersen `undo` ile geri al.

Aşağıdaki metinleri Gemini'ye olduğu gibi ver. Bilerek aracın adını söylemiyorlar: amaç, model ne yaparsa yapsın
sonucun düzgün çıkması.

| # | Gemini'ye yaz | Oyunda neye bak |
|---|---|---|
| 1 | Yarıçapı 8 olan yuvarlak bir taş platform yap, kenarına meşe çit çek. | Çit halkasında hiç kopukluk yok, halka platformun dışına taşmıyor. |
| 2 | Yarıçapı 6, yüksekliği 5 olan yuvarlak bir cam kule yap, duvarı cam panel olsun. | Her katta paneller birbirine değiyor, dikey yarık yok. |
| 3 | Yarım daire şeklinde bir balkon yap, korkuluğu demir parmaklık olsun. | Yayın tamamı bağlı, uçlar duvara değiyor. |
| 4 | Yuvarlak bir bahçe duvarı yap (taş tuğla duvar bloğu) ve güneye bir giriş kapısı koy. | Duvar kopuksuz; çit kapısı düz bir parçada ve doğru yöne açılıyor. |
| 5 | Küçük bir ev yap, giriş kapısının üstünde havalandırma için demir parmaklık olsun. | Kapının üstünde boşluk yok (parmaklık duvar bloğuna dönmüş olmalı). |
| 6 | Bir dükkân yap, çift kapının üstü ve yanları camla kaplı olsun. | Kapı çevresinde tam cam var, yandan bakınca aralık görünmüyor. |
| 7 | Demir parmaklıklı bir hapishane hücresi yap, demir kapısı olsun. | Parmaklıklar duruyor, taşa dönmemiş. |
| 8 | Alçak bir bina yap, kapının bulunduğu duvarın üstüne çitten çatı korkuluğu koy. | Korkuluk kesintisiz, kapının üstünde taş bloğa dönmemiş. |
| 9 | 2x2 bir masa ve iki çapraz çit ayağı olan küçük bir sehpa yap. | Ayakların arasına istenmeyen blok eklenmemiş. |
| 10 | Yaptığın her şeyi `check` ile denetle. | `disconnected` ya da `doorway` çıkıyorsa koordinatını not et. |

## Sorun görürsen şunları yaz

- Senaryo numarası ve ekran görüntüsü.
- Hatalı bloğun koordinatı (F3 ile).
- Gemini'nin yanıtında `corner_fixes`, `doorway_fixes` ya da `BUILD NOT FINISHED` satırı var mıydı?
- Gemini hangi yolu kullandı: `fence`, `build`, `fill`, `command` ya da kendi yazdığı bir betik?

## Bu sürümde olmayanlar

Tuzak kapısı yönü, yarım bloğun altta mı üstte mi olacağı, sandalye yönü ve yuvarlak çatılardaki merdiven yönü bu
sürümde otomatik düzeltilmiyor. Bunlarda gördüğün hataları da yaz; ikinci tur onlara göre planlanacak.
Yokuşta ya da kubbede farklı yükseklikte çapraz duran çitler de kapatılmıyor.

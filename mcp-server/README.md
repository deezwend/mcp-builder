# mcpbuilder-hermes

Minecraft "MCP Builder" modu (NeoForge 26.3) için Hermes Agent MCP köprüsü.

## Köprü 2.2.0 ve mod 0.14.0

Köprü 87 araç sunar. Bunlardan bazıları modun 42 yerel aracından birkaçını birlikte kullanır.
Modu güncelledikten sonra Minecraft'ı ve köprüyü yeniden başlatın. Kamera, hareket,
geri alma önizlemesi ve telemetri için yeni mod gerekir.

İlk denetim için `audit_build` aracına `from`, `to` ve `checks: ["all"]` verin.
Projeye özgü verileri `check_options` ile iletin. Planı, farm türünü veya ölçüm verilerini
sağlamadığınızda ilgili kontroller eksik kalabilir. Denetim oyuncuyu hareket ettirmez.

| Alan | Kılavuz |
| --- | --- |
| Birleşik sonuçlar ve eksik ölçümler | [audit_build](../docs/audit.md) |
| Blok durumları, boşluklar ve NBT | [Tam doğrulama](../docs/full_verify.md) |
| Display teması, kesişim ve simetri | [Geometri](../docs/display_geometry.md) |
| Serbest kamera ve gündüz/gece çekimi | [Kamera](../docs/camera.md) |
| Oda, görüş hattı ve mobilya kullanımı | [İç mekân](../docs/room_tools.md) |
| Su, lav ve çevresel risk tahminleri | [Sıvılar](../docs/fluid_tools.md) |
| Eşya akışı ve üretim ölçümü | [Farm](../docs/farm_tools.md) |
| Gerçek oyuncu hareketi ve geri alma önizlemesi | [Rota testi](../docs/traversal.md) |
| Sunucu ölçümleri ve çok noktalı redstone kaydı | [Telemetri](../docs/telemetry.md) |

`test_traversal` varsayılan olarak yalnızca planı kontrol eder. `execute: true` gerçek oyuncuyu yürütür.
`server_telemetry` ve `record_redstone` tek oyunculu dünyada entegre sunucuyu kullanabilir.
Uzak sunucudan ölçüm için uyumlu NeoForge sunucusunda mod, sunucu ayarında açık izin ve yetki gerekir.
İstemci ölçümlerini sunucunun bütün olaylarının kaydı olarak yorumlamayın.

```
Hermes Agent  ──stdio(MCP)──▶  server.py  ──HTTP JSON-RPC──▶  127.0.0.1:25590/mcp
                                                              (MCP Builder modu, oyun içinde)
```

## Oyun içi kontroller ve canlı yayın (mod 0.14.0)

| Tuş | Ne yapar |
| --- | --- |
| F8 | Yapımı duraklatır, yeniden basınca sürdürür. Süren yapım yoksa hiçbir şey yapmaz, bunu söyler. |
| F9 | Tüm yapım işlerini iptal eder. Konmuş bloklar yerinde kalır. |
| F10 | Son yapımı geri alır. 5 saniye içinde ikinci basış ister. Yapım sürerken ikinci basış önce hepsini durdurur, sonra geri alır. |

Tuşlar Seçenekler > Kontroller altında değişir. Aynı işler komutla da yapılır:

```
/mcpbuilder status | pause | resume | cancel | undo
/mcpbuilder speed <1-50>
/mcpbuilder sounds|particles|bossbar|broadcast|summary|preview|cinematic on|off
/mcpbuilder preview clear
```

Bütün ayarlar Modlar > MCP Builder > Yapılandır ekranında da vardır ve kalıcıdır.

- **Yayın:** İlerleme action bar'da görünür. Art arda gelen çağrılar tek yapım sayılır; `sessionIdleSeconds` (30 sn) boyunca
  yeni iş gelmezse ya da `announce(progress=100)` denince bir kez özet yazılır. Eksik blok varsa özet "tamamlandı" demez,
  eksik sayısını verir. Ses ve parçacık yalnız gerçekten tamamlanan yapımda çalışır.
- **`announce`:** `message`, `progress` (0-100), `stage`, `tone` (info/success/warning/error), `speaker`, `clear`, `bossbar`, `sound`.
  Yayın kapalıysa ya da sunucu izin vermiyorsa mesajı yalnız oyuncu görür; araç bunu söyler.
- **Hız sınırı:** Yayın komutları `commandsPerTick` sınırının içindedir. Bir yayın komutu bir blok komutunun yerini alır,
  yapım sürerken en çok 10 tick'te bir gider. Eskiyen ilerleme gönderilmez.
- **Duraklatma:** Oyuncu duraklatınca köprü "PAUSED BY THE PLAYER" der. Yapay zekâ işi iptal etmemeli, yeniden göndermemelidir.
- **Önizleme:** `dry_run` alanı `previewSeconds` boyunca, süren yapımın alanı iş bitene kadar çerçeveyle gösterilir. Yalnız sen görürsün.
- **Sinematik mod:** Yapı kat kat yükselir, sonuç bloğu bloğuna aynıdır. Yalnız sırası sonucu değiştirmeyen düz bloklar
  yer değiştirir. Akışkan, düşen blok ya da redstone içeren işler olağan sırayla gider; sonuçtaki `cinematic` satırı nedenini yazar.
  `commandsPerTick` üst sınır olarak kalır, `cinematicLayerTicks` her katın en az ne kadar gösterileceğidir.

## Neden köprü?

Mod zaten `/mcp` üzerinde konuşuyor; Hermes'e `--url` ile doğrudan bağlanabilir. Ama o durumda:

- Oyun kapalıyken MCP keşfi başarısız olur → oturumda hiç tool görünmez, oyunu açmak için Hermes'i yeniden başlatmak gerekir.
- Modun ham çıktısı LLM için düşmanca: palette index'leri, blok başına 30+ tag, 40 KB'lık `layers`.
- Büyük yapılar `maxBlocksPerCall` sınırına takılır; ilerleme takibi ve doğrulama elle yapılır.

Bu sunucu her zaman açıktır (oyun kapalıyken de tool'lar listelenir), endpoint'i modun kendi config'inden bulur, çıktıyı kompaktlaştırır, blueprint tur-gidişini ve parçalı inşayı yönetir.

## Kurulum (bu makinede yapıldı)

```bash
hermes mcp add mc \
  --command "C:/Users/remix/AppData/Local/Programs/Python/Python313/python.exe" \
  --args "C:/Users/remix/mcp-servers/mcpbuilder/server.py"
```

Hermes tool adları: `mcp__mc__status`, `mcp__mc__build`, ... (yeni oturum veya `/reload-mcp` gerekir).

Bağımlılık yok — sadece Python 3.9+ standart kütüphanesi.

## Tool'lar

| Tool | Ne yapar |
|---|---|
| `status` | Endpoint, mod limitleri, oyuncu konumu/yönü, önerilen build origin + rotation, `/setblock`/`/fill` izinleri |
| `scene` | Tek çağrıda brifing: oyuncu + kompakt arazi haritası (1 karakter = 1 kolon) + bakılan blok/varlık |
| `scan` | Kutuyu okur: `brief` (sayımlar+varlıklar), `layers` (y→z→x karakter grid + legend), `map` (üstten görünüm), `cross_section_x` / `cross_section_z` (yan kesit), `json`; `save_blueprint` ile dosyaya yazar |
| `inspect` | Tek pozisyon: tam state, property'ler, fluid, ışık, içindeki varlıklar |
| `blocks` | `search` / `describe` / `tags`; disk cache sayesinde oyun kapalıyken de çalışır |
| `fill` | Kutuyu tek state ile doldur: `replace`/`hollow`/`outline`/`keep` |
| `place` | Tek tek blok yerleştir (tamir, rötuş) |
| `stairs` | Niyet bazlı merdiven: `direction`, `steps`, `width`, alt destek (`inverted_stairs`/`solid`), korkuluk, sahanlık ve kafa boşluğu |
| `roof` | Çatı üretici: `gable`, `hip`, `pyramid`, `shed` stilleri, saçak çıkıntısı, mahya, üçgen duvar dolgu ve saçak altı ters merdiven |
| `fence` | Çit / duvar / demir parmaklık hattı veya çevre: köşe/ara direkler, başlıklar, arazi takibi ve otomatik hizalanmış kapılar (`gates`) |
| `build` | Blueprint'ten inşa; `auto_fix=true` (varsayılan) ile yaygın merdiven/kapı/basamak/meşale hatalarını otomatik onarır, büyük yapıları otomatik parçalar (`resume=true`) |
| `preview` | Oyun gerekmeden blueprint'i pusula haritası veya dikey yan kesit (`view="both"|"cross_section_x"|"cross_section_z"`) olarak çizer; `auto_fix=true` destekler |
| `check` | Dünyadaki bir bölgeyi genişletilmiş kurallarla denetler (ters merdiven, alt-basamak üstü havada blok, yanlış çit kapısı, havada çit, kapı/yatak/ışık, karanlık iç mekân); yan kesit destekler |
| `screenshot` | Oyun içi ekran görüntüsü alır (metadata + base64 PNG döner, kopyasını `state/last_screenshot.png` altına kaydeder) |
| `verify` | Bölgeyi blueprint ile karşılaştırır (missing/different/extra + pozisyonlar); `fix=true` düzeltir |
| `undo` | Son işlemleri geri alır; `list=true` geçmişi gösterir |
| `command` | Oyuncu olarak komut çalıştırır, chat geri bildirimini döner; yıkıcı komutlar `allow_dangerous` ister |
| `job` | Çalışan build'in ilerlemesi; `cancel=true` iptal eder |
| `announce` | Oyunculara mesaj, ilerleme çubuğu, isteğe bağlı boss bar ve ses (mod 0.14.0) |

## Mod 0.4.0 ile gelenler

Aşağıdakiler oyunda **mod 0.4.0 veya yenisini** ister. Eski mod `dry_run` parametresini yok sayıp gerçekten
inşa edeceği için sunucu bu istekleri eski moda hiç göndermez.

| Tool / parametre | Ne yapar |
|---|---|
| `dry_run=true` (tüm inşa araçları) | Dünyaya dokunmaz; blokların son hâlini, değişecek komşuları, korunan geçiş ihlallerini ve destek sorunlarını döner |
| `walk` | Sanal oyuncu (0,6 × 1,8, gerçek çarpışma şekilleri) başlangıçtan her hedefe yürür ve döner; engelleyen blokları söyler. İnşa araçlarına `walk={start,targets}` olarak da verilebilir |
| `protect` | Kapı ve koridor boşluğunu korur; kapatacak inşa reddedilir. `stairs` kendi kafa boşluğunu kendisi korur |
| `detail` | Tuzak kapısı süsleri: kepenk, denizlik, korniş, duvar kaplaması, saksı kenarı, masa yüzeyi. `facing/half/open` hesaplanır |
| `support` | Oyunun kurallarıyla desteksiz, alt basamak üstünde boşlukta kalan ve havada duran blokları bulur |
| `screenshot(camera=...)` | Oyuncuyu oynatmadan istenen noktadan ve açıdan görüntü alır |
| `strict` (varsayılan açık) | Sunucu destekliyorsa çit, duvar, cam, basamak ve kapı şekilleri `strict` ile en son gönderilir; sonraki komutlar bunları bozamaz |

### Yarım blok boşlukları (`gap_fix`)

İki yöndeki boşluk da denetlenir:

- **Havada kalma:** sandık, çit, fener gibi bir şey alt yarım bloğun üstünde.
- **Kısa kalma:** direk, zincir, kapı ya da asılı fener üst yarım bloğun altında.

Kesin hata olan yerde ilgili yarım blok `double` yapılır ve sonuçta `gap_fixes` altında yazılır. Masa (zemin
üstünde üst yarım blok), raf, tavan, merdiven basamağı, duvara takılı eşya gibi durumlara dokunulmaz. Emin
olunamayanlar (tek blokluk korkuluk, tek tam küp, tuzak kapısı) yalnızca bildirilir.

| Değer | Anlamı |
|---|---|
| `planned` (varsayılan) | Bu inşanın ve (mod 0.4.0'da) bu oturumdaki önceki inşaların yarım blokları |
| `all` | Dünyada önceden duran yarım bloklar da (mod 0.4.0) |
| `off` | Boşluk bilerek bırakıldı |

Mod 0.4.0 kararı gerçek blok şekillerinden verir. Eski modda yalnızca sunucunun blok adına dayanan, daha
temkinli kuralı çalışır; o da yalnızca `build` (`auto_fix` açıkken) ve `place` içinde, aynı çağrıdaki bloklar
için geçerlidir.

### Mod 0.5.0 ile gelenler

- **Temiz ekran görüntüsü:** görüntü yalnızca dünyayı içerir; sohbet, menü, arayüz ve el yoktur. Daha eski
  modda sunucu görüntü almayı reddeder, çünkü başka oyuncuların yazdıkları görüntüye girebilir.
  `include_gui=true` yalnızca kullanıcı isterse verilir.
- **Işık:** canavarlar yalnızca **blok ışığı 0** olan yerde doğar. `check` oyundaki gerçek ışığı okur, gizli
  ışık için az sayıda nokta önerir ve fazla feneri bildirir (bütçe: 4 + her 60 zemin bloğuna 1).
- **Camlı açıklık:** `support` ve inşa sonuçları, camın yanında dört yanı kapalı bir delik kalırsa
  `see-through` olarak bildirir. Açık havaya çıkan boşluklar (korkuluk, camsız kemer) bildirilmez.
- **Yürüyüş:** rota artık en fazla 1 blok düşer (eskiden 3). Başlangıçtan ulaşılabilen 2 blok ve üstü
  korumasız boşluklar `unguarded drops` olarak listelenir.
- `verify` büyük bölgeyi parçalar, boyutsuz dosyayı kabul eder; `strict_empty=true` boş hücreye eklenen bloğu
  da bildirir. `scan save_blueprint` her zaman tek karakterli kod yazar.

**Çift kapılar (0.5.1):** yan yana, aynı yöne bakan iki kapının menteşeleri kendiliğinden eşlenir
(`door_fixes`), böylece açılınca kanatlar ortaya değil kasaya gider. `auto_connect=false` bunu kapatır.

**Yarım kapı (0.5.2):** kapının yalnız alt yarısını yazın; üstüne `' '` ya da hava yazmak fark etmez, üst yarı
eklenir (yüksek bitkiler ve yatak başı da öyle). Üst hücrede başka blok varsa ya da `replace_filter` onu
atlıyorsa sonuçta `incomplete_parts` görünür; `support` dünyadaki yarım kapıları `breaks` olarak bildirir.

**Ters basamak ve sandalye (0.5.2):** `facing` yukarı çıkılan yöndür, sandalyede ise sırtlığın olduğu yandır.
Yalnız kesin olanlar çevrilir ve `stair_fixes` içinde listelenir (`stair_fix=off` ya da `auto_connect=false`
kapatır): iki zemini birleştiren ters merdiven; arkasında en az 3 blok derin üst zemin, önünde açık zemin olan
tek basamak ya da sıra; sırtlığı çit + halı/basınç plakası masasına dayalı sandalye. Şüpheliler `support`
çıktısında `stair` olur. Masa, tezgâh, kolçaklı bank, sıra sıra koltuk, çatı ve süs için uyarı üretilmez.
Arkasındaki yükselti tek blok derinse masadan ayırt edilemediği için de uyarı yoktur. Düz zemindeki bir
bankın hangi yöne bakması gerektiği bloklardan anlaşılamaz; inşa sonuçları `seats` altında her sıranın nereye
baktığını yazar, niyetle karşılaştırın.

**Kemerli pencere (0.5.2):** cam kemerin gerisindeyse, öndeki açıklık ile cam katmanı birlikte tamamen
örtülmelidir. Açıklığın yarısından azını kapatan cam korkuluk sayılır. Aynı katmandaki delik, bir ön ya da
arka katmandaki camla kapanıyorsa bildirilmez.

Merdiven kuralı: her basamağın üstünde 2 boş blok ve üçüncü bloğun alttaki 0,8'i gerekir. Üçüncü bloktaki
**üst yarım blok bile engeldir**; üste kapalı tuzak kapısı engel değildir.

`walk` herhangi bir yoldan ulaşılabiliyorsa geçer. Belirli bir kapıyı sınamak için başlangıç ve hedefi o
kapının iki yanına koyun, `margin` değerini küçük tutun.

### Mod 0.6.0 ile gelenler (sunucu 1.5.0)

Oyun çit, duvar, cam panel ve demir parmaklığı **çaprazdan bağlamaz**. Kapı ise hücrenin kenarında, bu ince
bloklar ortasında durur; yan yana ya da üst üste gelince boşluk görünür.

- **Köşe kapatma (`corner_fix`, varsayılan `auto`):** bir hat yalnız çaprazdan değiyorsa araya aynı bloktan
  bir köşe koyulur (`corner_fixes`). Altında zemin olan hücre, ikisi de uygunsa iç taraf seçilir. İki tek direk
  (masa ayağı), korumalı geçit ve `replace_filter` dışındaki hücreler değişmez.
- **Kapı çevresi (`doorway_fix`, varsayılan `auto`):** kapının üstündeki ve yanındaki cam panel aynı renk tam
  cama, parmaklık/çit/duvar bloğu çevredeki duvar bloğuna döner (`doorway_fixes`). Parmaklıktan kafes, çit
  hattındaki kapı ve duvarın üstünden geçen korkuluk korunur.
- İkisi de yalnız o inşanın (ve bu oturumda daha önce konan) bloklarını değiştirir; `auto_connect=false` ikisini
  de kapatır.
- **Modeller bu iki seçeneği göremez ve geçiremez (0.6.1 / 1.5.1):** hiçbir araç listelemez, sunucu model
  çağrısından ayıklar. Betikler moda doğrudan `corner_fix` / `doorway_fix` = `off` gönderebilir. Kapı üstünde
  parmaklık isteniyorsa kapının hemen üstüne tam blok, parmaklık onun üstüne konur.
- `build`/`preview` palet anahtarındaki fazladan tırnağı (`'"."'`, Antigravity) karakter olarak okur.
- **Daire ve yay:** `fence` aracına `center` + `radius` verin; yay için `start_angle` / `end_angle` (pusula:
  0 kuzey, 90 doğu, saat yönünde). Kapı için `{"angle": 180}`.
- `check`/`support` eski yapılarda da `disconnected` ve `doorway` bildirir; ikisi de "BUILD NOT FINISHED" sayılır.
- `command` ile kapı, çit, çit kapısı, duvar, panel ya da parmaklığın ham `setblock`/`fill` komutu gönderilmez.

Oyunda deneme senaryoları: [GEMINI_TEST.md](../GEMINI_TEST.md).

## Şekil derleyici (`mcshape/`)

Gerçek bir yapıyı katı şekillerle tarif edip bloklara çevirir. Hazır bina şablonu içermez.

```python
from mcshape import Model, geometry as g, preview, client

m = Model()
m.add(g.box(0, 0, 0, 20, 8, 12) - g.box(1, 0, 1, 19, 8, 11), "sandstone")
m.carve(g.arch(8, 12, 0, 3, 0, 1))
m.add(g.dome((10, 8, 6), 6, thickness=1), "waxed_oxidized_cut_copper")
m.compile()
preview.render(m, "onizleme.png")                       # oyun gerekmez
client.place(m.states(), (x, y, z), dry_run=True)       # dünyaya dokunmaz
```

- Malzeme: aile adı (`stone_brick`), karışım (`stone_brick:8,mossy_stone_brick:1`) veya tek blok (`terracotta`).
- Renge en yakın aile: `python -m mcshape.materials 214 196 160`
- Yarım bloktan ince parçalar `post`, `rail`, `pane`, `put` ile tek tek eklenir.
- Dikey eğriler (yuvarlak kule) tam bloktan örülür; Minecraft'ta dikey yarım blok yoktur.
- Tam örnek: `python examples/domed_pavilion.py`

## Geliştirme

`mcp-server/` sunucunun tek düzenlenen kopyasıdır.

```powershell
python tools/sync_server.py        # çalışan ve paylaşılan kopyalara aktar
python tools/test_server.py        # sunucu testleri (sahte mod)
python tools/test_shapes.py        # şekil derleyici testleri
cd mod; ./gradlew harness          # bağlantı, geçiş, destek testleri (gerçek blok kodu, oyun açmadan)
python tools/ingame_test.py --hall # oyun içi doğrulama, ayrı bir test dünyasında
```

## Blueprint formatı

```json
{
  "format": "mcpbuilder-blueprint/1",
  "origin": [100, 64, 200],
  "size": [3, 2, 2],
  "palette": {"#": "minecraft:stone_bricks", "G": "minecraft:glass", ".": "minecraft:air"},
  "layers": [
    ["###", "GGG"],
    ["# #", "G G"]
  ]
}
```

- `layers[0]` en alt y; her layer üstten bakılan bir pusula haritası: satır 0 = kuzey kenarı (satırlar güneye, +z), karakter 0 = batı kenarı (karakterler doğuya, +x). `facing=north` haritada yukarıyı gösterir.
- `build` çıktısı ve `preview` tasarım uyarıları verir; kurallar `design.py` içinde.
- `blocks action=describe` artık blok ailesine göre facing/half/axis açıklaması (`orientation:`) ekler.
- Boşluk `" "` **dokunma** demektir. Hava ile temizlemek için palette'de `"."` gibi bir karaktere `minecraft:air` verin.
- Kaydedilen blueprint'lerde boşluk yoktur; her hücre bir karaktere eşlenir.
- `build` çağrısında `origin` zorunlu (dosyada varsa argümanı atlayabilirsiniz), `rotation` isteğe bağlı.

Örnek:

```json
{
  "palette": {"#": "minecraft:stone_bricks", "G": "minecraft:glass"},
  "layers": [["###", "GGG"], ["# #", "G G"]],
  "origin": [123100, 200, 123070]
}
```

## Tipik akışlar

**1. Keşfet → planla → inşa et → doğrula**
```
status → scene(radius=24) → blocks(action="describe", block="minecraft:oak_stairs")
→ build(palette=..., layers=..., origin=...) → verify(blueprint_file=...) → undo(steps=N)
```

**2. Mevcut bir yapıyı kopyala**
```
scan(from=..., to=..., save_blueprint="kale")   # world → dosya
build(blueprint_file="kale", origin=[yeni x,y,z], rotation="clockwise_90")
```

**3. Büyük yapı**
`build` blok sayısı `maxBlocksPerCall`'ı (varsayılan 100.000) aşarsa y-tabanlı parçalara böler. `wait_seconds` bütçesi dolarsa "partial" döner:
```
job(wait_seconds=60) → build(resume=true)
```
Parçalı inşada her parça ayrı undo girdisi oluşturur; `build` çıktısı `undo steps=N` önerir.

**4. Onarım**
```
verify(blueprint_file="kale", fix=true) → verify(blueprint_file="kale")
```

## Endpoint keşfi ve ayarlar

Sırayla şunlara bakar:

1. `MCPBUILDER_URL` (tam URL) / `MCPBUILDER_TOKEN`
2. `MCPBUILDER_CONFIG` (toml yolu)
3. `%APPDATA%\.minecraft\config\*mcpbuilder*.toml`
4. `%APPDATA%\.minecraft\versions\*\config\*mcpbuilder*.toml` — en yeni mtime kazanır (bu makinede `versions/blueeser10/config/mcpbuilder-startup.toml`)
5. Bulunamazsa `http://127.0.0.1:25590/mcp`

Mod config'inden okunanlar: `bindAddress`, `port`, `authToken`, `maxBlocksPerCall`, `maxScanVolume`, `undoHistory`, `allowCommands`, `commandsPerTick`.

`MCPBUILDER_MC_DIR` ile .minecraft klasörünü elle verebilirsiniz.

## Dosya düzeni

```
server.py          stdio MCP sunucusu (stdlib)
design.py          facing notları, tasarım rehberi, çizim ve lint kuralları
cache/blocks.json  blok bilgisi cache'i (oyun kapalıyken de kullanılır)
blueprints/        scan ile kaydedilen varsayılan blueprint klasörü
state/             yarıda kalan parçalı build'in resume durumu
smoke_test.py      canlı oyunla uçtan uca test (inşa + undo)
```

## Sorun giderme

| Belirti | Çözüm |
|---|---|
| `status` OFFLINE | Oyunu aç, dünyaya gir; modun yüklü olduğundan emin ol. Config yolunu çıktıda gösterir. |
| 401 | Mod config'inde `authToken` var; `MCPBUILDER_TOKEN` aynı değere ayarla. |
| "The server does not let this player use /setblock" | OP yetkisi veya singleplayer'da cheats gerekli. |
| "outside the loaded area" | Chunk yüklü değil; oyuncuyu yaklaştır veya render distance artır. |
| "PAUSED BY THE PLAYER" | Oyuncu F8 ile duraklattı; hata değildir. F8 veya `/mcpbuilder resume` sürdürür. |
| `state=running` | `job(wait_seconds=...)` ile bekle; hâlâ sürüyorsa `job` tekrar. |
| succeeded=0, "sendCommandFeedback may be off" | Sunucu geri bildirimi kapalı; `scan` ile doğrula. |
| Build aniden "cancelled: left the world" | Oyuncu dünyadan çıktı; mod kuyruğu iptal eder. |
| `verify` yanlış pozitif | `auto_connect` yüzünden fence/stair state'leri farklı olabilir; `verify` alt-küme eşleşmesi kullanır, yine de şüphede `scan(format="layers")`. |
| Büyük scan yavaş/limit | `maxScanVolume` (32.768) ve 16.384 kolonluk `terrain` limiti; parçala. |

## Mod 0.7.0 ve köprü 1.6.0 ile doğrulama

Bu sürümde 38 araç vardı. Kurulumda `server.py`, `design.py` ve `diagnostics.py` aynı klasörde olmalı.
Yeni mod yüklendikten sonra Minecraft'ı ve açık MCP oturumunu yeniden başlatın.
Oyun kapalıyken de MCP araç listesi görünür. Eski mod bazı yeni çağrıları karşılayamaz.

`verify` için `from` planın başlangıcıdır. İnşa sırasında kullanılan `rotation` değerini verin ve
normalde `to` alanını boş bırakın. Dönen blok durumlarını Minecraft hesaplar.
`coverage` yalnızca istenen hücreleri sayar. Boş karakterler için hava aramak isterseniz
`strict_empty=true` kullanın. Yalnızca palette belirtilen özellikler karşılaştırılır.
Tanımsız karakterler hatadır. Okunamayan hücre veya sıfır karşılaştırma varsa `INCOMPLETE`
döner ve düzeltme gönderilmez. `fix=true` sonrasında tekrar doğrulayın.
`check` yapısal sonucu ve ışık ölçümlerini ayrı verir.

| Araç | Girdi ve sonuç |
|---|---|
| check_chunks | from, to ile okunabilir hücre sayısı ve eksik chunk koordinatları |
| snapshot / diff | from, to ile alınan son 8 kayıt aynı köprü sürecinde tutulur. diff için snapshot_id verilir. Blok durumları ve takip edilen varlıklar karşılaştırılır. Sandık içeriği kaydedilmez. |
| inspect_nbt | pos ya da uuid, isteğe bağlı fields dizisi. Sunucu debug sorgusu yetki gerektirir. JSON tipleri NBT sayısal türlerini birebir korumaz. |
| check_accessibility | targets dizisindeki blok merkezlerine mevcut oyuncudan görüş ve erişim testi |
| check_interior | from, to kutusuna zemin, duvar ve baş hizası dahil edilir. Dar geçitler, kapalı eşya çevreleri ve sandık kapağı riskleri yaklaşık bulunur. |
| check_geometry | from, to ve axis (x veya z) ile blok türü simetrisi, tek hücrelik boşluklar ve bağlantısız bloklar |
| check_fluid | from, to ve isteğe bağlı start ile akış yönleri, sınırdan çıkış riski ve tahmini sürüklenme yolu. Oyuncu fiziğini çalıştırmaz. |
| check_display | from, to ve isteğe bağlı expected_count ile takibi yapılan display verileri ve görünürlük riskleri. Son görünümü ekran görüntüsüyle kontrol edin. |
| check_stability | from, to kutusunu seconds süresince başlangıçla karşılaştırır. Örnekler arasındaki değişimler kaçabilir. |
| trace_redstone | pos konumunda 1–400 istemci tick'i boyunca komşu sinyali ve durum değişimleri. Sunucu içindeki tüm geçişleri göremez. |
| test_interaction | pos için nişan ve erişim. execute=true gerçek sağ tıklama gönderir. İki el boş olmalı, ekran menüsü kapalı olmalı, komutlar etkin olmalı. Eylem geri alınamayabilir. |
| check_spawn | from, to ve mob ile zemini, varlık boyutlarına uygun alanı ve ışığı ölçer. Biyom, oyuncu mesafesi ve sunucu limitlerini sınamaz. |
| test_farm | pos konumundaki tek kabın iki NBT ölçümünden net değişim ve saatlik tahmin. İsteğe bağlı item ve seconds. Harici giriş ve çıkışlar dahildir. |
| check_performance | from, to ve seconds ile izlenen varlık yoğunluğu, istemci FPS ve ping. Sunucu TPS ve MSPT verisi içermez. |

Yeni bölge analizleri en fazla 32.768 hücre kabul eder. check_interior, check_spawn ve check_fluid
için sınır 1.024 hücredir. seconds 0,1–60 saniye arasındadır ve varsayılanı 5'tir.
Raporların examples alanı örnekler içerir, toplam sayı count alanındadır.

Çevrimdışı kontroller için `py -3 tools/test_diagnostics.py`, `py -3 tools/test_server.py`,
`py -3 tools/test_shapes.py` ve mod dizininde `.\gradlew.bat build harness` çalıştırılır.

## Mod 0.8.0 ve köprü 1.7.0 · Mimari ve iç mekân denetimi

45 araç için köprü klasöründeki Python modüllerini birlikte kullanın. PNG için Pillow ve
colors.json kullanılır. Bu bölümdeki araçlar gerçek dünyayı değiştirmez.

1. `analyze_terrain` için dünya koordinatlarında from/to ve örneğin footprint=[17,13] verin.
   target_y zemin seviyesi, road=[[x1,z1],[x2,z2]] yol uçlarıdır. En iyi beş aday için cut kazıyı,
   fill dolguyu, foundation pozitif değerleri doldurulacak sütunları gösterir. Yol en çok bir blok
   kot farkıyla ilerler. Ağaç ve çatılar yüzeye dahildir. Mağaralar örtülü boşluk adaylarıdır.
   sampled_stride incelenen aday aralığıdır. Biyomlar mod 0.8.0 ile sütun yüzeyinde örneklenir.
2. `simulate_build` için build ile aynı blueprint_file veya palette/layers, origin ve rotation verin.
   dry_run planı taramanın bellek kopyasına uygulanır. Çevre payı bir bloktur. Giriş ve zemin
   için daha geniş from/to verilebilir. En fazla 20.000 açık hücre işlenir. Son üç sahne aynı
   süreçte tutulur. Otomatik rota birinci odadan diğerlerine gider ve geri döner. auto_walk=false
   bunu kapatır. walk için yerel koordinatlar kullanılır. render=true metin katmanlarını verir.
3. `analyze_structure`, `analyze_rooms`, `check_interior`, `preview_scene`, `simulate_redstone`,
   `analyze_terrain` ve `audit_build` ya scene_id ya da from/to kabul eder. Sınır 131.072 hücredir.
   Büyük bölgeler parça parça okunur ve zaman içinde değişebilir. Tarama sınırına uzanan açık
   alanlar oda sayılmaz. Duvarlar, çatı, zemin ve dışarıdan bir sıra boşluk dahil edilmelidir.
4. `check_interior` için headroom 2–6 arasındadır. rooms.examples içindeki target ayak konumu,
   adjacent komşu oda numaralarıdır. issue_counts bulgu sayılarını, issues konumlu örnekleri
   gösterir. Sandalye, sehpa, saksı, pencere hizası, zemin deliği, mum, koridor, kolon ve sahanlık
   kontrolleri tahminidir. Kapı sırtlığı için iki raf veya minder gerekir. Sanal sahnede yeni
   varlıklar ve minderler simüle edilmez. Açık planlarda oda sınırlarını görsel olarak doğrulayın.
5. `preview_scene` için base_y ve cut_y dahil dünya yükseklikleridir. view seçenekleri
   south_east, south_west, north_east, north_west. Görsel yaklaşık blok renk ve şekillerini gösterir.
6. `simulate_redstone` devreyi 1–400 oyun tick'i boyunca modeller. Örnek inputs dizisi
   `[{"pos":[1,64,2],"tick":0,"power":15},{"pos":[1,64,2],"tick":20,"power":0}]`.
   Giriş seviyesi aynı noktadaki sonraki olaya kadar sabittir. transitions sırası tick, konum ve güçtür.
   Yatay toz, repeater, comparator, observer, meşale, piston, bal ve slime desteklenir.
   Dikey toz, güncelleme sırası, hareket eden devre ve quasi-connectivity tam modellenmez.
   Gerçek düzenekte trace_redstone ile karşılaştırın.
7. `audit_build` için canlı bölgede from/to, start (ayak konumu), blueprint_file, origin, rotation
   ve seconds kullanın. İlk 40 odanın rotaları denenir. Yerel ışık, destek ve kararlılık sınırı
   32.768 hücredir. FAIL engeli, INCOMPLETE eksik kontrolleri, WARN incelenecek bulguları gösterir.
   PASS rapor kapsamı içindir. Sanal denetimde canlı ölçümler eksiktir. Akış ve düşme riskleri statiktir.

`py -3 tools/test_planning.py` çevrimdışı testleri çalıştırır. 25591 portundaki ayrı test
istemcisine MCPBUILDER_URL ve MCPBUILDER_CONFIG ile bağlanıldığında --game eklenebilir.

## Mod 0.9.0 ve köprü 1.8.0 · Güvenlik ve doğruluk

- **Parçalı build:** `build(resume=true)` kaldığı parçadan, aynı parça boyutuyla ve aynı dünyada devam eder.
  İptal edilen ya da hata veren parçada durur, sonrakileri göndermez.
- **Boyut ya da dünya değişimi:** Oyuncu başka boyuta ya da dünyaya geçerse çalışan ve sıradaki işler iptal edilir.
- **Dolu kaplar:** İçinde eşya olan sandık, fıçı vb. üstüne build, `fill`, undo ya da ham `setblock`/`fill`
  reddedilir. Sunucu NBT vermiyorsa içerik bilinmez ve yine reddedilir. Eşyalar silinecekse
  `allow_container_loss=true`; okunabilen içerik undo ile geri gelir.
- **Undo:** Kayıt ait olduğu sunucu ve boyuta bağlıdır; başka yerde çağrılırsa geçmiş değişmez. Build'den sonra
  biri başka blok koyduysa hiçbir şey geri alınmaz; `changed=keep` onları bırakır, `changed=overwrite` üstlerine yazar.
- **Summon:** `command` ile oluşturulan ve tek başına ayırt edilebilen entity undo'ya girer. Arka arkaya summon'lar
  tek adımdır. Aynı anda aynı türden birden çok entity belirirse kayıt tutulmaz ve yanıt bunu söyler.
- **Blok verisi:** `scan(save_blueprint=...)` tabela yazısı, sancak deseni, kafa, çömlek ve (NBT izni varsa) kap
  içeriğini `block_entities` olarak kaydeder; `build` bloklardan sonra `/data` ile yazar. 256 karaktere bölünemeyen
  değerler (ör. uzun kafa dokusu) atlanır ve listelenir. `replace_filter` ile verilen build'de veri yazılmaz.
- **Walk:** Elle açılan kapılar açık hâlinin şekliyle, çarpışan entity'ler (tekne, shulker) engel olarak hesaplanır.
  `check` ters dönük kapıları `door` olarak bildirir.
- **Zamanla değişenler:** `check`, `preview`, `build` ve `audit_build` çürüyecek yaprak, waxed olmayan bakır,
  eriyecek buz/kar, ölecek mercan, lav/ateş yanındaki yanıcı blok ve (check'te) soğuk biyomda açık suyu bildirir.
- **Redstone modeli:** Bir blok yukarı/aşağı giden tel ve katı blok üzerinden güçlü/zayıf besleme eklendi. Modelde
  olmayan parça (hopper, ray, dispenser...) ya da olası quasi-connectivity varsa sonuç `status: INCOMPLETE` olur.

Testler: `py -3 tools/test_safety.py` (oyunsuz), `gradlew harness` (oyunsuz, gerçek blok koduyla),
`py -3 tools/ingame_safety_test.py` (`gradlew runTestClient` ile açılan ayrı test istemcisinde).

## Mod 0.10.0 ve köprü 1.9.0 · Yeni araçlar

- **Atılma koruması:** 256 karakteri aşan, satır sonu, kontrol karakteri ya da `§` içeren komut moddan hiç çıkmaz.
  `command`, betiklerin `run_command` çağrıları ve modun kendi ürettiği komutlar aynı denetimden geçer.
- **Build sağlaması:** Her build, undo ve taşıma bittiğinde dünya planla karşılaştırılır. Yanıt ya "all N blocks are
  as planned" ya da "NOT FINISHED" ve ilk 12 farkı verir (ne planlandı, ne var). Blok türüne bakılır, state'e değil.
- **`display`:** `{kind:"text", text:"GS 5-2", wall:[x,y,z], face:"south", height:1.2}` yazıyı o duvar bloğunun güney
  yüzüne ortalar; `height` büyük harfin blok cinsinden boyudur, `max_width` sığdırır. `kind:"block"` ve `kind:"item"`
  de var. Bir çağrının yarattıkları tek undo adımıdır; `remove_tag` etiketlileri siler.
- **`move`:** `from`/`to` kutusunu `dest` ya da `offset` ile taşır (`mode:"copy"` kopyalar): bloklar, tabela, sancak,
  kafa, kap içeriği ve display'ler. Hedef kutunun tamamı (hava dahil) değişir, önce `dry_run`. Döndürme yoktur.
- **`views`:** Tek çağrı, tek PNG. `mode:"outside"` dört cephe + üstten + çapraz, `mode:"inside"` odanın dört üst köşesi.
- **Kalıcı undo:** Geçmiş oyunun `config/mcpbuilder-undo/` klasöründe durur, oyun kapanınca gitmez. `undo(list=true)`
  tarih ve yerle listeler, `undo(id=N)` tek kaydı geri alır (aynı bloklara dokunan daha yeni kayıt varsa reddeder).

Testler: `py -3 tools/test_features.py` (oyunsuz), `py -3 tools/ingame_features_test.py` (ayrı test istemcisinde).

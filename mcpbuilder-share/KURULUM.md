# MCP Builder Kurulum Rehberi

Bu paket **MCP Builder** Minecraft modunu (NeoForge 26.3, v0.3.0) ve Python tabanlı **MCP sunucusunu** içerir.

## Paket İçeriği
- `mod/mcpbuilder-0.3.0.jar` — Minecraft NeoForge modu
- `mcp-server/` — Python MCP köprü sunucusu (`server.py`, `design.py`, `cache/blocks.json`, `README.md`)
- `.mcp.json` — Örnek MCP yapılandırma dosyası

---

## 1. Minecraft Modunu Kurma
1. **NeoForge 26.3** (Java 25) kurulu bir Minecraft profili hazırlayın.
2. `mod/mcpbuilder-0.3.0.jar` dosyasını Minecraft'ın `mods` klasörüne kopyalayın:
   - Varsayılan konum: `%APPDATA%\.minecraft\mods\`
   - (Özel launcher/instance kullanıyorsanız ilgili instance'ın `mods` klasörüne atın.)
3. Oyunu başlatıp bir dünyaya girin. Mod otomatik olarak `http://127.0.0.1:25590/mcp` adresinde MCP endpoint'ini açar ve config dosyasını (`mcpbuilder-startup.toml`) oluşturur.
   - **Not:** Tek oyunculuda hilelerin (cheats) açık olması veya sunucuda OP yetkisi gerekir (`/setblock` ve `/fill` için).

---

## 2. MCP Sunucusunu Kurma
`server.py` yalnızca **Python 3.9+** standart kütüphanesini kullanır, ekstra `pip install` gerekmez.

1. `mcp-server` klasörünü bilgisayarınızda kalıcı bir yere çıkarın (örneğin `C:\mcp-servers\mcpbuilder\`).
2. Kullandığınız MCP istemcisine göre yapılandırmayı ekleyin:

### Seçenek A: `.mcp.json` ile (Antigravity / Claude Code / uyumlu istemciler)
Proje klasörünüzdeki `.mcp.json` dosyasını açın ve `args` yolunu kendi `server.py` konumunuza göre güncelleyin:
```json
{
  "mcpServers": {
    "mc": {
      "type": "stdio",
      "command": "python",
      "args": ["C:/mcp-servers/mcpbuilder/server.py"],
      "env": {}
    }
  }
}
```
*(Eğer `python` komutu PATH'te değilse, `command` kısmına `python.exe` tam yolunu yazın.)*

### Seçenek B: Hermes CLI ile
```bash
hermes mcp add mc --command "python" --args "C:/mcp-servers/mcpbuilder/server.py"
```

---

## 3. Hızlı Test
1. Minecraft'ı açıp bir dünyaya girin.
2. MCP istemcinizden `status` aracını çağırın; oyuncu konumu ve mod bilgisi geliyorsa kurulum tamamdır.
3. Sorun yaşarsanız `mcp-server/README.md` içindeki **Sorun giderme** tablosuna bakabilirsiniz.

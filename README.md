![FMU | Kare](docs/01-kapak.png)

# FMU | Kare

**Türkçe** · [English](#english)

Windows için ücretsiz ve açık kaynaklı ekran görüntüsü ve ekran kaydı aracı.
Alanı seçersin, üstüne çizersin, kaydedersin ya da doğrudan panoya alırsın.
Aynı seçimden GIF, MP4 ya da WEBP kaydına da geçebilirsin.

## İndir

**[FMU-Kare-Kurulum-1.1.0.exe dosyasını indir](../../raw/main/indir/FMU-Kare-Kurulum-1.1.0.exe)** (59 MB) ve
çalıştır. Windows 10 ya da 11 (64 bit) gerekir. Kurulum
yönetici izni istemez, yalnızca senin kullanıcı hesabına kurar.

Kurulum dosyası imzasız olduğu için Windows ilk çalıştırmada "Windows
kişisel bilgisayarınızı korudu" uyarısı gösterebilir. **Ek bilgi → Yine de
çalıştır** ile devam edilir.

## Ne yapar

![Alan seçimi](docs/02-alan-secimi.png)

**Alan seçimi.** Print Screen'e basınca ekran kararır, fareyle alanı
çizersin. Seçimi kenarlarından ayarlayabilir, içinden tutup taşıyabilirsin.
Yanındaki çubuktan ya da seçime sağ tıklayıp menüden işi seçersin: kaydet,
düzenle, kopyala, GIF, video.

![Düzenleyici](docs/03-duzenleyici.png)

**Düzenleyici.** Ok, kavisli ok, çizgi, kutu, daire, taralı bölge, kalem,
fosforlu kalem, yazı, numara, spot ışığı, bulanıklaştırma ve kırpma. İşaretler
sonradan seçilip taşınabilir, boyutlandırılabilir, rengi ve kalınlığı
değiştirilebilir. Geri al ve yinele vardır.

![Kayıt](docs/04-kayit.png)

**Ekran kaydı.** Kayıt boyunca ekranda süre, duraklat, durdur ve vazgeç
düğmeleri olan küçük bir çubuk durur. Durdurunca açılan önizlemede kaydı
oynatır, başını ve sonunu kırpar, biçimini (GIF, MP4, WEBP) seçersin. İş
bitince ekranın köşesinde dosyayı açan, klasörünü gösteren ve kopyalayan bir
kart çıkar.

## Özellikler

- Ekran görüntüsü: alan, son seçilen alan ya da tam ekran
- Biçimler: PNG, JPG, JPEG, WEBP, BMP; kayıplı biçimlerde kalite ayarı
- Kaydetmeden panoya kopyalama (Ctrl+C)
- Seçilen alanı hatırlama
- 3, 5 ya da 10 saniye gecikmeli çekim
- Ekran kaydı: GIF (en fazla 50 kare/sn), MP4, WEBP animasyon
- GIF için hazır boyutlar (Küçük, Dengeli, Yüksek, En yüksek); önizlemede tahmini
  dosya boyutu görünür
- GIF'te akıllı sıkıştırma: kaynakla fark görülmeyecek kadar azsa küçük dosyayı
  yazar, değilse tam kaliteyle kaydeder
- Kayıtta duraklatma, isteğe bağlı fare imleci ve tıklama vurgusu
- Arka planda çalışır, sistem tepsisinde durur; istenirse Windows ile açılır
- Tek tuşlu, değiştirilebilir kısayollar
- İnternete bağlanmaz, veri toplamaz, reklam içermez

## Kısayollar

| Tuş | İş |
| --- | --- |
| Print Screen | Alan seç, ekran görüntüsü al |
| Pause | Alan seç, kayıt başlat; kayıt sürerken durdur |
| S / Enter | Seçimi kaydet |
| E | Kaydet ve düzenleyicide aç |
| Ctrl+C | Kaydetmeden kopyala |
| G / V / W | GIF / MP4 / WEBP kaydı başlat |
| Ok tuşları | Seçimi 1 piksel kaydır (Shift ile 10) |
| Esc | İptal |

Print Screen ve Pause, Ayarlar → Kısayollar bölümünden değiştirilebilir;
"son alan" ve "tam ekran" işlerine de oradan tuş atanır.

## Sık sorulanlar

**Print Screen çalışmıyor.** Windows bu tuşu Ekran Alıntısı Aracı'na bağlamış
olabilir. Windows Ayarları → Erişilebilirlik → Klavye'de "Ekran yakalamayı
açmak için Print Screen tuşunu kullan" seçeneğini kapat.

**GIF soluk görünüyor.** GIF biçimi bir karede en fazla 256 renk tutar. Oyun
ve video görüntüsünde MP4 ya da WEBP seç; ikisi de tam renklidir.

**Ayarlar nerede duruyor?** `%LOCALAPPDATA%\FMUKare\ayarlar.json`

![Ana ekran](docs/05-ana-ekran.png)

## Kaynaktan çalıştırma

Python 3.12 ya da üstü gerekir.

```
kur.bat      sanal ortamı kurar, paketleri yükler
baslat.bat   programı başlatır
```

Kurulum dosyasını kendin oluşturmak için `kurulum_yap.bat` dosyasını
çalıştır. PyInstaller ile `dist\Kare` klasörünü, [Inno Setup 6](https://jrsoftware.org/isinfo.php)
ile `kurulum_cikti\FMU-Kare-Kurulum-1.1.0.exe` dosyasını üretir.

## Lisans

Programın kendi kodu [MIT lisansı](LICENSE) ile sunulur. Kurulum paketi
PySide6 (Qt), FFmpeg, mss ve NumPy içerir; bunların lisansları ve kaynak
adresleri [UCUNCU-TARAF-LISANSLARI.txt](UCUNCU-TARAF-LISANSLARI.txt)
dosyasındadır ve kurulumla birlikte `lisanslar` klasörüne kopyalanır.

---

<a name="english"></a>

# FMU | Kare (English)

[Türkçe](#fmu--kare) · **English**

A free, open-source screenshot and screen recording tool for Windows. Select
an area, draw on it, then save it or copy it straight to the clipboard. The
same selection can also start a GIF, MP4 or WEBP recording.

The interface is in Turkish.

## Download

**[Download FMU-Kare-Kurulum-1.1.0.exe](../../raw/main/indir/FMU-Kare-Kurulum-1.1.0.exe)** (59 MB) and run
it. Requires Windows 10 or 11 (64-bit). The installer does not
need administrator rights; it installs for the current user only.

The installer is not code-signed, so Windows may show a "Windows protected
your PC" warning on first run. Choose **More info → Run anyway** to continue.

## What it does

**Area selection.** Press Print Screen, the screen dims, and you drag out an
area. You can resize the selection from its edges or move it. Pick an action
from the bar next to it, or right-click the selection for the menu: save,
edit, copy, GIF, video.

**Editor.** Arrow, curved arrow, line, box, ellipse, hatched zone, pen,
highlighter, text, numbered marker, spotlight, blur and crop. Marks can be
selected afterwards to move, resize, recolour or change thickness. Undo and
redo are available.

**Screen recording.** A small control bar stays on screen while recording,
with the elapsed time and pause, stop and discard buttons. When you stop, a
preview window lets you play the recording, trim its start and end, and choose
the format (GIF, MP4, WEBP). When the file is ready, a card in the corner of
the screen opens it, shows its folder or copies it.

## Features

- Screenshots: area, last selected area or full screen
- Formats: PNG, JPG, JPEG, WEBP, BMP; quality setting for lossy formats
- Copy to clipboard without saving (Ctrl+C)
- Remembers the selected area
- Delayed capture: 3, 5 or 10 seconds
- Screen recording: GIF (up to 50 fps), MP4, animated WEBP
- GIF size presets (Small, Balanced, High, Maximum) with an estimated file size
  shown in the preview
- Smart GIF compression: writes the smaller file when the difference from the
  source is too small to see, otherwise keeps full quality
- Pause while recording; optional mouse cursor and click highlight
- Runs in the background from the system tray; can start with Windows
- Single-key, configurable shortcuts
- No network access, no data collection, no ads

## Shortcuts

| Key | Action |
| --- | --- |
| Print Screen | Select an area and take a screenshot |
| Pause | Select an area and record; stops a running recording |
| S / Enter | Save the selection |
| E | Save and open in the editor |
| Ctrl+C | Copy without saving |
| G / V / W | Start a GIF / MP4 / WEBP recording |
| Arrow keys | Nudge the selection by 1 pixel (10 with Shift) |
| Esc | Cancel |

Shortcuts can be changed under Ayarlar (Settings) → Kısayollar (Shortcuts).

## FAQ

**Print Screen does nothing.** Windows may have bound the key to the Snipping
Tool. Turn off "Use the Print screen key to open screen capture" under Windows
Settings → Accessibility → Keyboard.

**GIFs look washed out.** The GIF format holds at most 256 colours per frame.
For game or video footage choose MP4 or WEBP; both are full colour.

**Where are the settings stored?** `%LOCALAPPDATA%\FMUKare\ayarlar.json`

## Running from source

Requires Python 3.12 or newer.

```
kur.bat      creates the virtual environment and installs the packages
baslat.bat   starts the program
```

To build the installer yourself, run `kurulum_yap.bat`. It produces
`dist\Kare` with PyInstaller and `kurulum_cikti\FMU-Kare-Kurulum-1.1.0.exe`
with [Inno Setup 6](https://jrsoftware.org/isinfo.php).

## License

The program's own code is released under the [MIT license](LICENSE). The
installer bundles PySide6 (Qt), FFmpeg, mss and NumPy; their licenses and
source locations are listed in
[UCUNCU-TARAF-LISANSLARI.txt](UCUNCU-TARAF-LISANSLARI.txt) and are copied to
the `lisanslar` folder on installation.

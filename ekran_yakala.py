# -*- coding: utf-8 -*-
"""
FMU | Kare - ekran goruntusu (PNG/JPG/WEBP/BMP) ve ekran kaydi (GIF/MP4/WEBP).
Cekimden sonra duzenleme, kayittan sonra kirpma, gecikmeli cekim.
Internete baglanmaz; yalnizca kullanici baslattiginda ekrani yakalar.
"""
import json
import math
import os
import queue
import subprocess
import sys
import tempfile
import threading
import time
from datetime import datetime

import mss
import numpy as np
from PySide6.QtCore import (QAbstractNativeEventFilter, QEasingCurve, QMimeData, QObject,
                            QPoint, QPointF, QRect, QRectF, QSize,
                            QStandardPaths, Qt, QTimer, QUrl,
                            QVariantAnimation, Signal)
from PySide6.QtGui import (QAction, QColor, QCursor, QDesktopServices, QFont,
                           QFontMetricsF, QGuiApplication, QIcon, QImage,
                           QImageWriter, QKeySequence, QPainter, QPainterPath,
                           QPainterPathStroker, QPen, QPixmap, QPolygonF,
                           QShortcut)
from PySide6.QtNetwork import QLocalServer, QLocalSocket
from PySide6.QtWidgets import (QApplication, QButtonGroup, QCheckBox,
                               QColorDialog, QComboBox, QDialog, QFileDialog,
                               QFontComboBox,
                               QFrame, QGridLayout, QHBoxLayout, QLabel,
                               QLineEdit, QMenu, QMessageBox, QPushButton, QScrollArea,
                               QSlider, QSpinBox, QStackedWidget,
                               QSystemTrayIcon, QToolButton, QVBoxLayout,
                               QWidget)

APP_NAME = "FMU | Kare"
APP_ID = "FMUKare"          # ayar klasoru, tek kopya adi ve acilis kaydi
OLD_APP_ID = "EkranYakala"  # onceki ad; ayarlar ve acilis kaydi buradan tasinir
SETTINGS_VERSION = 2        # 2: kayitta imlec varsayilan olarak kapali
IS_WIN = sys.platform == "win32"
NO_WINDOW = subprocess.CREATE_NO_WINDOW if IS_WIN else 0
BLUE = "#1D4ED8"

# anahtar: (etiket, dosya uzantisi, Qt bicimi, kalite ayari kullanir mi)
IMAGE_FORMATS = {
    "png": ("PNG", "png", "PNG", False),
    "jpg": ("JPG", "jpg", "JPG", True),
    "jpeg": ("JPEG", "jpeg", "JPG", True),
    "webp": ("WEBP", "webp", "WEBP", True),
    "bmp": ("BMP", "bmp", "BMP", False),
}
VIDEO_FORMATS = [("GIF", "gif"), ("MP4 video (en net, 60+ kare/sn)", "mp4"),
                 ("WEBP animasyon (GIF'ten net ve küçük)", "webp")]
# (etiket, en fazla genislik px; 0 = orijinal)
GIF_SIZES = [("Orijinal (küçültme yok)", 0), ("2K  (en fazla 2560 px)", 2560),
             ("Full HD  (en fazla 1920 px)", 1920), ("HD  (en fazla 1280 px)", 1280),
             ("Orta  (en fazla 960 px)", 960), ("Küçük  (en fazla 640 px)", 640)]
GIF_MAX_FPS = 50      # GIF kare suresi 1/100 sn; 20 ms altini oynaticilar yavaslatir
FPS_RANGE = (1, 240)


def gif_profile(quality):
    """GIF kalite yuzdesini ayarlara cevirir:
    (renk sayisi, dither, her kareye ozel palet mi, aciklama)."""
    if quality >= 90:
        return 256, "sierra2_4a", True, "256 renk, her kareye özel palet (en iyi, büyük dosya)"
    if quality >= 70:
        return 256, "sierra2_4a", False, "256 renk"
    if quality >= 45:
        return 128, "sierra2_4a", False, "128 renk"
    if quality >= 25:
        return 64, "none", False, "64 renk (küçük dosya)"
    return 32, "none", False, "32 renk (en küçük dosya)"


# GIF dosya boyutu genislik x kare hizi ile buyur; hazir secenekler ikisini sinirlar.
GIF_PRESETS = [("Küçük · 640 px, 15 kare/sn", "small"),
               ("Dengeli · 960 px, 20 kare/sn", "balanced"),
               ("Yüksek · 1280 px, 30 kare/sn", "high"),
               ("En yüksek · ayarlardaki değerler (çok büyük dosya)", "max")]
# ad: (en fazla genislik, en fazla kare/sn, kalite yuzdesi); 0 ve None = sinir yok
GIF_PRESET_LIMITS = {"small": (640, 15, 60), "balanced": (960, 20, 80),
                     "high": (1280, 30, 85), "max": (0, 0, None)}


def gif_settings(cfg, preset):
    """Secilen hazir boyuta gore GIF icin (genislik siniri, kare/sn, kalite)."""
    width = int(cfg["gif_size"])
    fps = min(int(cfg["gif_fps"]), GIF_MAX_FPS)
    quality = int(cfg["gif_quality"])
    cap_width, cap_fps, fixed_quality = GIF_PRESET_LIMITS[preset]
    if cap_width:
        width = min(width, cap_width) if width else cap_width
    if cap_fps:
        fps = min(fps, cap_fps)
    if fixed_quality is not None:
        quality = fixed_quality
    return width, fps, quality


def size_text(size):
    kb = size / 1024
    return "%.1f MB" % (kb / 1024) if kb >= 1024 else "%d KB" % max(1, round(kb))


DELAYS = [("Yok", 0), ("3 saniye", 3), ("5 saniye", 5), ("10 saniye", 10)]

# Windows RegisterHotKey degistirici bitleri
MOD_ALT, MOD_CONTROL, MOD_SHIFT, MOD_WIN = 1, 2, 4, 8
# id: (aciklama, varsayilan degistiriciler, varsayilan sanal tus kodu, tur, hedef)
# Varsayilanlar tek tustur (Print Screen ve Pause); tus kodu None = atanmamis.
HOTKEYS = {
    1: ("Görüntü: alan seç", 0, 0x2C, "shot", "select"),
    2: ("Görüntü: son alan", 0, None, "shot", "last"),
    3: ("Görüntü: tam ekran", 0, None, "shot", "full"),
    4: ("Kayıt: alan seç", 0, 0x13, "gif", "select"),
    5: ("Kayıt: son alan", 0, None, "gif", "last"),
    6: ("Kayıt: tam ekran", 0, None, "gif", "full"),
}
HOTKEY_SCHEME = 2   # 1: Ctrl+Shift+1..6 varsayilanli eski duzen
VK_NAMES = {0x2C: "Print Screen", 0x20: "Boşluk", 0x2D: "Insert", 0x2E: "Delete",
            0x24: "Home", 0x23: "End", 0x21: "Page Up", 0x22: "Page Down",
            0x13: "Pause", 0x91: "Scroll Lock", 0x09: "Tab",
            0x25: "Sol", 0x26: "Yukarı", 0x27: "Sağ", 0x28: "Aşağı"}


def default_hotkeys():
    return {str(hid): [entry[1], entry[2]] if entry[2] else None
            for hid, entry in HOTKEYS.items()}


def valid_hotkey(combo):
    """[degistiriciler, sanal tus] bicimce gecerli mi? Tek tus da olabilir;
    o durumda tus baska programlarda kendi isini yapmaz (kullanicinin secimi)."""
    if not (isinstance(combo, (list, tuple)) and len(combo) == 2
            and all(isinstance(v, int) and not isinstance(v, bool) for v in combo)):
        return False
    mods, vk = combo
    return 0 <= mods <= 15 and 1 <= vk <= 254


def hotkey_label(combo):
    if not combo:
        return "Yok"
    mods, vk = combo
    parts = [name for bit, name in ((MOD_CONTROL, "Ctrl"), (MOD_ALT, "Alt"),
                                    (MOD_SHIFT, "Shift"), (MOD_WIN, "Win")) if mods & bit]
    if 0x30 <= vk <= 0x39 or 0x41 <= vk <= 0x5A:
        key = chr(vk)
    elif 0x70 <= vk <= 0x87:
        key = "F%d" % (vk - 0x6F)
    elif 0x60 <= vk <= 0x69:
        key = "Num %d" % (vk - 0x60)
    else:
        key = VK_NAMES.get(vk, "Tuş %d" % vk)
    return "+".join(parts + [key])

DEFAULTS = {
    "save_dir": "",
    "image_format": "png",
    "jpg_quality": 92,
    "copy_clipboard": True,
    "edit_after": True,
    "remember_region": True,
    "delay": 0,
    "video_format": "gif",
    "gif_size": 0,
    "gif_preset": "balanced",
    "gif_fps": 15,
    "gif_quality": 85,   # yuzde; gif_profile() ayarlara cevirir
    "gif_cursor": False,
    "settings_version": SETTINGS_VERSION,
    "gif_max_seconds": 60,
    "trim_after": True,
    "splash": True,
    "start_hidden": True,   # acilista pencere yerine tepside baslar
    "region": None,  # [x, y, w, h] fiziksel piksel
    "hotkeys": None,  # {"1": [degistiriciler, sanal tus] | None}; None = varsayilan
    "hotkey_scheme": HOTKEY_SCHEME,
    "quick_shot": False,    # secim birakilinca eylem cubugu cikmadan kaydeder
    "gif_compress": True,   # kalite ayni kalacaksa daha kucuk dosya veren yolu secer
    "gif_clicks": True,     # kayitta fare tiklamalarini halka ile gosterir
}
BOOL_KEYS = ("copy_clipboard", "edit_after", "remember_region", "gif_cursor",
             "trim_after", "splash", "start_hidden", "quick_shot", "gif_compress",
             "gif_clicks")
RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"

STYLE = """
QWidget#root, QWidget#page, QScrollArea, QDialog { background: #F3F6FB; }
QLabel { color: #111827; }
QWidget#header { background: #FFFFFF; border-bottom: 1px solid #E3E8F0; }
QFrame#card { background: #FFFFFF; border: 1px solid #E3E8F0; border-radius: 14px; }
QLabel#brand { font-size: 17px; font-weight: 600; }
QLabel#h1 { font-size: 21px; font-weight: 600; }
QLabel#h2 { font-size: 14px; font-weight: 600; }
QLabel#muted { color: #4B5563; }
QLabel#key { color: #1D4ED8; background: #E8EEFF; border-radius: 6px; padding: 3px 8px; font-weight: 600; }
QPushButton { border: 1px solid #D5DCE8; border-radius: 10px; background: #FFFFFF;
              padding: 8px 14px; color: #111827; font-weight: 600; }
QPushButton:hover { background: #F3F6FB; }
QPushButton:disabled { color: #9AA3B2; background: #F3F6FB; }
QPushButton#primary { background: #1D4ED8; color: #FFFFFF; border-color: #1D4ED8; }
QPushButton#primary:hover { background: #1E40AF; }
QPushButton#primary:disabled { background: #9DB4EE; border-color: #9DB4EE; color: #FFFFFF; }
QPushButton#danger { background: #DC2626; color: #FFFFFF; border-color: #DC2626; }
QPushButton#tab { border: none; background: transparent; color: #4B5563; padding: 7px 18px; border-radius: 7px; }
QPushButton#tab:checked { background: #E8EEFF; color: #1D4ED8; }
QPushButton#mode { border: 2px solid #D5DCE8; border-radius: 14px; }
QPushButton#mode:checked { border-color: #1D4ED8; background: #EDF2FF; }
QPushButton#pill:checked { background: #1D4ED8; color: #FFFFFF; border-color: #1D4ED8; }
QPushButton#iconbtn { padding: 0; border-color: transparent; background: transparent; }
QPushButton#iconbtn:hover { background: #EEF2F8; }
QPushButton#iconbtn:checked { background: #1D4ED8; }
QToolButton#railtool { border: none; border-radius: 10px; background: transparent;
                       color: #374151; font-size: 11px; font-weight: 600; padding-top: 4px; }
QToolButton#railtool:hover { background: #EEF2F8; }
QToolButton#railtool:checked { background: #1D4ED8; color: #FFFFFF; }
QScrollArea#stage { background: #E4E9F2; border-radius: 14px; }
QLabel#grouptitle { color: #6B7280; font-size: 11px; font-weight: 600; }
QScrollArea#stage > QWidget > QWidget { background: transparent; }
QScrollArea { border: none; }
"""


# --------------------------------------------------------------- ayarlar
def config_path():
    base = QStandardPaths.writableLocation(QStandardPaths.AppConfigLocation)
    os.makedirs(base, exist_ok=True)
    return os.path.join(base, "ayarlar.json")


def _as_int(value, low, high, default):
    try:
        return max(low, min(high, int(value)))
    except (TypeError, ValueError):
        return default


def sanitize_config(raw):
    """Dosyadan gelen ayarlari guvenilmez veri sayar: yalnizca bilinen
    anahtarlari alir, tur ve aralik disindakileri varsayilana cevirir."""
    cfg = dict(DEFAULTS)
    if not isinstance(raw, dict):
        return cfg
    if isinstance(raw.get("save_dir"), str) and "\x00" not in raw["save_dir"]:
        cfg["save_dir"] = raw["save_dir"]
    for key, allowed in (("image_format", list(IMAGE_FORMATS)),
                         ("video_format", [v for _, v in VIDEO_FORMATS]),
                         ("gif_size", [v for _, v in GIF_SIZES]),
                         ("gif_preset", [v for _, v in GIF_PRESETS]),
                         ("delay", [v for _, v in DELAYS])):
        if raw.get(key) in allowed:
            cfg[key] = raw[key]
    cfg["jpg_quality"] = _as_int(raw.get("jpg_quality"), 30, 100, DEFAULTS["jpg_quality"])
    cfg["gif_fps"] = _as_int(raw.get("gif_fps"), FPS_RANGE[0], FPS_RANGE[1], DEFAULTS["gif_fps"])
    old_levels = {0: 90, 1: 60, 2: 35}   # onceki surumdeki uc kademeli ayar
    quality = raw.get("gif_quality")
    cfg["gif_quality"] = _as_int(old_levels.get(quality, quality), 10, 100,
                                 DEFAULTS["gif_quality"])
    cfg["gif_max_seconds"] = _as_int(raw.get("gif_max_seconds"), 0, 600, 60)
    for key in BOOL_KEYS:
        if isinstance(raw.get(key), bool):
            cfg[key] = raw[key]
    if raw.get("settings_version") != SETTINGS_VERSION:
        cfg["gif_cursor"] = False     # eski surumde acik geliyordu; artik kapali baslar
    region = raw.get("region")
    if isinstance(region, list) and len(region) == 4:
        try:
            cfg["region"] = [int(v) for v in region]
        except (TypeError, ValueError):
            pass
    keys = default_hotkeys()
    if isinstance(raw.get("hotkeys"), dict):
        for hid in keys:
            value = raw["hotkeys"].get(hid, keys[hid])
            if value is None or valid_hotkey(value):
                keys[hid] = list(value) if value else None
        if raw.get("hotkey_scheme") != HOTKEY_SCHEME:
            # Eski surumden gelen, kullanicinin dokunmadigi Ctrl+Shift+N kisayollari
            # yeni tek tuslu varsayilana gecer; elle secilmis olanlara dokunulmaz.
            fresh = default_hotkeys()
            for hid in keys:
                old = [MOD_CONTROL | MOD_SHIFT, 0x30 + int(hid)]
                if keys[hid] == old and fresh[hid] and fresh[hid] not in keys.values():
                    keys[hid] = fresh[hid]
    cfg["hotkeys"] = keys
    return cfg


def old_config_path():
    """Program adi degismeden onceki ayar dosyasi."""
    folder = os.path.dirname(config_path())
    return os.path.join(os.path.dirname(folder), OLD_APP_ID, "ayarlar.json")


def load_config():
    path = config_path()
    if not os.path.exists(path):      # ilk acilis: eski addaki ayarlar varsa onlari al
        path = old_config_path()
    try:
        with open(path, "r", encoding="utf-8") as f:
            cfg = sanitize_config(json.load(f))
    except (OSError, ValueError):
        cfg = sanitize_config({})
    if not cfg["save_dir"]:
        pics = QStandardPaths.writableLocation(QStandardPaths.PicturesLocation)
        cfg["save_dir"] = os.path.join(pics or os.path.expanduser("~"), "Kare")
    return cfg


def save_config(cfg):
    try:
        with open(config_path(), "w", encoding="utf-8") as f:
            json.dump(cfg, f, ensure_ascii=False, indent=2)
    except OSError:
        pass


def launch_command():
    """Programi tepside baslatan komut satiri."""
    if getattr(sys, "frozen", False):
        return '"%s" --tray' % sys.executable
    exe = sys.executable
    windowless = os.path.join(os.path.dirname(exe), "pythonw.exe")
    if os.path.exists(windowless):
        exe = windowless
    return '"%s" "%s" --tray' % (exe, os.path.abspath(__file__))


def autostart_enabled():
    if not IS_WIN:
        return False
    import winreg
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY) as key:
            winreg.QueryValueEx(key, APP_ID)
        return True
    except OSError:
        return False


def set_autostart(on):
    """Windows acilisinda baslatmayi acar/kapatir (yalnizca bu kullanici icin)."""
    if not IS_WIN:
        return
    import winreg
    with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY, 0, winreg.KEY_SET_VALUE) as key:
        if on:
            winreg.SetValueEx(key, APP_ID, 0, winreg.REG_SZ, launch_command())
        else:
            try:
                winreg.DeleteValue(key, APP_ID)
            except FileNotFoundError:
                pass


def migrate_autostart():
    """Eski adla yazilmis Windows acilis kaydini yeni ada tasir."""
    if not IS_WIN:
        return
    import winreg
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY, 0,
                            winreg.KEY_READ | winreg.KEY_SET_VALUE) as key:
            winreg.QueryValueEx(key, OLD_APP_ID)      # yoksa OSError
            winreg.DeleteValue(key, OLD_APP_ID)
            winreg.SetValueEx(key, APP_ID, 0, winreg.REG_SZ, launch_command())
    except OSError:
        pass


def available_image_formats():
    supported = {bytes(f).decode().lower() for f in QImageWriter.supportedImageFormats()}
    return [k for k, v in IMAGE_FORMATS.items() if v[2].lower() in supported]


def save_image(img, path, cfg):
    _, _, qt_fmt, uses_quality = IMAGE_FORMATS[cfg["image_format"]]
    quality = int(cfg["jpg_quality"]) if uses_quality else -1
    if not img.save(path, qt_fmt, quality):
        raise RuntimeError("Dosya yazılamadı: " + path)


# --------------------------------------------------------------- koordinat
def screen_phys_rect(screen):
    """Qt ekraninin fiziksel piksel dikdortgeni."""
    g = screen.geometry()
    d = screen.devicePixelRatio()
    return QRect(g.x(), g.y(), round(g.width() * d), round(g.height() * d))


def local_to_phys(screen, rect):
    g = screen.geometry()
    d = screen.devicePixelRatio()
    return QRect(g.x() + round(rect.x() * d), g.y() + round(rect.y() * d),
                 round(rect.width() * d), round(rect.height() * d))


def phys_to_local(screen, rect):
    g = screen.geometry()
    d = screen.devicePixelRatio()
    return QRect(round((rect.x() - g.x()) / d), round((rect.y() - g.y()) / d),
                 round(rect.width() / d), round(rect.height() / d))


def screen_for_phys(rect):
    c = rect.center()
    for s in QGuiApplication.screens():
        if screen_phys_rect(s).contains(c):
            return s
    return None


def virtual_desktop():
    with mss.mss() as sct:
        m = sct.monitors[0]
        return QRect(m["left"], m["top"], m["width"], m["height"])


def grab(rect):
    """Fiziksel dikdortgeni yakalar, QImage dondurur."""
    with mss.mss() as sct:
        shot = sct.grab({"left": rect.x(), "top": rect.y(),
                         "width": rect.width(), "height": rect.height()})
        img = QImage(shot.bgra, shot.width, shot.height, shot.width * 4,
                     QImage.Format_RGB32)
        return img.copy()


def ffmpeg_exe():
    import imageio_ffmpeg
    return imageio_ffmpeg.get_ffmpeg_exe()


_CODEC = []


def intermediate_codec():
    """Gecici kayit icin kodlayici. Kayipsiz RGB varsa o kullanilir: renk
    donusumu olmadigi icin yazilar net kalir ve GIF paleti dogru cikar."""
    if not _CODEC:
        try:
            out = subprocess.run([ffmpeg_exe(), "-hide_banner", "-encoders"],
                                 stdin=subprocess.DEVNULL, capture_output=True,
                                 creationflags=NO_WINDOW).stdout
        except OSError:
            out = b""
        if b"libx264rgb" in out:
            _CODEC.extend(["-c:v", "libx264rgb", "-preset", "ultrafast", "-crf", "0",
                           "-pix_fmt", "bgr0"])
        else:
            _CODEC.extend(["-c:v", "libx264", "-preset", "ultrafast", "-crf", "4",
                           "-pix_fmt", "yuv444p"])
    return list(_CODEC)


def fmt_time(seconds):
    return "%02d:%04.1f" % (int(seconds) // 60, seconds % 60)


# --------------------------------------------------------------- imlec
def _premultiplied(image):
    """QImage -> (h, w, 4) uint16 dizi; BGRA, alfa ile onceden carpilmis."""
    image = image.convertToFormat(QImage.Format_ARGB32_Premultiplied)
    data = np.frombuffer(image.constBits(), dtype=np.uint8)
    rows = data.reshape(image.height(), image.bytesPerLine())[:, :image.width() * 4]
    return rows.reshape(image.height(), image.width(), 4).astype(np.uint16)


def cursor_sprite(scale):
    """Kayda cizilen imlec: koyu govde, beyaz kenar, hafif golge.
    Doner: (dizi, ucun dizi icindeki konumu)."""
    margin = 3 * scale
    img = QImage(18 * scale + 2 * margin, 25 * scale + 2 * margin,
                 QImage.Format_ARGB32_Premultiplied)
    img.fill(Qt.transparent)
    arrow = QPolygonF([QPointF(x, y) for x, y in
                       ((0, 0), (0, 19), (4.6, 14.8), (8.2, 22.5), (11.6, 21),
                        (8.1, 13.4), (14.2, 13.4))])
    p = QPainter(img)
    p.setRenderHint(QPainter.Antialiasing)
    p.translate(margin, margin)
    p.scale(scale, scale)
    p.setPen(Qt.NoPen)
    for offset, alpha in ((2.0, 22), (1.4, 34), (0.8, 46)):   # golge
        p.setBrush(QColor(0, 0, 0, alpha))
        p.drawPolygon(arrow.translated(offset * 0.6, offset))
    p.setPen(QPen(QColor("#FFFFFF"), 2.0, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
    p.setBrush(QColor("#111827"))
    p.drawPolygon(arrow)
    p.end()
    return _premultiplied(img), margin


def click_sprite(scale):
    """Fare tusu basiliyken imlecin altinda gorunen yari saydam halka."""
    size = 44 * scale
    img = QImage(size, size, QImage.Format_ARGB32_Premultiplied)
    img.fill(Qt.transparent)
    p = QPainter(img)
    p.setRenderHint(QPainter.Antialiasing)
    p.setPen(QPen(QColor(29, 78, 216, 210), 2.5 * scale))
    p.setBrush(QColor(29, 78, 216, 60))
    inset = 3.0 * scale
    p.drawEllipse(QRectF(inset, inset, size - 2 * inset, size - 2 * inset))
    p.end()
    return _premultiplied(img), size // 2


def blend(frame, sprite, x, y):
    """Onceden carpilmis BGRA sprite'i kareye (x, y) sol ust kosesinden karistirir."""
    h, w = frame.shape[:2]
    sh, sw = sprite.shape[:2]
    x0, y0, x1, y1 = max(x, 0), max(y, 0), min(x + sw, w), min(y + sh, h)
    if x0 >= x1 or y0 >= y1:
        return
    part = sprite[y0 - y:y1 - y, x0 - x:x1 - x]
    target = frame[y0:y1, x0:x1, :3]
    keep = 255 - part[:, :, 3:4]
    target[:] = (part[:, :, :3] + (target.astype(np.uint16) * keep + 127) // 255).astype(np.uint8)


def mouse_down():
    """Sol ya da sag fare tusu su an basili mi?"""
    if not IS_WIN:
        return False
    import ctypes
    state = ctypes.windll.user32.GetAsyncKeyState
    return bool((state(0x01) | state(0x02)) & 0x8000)


def cursor_pos():
    if not IS_WIN:
        return None
    import ctypes
    from ctypes import wintypes
    pt = wintypes.POINT()
    if ctypes.windll.user32.GetCursorPos(ctypes.byref(pt)):
        return pt.x, pt.y
    return None


# --------------------------------------------------------------- kayit
class Encoder:
    """Ham kaydi istenen bicime (GIF, MP4, WEBP) cevirir. Arayuzden bagimsizdir;
    ilerlemeyi report(asama, yuzde) ile bildirir."""
    NEAR_LOSSLESS_DB = 44.0   # bu PSNR ustunde tek palet gozle ayirt edilemez
    SAMPLE_FRAMES = 12        # akilli sikistirma kararinin verildigi ornek kare sayisi

    def __init__(self, fmt, fps, max_width, quality, compress, out_path, report=None):
        self.fmt = fmt
        self.fps = fps
        self.max_width = max_width
        self.quality = quality
        self.compress = compress
        self.out_path = out_path
        self.report = report or (lambda stage, percent: None)
        self.compressed = False   # kucuk dosya veren tek paletli yol secildi mi

    def _run_ffmpeg(self, args, label=None, span=0.0):
        """ffmpeg calistirir. label ve span (sn) verilirse ilerleme yuzdesi bildirir.
        Doner: (cikis kodu, hata metni)."""
        cmd = [ffmpeg_exe(), "-y", "-loglevel", "error"]
        if not (label and span > 0):
            res = subprocess.run(cmd + args, stdin=subprocess.DEVNULL,
                                 stdout=subprocess.DEVNULL, stderr=subprocess.PIPE,
                                 creationflags=NO_WINDOW)
            return res.returncode, res.stderr.decode("utf-8", "ignore")
        # hata cikisi dosyaya gider; boylece ilerleme okunurken boru dolup tikanmaz
        with tempfile.TemporaryFile() as errors:
            proc = subprocess.Popen(cmd + ["-nostats", "-progress", "pipe:1"] + args,
                                    stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                                    stderr=errors, creationflags=NO_WINDOW)
            last = -1
            for raw in proc.stdout:
                line = raw.decode("ascii", "ignore").strip()
                if line.startswith("out_time_us=") or line.startswith("out_time_ms="):
                    try:
                        done = int(line.split("=", 1)[1]) / 1e6
                    except ValueError:
                        continue
                    pct = max(0, min(99, int(done * 100 / span)))
                    if pct != last:
                        last = pct
                        self.report(label, pct)
            code = proc.wait()
            errors.seek(0)
            return code, errors.read().decode("utf-8", "ignore")

    def _chain(self, fps=None):
        """Kare hizi ve olcekleme suzgecleri."""
        chain = "fps=%s" % (fps if fps is not None else self.fps)
        if self.max_width:
            chain += ",scale='min(%d,iw)':-1:flags=lanczos" % self.max_width
        return chain

    def _gif_psnr(self, gif, tmp, cut, rate):
        """GIF ile kaynagin benzerligi (dB), ayni ornekleme hiziyla. Olculemezse 0."""
        graph = "[0:v]fps=%s[a];[1:v]%s[b];[a][b]psnr" % (rate, self._chain(rate))
        res = subprocess.run([ffmpeg_exe(), "-loglevel", "info", "-i", gif]
                             + cut + ["-i", tmp, "-lavfi", graph, "-f", "null", "-"],
                             stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                             stderr=subprocess.PIPE, creationflags=NO_WINDOW)
        text = res.stderr.decode("utf-8", "ignore")
        mark = text.rfind("average:")
        if res.returncode != 0 or mark < 0:
            return 0.0
        value = text[mark + 8:].split()[0]
        try:
            return float("inf") if value.startswith("inf") else float(value)
        except ValueError:
            return 0.0

    def _single_palette_is_enough(self, tmp, cut, span, colors, work):
        """Kayda yayilmis birkac ornek kareyi tek paletle yazip kaynakla karsilastirir.
        Tum kaydi iki kez kodlamamak icin karar bu kucuk ornekle verilir."""
        rate = "%.4f" % min(2.0, self.SAMPLE_FRAMES / max(span, 0.5))
        sample = os.path.join(work, "ornek.gif")
        vf = ("%s,split[a][b];[a]palettegen=max_colors=%d:stats_mode=full[p];"
              "[b][p]paletteuse=dither=none" % (self._chain(rate), colors))
        code, _ = self._run_ffmpeg(cut + ["-i", tmp, "-vf", vf, sample])
        return code == 0 and self._gif_psnr(sample, tmp, cut, rate) >= self.NEAR_LOSSLESS_DB

    def _gif_in_parts(self, tmp, first, span, extra_inputs, graph, work):
        """GIF'i zaman dilimlerine bolup ayni anda kodlar, sonra yeniden kodlamadan
        birlestirir. GIF suzgecleri tek cekirdek kullandigi icin sure cekirdek
        sayisina yakin oranda kisalir. Kisa kayitlar tek parcada yazilir."""
        frames = int(round(span * self.fps))
        parts = max(1, min(os.cpu_count() or 2, 8, frames // 40))
        label = "GIF yazılıyor"
        if parts == 1:
            return self._run_ffmpeg(
                ["-ss", "%.3f" % first, "-to", "%.3f" % (first + span), "-i", tmp]
                + extra_inputs + ["-lavfi", graph, "-loop", "0", self.out_path], label, span)
        # dilim sinirlari kare araligina denk gelir; kare atlanmaz, yinelenmez
        edges = [first + round(frames * k / parts) / self.fps for k in range(parts)]
        edges.append(first + span)
        jobs = []
        self.report(label, 0)
        for k in range(parts):
            piece = os.path.join(work, "parca%02d.gif" % k)
            errors = tempfile.TemporaryFile()
            proc = subprocess.Popen(
                [ffmpeg_exe(), "-y", "-loglevel", "error", "-ss", "%.4f" % edges[k],
                 "-to", "%.4f" % edges[k + 1], "-i", tmp] + extra_inputs
                + ["-lavfi", graph, piece],
                stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=errors,
                creationflags=NO_WINDOW)
            jobs.append((proc, errors, piece))
        failed = None
        for done, (proc, errors, _) in enumerate(jobs, 1):
            code = proc.wait()
            errors.seek(0)
            text = errors.read().decode("utf-8", "ignore")
            errors.close()
            if code != 0 and failed is None:
                failed = (code, text)
                for other, _, _ in jobs:
                    if other.poll() is None:
                        other.kill()
            self.report(label, min(99, done * 100 // parts))
        if failed:
            return failed
        listing = os.path.join(work, "liste.txt")
        with open(listing, "w", encoding="utf-8") as f:
            for _, _, piece in jobs:
                f.write("file '%s'\n" % piece.replace("\\", "/").replace("'", "'\\''"))
        return self._run_ffmpeg(["-f", "concat", "-safe", "0", "-i", listing, "-c", "copy",
                                 "-loop", "0", self.out_path])

    def _gif_single_palette(self, tmp, cut, first, span, colors, dither, work):
        """Iki gecis: once palet (seyrek orneklenmis karelerden), sonra kodlama.
        Tek geciste 'split' butun kareleri bellekte tutar; uzun kayitta cok yavaslar."""
        palette = os.path.join(work, "palet.png")
        rate = min(self.fps, 5)
        code, err = self._run_ffmpeg(
            cut + ["-i", tmp, "-vf", "%s,palettegen=max_colors=%d:stats_mode=full"
                   % (self._chain(rate), colors), "-update", "1", palette],
            "Renk paleti çıkarılıyor", span)
        if code != 0:
            return code, err
        graph = "[0:v]%s[x];[x][1:v]paletteuse=dither=%s:diff_mode=rectangle" \
            % (self._chain(), dither)
        return self._gif_in_parts(tmp, first, span, ["-i", palette], graph, work)

    def run(self, tmp, start, end, duration):
        """tmp'deki ham kaydi (istenirse start-end araligini) out_path'e yazar."""
        cut = []
        first, span = 0.0, duration
        if start is not None and end is not None:
            cut = ["-ss", "%.3f" % start, "-to", "%.3f" % end]
            first, span = start, end - start
        if self.fmt == "mp4":
            # H.264 cift sayili boyut ister
            if self.max_width:
                vf = "fps=%d,scale='min(%d,iw)':-2:flags=lanczos" % (self.fps, self.max_width)
            else:
                vf = "fps=%d,scale=trunc(iw/2)*2:trunc(ih/2)*2" % self.fps
            code, err = self._run_ffmpeg(
                cut + ["-i", tmp, "-vf", vf, "-c:v", "libx264", "-preset", "medium",
                       "-crf", "18", "-pix_fmt", "yuv420p", "-movflags", "+faststart",
                       self.out_path], "Video yazılıyor", span)
        elif self.fmt == "webp":
            # Animasyonlu WebP: tam renk; kalite %100 ise kayipsiz
            code, err = self._run_ffmpeg(
                cut + ["-i", tmp, "-vf", self._chain(), "-c:v", "libwebp_anim",
                       "-lossless", "1" if self.quality >= 100 else "0",
                       "-q:v", str(max(40, min(self.quality, 95))),
                       "-compression_level", "4", "-loop", "0", "-an", self.out_path],
                "WEBP yazılıyor", span)
        else:
            colors, dither, per_frame, _ = gif_profile(self.quality)
            with tempfile.TemporaryDirectory(prefix="ekranyakala_") as work:
                if per_frame and self.compress:
                    self.report("Kayıt inceleniyor", 0)
                    self.compressed = self._single_palette_is_enough(tmp, cut, span,
                                                                     colors, work)
                if per_frame and not self.compressed:
                    # her kareye kendi paleti: en dogru renk, buyuk dosya
                    graph = ("%s,split[a][b];[a]palettegen=max_colors=%d:stats_mode=single[p];"
                             "[b][p]paletteuse=new=1:dither=%s" % (self._chain(), colors, dither))
                    code, err = self._gif_in_parts(tmp, first, span, [], graph, work)
                else:
                    code, err = self._gif_single_palette(
                        tmp, cut, first, span, colors,
                        "none" if self.compressed else dither, work)
        if code != 0 or not os.path.exists(self.out_path):
            raise RuntimeError("Kayıt dosyası oluşturulamadı:\n" + err[-600:])



class Recorder(QObject):
    """Once ham kaydi alir (recorded), sonra istenen araligi dosyaya cevirir."""
    progress = Signal(str, int)    # asama adi, yuzde
    recorded = Signal(float)  # sure (sn)
    finished = Signal(str)    # dosya yolu
    failed = Signal(str)
    THUMB_WIDTH = 480
    MAX_THUMBS = 240

    def __init__(self, rect, out_path, fmt, fps, max_width, quality,
                 show_cursor, cursor_scale, max_seconds, compress=True,
                 show_clicks=True):
        super().__init__()
        self.rect = rect
        self.out_path = out_path
        self.fmt = fmt
        self.fps = fps
        self.max_width = max_width
        self.quality = quality
        self.show_cursor = show_cursor
        self.cursor_scale = max(1, cursor_scale)
        self.max_seconds = max_seconds
        self.compress = compress
        self.out_fps = None       # dosyaya yazilacak kare hizi; None = kayit hizi
        self.show_clicks = show_clicks
        self.compressed = False   # kucuk dosya veren yol secildi mi
        # imlec gorselleri arayuz is parcaciginda bir kez cizilir
        self.cursor_img, self.cursor_tip = cursor_sprite(self.cursor_scale)
        self.click_img, self.click_mid = click_sprite(self.cursor_scale)
        self.real_fps = 0.0
        self.duration = 0.0
        self.thumbs = []          # (zaman, bgra bayt, genislik, yukseklik)
        self.tmp = None
        self._stop = threading.Event()
        self._paused = threading.Event()
        self._pause_from = 0.0    # duraklatmanin basladigi an
        self._pause_total = 0.0   # bitmis duraklatmalarin toplami
        self.started_at = time.time()

    def start(self):
        self.started_at = time.time()
        threading.Thread(target=self._record_run, daemon=True).start()

    def paused(self):
        return self._paused.is_set()

    def toggle_pause(self):
        now = time.time()
        if self._paused.is_set():
            self._pause_total += now - self._pause_from
            self._paused.clear()
        else:
            self._pause_from = now
            self._paused.set()

    def clock(self):
        """Duraklatmalar haric gecen kayit suresi (sn)."""
        now = self._pause_from if self._paused.is_set() else time.time()
        return max(0.0, now - self.started_at - self._pause_total)

    def stop(self):
        self._stop.set()

    def finish(self, start=None, end=None):
        """Kaydi (istenirse kirparak) son dosyaya cevirir."""
        threading.Thread(target=self._convert_run, args=(start, end),
                         daemon=True).start()

    def discard(self):
        if self.tmp:
            try:
                os.remove(self.tmp)
            except OSError:
                pass
            self.tmp = None

    def _record_run(self):
        # Tahmin edilemeyen adla, yalnizca bu kullaniciya ait gecici dosya
        fd, self.tmp = tempfile.mkstemp(prefix="ekranyakala_", suffix=".mkv")
        os.close(fd)
        try:
            self._record(self.tmp)
            self.recorded.emit(self.duration)
        except Exception as e:  # noqa
            self.discard()
            self.failed.emit(str(e))

    def _convert_run(self, start, end):
        try:
            self._convert(self.tmp, start, end)
            self.finished.emit(self.out_path)
        except Exception as e:  # noqa
            self.failed.emit(str(e))
        finally:
            self.discard()

    def _record(self, tmp):
        r = self.rect
        w, h = r.width(), r.height()
        cmd = [ffmpeg_exe(), "-y", "-loglevel", "error",
               "-f", "rawvideo", "-pix_fmt", "bgra", "-s", "%dx%d" % (w, h),
               "-r", str(self.fps), "-i", "-",
               ] + intermediate_codec() + [tmp]
        proc = subprocess.Popen(cmd, stdin=subprocess.PIPE,
                                stdout=subprocess.DEVNULL,
                                stderr=subprocess.DEVNULL,
                                creationflags=NO_WINDOW)
        mon = {"left": r.x(), "top": r.y(), "width": w, "height": h}
        step = max(1, math.ceil(w / self.THUMB_WIDTH))
        thumb_every, next_thumb = 0.2, 0.0
        written = grabbed = 0
        elapsed = 0.0
        try:
            with mss.mss() as sct:
                t0 = time.perf_counter()
                while not self._stop.is_set():
                    if self._paused.is_set():   # duraklatilan sure kayda girmez
                        time.sleep(0.05)
                        t0 = time.perf_counter() - written / self.fps
                        continue
                    wait = t0 + written / self.fps - time.perf_counter()
                    if wait > 0:
                        time.sleep(wait)
                    shot = sct.grab(mon)
                    grabbed += 1
                    data = shot.raw  # bytearray (BGRA); kopyasiz kullanilir
                    frame = np.frombuffer(data, dtype=np.uint8).reshape(h, w, 4)
                    pos = cursor_pos() if self.show_cursor else None
                    if pos:
                        cx, cy = pos[0] - r.x(), pos[1] - r.y()
                        if 0 <= cx < w and 0 <= cy < h:
                            if self.show_clicks and mouse_down():
                                blend(frame, self.click_img, cx - self.click_mid,
                                      cy - self.click_mid)
                            blend(frame, self.cursor_img, cx - self.cursor_tip,
                                  cy - self.cursor_tip)
                    elapsed = time.perf_counter() - t0
                    if elapsed >= next_thumb:
                        small = np.ascontiguousarray(frame[::step, ::step])
                        self.thumbs.append((written / self.fps, small.tobytes(),
                                            small.shape[1], small.shape[0]))
                        if len(self.thumbs) > self.MAX_THUMBS:
                            self.thumbs = self.thumbs[::2]
                            thumb_every *= 2
                        next_thumb = elapsed + thumb_every
                    # Yakalama gecikirse sure bozulmasin diye kare tekrarlanir
                    need = max(1, min(int(elapsed * self.fps) - written + 1,
                                      self.fps * 2))
                    for _ in range(need):
                        proc.stdin.write(data)
                    written += need
                    if self.max_seconds and elapsed >= self.max_seconds:
                        break
        finally:
            try:
                proc.stdin.close()
            except Exception:
                pass
            proc.wait()
        if written == 0 or not os.path.exists(tmp):
            raise RuntimeError("Kayıt alınamadı.")
        self.real_fps = grabbed / elapsed if elapsed > 0 else 0.0
        self.duration = written / self.fps

    def _convert(self, tmp, start, end):
        enc = Encoder(self.fmt, self.out_fps or self.fps, self.max_width, self.quality,
                      self.compress, self.out_path, self.progress.emit)
        enc.run(tmp, start, end, self.duration)
        self.compressed = enc.compressed


# --------------------------------------------------------------- alan secici
def glyph_icon(name, color="#FFFFFF", size=20):
    """Dugmelerde kullanilan cizgi simgeler (20 birimlik karede cizilir)."""
    pm = QPixmap(size * 2, size * 2)
    pm.setDevicePixelRatio(2)
    pm.fill(Qt.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.Antialiasing)
    p.scale(size / 20, size / 20)
    ink = QColor(color)
    p.setPen(QPen(ink, 1.7, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
    p.setBrush(Qt.NoBrush)

    def line(*pts):
        p.drawPolyline(QPolygonF([QPointF(x, y) for x, y in pts]))
    if name == "save":
        line((10, 3), (10, 12.5))
        line((6, 8.5), (10, 12.5), (14, 8.5))
        line((3.5, 13), (3.5, 16.5), (16.5, 16.5), (16.5, 13))
    elif name == "edit":
        p.drawPolygon(QPolygonF([QPointF(x, y) for x, y in
                                 ((4, 16), (4.8, 12.6), (13.2, 4.2), (15.8, 6.8), (7.4, 15.2))]))
    elif name == "copy":
        p.drawRoundedRect(QRectF(7, 7, 9.5, 9.5), 2, 2)
        line((13, 4.6), (13, 3.5), (3.5, 3.5), (3.5, 13), (4.6, 13))
    elif name == "gif":
        p.drawRoundedRect(QRectF(2, 5, 16, 10), 2.5, 2.5)
        f = QFont()
        f.setPixelSize(6)
        f.setBold(True)
        p.setFont(f)
        p.drawText(QRectF(2, 5, 16, 10), Qt.AlignCenter, "GIF")
    elif name == "video":
        p.drawRoundedRect(QRectF(2.5, 5, 10.5, 10), 2, 2)
        p.drawPolygon(QPolygonF([QPointF(x, y) for x, y in
                                 ((13, 9), (17.5, 6.5), (17.5, 13.5), (13, 11))]))
    elif name == "cancel":
        line((5, 5), (15, 15))
        line((15, 5), (5, 15))
    elif name == "open":
        line((11, 3.5), (16.5, 3.5), (16.5, 9))
        line((16.5, 3.5), (9.5, 10.5))
        line((14, 12), (14, 16.5), (3.5, 16.5), (3.5, 6), (8, 6))
    elif name == "select":      # kesikli cerceve + imlec
        pen = QPen(ink, 1.7, Qt.CustomDashLine, Qt.RoundCap, Qt.RoundJoin)
        pen.setDashPattern([2.2, 2.4])
        p.setPen(pen)
        p.drawRoundedRect(QRectF(2.5, 3, 12.5, 11), 2, 2)
        p.setPen(Qt.NoPen)
        p.setBrush(ink)
        p.drawPolygon(QPolygonF([QPointF(x, y) for x, y in
                                 ((10.5, 9.5), (17.8, 12.4), (14.6, 13.6), (13.4, 16.8))]))
    elif name == "last":        # cerceve + geri donen ok
        p.drawRoundedRect(QRectF(2.5, 6.5, 11, 9.5), 2, 2)
        path = QPainterPath()
        path.moveTo(10.5, 4)
        path.cubicTo(15, 2.6, 18, 6, 16.6, 10.2)
        p.drawPath(path)
        line((8.4, 4.6), (10.9, 2.2))
        line((8.4, 4.6), (11.2, 6.2))
    elif name == "full":        # ekran
        p.drawRoundedRect(QRectF(2.5, 3.5, 15, 10), 2, 2)
        line((10, 13.5), (10, 16.5))
        line((6.5, 16.5), (13.5, 16.5))
    elif name == "camera":
        p.drawRoundedRect(QRectF(2.5, 6, 15, 10), 2.5, 2.5)
        line((7, 6), (8.2, 3.8), (11.8, 3.8), (13, 6))
        p.drawEllipse(QPointF(10, 11), 2.7, 2.7)
    elif name == "record":
        p.drawEllipse(QPointF(10, 10), 7, 7)
        p.setBrush(ink)
        p.drawEllipse(QPointF(10, 10), 2.8, 2.8)
    elif name == "region":
        for (x0, y0), (x1, y1), (x2, y2) in (((3, 7), (3, 3), (7, 3)), ((13, 3), (17, 3), (17, 7)),
                                             ((17, 13), (17, 17), (13, 17)),
                                             ((7, 17), (3, 17), (3, 13))):
            line((x0, y0), (x1, y1), (x2, y2))
    elif name == "sliders":
        for y, knob in ((5.5, 12.5), (10, 6.5), (14.5, 11)):
            line((3, y), (17, y))
            p.setBrush(ink)
            p.drawEllipse(QPointF(knob, y), 1.9, 1.9)
            p.setBrush(Qt.NoBrush)
    elif name == "keyboard":
        p.drawRoundedRect(QRectF(2, 5, 16, 10.5), 2.2, 2.2)
        for x in (5.4, 8.5, 11.6, 14.7):
            p.drawPoint(QPointF(x, 8.6))
        line((6.2, 12.2), (13.8, 12.2))
    elif name == "gear":
        p.drawEllipse(QPointF(10, 10), 2.6, 2.6)
        p.drawEllipse(QPointF(10, 10), 5.6, 5.6)
        for k in range(8):
            a = math.pi / 4 * k
            line((10 + 5.6 * math.cos(a), 10 + 5.6 * math.sin(a)),
                 (10 + 7.8 * math.cos(a), 10 + 7.8 * math.sin(a)))
    elif name == "folder":
        p.drawPolygon(QPolygonF([QPointF(x, y) for x, y in
                                 ((2.5, 5), (8, 5), (9.8, 7.3), (17.5, 7.3), (17.5, 15.5),
                                  (2.5, 15.5))]))
    else:                       # dolu simgeler
        p.setPen(Qt.NoPen)
        p.setBrush(ink)
        if name == "pause":
            p.drawRoundedRect(QRectF(5.6, 4.5, 3.2, 11), 1, 1)
            p.drawRoundedRect(QRectF(11.2, 4.5, 3.2, 11), 1, 1)
        elif name == "play":
            p.drawPolygon(QPolygonF([QPointF(7, 4.5), QPointF(15.5, 10), QPointF(7, 15.5)]))
        elif name == "stop":
            p.drawRoundedRect(QRectF(5.5, 5.5, 9, 9), 1.6, 1.6)
    p.end()
    return QIcon(pm)


DARK_BAR = ("QFrame#capbar{background:#111827;border:1px solid #374151;border-radius:12px;}"
            "QToolButton{color:#E5E7EB;background:transparent;border:none;border-radius:8px;"
            "padding:4px 6px;font-size:11px;}"
            "QToolButton:hover{background:#273244;}"
            "QToolButton#go{background:#1D4ED8;color:#FFFFFF;}"
            "QToolButton#go:hover{background:#2563EB;}"
            "QToolButton#danger{background:#DC2626;color:#FFFFFF;}"
            "QToolButton#danger:hover{background:#EF4444;}"
            "QLabel{color:#FFFFFF;background:transparent;}"
            "QFrame#sep{background:#374151;}")


def bar_button(text, icon, tip, name=None, under=True):
    b = QToolButton()
    b.setIcon(glyph_icon(icon))
    b.setIconSize(QSize(20, 20))
    b.setText(text)
    b.setToolButtonStyle(Qt.ToolButtonTextUnderIcon if under and text
                         else Qt.ToolButtonIconOnly)
    b.setToolTip(tip)
    b.setAccessibleName(text or tip)
    b.setFocusPolicy(Qt.NoFocus)
    b.setCursor(Qt.PointingHandCursor)
    if name:
        b.setObjectName(name)
    return b


def bar_separator():
    line = QFrame()
    line.setObjectName("sep")
    line.setFixedWidth(1)
    return line


class Overlay(QWidget):
    """Alan secici. Surukleyerek secilir; secim sonradan tasinabilir ve
    kenarlarindan boyutlandirilabilir. Secimin yaninda simgeli eylem cubugu
    durur; secime sag tiklayinca ayni eylemler menu olarak acilir."""
    selected = Signal(QRect, str)   # fiziksel dikdortgen, eylem
    cancelled = Signal()
    began = Signal()                # bu ekranda yeni secim basladi
    # (eylem, yazi, simge, tus); None = ayirici
    ACTIONS = [("save", "Kaydet", "save", "S"), ("edit", "Düzenle", "edit", "E"),
               ("copy", "Kopyala", "copy", "Ctrl+C"), None,
               ("rec:gif", "GIF", "gif", "G"), ("rec:mp4", "Video", "video", "V"), None,
               ("cancel", "İptal", "cancel", "Esc")]
    MENU_EXTRA = [("rec:webp", "WEBP animasyon kaydet", "video", "W")]
    MENU_TEXT = {"save": "Görüntüyü kaydet", "edit": "Kaydet ve düzenle",
                 "copy": "Kaydetmeden kopyala", "rec:gif": "GIF kaydet",
                 "rec:mp4": "Video (MP4) kaydet", "cancel": "İptal"}
    KEYS = {Qt.Key_S: "save", Qt.Key_E: "edit", Qt.Key_C: "copy", Qt.Key_G: "rec:gif",
            Qt.Key_V: "rec:mp4", Qt.Key_W: "rec:webp"}
    CURSORS = {"tl": Qt.SizeFDiagCursor, "br": Qt.SizeFDiagCursor,
               "tr": Qt.SizeBDiagCursor, "bl": Qt.SizeBDiagCursor,
               "l": Qt.SizeHorCursor, "r": Qt.SizeHorCursor,
               "t": Qt.SizeVerCursor, "b": Qt.SizeVerCursor, "move": Qt.SizeAllCursor}
    GRIP = 9    # tutamaclarin yakalama yaricapi

    def __init__(self, screen, last_phys, mode, default_action, quick=False):
        super().__init__(None, Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint
                         | Qt.Tool)
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setAttribute(Qt.WA_DeleteOnClose)
        self.setCursor(Qt.CrossCursor)
        self.setMouseTracking(True)
        self._screen = screen
        self.setGeometry(screen.geometry())
        self.default_action = default_action
        self.quick = quick and mode == "shot"   # secim birakilinca hemen uygula
        self.sel = None           # secim, pencere koordinatinda
        self.drag = None          # (tur, baslangic noktasi, baslangic secimi)
        self.pointer = None       # secim yokken kilavuz cizgileri icin fare konumu
        if last_phys is not None and screen_for_phys(last_phys) is screen:
            self.sel = phys_to_local(screen, last_phys)   # hatirlanan alan hazir gelir
        self.bar = QFrame(self)
        self.bar.setObjectName("capbar")
        self.bar.setStyleSheet(DARK_BAR)
        self.bar.setCursor(Qt.ArrowCursor)
        row = QHBoxLayout(self.bar)
        row.setContentsMargins(6, 6, 6, 6)
        row.setSpacing(2)
        self.buttons = {}
        for entry in self.ACTIONS:
            if entry is None:
                row.addSpacing(3)
                row.addWidget(bar_separator())
                row.addSpacing(3)
                continue
            action, text, icon, key = entry
            tip = "%s  (%s)" % (self.MENU_TEXT[action], key)
            if action == default_action:
                tip += " · Enter ya da çift tık"
            b = bar_button(text, icon, tip, "go" if action == default_action else None)
            b.setMinimumWidth(52)
            b.clicked.connect(lambda _=False, a=action: self.confirm(a))
            self.buttons[action] = b
            row.addWidget(b)
        self._place_bar()

    def confirm(self, action=None):
        action = action or self.default_action
        if action == "cancel":
            self.cancelled.emit()
        elif self.sel is not None and self.sel.width() >= 5 and self.sel.height() >= 5:
            self.selected.emit(local_to_phys(self._screen, self.sel), action)

    def clear_selection(self):
        """Baska ekranda secim baslayinca buradaki secim kalkar."""
        if self.sel is not None or self.drag is not None:
            self.sel = self.drag = None
            self._place_bar()
            self.update()

    def _menu(self, global_pos):
        menu = QMenu(self)
        for entry in self.ACTIONS[:-2] + self.MENU_EXTRA + [None, self.ACTIONS[-1]]:
            if entry is None:
                menu.addSeparator()
                continue
            action, _, icon, key = entry
            text = self.MENU_TEXT.get(action) or entry[1]
            act = menu.addAction(glyph_icon(icon, "#111827"), "%s\t%s" % (text, key))
            act.triggered.connect(lambda _=False, a=action: self.confirm(a))
        menu.exec(global_pos)

    # ---- yerlesim
    def _handles(self):
        r = self.sel
        cx, cy = r.center().x(), r.center().y()
        return {"tl": r.topLeft(), "t": QPoint(cx, r.top()), "tr": r.topRight(),
                "r": QPoint(r.right(), cy), "br": r.bottomRight(),
                "b": QPoint(cx, r.bottom()), "bl": r.bottomLeft(),
                "l": QPoint(r.left(), cy)}

    def _hit(self, pos):
        """Fare neyin ustunde: tutamac adi, 'move' (secimin ici) ya da None."""
        if self.sel is None:
            return None
        for name, pt in self._handles().items():
            if abs(pos.x() - pt.x()) <= self.GRIP and abs(pos.y() - pt.y()) <= self.GRIP:
                return name
        return "move" if self.sel.contains(pos) else None

    def _place_bar(self):
        if self.sel is None or self.drag is not None:
            self.bar.hide()
            return
        self.bar.adjustSize()
        bw, bh = self.bar.width(), self.bar.height()
        x = max(4, min(self.sel.right() - bw + 1, self.width() - bw - 4))
        y = self.sel.bottom() + 12
        if y + bh > self.height() - 4:          # altta yer yoksa uste
            y = self.sel.top() - bh - 12
        if y < 4:                               # ustte de yoksa secimin icine
            y = self.sel.bottom() - bh - 12
        self.bar.move(x, y)
        self.bar.show()
        self.bar.raise_()

    # ---- fare ve klavye
    def mousePressEvent(self, e):
        pos = e.position().toPoint()
        if e.button() == Qt.RightButton:
            if self.drag is None and self.sel is not None and self.sel.contains(pos):
                self._menu(e.globalPosition().toPoint())
            else:
                self.cancelled.emit()
        elif e.button() == Qt.LeftButton:
            hit = self._hit(pos)
            if hit is None:                     # bos yere tiklamak yeni secim baslatir
                self.drag = ("new", pos, None)
                self.sel = QRect(pos, pos)
                self.began.emit()
            else:
                self.drag = (hit, pos, QRect(self.sel))
            self._place_bar()
            self.update()

    def mouseMoveEvent(self, e):
        pos = e.position().toPoint()
        if self.drag is None:
            self.setCursor(self.CURSORS.get(self._hit(pos), Qt.CrossCursor))
            if self.sel is None:
                self.pointer = pos
                self.update()
            return
        kind, start, orig = self.drag
        if kind == "new":
            r = QRect(start, pos).normalized()
        elif kind == "move":
            r = orig.translated(pos - start)
            r.moveLeft(max(0, min(r.left(), self.width() - r.width())))
            r.moveTop(max(0, min(r.top(), self.height() - r.height())))
        else:                                   # tutamac: adindaki kenarlar fareyi izler
            left, top, right, bottom = orig.left(), orig.top(), orig.right(), orig.bottom()
            if "l" in kind:
                left = pos.x()
            if "r" in kind:
                right = pos.x()
            if "t" in kind:
                top = pos.y()
            if "b" in kind:
                bottom = pos.y()
            r = QRect(QPoint(left, top), QPoint(right, bottom)).normalized()
        self.sel = r.intersected(self.rect())
        self.update()

    def leaveEvent(self, _):
        if self.pointer is not None:
            self.pointer = None
            self.update()

    def mouseReleaseEvent(self, e):
        if e.button() != Qt.LeftButton or self.drag is None:
            return
        new_selection = self.drag[0] == "new"
        self.drag = None
        if self.sel is not None and (self.sel.width() < 5 or self.sel.height() < 5):
            self.sel = None
        self._place_bar()
        self.update()
        if self.quick and new_selection and self.sel is not None:
            self.confirm()

    def mouseDoubleClickEvent(self, e):
        if (e.button() == Qt.LeftButton and self.sel is not None
                and self.sel.contains(e.position().toPoint())):
            self.drag = None
            self.confirm()

    def keyPressEvent(self, e):
        steps = {Qt.Key_Left: (-1, 0), Qt.Key_Right: (1, 0), Qt.Key_Up: (0, -1),
                 Qt.Key_Down: (0, 1)}
        if e.key() == Qt.Key_Escape:
            self.cancelled.emit()
        elif e.key() in (Qt.Key_Return, Qt.Key_Enter, Qt.Key_Space):
            self.confirm()
        elif e.key() == Qt.Key_C and e.modifiers() == Qt.ControlModifier:
            self.confirm("copy")            # Ctrl+C: kaydetmeden panoya
        elif e.key() == Qt.Key_S and e.modifiers() == Qt.ControlModifier:
            self.confirm("save")
        elif e.key() in self.KEYS and not e.modifiers():
            self.confirm(self.KEYS[e.key()])
        elif e.key() == Qt.Key_R and not e.modifiers():   # varsayilan kayit turu
            self.confirm(self.default_action if self.default_action.startswith("rec:")
                         else "rec:gif")
        elif e.key() in steps and self.sel is not None:   # ok tuslari: ince ayar
            k = 10 if e.modifiers() & Qt.ShiftModifier else 1
            dx, dy = steps[e.key()]
            moved = self.sel.translated(dx * k, dy * k)
            if self.rect().contains(moved):
                self.sel = moved
                self._place_bar()
                self.update()

    @staticmethod
    def _pill(p, rect, text, radius=8):
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(17, 24, 39, 225))
        p.drawRoundedRect(rect, radius, radius)
        p.setPen(Qt.white)
        p.drawText(rect, Qt.AlignCenter, text)

    def paintEvent(self, _):
        p = QPainter(self)
        p.fillRect(self.rect(), QColor(0, 0, 0, 115))
        sel = self.sel
        if sel is not None and sel.width() > 0 and sel.height() > 0:
            p.setCompositionMode(QPainter.CompositionMode_Source)
            p.fillRect(sel, QColor(0, 0, 0, 1))
            p.setCompositionMode(QPainter.CompositionMode_SourceOver)
            p.setPen(QPen(QColor("#3B82F6"), 2))
            p.setBrush(Qt.NoBrush)
            p.drawRect(sel.adjusted(-1, -1, 0, 0))
            d = self._screen.devicePixelRatio()
            txt = "%d × %d" % (round(sel.width() * d), round(sel.height() * d))
            f = QFont()
            f.setPointSize(10)
            f.setBold(True)
            p.setFont(f)
            tw = p.fontMetrics().horizontalAdvance(txt) + 16
            ty = sel.y() - 30 if sel.y() > 34 else sel.y() + 6
            self._pill(p, QRect(sel.x(), ty, tw, 24), txt, 6)
            if self.drag is None or self.drag[0] != "new":
                p.setRenderHint(QPainter.Antialiasing)
                p.setPen(QPen(QColor("#1D4ED8"), 1.5))
                p.setBrush(Qt.white)
                for pt in self._handles().values():
                    p.drawEllipse(QPointF(pt), 4.5, 4.5)
                p.setRenderHint(QPainter.Antialiasing, False)
        elif self.pointer is not None:          # kilavuz cizgileri
            p.setPen(QPen(QColor(255, 255, 255, 90), 1))
            p.drawLine(0, self.pointer.y(), self.width(), self.pointer.y())
            p.drawLine(self.pointer.x(), 0, self.pointer.x(), self.height())
        if sel is None:
            hint = "Sürükleyerek alan seç   •   Esc ya da sağ tık: iptal"
        else:
            hint = ("Enter: %s   •   Ctrl+C: kopyala   •   Sağ tık: tüm seçenekler"
                    "   •   Esc: iptal") \
                % self.MENU_TEXT.get(self.default_action, "kaydı başlat").lower()
        f = QFont()
        f.setPointSize(10)
        p.setFont(f)
        p.setRenderHint(QPainter.Antialiasing)
        hw = p.fontMetrics().horizontalAdvance(hint) + 32
        self._pill(p, QRect((self.width() - hw) // 2, 16, hw, 32), hint)


# --------------------------------------------------------------- kayit gostergesi
PASSIVE_FLAGS = (Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint | Qt.Tool
                 | Qt.WindowDoesNotAcceptFocus)


def exclude_from_capture(widget):
    """Pencereyi ekran yakalamalarindan gizler (Windows 10 2004 ve sonrasi).
    Kullanici pencereyi gorur, kayda girmez. Basarisizsa False doner."""
    if not IS_WIN:
        return False
    try:
        import ctypes
        return bool(ctypes.windll.user32.SetWindowDisplayAffinity(int(widget.winId()), 0x11))
    except Exception:   # eski Windows surumleri
        return False


class RecordFrame(QObject):
    """Kayit sirasinda gorunenler: alanin cevresinde kirmizi cerceve ve her zaman
    acik duran kucuk denetim cubugu (sure, duraklat, durdur, vazgec)."""
    stop_clicked = Signal()
    pause_clicked = Signal()
    cancel_clicked = Signal()

    def __init__(self, phys, fullscreen, stop_hint=""):
        super().__init__()
        self.widgets = []
        screen = screen_for_phys(phys) or QGuiApplication.primaryScreen()
        sg = screen.geometry()
        r = phys_to_local(screen, phys).translated(sg.topLeft())
        t = 3
        if not fullscreen:
            for g in (QRect(r.x() - t, r.y() - t, r.width() + 2 * t, t),
                      QRect(r.x() - t, r.bottom() + 1, r.width() + 2 * t, t),
                      QRect(r.x() - t, r.y(), t, r.height()),
                      QRect(r.right() + 1, r.y(), t, r.height())):
                g = g.intersected(sg)
                if g.isEmpty():
                    continue
                w = QWidget(None, PASSIVE_FLAGS | Qt.WindowTransparentForInput)
                w.setAttribute(Qt.WA_ShowWithoutActivating)
                w.setStyleSheet("background:#ff3b30;")
                w.setGeometry(g)
                w.show()
                self.widgets.append(w)

        panel = QWidget(None, PASSIVE_FLAGS)
        panel.setAttribute(Qt.WA_ShowWithoutActivating)
        panel.setAttribute(Qt.WA_TranslucentBackground)
        outer = QHBoxLayout(panel)
        outer.setContentsMargins(0, 0, 0, 0)
        bar = QFrame()
        bar.setObjectName("capbar")
        bar.setStyleSheet(DARK_BAR)
        outer.addWidget(bar)
        lay = QHBoxLayout(bar)
        lay.setContentsMargins(12, 6, 6, 6)
        lay.setSpacing(4)
        self.dot = QLabel("●")
        self.dot.setStyleSheet("color:#EF4444;font-size:15px;")
        self.label = QLabel("00:00")
        self.label.setStyleSheet("font-weight:bold;font-size:13px;")
        self.label.setMinimumWidth(46)
        self.btn_pause = bar_button("", "pause", "Duraklat", under=False)
        self.btn_pause.clicked.connect(self.pause_clicked)
        btn_stop = bar_button("", "stop", "Durdur ve kaydet" +
                              (" (%s)" % stop_hint if stop_hint else ""), "danger", False)
        btn_stop.clicked.connect(self.stop_clicked)
        btn_cancel = bar_button("", "cancel", "Vazgeç, kaydı sil", under=False)
        btn_cancel.clicked.connect(self.cancel_clicked)
        lay.addWidget(self.dot)
        lay.addWidget(self.label)
        lay.addSpacing(4)
        for b in (self.btn_pause, btn_stop, btn_cancel):
            lay.addWidget(b)
        panel.adjustSize()
        bw, bh = panel.width(), panel.height()
        # Alanin disinda yer varsa oraya; yoksa (tam ekran) ust ortaya konur
        self.inside = False
        if fullscreen or r.bottom() + 8 + bh > sg.bottom():
            if not fullscreen and r.y() - 8 - bh >= sg.y():
                pos = QPoint(r.x(), r.y() - 8 - bh)
            else:
                pos = QPoint(r.center().x() - bw // 2, max(r.y(), sg.y()) + 10)
                self.inside = True
        else:
            pos = QPoint(r.x(), r.bottom() + 8)
        pos.setX(max(sg.x() + 4, min(pos.x(), sg.right() - bw - 4)))
        panel.move(pos)
        panel.show()
        # Alanin icinde kalsa bile kayitta gorunmesin
        self.hidden_from_capture = exclude_from_capture(panel)
        self.widgets.append(panel)
        self.panel = panel
        self.blink = False

    def set_time(self, text, paused=False):
        if self.label is None:
            return
        self.label.setText(text)
        self.blink = not self.blink
        self.dot.setStyleSheet("color:%s;font-size:15px;"
                               % ("#F59E0B" if paused else
                                  "#EF4444" if self.blink else "#7F1D1D"))
        self.btn_pause.setIcon(glyph_icon("play" if paused else "pause"))
        self.btn_pause.setToolTip("Sürdür" if paused else "Duraklat")

    def close(self):
        for w in self.widgets:
            w.close()
            w.deleteLater()
        self.widgets = []
        self.label = None


class ResultCard(QWidget):
    """Cekimden sonra ekranin kosesinde beliren kucuk kart: onizleme ve
    dosyayi ac / klasoru ac / kopyala / duzenle dugmeleri. Kendiliginden kapanir."""
    edit_requested = Signal(str)
    closed = Signal()

    def __init__(self, title, path=None, image=None, detail="", busy=False,
                 editable=False):
        super().__init__(None, PASSIVE_FLAGS)
        self.setAttribute(Qt.WA_ShowWithoutActivating)
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setAttribute(Qt.WA_DeleteOnClose)
        self.path = path
        self.image = image
        outer = QHBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        frame = QFrame()
        frame.setObjectName("capbar")
        frame.setStyleSheet(DARK_BAR)
        outer.addWidget(frame)
        row = QHBoxLayout(frame)
        row.setContentsMargins(10, 10, 10, 10)
        row.setSpacing(12)
        if image is not None and not image.isNull():
            thumb = QLabel()
            pm = QPixmap.fromImage(image.scaled(QSize(240, 150), Qt.KeepAspectRatio,
                                                Qt.SmoothTransformation))
            pm.setDevicePixelRatio(2)
            thumb.setPixmap(pm)
            row.addWidget(thumb)
        col = QVBoxLayout()
        col.setSpacing(2)
        head = QLabel(title)
        head.setStyleSheet("font-weight:bold;font-size:13px;")
        col.addWidget(head)
        self.sub = QLabel(detail or (os.path.basename(path) if path else ""))
        self.sub.setStyleSheet("color:#9CA3AF;font-size:11px;")
        self.sub.setMinimumWidth(190)
        self.sub.setVisible(bool(self.sub.text()))
        col.addWidget(self.sub)
        self.buttons = {}
        if path:
            btns = QHBoxLayout()
            btns.setSpacing(2)
            for key, text, icon, fn in (("open", "Aç", "open", self._open),
                                        ("folder", "Klasör", "folder", self._folder),
                                        ("copy", "Kopyala", "copy", self._copy),
                                        ("edit", "Düzenle", "edit", self._edit)):
                if key == "edit" and not editable:
                    continue
                b = bar_button(text, icon, text)
                b.clicked.connect(fn)
                self.buttons[key] = b
                btns.addWidget(b)
            btns.addStretch()
            col.addSpacing(4)
            col.addLayout(btns)
        col.addStretch()
        row.addLayout(col, 1)
        if not busy:
            close = bar_button("", "cancel", "Kapat", under=False)
            close.setIconSize(QSize(14, 14))
            close.clicked.connect(self.close)
            row.addWidget(close, 0, Qt.AlignTop)
        self.timer = QTimer(self)
        self.timer.setSingleShot(True)
        self.timer.timeout.connect(self.close)
        self.adjustSize()
        screen = QGuiApplication.screenAt(QCursor.pos()) or QGuiApplication.primaryScreen()
        area = screen.availableGeometry()
        self.move(area.right() - self.width() - 16, area.bottom() - self.height() - 16)
        exclude_from_capture(self)      # sonraki cekimlere girmesin
        if not busy:
            self.timer.start(6000)

    def closeEvent(self, e):
        self.closed.emit()
        super().closeEvent(e)

    def set_detail(self, text):
        self.sub.setText(text)
        self.sub.show()

    def enterEvent(self, _):
        self.timer.stop()

    def leaveEvent(self, _):
        if self.timer.interval():
            self.timer.start(2500)

    def _open(self):
        QDesktopServices.openUrl(QUrl.fromLocalFile(self.path))
        self.close()

    def _folder(self):
        QDesktopServices.openUrl(QUrl.fromLocalFile(os.path.dirname(self.path)))
        self.close()

    def _copy(self):
        """Goruntuyu resim olarak, kaydi dosya olarak panoya koyar."""
        clip = QGuiApplication.clipboard()
        if "edit" in self.buttons:
            clip.setImage(QImage(self.path))
        else:
            data = QMimeData()
            data.setUrls([QUrl.fromLocalFile(self.path)])
            clip.setMimeData(data)
        self.buttons["copy"].setText("Kopyalandı")

    def _edit(self):
        self.edit_requested.emit(self.path)
        self.close()


class Countdown(QWidget):
    """Gecikmeli cekim icin geri sayim; bitince kapanir ve done yayar."""
    done = Signal()
    SIZE = 150

    def __init__(self, phys, seconds):
        super().__init__(None, PASSIVE_FLAGS | Qt.WindowTransparentForInput)
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setAttribute(Qt.WA_ShowWithoutActivating)
        self.left = seconds
        screen = screen_for_phys(phys) or QGuiApplication.primaryScreen()
        c = phys_to_local(screen, phys).translated(screen.geometry().topLeft()).center()
        self.setGeometry(c.x() - self.SIZE // 2, c.y() - self.SIZE // 2,
                         self.SIZE, self.SIZE)
        self.timer = QTimer(self)
        self.timer.setInterval(1000)
        self.timer.timeout.connect(self._tick)
        self.timer.start()

    def _tick(self):
        self.left -= 1
        if self.left <= 0:
            self.timer.stop()
            self.close()
            self.done.emit()
        else:
            self.update()

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(29, 78, 216, 230))
        p.drawEllipse(self.rect().adjusted(6, 6, -6, -6))
        f = QFont()
        f.setPixelSize(72)
        f.setBold(True)
        p.setFont(f)
        p.setPen(Qt.white)
        p.drawText(self.rect(), Qt.AlignCenter, str(self.left))


# --------------------------------------------------------------- duzenleyici
# (anahtar, ad, kisayol tusu)
EDIT_TOOLS = [("select", "Seç", "V"), ("arrow", "Ok", "O"),
              ("curve", "Kavisli ok", "A"), ("line", "Çizgi", "L"),
              ("rect", "Kutu", "K"), ("ellipse", "Daire", "D"),
              ("zone", "Bölge", "B"), ("pen", "Kalem", "P"),
              ("marker", "Fosforlu", "F"), ("text", "Yazı", "T"),
              ("step", "Numara", "N"), ("spot", "Spot", "S"),
              ("blur", "Bulanık", "U"), ("crop", "Kırp", "C")]
EDIT_COLORS = ["#EF4444", "#F59E0B", "#FACC15", "#22C55E", "#1D4ED8", "#111827",
               "#FFFFFF"]
# Arac cubugundaki gruplar: (baslik, [arac turleri])
TOOL_GROUPS = [("Seçim", ["select"]), ("Oklar", ["arrow", "curve", "line"]),
               ("Şekiller", ["rect", "ellipse", "zone"]), ("Çizim", ["pen", "marker"]),
               ("Yazı", ["text", "step"]), ("Efekt", ["spot", "blur", "crop"])]
# Her aracin kullandigi ozellikler; sag panel yalnizca bunlari gosterir
_LINE = ("color", "width", "dash")
TOOL_OPTIONS = {"arrow": _LINE + ("double",), "curve": _LINE + ("double",), "line": _LINE,
                "rect": _LINE + ("fill",), "ellipse": _LINE + ("fill",),
                "zone": _LINE + ("fill",), "pen": ("color", "width"),
                "marker": ("color", "width"), "text": ("color", "text"),
                "step": ("color", "text")}
TOOL_HINTS = {"select": "Bir işarete tıkla; sürükleyerek taşı, köşe ve uçlarından "
                        "boyutlandır. Yazıya çift tıkla: düzenle. Delete: sil.",
              "arrow": "Sürükleyerek çiz.", "line": "Sürükleyerek çiz.",
              "curve": "Sürükleyerek çiz; sonra Seç ile eğriliği ayarla.",
              "rect": "Sürükleyerek çiz.", "ellipse": "Sürükleyerek çiz.",
              "zone": "Köşeleri tek tek tıkla; çift tık ya da Enter ile kapat.",
              "pen": "Basılı tutup serbest çiz.", "marker": "Yazının üstünden geçir.",
              "text": "Tıkla ve yaz; Enter ile bitir.",
              "step": "Her tıklama sıradaki numarayı koyar.",
              "spot": "Seçtiğin alan aydınlık kalır, dışı kararır.",
              "blur": "Gizlemek istediğin yeri sürükleyerek seç.",
              "crop": "Kalacak alanı sürükleyerek seç."}
EDIT_WIDTHS = [("İnce", 2), ("Orta", 4), ("Kalın", 8)]
DRAG_TOOLS = ("arrow", "curve", "line", "rect", "ellipse", "pen", "marker",
              "spot", "blur", "crop")
TWO_POINT = ("arrow", "line", "rect", "ellipse", "spot", "blur")
FILLABLE = ("rect", "ellipse", "zone")
STROKED = ("rect", "ellipse", "zone", "line", "pen")
SOLID_HIT = ("text", "step", "blur", "spot")   # ici tiklaninca secilenler


def shape_rect(s):
    return QRectF(s["a"], s["b"]).normalized()


def curve_ctrl(s):
    """Kavisli okun kontrol noktasi; yoksa ortadan yana dogru varsayilan."""
    if "c" in s:
        return s["c"]
    a, b = s["a"], s["b"]
    return QPointF((a.x() + b.x()) / 2 - (b.y() - a.y()) * 0.25,
                   (a.y() + b.y()) / 2 + (b.x() - a.x()) * 0.25)


def text_font(s):
    f = QFont(s["font"]) if s["font"] else QFont()
    f.setPixelSize(max(6, round(s["size"])))
    f.setBold(s["bold"])
    return f


def step_radius(s):
    return max(6.0, s["size"] * 0.62)


def shape_path(s):
    """Isaretin geometrisi; cizim, secim ve isabet testi bunu kullanir."""
    kind, a, b = s["kind"], s["a"], s["b"]
    path = QPainterPath()
    if kind in ("rect", "blur"):
        path.addRect(shape_rect(s))
    elif kind in ("ellipse", "spot"):
        path.addEllipse(shape_rect(s))
    elif kind in ("line", "arrow"):
        path.moveTo(a)
        path.lineTo(b)
    elif kind == "curve":
        path.moveTo(a)
        path.quadTo(curve_ctrl(s), b)
    elif kind in ("pen", "marker", "zone"):
        path.moveTo(s["pts"][0])
        for pt in s["pts"][1:]:
            path.lineTo(pt)
        if kind == "zone":
            path.closeSubpath()
    elif kind == "text":
        fm = QFontMetricsF(text_font(s))
        path.addRect(QRectF(a.x(), a.y(), fm.horizontalAdvance(s["text"]) + 6,
                            fm.height()))
    elif kind == "step":
        path.addEllipse(a, step_radius(s), step_radius(s))
    return path


def shape_handles(s):
    """Secili isarette suruklenebilen noktalar: [(anahtar, nokta)]."""
    if s["kind"] in TWO_POINT:
        return [("a", s["a"]), ("b", s["b"])]
    if s["kind"] == "curve":
        return [("a", s["a"]), ("b", s["b"]), ("c", curve_ctrl(s))]
    return list(bbox_corners(s).items())   # digerleri: cerceve koselerinden olceklenir


OPPOSITE = {"tl": "br", "tr": "bl", "br": "tl", "bl": "tr"}
UNIFORM = ("text", "step")   # en-boy orani korunarak olceklenenler


def bbox_corners(s):
    r = shape_path(s).boundingRect()
    return {"tl": r.topLeft(), "tr": r.topRight(), "br": r.bottomRight(),
            "bl": r.bottomLeft()}


def scaled_shape(s, corner, pt):
    """Isareti, karsi kose sabit kalacak sekilde corner'i pt'ye tasiyarak olcekler."""
    corners = bbox_corners(s)
    anchor, span = corners[OPPOSITE[corner]], corners[corner] - corners[OPPOSITE[corner]]
    fx = max(0.05, (pt.x() - anchor.x()) / span.x()) if abs(span.x()) > 1e-6 else 1.0
    fy = max(0.05, (pt.y() - anchor.y()) / span.y()) if abs(span.y()) > 1e-6 else 1.0
    if s["kind"] in UNIFORM:
        fx = fy = max(fx, fy)

    def move(p):
        return QPointF(anchor.x() + (p.x() - anchor.x()) * fx,
                       anchor.y() + (p.y() - anchor.y()) * fy)
    n = {k: v for k, v in s.items() if k != "cache"}
    for key in ("a", "b", "c"):
        if key in s:
            n[key] = move(s[key])
    if "pts" in s:
        n["pts"] = [move(p) for p in s["pts"]]
    if s["kind"] in UNIFORM:
        n["size"] = max(6.0, s["size"] * fx)
    return n


def shape_hit(s, pt, tol):
    path = shape_path(s)
    filled = s["kind"] in SOLID_HIT or (s["kind"] in FILLABLE and s["fill"] != "none")
    if filled and path.contains(pt):
        return True
    stroker = QPainterPathStroker()
    width = s["width"] * (5 if s["kind"] == "marker" else 1)
    stroker.setWidth(max(width, 2 * tol))
    return stroker.createStroke(path).contains(pt)


def moved_shape(s, d):
    n = {k: v for k, v in s.items() if k != "cache"}
    for key in ("a", "b", "c"):
        if key in s:
            n[key] = s[key] + d
    if "pts" in s:
        n["pts"] = [pt + d for pt in s["pts"]]
    return n


def pixelate(base, rect):
    r = rect.toRect().intersected(base.rect())
    if r.width() < 2 or r.height() < 2:
        return None, r
    block = max(6, min(r.width(), r.height()) // 8)
    small = base.copy(r).scaled(max(1, r.width() // block), max(1, r.height() // block),
                                Qt.IgnoreAspectRatio, Qt.SmoothTransformation)
    return small.scaled(r.size(), Qt.IgnoreAspectRatio, Qt.FastTransformation), r


def fill_path(p, path, color, mode, width):
    """Dolu: yari saydam renk. Tarali: hafif zemin + capraz cizgiler."""
    if mode == "none":
        return
    tint = QColor(color)
    tint.setAlpha(75 if mode == "solid" else 30)
    p.fillPath(path, tint)
    if mode != "hatch":
        return
    p.save()
    p.setClipPath(path, Qt.IntersectClip)
    p.setPen(QPen(QColor(color), max(1.5, width * 0.5)))
    br = path.boundingRect()
    step = 9 + width * 1.5
    x = br.left() - br.height()
    while x < br.right():
        p.drawLine(QPointF(x, br.bottom()), QPointF(x + br.height(), br.top()))
        x += step
    p.restore()


def draw_arrow(p, path, color, width, dash, double):
    """Yol boyunca govde ve ok ucu (cift ucluysa iki basta)."""
    length = path.length()
    if length < 1:
        return
    head = max(14.0, width * 4.5)
    cut = min(head * 0.8, length * 0.45)
    start, end = (cut if double else 0.0), length - cut
    n = 2 if path.elementCount() == 2 else 32
    pts = [path.pointAtPercent(path.percentAtLength(start + (end - start) * i / (n - 1)))
           for i in range(n)]
    body = QPainterPath(pts[0])
    for pt in pts[1:]:
        body.lineTo(pt)
    p.setBrush(Qt.NoBrush)
    p.setPen(QPen(color, width, Qt.DashLine if dash else Qt.SolidLine,
                  Qt.FlatCap, Qt.RoundJoin))
    p.drawPath(body)
    p.setPen(Qt.NoPen)
    p.setBrush(color)
    for at_end in ((True, False) if double else (True,)):
        tip = path.pointAtPercent(1.0 if at_end else 0.0)
        # angleAtPercent saat yonunun tersine derece verir; ekran y ekseni asagi
        ang = -math.radians(path.angleAtPercent(0.999 if at_end else 0.001))
        if not at_end:
            ang += math.pi
        p.drawPolygon(QPolygonF([tip] + [
            QPointF(tip.x() - head * math.cos(ang + d), tip.y() - head * math.sin(ang + d))
            for d in (0.42, -0.42)]))


def draw_shape(p, s, base):
    """Tek bir isareti cizer; hem ekranda hem kaydedilen goruntude kullanilir."""
    kind, color, w = s["kind"], QColor(s["color"]), s["width"]
    path = shape_path(s)
    if kind in FILLABLE:
        fill_path(p, path, color, s["fill"], w)
    if kind in STROKED:
        p.setBrush(Qt.NoBrush)
        p.setPen(QPen(color, w, Qt.DashLine if s["dash"] else Qt.SolidLine,
                      Qt.RoundCap, Qt.RoundJoin))
        p.drawPath(path)
    elif kind in ("arrow", "curve"):
        draw_arrow(p, path, color, w, s["dash"], s["double"])
    elif kind == "marker":
        color.setAlpha(95)
        p.setBrush(Qt.NoBrush)
        p.setPen(QPen(color, w * 5, Qt.SolidLine, Qt.FlatCap, Qt.RoundJoin))
        p.drawPath(path)
    elif kind == "text":
        p.setFont(text_font(s))
        p.setPen(color)
        p.drawText(path.boundingRect().adjusted(3, 0, 0, 0),
                   Qt.AlignLeft | Qt.AlignVCenter, s["text"])
    elif kind == "step":
        radius = step_radius(s)
        p.setPen(Qt.NoPen)
        p.setBrush(color)
        p.drawPath(path)
        f = QFont()
        f.setPixelSize(int(radius * 1.1))
        f.setBold(True)
        p.setFont(f)
        p.setPen(Qt.black if color.lightness() > 170 else Qt.white)
        p.drawText(path.boundingRect(), Qt.AlignCenter, s["text"])
    elif kind == "blur":
        if "cache" not in s:
            s["cache"] = pixelate(base, shape_rect(s))
        img, r = s["cache"]
        if img is not None:
            p.drawImage(r.topLeft(), img)


class InlineEdit(QLineEdit):
    """Goruntu uzerinde yazi girisi; Esc vazgecer."""

    def __init__(self, parent):
        super().__init__(parent)
        self.cancelled = False

    def keyPressEvent(self, e):
        if e.key() == Qt.Key_Escape:
            self.cancelled = True
            self.clearFocus()
        else:
            super().keyPressEvent(e)


class EditCanvas(QWidget):
    """Goruntu uzerine isaret cizme alani. Koordinatlar goruntu pikselidir.
    Isaret sozlukleri yerinde degistirilmez; her degisiklik yeni sozluk koyar,
    boylece gecmis kayitlari ayni sozlukleri guvenle paylasir."""
    changed = Signal()            # icerik ya da gecmis degisti
    selection_changed = Signal()
    zoom_changed = Signal()
    ZOOM_RANGE = (0.1, 8.0)

    def __init__(self, image):
        super().__init__()
        self.base = image
        self.shapes = []
        self.undo_stack = []
        self.redo_stack = []
        self.tool = "arrow"
        self.style = {"color": EDIT_COLORS[0], "width": 4, "fill": "none",
                      "dash": False, "double": False,
                      "font": "", "size": 30, "bold": True}   # font "" = sistem yazi tipi
        self.selected = None
        self.draft = None
        self.hover = None         # bolge cizerken fare konumu
        self.drag = None          # [anahtar, son nokta, tasindi mi]
        self.text_edit = None     # (InlineEdit, nokta, duzenlenen isaret sirasi)
        self.zoom = 1.0
        self.max_size = QSize(1200, 700)
        self.setFocusPolicy(Qt.StrongFocus)
        self.setMouseTracking(True)
        self.setCursor(Qt.CrossCursor)
        self.fit()

    # ---- yakinlastirma
    def set_zoom(self, zoom):
        self.zoom = max(self.ZOOM_RANGE[0], min(self.ZOOM_RANGE[1], zoom))
        self.setFixedSize(max(1, round(self.base.width() * self.zoom)),
                          max(1, round(self.base.height() * self.zoom)))
        self.update()
        self.zoom_changed.emit()

    def fit(self):
        self.set_zoom(min(1.0, self.max_size.width() / self.base.width(),
                          self.max_size.height() / self.base.height()))

    def wheelEvent(self, e):
        if e.modifiers() & Qt.ControlModifier:
            self.set_zoom(self.zoom * (1.15 if e.angleDelta().y() > 0 else 1 / 1.15))
            e.accept()
        else:
            e.ignore()  # kaydirma alani kaydirsin

    # ---- gecmis
    def _state(self):
        return self.base, list(self.shapes)

    def _commit(self):
        self.undo_stack.append(self._state())
        self.redo_stack.clear()

    def _swap(self, source, target):
        if not source:
            return
        self.commit_text()
        target.append(self._state())
        resized = source[-1][0].size() != self.base.size()
        self.base, self.shapes = source.pop()
        self.draft = None
        self.select(None)
        if resized:
            self.fit()
        self.update()
        self.changed.emit()

    def undo(self):
        self._swap(self.undo_stack, self.redo_stack)

    def redo(self):
        self._swap(self.redo_stack, self.undo_stack)

    # ---- secenekler ve secim
    def set_tool(self, tool):
        self.commit_text()
        self.draft = None
        self.hover = None
        self.tool = tool
        if tool != "select":
            self.select(None)
        self.setCursor(Qt.ArrowCursor if tool == "select" else Qt.CrossCursor)
        self.update()

    def set_style(self, key, value):
        """Yeni isaretlerin ve varsa secili isaretin ozelligini degistirir."""
        self.style[key] = value
        if self.selected is not None and self.shapes[self.selected].get(key) != value:
            self._replace(self.selected, {key: value})

    def _replace(self, index, updates):
        self._commit()
        n = {k: v for k, v in self.shapes[index].items() if k != "cache"}
        n.update(updates)
        self.shapes[index] = n
        self.update()
        self.changed.emit()

    def select(self, index):
        if index != self.selected:
            self.selected = index
            self.update()
            self.selection_changed.emit()

    def selected_shape(self):
        return None if self.selected is None else self.shapes[self.selected]

    def shape_at(self, pt):
        tol = 6 / self.zoom
        for i in range(len(self.shapes) - 1, -1, -1):
            if shape_hit(self.shapes[i], pt, tol):
                return i
        return None

    def delete_selected(self):
        if self.selected is None:
            return
        self._commit()
        del self.shapes[self.selected]
        self.select(None)
        self.update()
        self.changed.emit()

    def reorder_selected(self, to_front):
        if self.selected is None:
            return
        self._commit()
        s = self.shapes.pop(self.selected)
        self.shapes.insert(len(self.shapes) if to_front else 0, s)
        self.selected = len(self.shapes) - 1 if to_front else 0
        self.update()
        self.changed.emit()

    # ---- isaret ekleme
    def add_shape(self, shape):
        self._commit()
        self.shapes.append(shape)
        self.update()
        self.changed.emit()

    def _new(self, kind, a, **extra):
        s = dict(self.style, kind=kind, a=a, b=a)
        if kind == "zone" and s["fill"] == "none":
            s["fill"] = "hatch"  # bolge, dolgusuz anlam tasimaz
        s.update(extra)
        return s

    def crop(self, rect):
        r = rect.toRect().intersected(self.base.rect())
        if r.width() < 8 or r.height() < 8:
            return
        self._commit()
        off = QPointF(r.topLeft())
        self.shapes = [moved_shape(s, -off) for s in self.shapes]
        self.base = self.base.copy(r)
        self.select(None)
        self.fit()
        self.changed.emit()

    def finish_zone(self):
        s, self.draft, self.hover = self.draft, None, None
        if s is None or s["kind"] != "zone":
            self.draft = s
            return
        pts = []
        for pt in s["pts"]:
            d = pt - pts[-1] if pts else None
            if d is None or abs(d.x()) + abs(d.y()) > 2:
                pts.append(pt)
        if len(pts) >= 3:
            s["pts"] = pts
            br = QPolygonF(pts).boundingRect()
            s["a"], s["b"] = br.topLeft(), br.bottomRight()
            self.add_shape(s)
        self.update()

    # ---- goruntu uzerinde yazi
    def start_text(self, pt, index=None):
        self.commit_text()
        style = self.shapes[index] if index is not None else self.style
        ed = InlineEdit(self)
        f = text_font(style)
        f.setPixelSize(max(9, round(f.pixelSize() * self.zoom)))
        ed.setFont(f)
        dark = QColor(style["color"]).lightness() > 170
        ed.setStyleSheet("QLineEdit{background:%s;color:%s;border:2px solid #1D4ED8;"
                         "border-radius:4px;padding:0 2px;}"
                         % ("rgba(17,24,39,220)" if dark else "rgba(255,255,255,230)",
                            style["color"]))
        if index is not None:
            ed.setText(self.shapes[index]["text"])
        ed.setMinimumWidth(180)
        ed.adjustSize()
        ed.move(round(pt.x() * self.zoom), round(pt.y() * self.zoom))
        ed.show()
        ed.setFocus()
        ed.editingFinished.connect(self.commit_text)
        self.text_edit = (ed, pt, index)

    def commit_text(self):
        if self.text_edit is None:
            return
        ed, pt, index = self.text_edit
        self.text_edit = None
        text = "" if ed.cancelled else ed.text().strip()[:200]
        ed.hide()
        ed.deleteLater()
        if not text:
            return
        if index is None:
            self.add_shape(self._new("text", pt, text=text))
        elif text != self.shapes[index]["text"]:
            self._replace(index, {"text": text})

    # ---- fare ve klavye
    def _pos(self, e):
        return QPointF(e.position().x() / self.zoom, e.position().y() / self.zoom)

    @staticmethod
    def _near(p1, p2, tol):
        d = p1 - p2
        return abs(d.x()) <= tol and abs(d.y()) <= tol

    def mousePressEvent(self, e):
        if e.button() != Qt.LeftButton:
            return
        self.setFocus()
        self.commit_text()
        pt = self._pos(e)
        tol = 8 / self.zoom
        if self.tool == "select":
            s = self.selected_shape()
            for key, hp in (shape_handles(s) if s else []):
                if self._near(pt, hp, tol):
                    self.drag = [key, pt, False, s]
                    return
            self.select(self.shape_at(pt))
            if self.selected is not None:
                self.drag = ["move", pt, False, self.selected_shape()]
        elif self.tool == "zone":
            if self.draft is None:
                self.draft = self._new("zone", pt, pts=[pt])
            elif len(self.draft["pts"]) >= 3 and self._near(pt, self.draft["pts"][0], tol * 1.5):
                self.finish_zone()
            else:
                self.draft["pts"].append(pt)
            self.hover = pt
            self.update()
        elif self.tool == "text":
            self.start_text(pt)
        elif self.tool == "step":
            n = sum(1 for s in self.shapes if s["kind"] == "step") + 1
            # numara balonu yazi boyutundan bagimsiz, kalinliga gore baslar
            self.add_shape(self._new("step", pt, text=str(n),
                                     size=(12 + self.style["width"] * 2) / 0.62))
        elif self.tool in DRAG_TOOLS:
            self.draft = self._new(self.tool, pt, pts=[pt])

    def mouseDoubleClickEvent(self, e):
        pt = self._pos(e)
        if self.tool == "zone":
            self.finish_zone()
        elif self.tool == "select":
            i = self.shape_at(pt)
            if i is not None and self.shapes[i]["kind"] == "text":
                self.drag = None
                self.select(i)
                self.start_text(self.shapes[i]["a"], i)

    def mouseMoveEvent(self, e):
        pt = self._pos(e)
        if self.drag is not None:
            key, last, moved, original = self.drag
            if not moved:
                self._commit()
            s = self.shapes[self.selected]
            if key == "move":
                self.shapes[self.selected] = moved_shape(s, pt - last)
            elif key in OPPOSITE:    # cerceve kosesi: surukleme basindaki hale gore olcekle
                self.shapes[self.selected] = scaled_shape(original, key, pt)
            else:                    # uc noktasi
                n = {k: v for k, v in s.items() if k != "cache"}
                n[key] = pt
                self.shapes[self.selected] = n
            self.drag = [key, pt, True, original]
            self.update()
        elif self.draft is None:
            return
        elif self.draft["kind"] == "zone":
            self.hover = pt
            self.update()
        else:
            self.draft["b"] = pt
            self.draft["pts"].append(pt)
            self.update()

    def mouseReleaseEvent(self, e):
        if e.button() != Qt.LeftButton:
            return
        if self.drag is not None:
            moved, self.drag = self.drag[2], None
            if moved:
                self.changed.emit()
            return
        if self.draft is None or self.draft["kind"] == "zone":
            return
        s, self.draft = self.draft, None
        d = s["b"] - s["a"]
        freehand = s["kind"] in ("pen", "marker")
        if s["kind"] == "crop":
            self.crop(shape_rect(s))
        elif len(s["pts"]) > 1 and (freehand or abs(d.x()) + abs(d.y()) >= 4):
            if not freehand:
                del s["pts"]
            if s["kind"] == "curve":
                s["c"] = curve_ctrl(s)
            self.add_shape(s)
        self.update()

    def keyPressEvent(self, e):
        if e.key() in (Qt.Key_Delete, Qt.Key_Backspace):
            self.delete_selected()
        elif e.key() in (Qt.Key_Return, Qt.Key_Enter):
            self.finish_zone()
        elif e.key() == Qt.Key_Escape:
            if self.draft is not None:
                self.draft, self.hover = None, None
                self.update()
            else:
                self.select(None)
        else:
            super().keyPressEvent(e)

    # ---- cizim
    def render(self, p, extra=()):
        """Sira: goruntu, bulanik bolgeler, spot karartmasi, diger isaretler."""
        p.setRenderHint(QPainter.Antialiasing)
        p.drawImage(0, 0, self.base)
        items = list(self.shapes) + list(extra)
        for s in items:
            if s["kind"] == "blur":
                draw_shape(p, s, self.base)
        spots = [s for s in items if s["kind"] == "spot"]
        if spots:
            dim = QPainterPath()
            dim.addRect(QRectF(self.base.rect()))
            for s in spots:
                dim = dim.subtracted(shape_path(s))
            p.fillPath(dim, QColor(0, 0, 0, 150))
        for s in items:
            if s["kind"] not in ("blur", "spot"):
                draw_shape(p, s, self.base)

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.SmoothPixmapTransform)
        p.scale(self.zoom, self.zoom)
        d = self.draft
        guide = d is not None and d["kind"] in ("crop", "blur", "zone")
        self.render(p, [d] if d is not None and not guide else [])
        thin = QPen(QColor(BLUE), 1.5 / self.zoom, Qt.DashLine)
        if guide and d["kind"] == "zone":
            path = QPainterPath(d["pts"][0])
            for pt in d["pts"][1:] + ([self.hover] if self.hover else []):
                path.lineTo(pt)
            p.setPen(thin)
            p.setBrush(Qt.NoBrush)
            p.drawPath(path)
            r = 4 / self.zoom
            p.setBrush(Qt.white)
            for pt in d["pts"]:
                p.drawEllipse(pt, r, r)
        elif guide:
            p.setPen(thin)
            p.setBrush(QColor(29, 78, 216, 40))
            p.drawRect(shape_rect(d))
        s = self.selected_shape()
        if s is not None:
            m = (s["width"] / 2 + 5)
            p.setPen(thin)
            p.setBrush(Qt.NoBrush)
            p.drawRect(shape_path(s).boundingRect().adjusted(-m, -m, m, m))
            h = 5 / self.zoom
            p.setPen(QPen(QColor(BLUE), 1.5 / self.zoom))
            p.setBrush(Qt.white)
            for _, hp in shape_handles(s):
                p.drawRect(QRectF(hp.x() - h, hp.y() - h, 2 * h, 2 * h))

    def result(self):
        img = QImage(self.base.size(), QImage.Format_RGB32)
        p = QPainter(img)
        self.render(p)
        p.end()
        return img


def tool_pixmap(kind, color, accent=BLUE):
    """24 birimlik simge; keskin gorunmesi icin 2 kat cizilir."""
    pm = QPixmap(48, 48)
    pm.setDevicePixelRatio(2)
    pm.fill(Qt.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.Antialiasing)
    c = QColor(color)
    soft = QColor(c)
    soft.setAlpha(110)
    line = QPen(c, 2, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin)
    p.setPen(line)
    p.setBrush(Qt.NoBrush)

    def poly(points, closed=False):
        path = QPainterPath(QPointF(*points[0]))
        for pt in points[1:]:
            path.lineTo(QPointF(*pt))
        if closed:
            path.closeSubpath()
        return path

    def head(points):
        p.setPen(Qt.NoPen)
        p.setBrush(c)
        p.drawPath(poly(points, True))
        p.setPen(line)
        p.setBrush(Qt.NoBrush)

    def hatch(path):
        p.save()
        p.setClipPath(path)
        p.setPen(QPen(c, 1.3))
        for x in range(-18, 24, 5):
            p.drawLine(QPointF(x, 22), QPointF(x + 20, 2))
        p.restore()

    square = QPainterPath()
    square.addRoundedRect(QRectF(5, 5, 14, 14), 2, 2)
    if kind == "select":
        p.setBrush(c)
        p.setPen(QPen(c, 1, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
        p.drawPath(poly([(6, 3), (6, 19), (10.3, 15.2), (13.2, 21), (15.8, 19.8),
                         (13, 14.2), (18.8, 14)], True))
    elif kind == "arrow":
        p.drawLine(QPointF(5, 19), QPointF(15, 9))
        head([(19, 5), (11.5, 7), (17, 12.5)])
    elif kind == "curve":
        path = QPainterPath(QPointF(4, 19))
        path.quadTo(5, 7, 15, 7)
        p.drawPath(path)
        head([(21, 7), (14.5, 3.2), (14.5, 10.8)])
    elif kind == "line":
        p.drawLine(QPointF(5, 19), QPointF(19, 5))
    elif kind == "rect":
        p.drawRoundedRect(QRectF(4, 6, 16, 12), 2, 2)
    elif kind == "ellipse":
        p.drawEllipse(QRectF(4, 5, 16, 14))
    elif kind == "zone":
        path = poly([(5, 9), (13, 4), (20, 10), (17, 19), (7, 18)], True)
        hatch(path)
        p.drawPath(path)
    elif kind == "pen":
        path = QPainterPath(QPointF(4, 16))
        path.cubicTo(8, 2, 12, 24, 20, 8)
        p.drawPath(path)
    elif kind == "marker":
        p.setPen(QPen(soft, 7, Qt.SolidLine, Qt.FlatCap))
        p.drawLine(QPointF(4, 11), QPointF(20, 11))
        p.setPen(line)
        p.drawLine(QPointF(4, 19), QPointF(20, 19))
    elif kind == "text":
        f = QFont()
        f.setPixelSize(19)
        f.setBold(True)
        p.setFont(f)
        p.drawText(QRectF(0, 0, 24, 24), Qt.AlignCenter, "T")
    elif kind == "step":
        p.setPen(Qt.NoPen)
        p.setBrush(c)
        p.drawEllipse(QPointF(12, 12), 9, 9)
        f = QFont()
        f.setPixelSize(12)
        f.setBold(True)
        p.setFont(f)
        p.setPen(QColor(accent) if c.lightness() > 170 else Qt.white)
        p.drawText(QRectF(3, 3, 18, 18), Qt.AlignCenter, "1")
    elif kind == "spot":
        dim = QPainterPath()
        dim.addRoundedRect(QRectF(3, 3, 18, 18), 3, 3)
        hole = QPainterPath()
        hole.addEllipse(QPointF(12, 12), 5.5, 5.5)
        p.fillPath(dim.subtracted(hole), soft)
        p.drawEllipse(QPointF(12, 12), 5.5, 5.5)
    elif kind == "blur":
        p.setPen(Qt.NoPen)
        for row in range(3):
            for col in range(3):
                p.setBrush(c if (row + col) % 2 == 0 else soft)
                p.drawRect(QRectF(4 + col * 5.5, 4 + row * 5.5, 5, 5))
    elif kind == "crop":
        p.drawPath(poly([(8, 3), (8, 16), (21, 16)]))
        p.drawPath(poly([(3, 8), (16, 8), (16, 21)]))
    elif kind in ("undo", "redo"):
        if kind == "redo":  # ayni sekil, yatayda cevrilmis
            p.translate(24, 0)
            p.scale(-1, 1)
        path = QPainterPath(QPointF(6, 9))
        path.lineTo(14, 9)
        path.cubicTo(20, 9, 20, 18, 14, 18)
        path.lineTo(9, 18)
        p.drawPath(path)
        p.drawPath(poly([(10, 5), (6, 9), (10, 13)]))
    elif kind == "delete":
        p.drawLine(QPointF(5, 8), QPointF(19, 8))
        p.drawLine(QPointF(10, 5), QPointF(14, 5))
        p.drawPath(poly([(7, 8), (8, 20), (16, 20), (17, 8)]))
    elif kind in ("front", "back"):
        top, under = QRectF(4, 4, 11, 11), QRectF(9, 9, 11, 11)
        p.drawRoundedRect(under if kind == "front" else top, 2, 2)
        p.setBrush(c)
        p.drawRoundedRect(top if kind == "front" else under, 2, 2)
    elif kind.startswith("fill_"):
        if kind == "fill_solid":
            p.fillPath(square, soft)
        elif kind == "fill_hatch":
            hatch(square)
        p.drawPath(square)
    elif kind.startswith("dash_"):
        if kind == "dash_on":
            p.setPen(QPen(c, 2, Qt.CustomDashLine, Qt.FlatCap))
            pen = p.pen()
            pen.setDashPattern([2, 1.5])
            p.setPen(pen)
        p.drawLine(QPointF(4, 12), QPointF(20, 12))
    elif kind.startswith("head"):
        both = kind == "head2"
        p.drawLine(QPointF(8 if both else 4, 12), QPointF(15, 12))
        head([(21, 12), (14.5, 8), (14.5, 16)])
        if both:
            head([(3, 12), (9.5, 8), (9.5, 16)])
    elif kind.startswith("dot"):
        p.setPen(Qt.NoPen)
        p.setBrush(c)
        r = float(kind[3:])
        p.drawEllipse(QPointF(12, 12), r, r)
    p.end()
    return pm


def tool_icon(kind):
    """Secili degilken koyu, seciliyken beyaz cizilen simge."""
    icon = QIcon()
    icon.addPixmap(tool_pixmap(kind, "#374151"), QIcon.Normal, QIcon.Off)
    icon.addPixmap(tool_pixmap(kind, "#FFFFFF"), QIcon.Normal, QIcon.On)
    icon.addPixmap(tool_pixmap(kind, "#A8B0BD"), QIcon.Disabled, QIcon.Off)
    return icon


class Editor(QDialog):
    """Cekimden sonra duzenleme: solda araclar, ortada goruntu, sagda ozellikler.
    Kaydet, dosyanin uzerine yazar."""
    # ozellik anahtari: (baslik, [(simge, ipucu, deger)])
    OPTIONS = {
        "width": ("Kalınlık", [("dot2.0", "İnce", 2), ("dot4.5", "Orta", 4),
                                ("dot7.0", "Kalın", 8)]),
        "fill": ("Dolgu", [("fill_none", "Boş", "none"), ("fill_solid", "Dolu", "solid"),
                           ("fill_hatch", "Taralı", "hatch")]),
        "dash": ("Çizgi", [("dash_off", "Düz", False), ("dash_on", "Kesikli", True)]),
        "double": ("Ok ucu", [("head1", "Tek uç", False), ("head2", "Çift uç", True)]),
    }

    def __init__(self, image, path, cfg, parent=None):
        super().__init__(parent)
        self.path = path
        self.cfg = cfg
        self.setObjectName("editor")
        self.setWindowTitle("%s — Düzenle" % APP_NAME)
        self.setWindowFlag(Qt.WindowMaximizeButtonHint, True)
        self.canvas = EditCanvas(image)
        screen = QGuiApplication.screenAt(QCursor.pos()) or QGuiApplication.primaryScreen()
        avail = screen.availableGeometry().size()
        self.canvas.max_size = QSize(max(420, avail.width() - 520),
                                     max(320, avail.height() - 260))
        self.canvas.fit()

        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)
        root.addWidget(self._top_bar())
        middle = QHBoxLayout()
        middle.setContentsMargins(14, 14, 14, 14)
        middle.setSpacing(14)
        middle.addWidget(self._tool_rail(), 0, Qt.AlignTop)
        self.stage = QScrollArea()
        self.stage.setObjectName("stage")
        self.stage.setAlignment(Qt.AlignCenter)
        self.stage.setWidget(self.canvas)
        self.stage.setMinimumSize(self.canvas.width() + 40, self.canvas.height() + 40)
        center = QVBoxLayout()
        center.setSpacing(8)
        center.addWidget(self.stage, 1)
        self.hint = label("", "muted")
        center.addWidget(self.hint)
        middle.addLayout(center, 1)
        middle.addWidget(self._properties(), 0, Qt.AlignTop)
        root.addLayout(middle, 1)
        self.auto_fit = True      # pencere boyutu degistikce goruntuyu sigdir
        self._fitting = False

        for seq, fn in ((QKeySequence.Undo, self.canvas.undo),
                        (QKeySequence.Redo, self.canvas.redo),
                        (QKeySequence.Save, self.save),
                        (QKeySequence.Copy, self.copy)):
            QShortcut(seq, self).activated.connect(fn)
        self.canvas.changed.connect(self._refresh)
        self.canvas.selection_changed.connect(self._refresh)
        self.canvas.zoom_changed.connect(self._zoomed)
        self._refresh()
        self.stage.setMinimumSize(320, 240)  # ilk boyuttan sonra kucultulebilsin

    # ---- parcalar
    def _icon_button(self, kind, tip, callback=None, checkable=False):
        b = QPushButton()
        b.setObjectName("iconbtn")
        b.setIcon(tool_icon(kind))
        b.setIconSize(QSize(22, 22))
        b.setFixedSize(40, 40)
        b.setCheckable(checkable)
        b.setToolTip(tip)
        b.setAccessibleName(tip)
        if callback:
            b.clicked.connect(callback)
        return b

    def _top_bar(self):
        bar = QWidget()
        bar.setObjectName("header")
        h = QHBoxLayout(bar)
        h.setContentsMargins(18, 10, 14, 10)
        h.setSpacing(6)
        text = QVBoxLayout()
        text.setSpacing(0)
        text.addWidget(label("Düzenle", "brand"))
        self.info = label("", "muted")
        text.addWidget(self.info)
        h.addLayout(text, 1)
        zoom_out = QPushButton("−")
        zoom_in = QPushButton("+")
        for b, tip, factor in ((zoom_out, "Uzaklaştır (Ctrl + tekerlek)", 1 / 1.25),
                               (zoom_in, "Yakınlaştır (Ctrl + tekerlek)", 1.25)):
            b.setFixedSize(40, 40)
            b.setToolTip(tip)
            b.setAccessibleName(tip)
            b.clicked.connect(lambda _=False, k=factor: self.canvas.set_zoom(self.canvas.zoom * k))
        self.btn_fit = QPushButton("%100")
        self.btn_fit.setToolTip("Pencereye sığdır")
        self.btn_fit.setMinimumSize(64, 40)
        self.btn_fit.clicked.connect(self.fit_view)
        h.addWidget(zoom_out)
        h.addWidget(self.btn_fit)
        h.addWidget(zoom_in)
        h.addSpacing(10)
        self.btn_undo = self._icon_button("undo", "Geri al (Ctrl+Z)", self.canvas.undo)
        self.btn_redo = self._icon_button("redo", "Yinele (Ctrl+Y)", self.canvas.redo)
        h.addWidget(self.btn_undo)
        h.addWidget(self.btn_redo)
        h.addSpacing(10)
        b_close = QPushButton("Kapat")
        b_close.clicked.connect(self.reject)
        b_copy = QPushButton("Kopyala")
        b_copy.setToolTip("Düzenlenmiş görüntüyü panoya alır (Ctrl+C)")
        b_copy.clicked.connect(self.copy)
        b_as = QPushButton("Farklı kaydet")
        b_as.setToolTip("Başka adla ya da başka biçimde kaydeder; ilk dosya değişmez")
        b_as.clicked.connect(self.save_as)
        b_save = QPushButton("Kaydet")
        b_save.setObjectName("primary")
        b_save.setToolTip("Dosyanın üzerine yazar (Ctrl+S)")
        b_save.clicked.connect(self.save)
        for b in (b_close, b_copy, b_as, b_save):
            b.setMinimumHeight(40)
            b.setAutoDefault(False)
            h.addWidget(b)
        return bar

    def _tool_rail(self):
        """Araclar ise gore gruplanir; her grup bir satirdir."""
        rail = QFrame()
        rail.setObjectName("card")
        v = QVBoxLayout(rail)
        v.setContentsMargins(10, 10, 10, 12)
        v.setSpacing(4)
        self.tool_group = QButtonGroup(self)
        kinds = [t[0] for t in EDIT_TOOLS]
        for n, (title, members) in enumerate(TOOL_GROUPS):
            if n:
                v.addSpacing(6)
            v.addWidget(label(title, "grouptitle"))
            row = QHBoxLayout()
            row.setSpacing(4)
            for kind in members:
                _, name, key = EDIT_TOOLS[kinds.index(kind)]
                b = self._icon_button(kind, "%s  (%s)\n%s" % (name, key, TOOL_HINTS[kind]),
                                      checkable=True)
                b.setAccessibleName(name)
                b.clicked.connect(lambda _=False, k=kind: self._tool_chosen(k))
                QShortcut(QKeySequence(key), self).activated.connect(b.click)
                self.tool_group.addButton(b, kinds.index(kind))
                row.addWidget(b)
            row.addStretch()
            v.addLayout(row)
        self.tool_group.button(1).setChecked(True)
        return rail

    def _tool_chosen(self, kind):
        self.canvas.set_tool(kind)
        self._refresh()

    def _section(self, parent_layout, key, title):
        """Sag panelde basligi olan, araca gore gizlenebilen bolum."""
        box = QWidget()
        lay = QVBoxLayout(box)
        lay.setContentsMargins(0, 0, 0, 6)
        lay.setSpacing(6)
        lay.addWidget(label(title, "grouptitle"))
        parent_layout.addWidget(box)
        self.sections[key] = box
        return lay

    def _properties(self):
        panel = QFrame()
        panel.setObjectName("card")
        panel.setFixedWidth(204)
        v = QVBoxLayout(panel)
        v.setContentsMargins(14, 12, 14, 14)
        v.setSpacing(4)
        self.sections = {}
        self.lb_tool = label("", "h2")
        v.addWidget(self.lb_tool)
        self.lb_none = label("Bu aracın ayarı yok.", "muted", wrap=True)
        v.addWidget(self.lb_none)
        v.addSpacing(4)

        lay = self._section(v, "color", "RENK")
        colors = QGridLayout()
        colors.setSpacing(8)
        self.color_group = QButtonGroup(self)
        self.color_values = list(EDIT_COLORS) + [None]  # son: ozel renk
        for i, c in enumerate(self.color_values):
            b = QPushButton("" if c else "+")
            b.setCheckable(True)
            b.setFixedSize(32, 32)
            b.setAccessibleName("Renk " + c if c else "Özel renk seç")
            b.setToolTip("" if c else "Özel renk seç")
            b.clicked.connect(lambda _=False, n=i: self._pick_color(n))
            self.color_group.addButton(b, i)
            colors.addWidget(b, i // 4, i % 4)
            self._paint_swatch(i)
        lay.addLayout(colors)

        self.option_groups = {}
        for key, (title, items) in self.OPTIONS.items():
            lay = self._section(v, key, title.upper())
            row = QHBoxLayout()
            row.setSpacing(6)
            group = QButtonGroup(self)
            for i, (icon, tip, value) in enumerate(items):
                b = self._icon_button(icon, tip, checkable=True)
                b.clicked.connect(lambda _=False, k=key, val=value: self._set_option(k, val))
                group.addButton(b, i)
                row.addWidget(b)
            row.addStretch()
            lay.addLayout(row)
            self.option_groups[key] = (group, [item[2] for item in items])
            if key == "width":      # hazir uc kalinligin yaninda ince ayar
                row = QHBoxLayout()
                row.setSpacing(8)
                self.sl_width = QSlider(Qt.Horizontal)
                self.sl_width.setRange(1, 24)
                self.sl_width.setAccessibleName("Kalınlık (piksel)")
                self.sl_width.valueChanged.connect(
                    lambda n: self._set_option("width", n))
                self.lb_width = label("", "muted")
                self.lb_width.setMinimumWidth(34)
                row.addWidget(self.sl_width, 1)
                row.addWidget(self.lb_width)
                lay.addLayout(row)

        lay = self._section(v, "text", "YAZI")
        self.cb_font = QFontComboBox()
        self.cb_font.setEditable(False)
        self.cb_font.setFontFilters(QFontComboBox.ScalableFonts)
        self.cb_font.setAccessibleName("Yazı tipi")
        self.cb_font.currentFontChanged.connect(
            lambda f: self.canvas.set_style("font", f.family()))
        lay.addWidget(self.cb_font)
        row = QHBoxLayout()
        row.setSpacing(6)
        self.sp_size = QSpinBox()
        self.sp_size.setRange(8, 400)
        self.sp_size.setSuffix(" px")
        self.sp_size.setMinimumHeight(32)
        self.sp_size.setAccessibleName("Yazı boyutu")
        self.sp_size.valueChanged.connect(lambda n: self.canvas.set_style("size", n))
        self.btn_bold = QPushButton("K")
        self.btn_bold.setObjectName("pill")
        self.btn_bold.setCheckable(True)
        self.btn_bold.setFixedSize(40, 32)
        self.btn_bold.setToolTip("Kalın")
        self.btn_bold.setAccessibleName("Kalın yazı")
        self.btn_bold.toggled.connect(lambda on: self.canvas.set_style("bold", on))
        row.addWidget(self.sp_size, 1)
        row.addWidget(self.btn_bold)
        lay.addLayout(row)

        lay = self._section(v, "selection", "SEÇİLİ İŞARET")
        row = QHBoxLayout()
        row.setSpacing(6)
        self.sel_buttons = [
            self._icon_button("front", "Öne getir", lambda: self.canvas.reorder_selected(True)),
            self._icon_button("back", "Arkaya gönder", lambda: self.canvas.reorder_selected(False)),
            self._icon_button("delete", "Sil (Delete)", self.canvas.delete_selected)]
        for b in self.sel_buttons:
            row.addWidget(b)
        row.addStretch()
        lay.addLayout(row)
        v.addStretch()
        # Bolumler gizlenip acildikca pencere boyutu oynamasin
        panel.setMinimumHeight(panel.sizeHint().height())
        return panel

    def _set_option(self, key, value):
        self.canvas.set_style(key, value)
        self._refresh()

    def _paint_swatch(self, index):
        c = self.color_values[index]
        self.color_group.button(index).setStyleSheet(
            "QPushButton{background:%s;border:2px solid #D5DCE8;border-radius:16px;"
            "padding:0;color:#374151;font-size:16px;}"
            "QPushButton:checked{border:3px solid #1D4ED8;}" % (c or "#FFFFFF"))

    def _pick_color(self, index):
        if index == len(EDIT_COLORS):  # ozel renk
            chosen = QColorDialog.getColor(QColor(self.canvas.style["color"]), self,
                                           "Renk seç")
            if chosen.isValid():
                self.color_values[index] = chosen.name()
                self.color_group.button(index).setText("")
                self._paint_swatch(index)
        if self.color_values[index]:
            self.canvas.set_style("color", self.color_values[index])
        self._refresh()

    # ---- islemler
    def _refresh(self):
        c = self.canvas
        self.btn_undo.setEnabled(bool(c.undo_stack))
        self.btn_redo.setEnabled(bool(c.redo_stack))
        self.btn_fit.setText("%%%d" % round(c.zoom * 100))
        self.info.setText("%d × %d piksel  ·  %s" % (c.base.width(), c.base.height(),
                                                    os.path.basename(self.path)))
        shown = c.selected_shape() or c.style   # panel secili isareti gosterir
        if shown["color"] in self.color_values:
            self.color_group.button(self.color_values.index(shown["color"])).setChecked(True)
        for key, (group, values) in self.option_groups.items():
            if shown[key] in values:
                group.button(values.index(shown[key])).setChecked(True)
            elif group.checkedButton():     # hazir degerlerin disinda: hicbiri secili degil
                group.setExclusive(False)
                group.checkedButton().setChecked(False)
                group.setExclusive(True)
        for w, setter, value in ((self.sp_size, self.sp_size.setValue, round(shown["size"])),
                                 (self.btn_bold, self.btn_bold.setChecked, shown["bold"])):
            w.blockSignals(True)   # paneli guncellerken isareti degistirme
            setter(value)
            w.blockSignals(False)
        if shown["font"] and shown["font"] != self.cb_font.currentFont().family():
            self.cb_font.blockSignals(True)
            self.cb_font.setCurrentFont(QFont(shown["font"]))
            self.cb_font.blockSignals(False)
        for b in self.sel_buttons:
            b.setEnabled(c.selected is not None)
        self.sl_width.blockSignals(True)
        self.sl_width.setValue(round(shown["width"]))
        self.sl_width.blockSignals(False)
        self.lb_width.setText("%d px" % round(shown["width"]))
        # Panel yalnizca gecerli aracin (ya da secili isaretin) ozelliklerini gosterir
        chosen = c.selected_shape()
        kind = chosen["kind"] if chosen else c.tool
        visible = TOOL_OPTIONS.get(kind, ())
        for key, box in self.sections.items():
            box.setVisible(key in visible or (key == "selection" and chosen is not None))
        self.lb_none.setVisible(not visible and chosen is None)
        names = {k: (name, key) for k, name, key in EDIT_TOOLS}
        self.lb_tool.setText(names[kind][0] if chosen is None else names[kind][0] + " (seçili)")
        self.hint.setText("%s  ·  %s" % (names[c.tool][0], TOOL_HINTS[c.tool]))

    def _zoomed(self):
        if not self._fitting:
            self.auto_fit = False     # kullanici kendi yakinlastirdi
        self._refresh()

    def fit_view(self):
        """Goruntuyu calisma alanina sigdirir; pencere buyudukce de sigdirmayi surdurur."""
        self.auto_fit = True
        self._fitting = True
        view = self.stage.viewport().size()
        self.canvas.max_size = QSize(max(100, view.width() - 24), max(100, view.height() - 24))
        self.canvas.fit()
        self._fitting = False

    def resizeEvent(self, e):
        super().resizeEvent(e)
        if self.auto_fit:
            QTimer.singleShot(0, lambda: self.auto_fit and self.fit_view())

    def keyPressEvent(self, e):
        # Esc ile pencere kapanip cizimler kaybolmasin; Enter dugme tetiklemesin
        if e.key() in (Qt.Key_Escape, Qt.Key_Return, Qt.Key_Enter):
            e.accept()
        else:
            super().keyPressEvent(e)

    def copy(self):
        self.canvas.commit_text()
        QGuiApplication.clipboard().setImage(self.canvas.result())
        self.info.setText("Panoya kopyalandı.")

    def save_as(self):
        """Baska ad ya da bicimle kaydeder; pencere acik kalir."""
        kinds = ";;".join("%s (*.%s)" % (IMAGE_FORMATS[k][0], IMAGE_FORMATS[k][1])
                          for k in available_image_formats())
        path, _ = QFileDialog.getSaveFileName(self, "Farklı kaydet", self.path, kinds)
        if not path:
            return
        ext = path.rsplit(".", 1)[-1].lower() if "." in os.path.basename(path) else ""
        if ext not in IMAGE_FORMATS:
            QMessageBox.warning(self, APP_NAME, "Desteklenen uzantılar: "
                                + ", ".join(IMAGE_FORMATS))
            return
        try:
            self.canvas.commit_text()
            save_image(self.canvas.result(), path, dict(self.cfg, image_format=ext))
            self.info.setText("Kaydedildi: " + path)
        except Exception as e:  # noqa
            QMessageBox.warning(self, APP_NAME, str(e))

    def save(self):
        try:
            self.canvas.commit_text()
            img = self.canvas.result()
            save_image(img, self.path, self.cfg)
            if self.cfg["copy_clipboard"]:
                QGuiApplication.clipboard().setImage(img)
            self.accept()
        except Exception as e:  # noqa
            QMessageBox.warning(self, APP_NAME, str(e))


# --------------------------------------------------------------- kayit kirpma
class PreviewStream:
    """Ham kaydi ffmpeg ile kucuk karelere cevirip sirayla verir (oynatma icin).
    Kareler ayri bir is parcaciginda okunur; arayuz take() ile alir."""
    END = object()

    def __init__(self, path, start, end, width, height, fps):
        self.size = (width, height)
        self.frames = queue.Queue(maxsize=8)
        self._alive = True
        self.proc = subprocess.Popen(
            [ffmpeg_exe(), "-loglevel", "error", "-ss", "%.3f" % start, "-to", "%.3f" % end,
             "-i", path, "-vf", "fps=%d,scale=%d:%d:flags=bilinear" % (fps, width, height),
             "-f", "rawvideo", "-pix_fmt", "bgra", "-"],
            stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
            creationflags=NO_WINDOW)
        threading.Thread(target=self._read, daemon=True).start()

    def _read(self):
        size = self.size[0] * self.size[1] * 4
        try:
            while self._alive:
                data = self.proc.stdout.read(size)
                if len(data) < size:
                    break
                self._put(data)
        except (OSError, ValueError):
            pass
        self._put(self.END)

    def _put(self, item):
        while self._alive:
            try:
                self.frames.put(item, timeout=0.1)
                return
            except queue.Full:
                continue

    def take(self):
        """Siradaki kare (bayt), END ya da henuz hazir degilse None."""
        try:
            return self.frames.get_nowait()
        except queue.Empty:
            return None

    def stop(self):
        self._alive = False
        try:
            self.proc.kill()
            self.proc.stdout.close()
        except OSError:
            pass


class TrimDialog(QDialog):
    """Kayit onizleme: oynatma, basi ve sonu kirpma, kayit bicimini secme.
    range() -> (baslangic, bitis) sn; fmt() -> secilen bicim."""
    STEP = 0.1
    PLAY_FPS = 20
    estimated = Signal(int, int)    # istek numarasi, tahmini bayt (-1: hesaplanamadi)

    def __init__(self, recorder, parent=None, preset="balanced", output_for=None):
        """output_for(bicim, hazir boyut) -> (kare/sn, genislik siniri, kalite)."""
        super().__init__(parent)
        self.recorder = recorder
        self.output_for = output_for
        self.request = 0          # en son tahmin isteginin numarasi
        self.setWindowTitle("%s — Kaydı önizle" % APP_NAME)
        self.duration = recorder.duration
        self.thumbs = recorder.thumbs
        self.source = recorder.tmp
        self.stream = None
        self.position = 0.0       # oynatma konumu (sn)
        # onizleme boyutu: en fazla 960 x 540, cift sayili
        rw, rh = max(1, recorder.rect.width()), max(1, recorder.rect.height())
        k = min(1.0, 960 / rw, 540 / rh)
        self.view = (max(2, int(rw * k) // 2 * 2), max(2, int(rh * k) // 2 * 2))
        self.play_fps = max(1, min(self.PLAY_FPS, recorder.fps))
        ticks = max(1, int(round(self.duration / self.STEP)))
        root = QVBoxLayout(self)
        root.setSpacing(10)
        self.preview = QLabel()
        self.preview.setAlignment(Qt.AlignCenter)
        self.preview.setMinimumSize(640, 360)
        self.preview.setStyleSheet("background:#111827;border-radius:10px;")
        root.addWidget(self.preview, 1)

        row = QHBoxLayout()
        self.btn_play = QPushButton("▶  Oynat")
        self.btn_play.setObjectName("primary")
        self.btn_play.setMinimumSize(110, 38)
        self.btn_play.setToolTip("Seçili aralığı oynatır (Boşluk)")
        self.btn_play.setAutoDefault(False)
        self.btn_play.clicked.connect(self.toggle_play)
        self.lb_pos = QLabel()
        self.lb_pos.setObjectName("muted")
        self.sw_loop = QCheckBox("Döngü")
        self.sw_loop.setChecked(True)
        row.addWidget(self.btn_play)
        row.addWidget(self.lb_pos)
        row.addStretch()
        row.addWidget(self.sw_loop)
        root.addLayout(row)

        grid = QGridLayout()
        self.sl_start, self.lb_start = self._slider(grid, 0, "Başlangıç", ticks, 0)
        self.sl_end, self.lb_end = self._slider(grid, 1, "Bitiş", ticks, ticks)
        root.addLayout(grid)
        row = QHBoxLayout()
        row.addWidget(QLabel("Biçim"))
        self.cb_fmt = combo(VIDEO_FORMATS, recorder.fmt)
        self.cb_fmt.setToolTip("GIF en fazla 256 renk tutar; oyun ve video görüntüsünde "
                               "MP4 ya da WEBP daha nettir.")
        row.addWidget(self.cb_fmt)
        self.cb_preset = combo(GIF_PRESETS, preset)
        self.cb_preset.setAccessibleName("GIF boyutu")
        self.cb_preset.setToolTip("GIF dosyası genişlik ve kare hızıyla büyür. "
                                  "Forum için Küçük ya da Dengeli yeterlidir.")
        row.addWidget(self.cb_preset)
        row.addStretch()
        root.addLayout(row)
        row = QHBoxLayout()
        self.lb_total = QLabel()
        self.lb_total.setObjectName("muted")
        row.addWidget(self.lb_total)
        row.addStretch()
        self.lb_size = QLabel()
        self.lb_size.setStyleSheet("font-weight:600;")
        row.addWidget(self.lb_size)
        root.addLayout(row)
        self.estimate_timer = QTimer(self)    # secim degistikce tahmini yeniler
        self.estimate_timer.setSingleShot(True)
        self.estimate_timer.setInterval(350)
        self.estimate_timer.timeout.connect(self._estimate)
        self.estimated.connect(self._show_estimate)
        self.cb_fmt.currentIndexChanged.connect(self._output_changed)
        self.cb_preset.currentIndexChanged.connect(self._output_changed)
        bottom = QHBoxLayout()
        b_drop = QPushButton("Kaydı sil")
        b_drop.setAutoDefault(False)
        b_drop.clicked.connect(self.reject)
        b_save = QPushButton("Kaydet")
        b_save.setObjectName("primary")
        b_save.setDefault(True)
        b_save.clicked.connect(self.accept)
        bottom.addWidget(b_drop)
        bottom.addStretch()
        bottom.addWidget(b_save)
        root.addLayout(bottom)
        self.timer = QTimer(self)
        self.timer.setInterval(round(1000 / self.play_fps))
        self.timer.timeout.connect(self._next_frame)
        self.restart = QTimer(self)       # kaydirici oynarken oynatmayi yeniden baslatir
        self.restart.setSingleShot(True)
        self.restart.setInterval(250)
        self.restart.timeout.connect(self._start_stream)
        QShortcut(QKeySequence(Qt.Key_Space), self).activated.connect(self.toggle_play)
        self.sl_start.valueChanged.connect(lambda v: self._moved(self.sl_start))
        self.sl_end.valueChanged.connect(lambda v: self._moved(self.sl_end))
        self._moved(self.sl_start)
        self._output_changed()

    def preset(self):
        return self.cb_preset.currentData()

    def _output_changed(self, *_):
        self.cb_preset.setVisible(self.fmt() == "gif")
        if self.output_for is not None:
            self.lb_size.setText("Tahmini boyut hesaplanıyor…")
            self.estimate_timer.start()

    def _estimate(self):
        """Secili araligin ortasindan bir saniyeyi secili ayarlarla kodlar ve
        boyutunu sureyle carpar. Arka planda calisir; sonuc 'estimated' ile gelir."""
        self.request += 1
        number, fmt = self.request, self.fmt()
        fps, width, quality = self.output_for(fmt, self.preset())
        start, end = self.range()
        length = min(1.0, end - start)
        middle = start + (end - start - length) / 2
        span = end - start

        def work():
            size = -1
            try:
                with tempfile.TemporaryDirectory(prefix="ekranyakala_") as folder:
                    sample = os.path.join(folder, "ornek." + fmt)
                    Encoder(fmt, fps, width, quality, False, sample).run(
                        self.recorder.tmp, middle, middle + length, self.recorder.duration)
                    size = int(os.path.getsize(sample) * span / length)
            except Exception:   # noqa: tahmin yapilamadi; pencere calismaya devam eder
                pass
            self.estimated.emit(number, size)
        threading.Thread(target=work, daemon=True).start()

    def _show_estimate(self, number, size):
        if number != self.request:      # bu arada secim degisti
            return
        if size < 0:
            self.lb_size.setText("")
            return
        text = "Tahmini boyut: yaklaşık " + size_text(size)
        heavy = self.fmt() == "gif" and size > 40 * 1024 * 1024
        if heavy:
            text += " · büyük; daha küçük boyut ya da MP4 seç"
        self.lb_size.setText(text)
        self.lb_size.setStyleSheet("font-weight:600;color:%s;"
                                   % ("#B45309" if heavy else "#111827"))

    @staticmethod
    def _slider(grid, row, text, ticks, value):
        sl = QSlider(Qt.Horizontal)
        sl.setRange(0, ticks)
        sl.setValue(value)
        sl.setAccessibleName(text)
        lb = QLabel()
        lb.setMinimumWidth(64)
        grid.addWidget(QLabel(text), row, 0)
        grid.addWidget(sl, row, 1)
        grid.addWidget(lb, row, 2)
        return sl, lb

    def range(self):
        start = self.sl_start.value() * self.STEP
        end = min(self.duration, self.sl_end.value() * self.STEP)
        return start, max(end, start + self.STEP)

    def fmt(self):
        return self.cb_fmt.currentData()

    # ---- oynatma
    def playing(self):
        return self.stream is not None

    def toggle_play(self):
        if self.playing():
            self._stop_stream()
        else:
            self._start_stream()

    def _start_stream(self):
        self._stop_stream()
        start, end = self.range()
        try:
            self.stream = PreviewStream(self.source, start, end, self.view[0], self.view[1],
                                        self.play_fps)
        except Exception:   # noqa: ffmpeg baslatilamadi; onizleme kareleriyle yetin
            self.stream = None
            return
        self.position = start
        self.btn_play.setText("❚❚  Duraklat")
        self.timer.start()

    def _stop_stream(self):
        self.timer.stop()
        self.restart.stop()
        if self.stream is not None:
            self.stream.stop()
            self.stream = None
        self.btn_play.setText("▶  Oynat")

    def _next_frame(self):
        if self.stream is None:
            return
        frame = self.stream.take()
        if frame is None:               # kare henuz hazir degil
            return
        if frame is PreviewStream.END:
            if self.sw_loop.isChecked():
                self._start_stream()
            else:
                self._stop_stream()
            return
        w, h = self.view
        img = QImage(frame, w, h, w * 4, QImage.Format_RGB32)
        self.preview.setPixmap(QPixmap.fromImage(img).scaled(
            self.preview.size(), Qt.KeepAspectRatio, Qt.SmoothTransformation))
        self.position += 1.0 / self.play_fps
        self._show_position()

    def _show_position(self):
        start, end = self.range()
        self.lb_pos.setText("%s / %s" % (fmt_time(max(0.0, min(self.position, end) - start)),
                                         fmt_time(end - start)))

    def _moved(self, source):
        # iki uc birbirini gecemez; en az bir adim aralik kalir
        if self.sl_start.value() >= self.sl_end.value():
            other = self.sl_end if source is self.sl_start else self.sl_start
            other.blockSignals(True)
            other.setValue(source.value() + (1 if source is self.sl_start else -1))
            other.blockSignals(False)
            if self.sl_start.value() >= self.sl_end.value():
                source.blockSignals(True)
                source.setValue(self.sl_end.value() - 1 if source is self.sl_start
                                else self.sl_start.value() + 1)
                source.blockSignals(False)
        start, end = self.range()
        self.lb_start.setText(fmt_time(start))
        self.lb_end.setText(fmt_time(end))
        self.lb_total.setText("Kaydedilecek süre: %s  (toplam %s)"
                              % (fmt_time(end - start), fmt_time(self.duration)))
        if self.output_for is not None:
            self.lb_size.setText("Tahmini boyut hesaplanıyor…")
            self.estimate_timer.start()
        if self.playing():              # aralik degisti: yeni araligi bastan oynat
            self.timer.stop()
            self.restart.start()
        else:
            self.position = start
            self._show_frame(start if source is self.sl_start else end)
        self._show_position()

    def _show_frame(self, t):
        if not self.thumbs:
            return
        _, data, w, h = min(self.thumbs, key=lambda th: abs(th[0] - t))
        img = QImage(data, w, h, w * 4, QImage.Format_RGB32)
        self.preview.setPixmap(QPixmap.fromImage(img).scaled(
            self.preview.size(), Qt.KeepAspectRatio, Qt.SmoothTransformation))

    def done(self, code):
        self.request += 1               # bekleyen tahmin sonucu yok sayilsin
        self.estimate_timer.stop()
        self._stop_stream()             # ffmpeg acik kalmasin
        super().done(code)


# --------------------------------------------------------------- logo, acilis
def draw_logo(p, size, progress=1.0, dot=1.0, color=Qt.white):
    """Kose ayraclari ve ortadaki nokta; (0,0) merkezli cizer."""
    p.save()
    p.rotate(-90 * (1 - progress))
    k = 0.35 + 0.65 * progress
    p.scale(k, k)
    p.setOpacity(progress)
    pen = QPen(color, size * 0.085, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin)
    p.setPen(pen)
    p.setBrush(Qt.NoBrush)
    a, b = size * 0.42, size * 0.16
    for sx, sy in ((-1, -1), (1, -1), (1, 1), (-1, 1)):
        path = QPainterPath(QPointF(sx * a, sy * b))
        path.lineTo(sx * a, sy * a)
        path.lineTo(sx * b, sy * a)
        p.drawPath(path)
    p.restore()
    if dot > 0:
        p.setPen(Qt.NoPen)
        p.setBrush(color)
        r = size * 0.1 * dot
        p.drawEllipse(QPointF(0, 0), r, r)


def make_icon():
    """Program simgesi; gorev cubugu ve baslik icin her boyutta net cizilir."""
    icon = QIcon()
    for size in (16, 24, 32, 48, 64, 128, 256):
        pm = QPixmap(size, size)
        pm.fill(Qt.transparent)
        p = QPainter(pm)
        p.setRenderHint(QPainter.Antialiasing)
        p.scale(size / 64, size / 64)
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(BLUE))
        p.drawRoundedRect(3, 3, 58, 58, 14, 14)
        p.translate(32, 32)
        draw_logo(p, 40)
        p.end()
        icon.addPixmap(pm)
    return icon


def recording_icon():
    """Kayit surerken tepside gorunen kirmizi simge."""
    pm = QPixmap(64, 64)
    pm.fill(Qt.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.Antialiasing)
    p.setPen(Qt.NoPen)
    p.setBrush(QColor("#DC2626"))
    p.drawRoundedRect(2, 2, 60, 60, 16, 16)
    p.setBrush(Qt.white)
    p.drawEllipse(QPointF(32, 32), 13, 13)
    p.end()
    return QIcon(pm)


def mode_pixmap(kind):
    pm = QPixmap(44, 44)
    pm.fill(Qt.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.Antialiasing)
    p.setPen(Qt.NoPen)
    p.setBrush(QColor(BLUE))
    p.drawRoundedRect(0, 0, 44, 44, 11, 11)
    p.setPen(QPen(Qt.white, 2.2, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
    p.setBrush(Qt.NoBrush)
    p.drawRoundedRect(QRectF(10, 13, 24, 19), 4, 4)
    if kind == "shot":
        p.drawEllipse(QPointF(22, 22.5), 5, 5)
    else:
        p.setBrush(Qt.white)
        p.drawPolygon(QPolygonF([QPointF(19, 17.5), QPointF(27, 22.5), QPointF(19, 27.5)]))
    p.end()
    return pm


class Splash(QWidget):
    """Kisa acilis animasyonu."""
    done = Signal()

    def __init__(self):
        super().__init__(None, Qt.FramelessWindowHint | Qt.SplashScreen
                         | Qt.WindowStaysOnTopHint)
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.resize(420, 300)
        geo = QGuiApplication.primaryScreen().availableGeometry()
        self.move(geo.center() - self.rect().center())
        self.t = 0.0
        self.anim = QVariantAnimation(self)
        self.anim.setStartValue(0.0)
        self.anim.setEndValue(1.0)
        self.anim.setDuration(1700)
        self.anim.valueChanged.connect(self._step)
        self.anim.finished.connect(self._end)

    def start(self):
        self.show()
        self.anim.start()

    def _step(self, value):
        self.t = float(value)
        self.update()

    def _end(self):
        self.close()
        self.done.emit()

    @staticmethod
    def _phase(t, begin, length):
        return QEasingCurve(QEasingCurve.OutCubic).valueForProgress(
            max(0.0, min(1.0, (t - begin) / length)))

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(BLUE))
        p.drawRoundedRect(self.rect(), 22, 22)
        p.save()
        p.translate(self.width() / 2, 112)
        draw_logo(p, 96, self._phase(self.t, 0.0, 0.5), self._phase(self.t, 0.42, 0.2))
        p.restore()
        name = self._phase(self.t, 0.5, 0.3)
        p.setOpacity(name)
        f = QFont()
        f.setPixelSize(34)
        f.setBold(True)
        p.setFont(f)
        p.setPen(Qt.white)
        rise = int(12 * (1 - name))
        p.drawText(QRect(0, 180 + rise, self.width(), 44), Qt.AlignCenter, APP_NAME)
        f.setPixelSize(15)
        f.setBold(False)
        p.setFont(f)
        p.setPen(QColor("#DCE6FF"))
        p.drawText(QRect(0, 226 + rise, self.width(), 26), Qt.AlignCenter,
                   "Seç, çek, kaydet.")


# --------------------------------------------------------------- kisayollar
class HotkeyFilter(QAbstractNativeEventFilter):
    def __init__(self, callback):
        super().__init__()
        self.callback = callback

    def nativeEventFilter(self, event_type, message):
        if IS_WIN and bytes(event_type) in (b"windows_generic_MSG",
                                            b"windows_dispatcher_MSG"):
            from ctypes import wintypes
            msg = wintypes.MSG.from_address(int(message))
            if msg.message == 0x0312:  # WM_HOTKEY
                hid = int(msg.wParam)
                QTimer.singleShot(0, lambda: self.callback(hid))
                return True, 0
        return False, 0


# --------------------------------------------------------------- kucuk arayuz parcalari
class Switch(QCheckBox):
    """Ac/kapa anahtari gorunumlu onay kutusu."""

    def __init__(self, name):
        super().__init__()
        self.setAccessibleName(name)
        self.setCursor(Qt.PointingHandCursor)
        self.setFixedSize(48, 28)

    def hitButton(self, pos):
        return self.rect().contains(pos)

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(BLUE) if self.isChecked() else QColor("#8A94A6"))
        p.drawRoundedRect(self.rect(), 14, 14)
        p.setBrush(Qt.white)
        x = self.width() - 25 if self.isChecked() else 3
        p.drawEllipse(x, 3, 22, 22)
        if self.hasFocus():
            p.setBrush(Qt.NoBrush)
            p.setPen(QPen(QColor("#111827"), 1, Qt.DotLine))
            p.drawRoundedRect(self.rect().adjusted(1, 1, -1, -1), 13, 13)


class HotkeyEdit(QPushButton):
    """Tiklayinca bir sonraki tus birlesimini kisayol olarak alir."""
    capture_started = Signal()
    capture_ended = Signal()
    changed = Signal(object)    # [degistiriciler, sanal tus] ya da None
    # Windows disinda (deneme ortami) Qt tusundan sanal tus koduna
    QT_KEYS = {Qt.Key_Print: 0x2C, Qt.Key_Insert: 0x2D, Qt.Key_Delete: 0x2E,
               Qt.Key_Home: 0x24, Qt.Key_End: 0x23, Qt.Key_PageUp: 0x21,
               Qt.Key_PageDown: 0x22, Qt.Key_Pause: 0x13, Qt.Key_ScrollLock: 0x91}
    PLAIN = (Qt.Key_Control, Qt.Key_Shift, Qt.Key_Alt, Qt.Key_Meta, Qt.Key_AltGr,
             Qt.Key_unknown)

    def __init__(self, name):
        super().__init__()
        self.combo = None
        self.capturing = False
        self.setMinimumWidth(170)
        self.setAccessibleName(name + " kısayolu")
        self.clicked.connect(self.begin)

    def set_combo(self, combo):
        self.combo = combo
        self.setText(hotkey_label(combo))

    def begin(self):
        if self.capturing:
            return
        self.capturing = True
        self.setText("Tuşlara bas…")
        self.capture_started.emit()   # mevcut kisayollar gecici olarak birakilir
        self.grabKeyboard()

    def _end(self):
        if not self.capturing:
            return
        self.capturing = False
        self.releaseKeyboard()
        self.setText(hotkey_label(self.combo))
        self.capture_ended.emit()

    def _take(self, e):
        key = e.key()
        if key in self.PLAIN:
            return
        m = e.modifiers()
        mods = ((MOD_CONTROL if m & Qt.ControlModifier else 0)
                | (MOD_ALT if m & Qt.AltModifier else 0)
                | (MOD_SHIFT if m & Qt.ShiftModifier else 0)
                | (MOD_WIN if m & Qt.MetaModifier else 0))
        if key == Qt.Key_Escape and not mods:
            self._end()
            return
        if key == Qt.Key_Backspace and not mods:
            self.combo = None
            self.changed.emit(None)
            self._end()
            return
        vk = e.nativeVirtualKey() if IS_WIN else 0
        if not vk:
            if Qt.Key_F1 <= key <= Qt.Key_F24:
                vk = 0x70 + (key - Qt.Key_F1)
            else:
                vk = self.QT_KEYS.get(key, key if 0x20 <= key <= 0x5A else 0)
        combo = [mods, int(vk)]
        if not valid_hotkey(combo):
            self.setText("Bu tuş atanamıyor, başka bir tuş dene")
            return
        self.combo = combo
        self.changed.emit(combo)
        self._end()

    def keyPressEvent(self, e):
        if self.capturing:
            self._take(e)
        else:
            super().keyPressEvent(e)

    def keyReleaseEvent(self, e):
        # Windows, Print Screen icin yalnizca tus birakma olayi gonderir
        if self.capturing and e.key() == Qt.Key_Print:
            self._take(e)
        else:
            super().keyReleaseEvent(e)

    def focusOutEvent(self, e):
        self._end()
        super().focusOutEvent(e)


def percent_slider(low, high, value, name):
    """Yaninda degeri yazan yuzde kaydiricisi: (kap, kaydirici)."""
    box = QWidget()
    row = QHBoxLayout(box)
    row.setContentsMargins(0, 0, 0, 0)
    slider = QSlider(Qt.Horizontal)
    slider.setRange(low, high)
    slider.setPageStep(5)
    slider.setValue(int(value))
    slider.setFixedWidth(180)
    slider.setAccessibleName(name)
    shown = QLabel("%d %%" % slider.value())
    shown.setFixedWidth(48)
    shown.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
    slider.valueChanged.connect(lambda v: shown.setText("%d %%" % v))
    row.addWidget(slider)
    row.addWidget(shown)
    return box, slider


def label(text, name=None, wrap=False):
    lb = QLabel(text)
    if name:
        lb.setObjectName(name)
    lb.setWordWrap(wrap)
    return lb


def card(title=None, icon=None):
    frame = QFrame()
    frame.setObjectName("card")
    lay = QVBoxLayout(frame)
    lay.setContentsMargins(18, 16, 18, 16)
    lay.setSpacing(12)
    if title:
        head = QHBoxLayout()
        head.setSpacing(8)
        if icon:
            mark = QLabel()
            mark.setPixmap(glyph_icon(icon, BLUE).pixmap(20, 20))
            head.addWidget(mark)
        head.addWidget(label(title, "h2"))
        head.addStretch()
        lay.addLayout(head)
    return frame, lay


def two_state_icon(name, off="#4B5563", on=BLUE):
    """Secili degilken gri, seciliyken mavi cizilen simge."""
    icon = QIcon()
    icon.addPixmap(glyph_icon(name, off).pixmap(20, 20), QIcon.Normal, QIcon.Off)
    icon.addPixmap(glyph_icon(name, on).pixmap(20, 20), QIcon.Normal, QIcon.On)
    return icon


class ActionButton(QPushButton):
    """Ana ekrandaki is dugmesi: solda simge, yaninda ad ve altinda kisayol tusu."""

    def __init__(self, icon, primary=False):
        super().__init__()
        self.icon_name = icon
        self.primary = primary
        if primary:
            self.setObjectName("primary")
        self.setMinimumHeight(64)
        self.setCursor(Qt.PointingHandCursor)
        row = QHBoxLayout(self)
        row.setContentsMargins(14, 8, 12, 8)
        row.setSpacing(12)
        self.mark = QLabel()
        self.title = QLabel()
        self.key = QLabel()
        col = QVBoxLayout()
        col.setSpacing(3)
        col.addStretch()
        col.addWidget(self.title)
        col.addWidget(self.key, 0, Qt.AlignLeft)
        col.addStretch()
        row.addWidget(self.mark)
        row.addLayout(col, 1)
        for w in (self.mark, self.title, self.key):   # tiklama dugmeye gitsin
            w.setAttribute(Qt.WA_TransparentForMouseEvents)
        self._restyle()

    def set_texts(self, title, key):
        self.title.setText(title)
        self.key.setText(key or "Kısayol yok")
        self.setAccessibleName("%s, %s" % (title, key) if key else title)
        self.setToolTip(title + ("  (%s)" % key if key else ""))

    def text(self):
        return "%s\n%s" % (self.title.text(), self.key.text())

    def _restyle(self):
        on = self.isEnabled()
        ink = "#FFFFFF" if self.primary else ("#111827" if on else "#9AA3B2")
        self.mark.setPixmap(glyph_icon(self.icon_name, ink, 26).pixmap(26, 26))
        self.title.setStyleSheet("background:transparent;font-weight:600;font-size:13px;"
                                 "color:%s;" % ink)
        chip = ("rgba(255,255,255,0.20)", "#FFFFFF") if self.primary else \
            ("#EEF2F8", "#4B5563" if on else "#9AA3B2")
        self.key.setStyleSheet("background:%s;color:%s;border-radius:5px;padding:1px 7px;"
                               "font-size:11px;font-weight:600;" % chip)

    def changeEvent(self, e):
        super().changeEvent(e)
        if e.type() == e.Type.EnabledChange:
            self._restyle()


def setting_row(layout, title, widget, hint=None):
    """Solda baslik (ve aciklama), sagda denetim."""
    row = QHBoxLayout()
    text = QVBoxLayout()
    text.setSpacing(2)
    text.addWidget(label(title))
    if hint:
        text.addWidget(label(hint, "muted", wrap=True))
    row.addLayout(text, 1)
    row.addWidget(widget, 0, Qt.AlignRight | Qt.AlignVCenter)
    layout.addLayout(row)


def combo(items, current):
    cb = QComboBox()
    for text, value in items:
        cb.addItem(text, value)
    cb.setCurrentIndex(max(0, cb.findData(current)))
    return cb


# --------------------------------------------------------------- ana pencere
class MainWindow(QWidget):
    def __init__(self):
        super().__init__()
        self.setObjectName("root")
        self.cfg = load_config()
        self.overlays = []
        self.mode = None
        self.recorder = None
        self.rec_frame = None
        self.rec_cancelled = False
        self.result_card = None   # son cekimin kose karti
        self.countdown = None
        self.pending = False
        self.editors = []
        self.was_visible = True
        self.last_file = None
        self.really_quit = False
        self.registered = []

        self.setWindowTitle(APP_NAME)
        self.setWindowIcon(make_icon())
        self._build_ui()
        self._build_tray()

        self.rec_timer = QTimer(self)
        self.rec_timer.setInterval(500)
        self.rec_timer.timeout.connect(self._tick)

        self.hotkey_filter = HotkeyFilter(self.on_hotkey)
        QApplication.instance().installNativeEventFilter(self.hotkey_filter)
        self._register_hotkeys()
        self.store_settings()

    # ---- arayuz
    def _build_ui(self):
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        header = QWidget()
        header.setObjectName("header")
        h = QHBoxLayout(header)
        h.setContentsMargins(20, 10, 20, 10)
        logo = QLabel()
        logo.setPixmap(make_icon().pixmap(28, 28))
        h.addWidget(logo)
        h.addWidget(label(APP_NAME, "brand"))
        h.addStretch()
        self.tabs = QButtonGroup(self)
        for i, (text, icon) in enumerate((("Yakala", "camera"), ("Ayarlar", "gear"))):
            b = QPushButton(text)
            b.setObjectName("tab")
            b.setIcon(two_state_icon(icon))
            b.setIconSize(QSize(18, 18))
            b.setCheckable(True)
            self.tabs.addButton(b, i)
            h.addWidget(b)
        self.tabs.button(0).setChecked(True)
        root.addWidget(header)

        self.stack = QStackedWidget()
        self.stack.addWidget(self._capture_page())
        self.stack.addWidget(self._settings_page())
        self.tabs.idClicked.connect(self.stack.setCurrentIndex)
        root.addWidget(self.stack, 1)
        self.resize(640, 440)
        self.setMinimumSize(560, 420)

    def _capture_page(self):
        """Iki satir: goruntu ve kayit. Her dugme isi tek tikla baslatir."""
        page = QWidget()
        page.setObjectName("page")
        lay = QVBoxLayout(page)
        lay.setContentsMargins(20, 18, 20, 16)
        lay.setSpacing(12)
        self.mode_subs = {}
        self.action_btns = {}     # kisayol kimligi -> dugme
        for kind, title in (("shot", "Ekran görüntüsü"), ("gif", "Ekran kaydı")):
            frame = QFrame()
            frame.setObjectName("card")
            box = QVBoxLayout(frame)
            box.setContentsMargins(16, 14, 16, 16)
            box.setSpacing(12)
            head = QHBoxLayout()
            head.setSpacing(10)
            icon = QLabel()
            icon.setPixmap(mode_pixmap(kind).scaled(30, 30, Qt.KeepAspectRatio,
                                                     Qt.SmoothTransformation))
            t = label(title)
            t.setStyleSheet("font-size:15px;font-weight:600;")
            sub = label("", "muted")
            self.mode_subs[kind] = sub
            head.addWidget(icon)
            head.addWidget(t)
            head.addStretch()
            head.addWidget(sub)
            box.addLayout(head)
            row = QHBoxLayout()
            row.setSpacing(10)
            for hid, entry in HOTKEYS.items():
                if entry[3] != kind:
                    continue
                b = ActionButton(entry[4], primary=entry[4] == "select")
                b.clicked.connect(lambda _=False, n=hid: self.trigger(n))
                self.action_btns[hid] = b
                row.addWidget(b)
            box.addLayout(row)
            lay.addWidget(frame)

        self.btn_stop = QPushButton("■  Kaydı durdur")
        self.btn_stop.setObjectName("danger")
        self.btn_stop.setMinimumHeight(46)
        self.btn_stop.clicked.connect(self.stop_recording)
        self.btn_stop.hide()
        lay.addWidget(self.btn_stop)
        lay.addStretch()

        foot = QHBoxLayout()
        foot.setSpacing(8)
        self.lb_status = label("Hazır.", "muted", wrap=True)
        foot.addWidget(self.lb_status, 1)
        b_last = QPushButton("Son dosya")
        b_last.setIcon(glyph_icon("open", "#111827"))
        b_last.clicked.connect(self.open_last)
        b_open = QPushButton("Klasörü aç")
        b_open.setIcon(glyph_icon("folder", "#111827"))
        b_open.clicked.connect(self.open_dir)
        self.btn_open_dir = b_open
        foot.addWidget(b_last)
        foot.addWidget(b_open)
        lay.addLayout(foot)
        return page

    def _settings_page(self):
        body = QWidget()
        body.setObjectName("page")
        lay = QVBoxLayout(body)
        lay.setContentsMargins(22, 20, 22, 20)
        lay.setSpacing(14)
        c = self.cfg

        # Goruntu
        frame, box = card("Ekran görüntüsü", "camera")
        pills = QHBoxLayout()
        self.format_group = QButtonGroup(self)
        self.format_keys = available_image_formats()
        if c["image_format"] not in self.format_keys:
            c["image_format"] = "png"
        for i, key in enumerate(self.format_keys):
            b = QPushButton(IMAGE_FORMATS[key][0])
            b.setObjectName("pill")
            b.setCheckable(True)
            b.setChecked(key == c["image_format"])
            self.format_group.addButton(b, i)
            pills.addWidget(b)
        pills.addStretch()
        box.addLayout(pills)
        box.addWidget(label("PNG en net olanıdır. JPG ve JPEG aynı biçimdir; WEBP "
                            "en küçük dosyayı verir.", "muted", wrap=True))
        holder, self.sl_jpg = percent_slider(30, 100, c["jpg_quality"], "Görüntü kalitesi")
        setting_row(box, "Kalite", holder)
        self.lb_jpg = label("", "muted", wrap=True)
        box.addWidget(self.lb_jpg)
        self.sw_edit = Switch("Çekimden sonra düzenle")
        setting_row(box, "Çekimden sonra düzenle", self.sw_edit,
                    "Ok, kutu, yazı, bulanıklaştırma ve kırpma penceresi açılır.")
        self.sw_clip = Switch("Panoya kopyala")
        setting_row(box, "Panoya da kopyala", self.sw_clip)
        self.sw_quick = Switch("Seçince hemen kaydet")
        setting_row(box, "Seçince hemen kaydet", self.sw_quick,
                    "Alanı seçip fareyi bırakınca düğmelere basmadan kaydeder.")
        self.cb_delay = combo(DELAYS, c["delay"])
        setting_row(box, "Gecikme", self.cb_delay,
                    "Çekimden ya da kayıttan önce geri sayım.")
        lay.addWidget(frame)

        # Alan
        frame, box = card("Seçili alan", "region")
        self.sw_remember = Switch("Seçtiğim alanı hatırla")
        self.lb_region = label("", "muted", wrap=True)
        setting_row(box, "Seçtiğim alanı hatırla", self.sw_remember,
                    "Açıkken “Son alan” aynı yeri çeker.")
        row = QHBoxLayout()
        row.addWidget(self.lb_region, 1)
        self.btn_forget = QPushButton("Alanı unut")
        self.btn_forget.clicked.connect(self.forget_region)
        row.addWidget(self.btn_forget)
        box.addLayout(row)
        lay.addWidget(frame)

        # Kayit
        frame, box = card("Ekran kaydı", "record")
        self.cb_video = combo(VIDEO_FORMATS, c["video_format"])
        setting_row(box, "Biçim", self.cb_video)
        self.cb_preset = combo(GIF_PRESETS, c["gif_preset"])
        setting_row(box, "GIF boyutu", self.cb_preset,
                    "GIF dosyası genişlik ve kare hızıyla büyür. Kayıttan sonraki "
                    "önizlemede de değiştirilebilir.")
        self.cb_size = combo(GIF_SIZES, c["gif_size"])
        setting_row(box, "Çözünürlük", self.cb_size, "Düşürdükçe dosya küçülür.")
        self.sp_fps = QSpinBox()
        self.sp_fps.setRange(*FPS_RANGE)
        self.sp_fps.setValue(int(c["gif_fps"]))
        self.sp_fps.setSuffix(" kare/sn")
        self.lb_fps = label("", "muted", wrap=True)
        setting_row(box, "Akıcılık", self.sp_fps)
        box.addWidget(self.lb_fps)
        holder, self.sl_gifq = percent_slider(10, 100, c["gif_quality"], "GIF kalitesi")
        setting_row(box, "GIF kalitesi", holder)
        self.lb_gifq = label("", "muted", wrap=True)
        box.addWidget(self.lb_gifq)
        self.sp_max = QSpinBox()
        self.sp_max.setRange(0, 600)
        self.sp_max.setValue(int(c["gif_max_seconds"]))
        self.sp_max.setSuffix(" sn")
        self.sp_max.setSpecialValueText("Sınırsız")
        setting_row(box, "En uzun kayıt", self.sp_max)
        self.sw_trim = Switch("Kayıttan sonra önizle")
        setting_row(box, "Kayıttan sonra önizle", self.sw_trim,
                    "Durdurunca başı ve sonu kesebileceğin pencere açılır.")
        self.sw_compress = Switch("Akıllı sıkıştırma")
        setting_row(box, "Akıllı sıkıştırma", self.sw_compress,
                    "Önce küçük dosya veren yolu dener; kaynakla fark görülmeyecek "
                    "kadar azsa onu kullanır, değilse tam kaliteyle yazar.")
        self.sw_cursor = Switch("Fare imlecini göster")
        setting_row(box, "Fare imlecini göster", self.sw_cursor)
        self.sw_clicks = Switch("Tıklamaları vurgula")
        setting_row(box, "Tıklamaları vurgula", self.sw_clicks,
                    "Fare tuşuna basıldığında imlecin çevresinde halka gösterir.")
        lay.addWidget(frame)

        # Genel
        frame, box = card("Genel", "sliders")
        self.lb_dir2 = label("", "muted", wrap=True)
        b_dir = QPushButton("Değiştir")
        b_dir.clicked.connect(self.choose_dir)
        row = QHBoxLayout()
        text = QVBoxLayout()
        text.setSpacing(2)
        text.addWidget(label("Kayıt klasörü"))
        text.addWidget(self.lb_dir2)
        row.addLayout(text, 1)
        row.addWidget(b_dir)
        box.addLayout(row)
        self.sw_splash = Switch("Açılış animasyonu")
        setting_row(box, "Açılış animasyonu", self.sw_splash)
        self.sw_hidden = Switch("Tepside başlat")
        setting_row(box, "Tepside başlat", self.sw_hidden,
                    "Açılışta pencere göstermez; saatin yanındaki simgede bekler.")
        self.sw_autostart = Switch("Windows açılışında başlat")
        self.sw_autostart.setChecked(autostart_enabled())
        self.sw_autostart.setEnabled(IS_WIN)
        self.sw_autostart.toggled.connect(self._autostart_toggled)
        setting_row(box, "Windows açılışında başlat", self.sw_autostart,
                    "Bilgisayar açılınca arka planda hazır bekler.")
        lay.addWidget(frame)

        # Kisayollar
        frame, box = card("Kısayollar", "keyboard")
        box.addWidget(label("Değiştirmek için kısayola tıkla, sonra yeni tuşa ya da tuşlara "
                            "bas. Backspace kaldırır, Esc vazgeçer. Tek tuş da atanabilir; "
                            "o tuş artık diğer programlarda kendi işini yapmaz.",
                            "muted", wrap=True))
        self.key_edits = {}
        for hid, entry in HOTKEYS.items():
            edit = HotkeyEdit(entry[0])
            edit.capture_started.connect(self._unregister_hotkeys)
            edit.capture_ended.connect(self._register_hotkeys)
            edit.changed.connect(lambda combo, n=hid: self._hotkey_changed(n, combo))
            self.key_edits[hid] = edit
            setting_row(box, entry[0], edit)
        b_defaults = QPushButton("Varsayılan kısayollara dön")
        b_defaults.clicked.connect(self.reset_hotkeys)
        box.addWidget(b_defaults, 0, Qt.AlignLeft)
        self.lb_keys = label("", "muted", wrap=True)
        box.addWidget(self.lb_keys)
        lay.addWidget(frame)
        lay.addStretch()

        self.switches = {"edit_after": self.sw_edit, "copy_clipboard": self.sw_clip,
                         "remember_region": self.sw_remember, "trim_after": self.sw_trim,
                         "gif_cursor": self.sw_cursor, "splash": self.sw_splash,
                         "start_hidden": self.sw_hidden, "quick_shot": self.sw_quick,
                         "gif_compress": self.sw_compress, "gif_clicks": self.sw_clicks}
        for key, sw in self.switches.items():
            sw.setChecked(bool(c[key]))
            sw.toggled.connect(self.store_settings)
        for w in (self.cb_delay, self.cb_video, self.cb_size, self.cb_preset):
            w.currentIndexChanged.connect(self.store_settings)
        for w in (self.sl_jpg, self.sl_gifq, self.sp_fps, self.sp_max):
            w.valueChanged.connect(self.store_settings)
        self.format_group.idClicked.connect(self.store_settings)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setWidget(body)
        return scroll

    def _build_tray(self):
        self.tray = QSystemTrayIcon(make_icon(), self)
        self.tray.setToolTip(APP_NAME)
        m = QMenu()
        for hid, entry in HOTKEYS.items():
            if hid == 4:
                m.addSeparator()
            a = QAction(entry[0], self)
            a.triggered.connect(lambda _=False, n=hid: self.trigger(n))
            m.addAction(a)
        self.act_stop = QAction("■ Kaydı durdur", self)
        self.act_stop.triggered.connect(self.stop_recording)
        self.act_stop.setEnabled(False)
        m.addAction(self.act_stop)
        m.addSeparator()
        a = QAction("Pencereyi göster", self)
        a.triggered.connect(self.show_window)
        m.addAction(a)
        a = QAction("Çıkış", self)
        a.triggered.connect(self.quit_app)
        m.addAction(a)
        self.tray_menu = m
        self.tray.setContextMenu(m)
        self.tray.activated.connect(self._tray_activated)
        self.tray.messageClicked.connect(self.open_last)
        self.tray.show()

    def _tray_activated(self, reason):
        if reason == QSystemTrayIcon.Trigger:
            if self.recorder is not None:
                self.stop_recording()
            else:
                self.trigger(1)
        elif reason == QSystemTrayIcon.MiddleClick:
            self.show_window()

    def key_text(self, hid):
        return hotkey_label(self.cfg["hotkeys"].get(str(hid)))

    def _unregister_hotkeys(self):
        if IS_WIN:
            import ctypes
            for hid in self.registered:
                ctypes.windll.user32.UnregisterHotKey(int(self.winId()), hid)
        self.registered = []

    def _register_hotkeys(self):
        self._unregister_hotkeys()
        failed = []
        for hid in HOTKEYS:
            combo = self.cfg["hotkeys"].get(str(hid))
            self.key_edits[hid].set_combo(combo)
            if not combo or not IS_WIN:
                continue
            import ctypes
            # 0x4000 = MOD_NOREPEAT: tus basili tutulunca yinelenmez
            if ctypes.windll.user32.RegisterHotKey(int(self.winId()), hid,
                                                   combo[0] | 0x4000, combo[1]):
                self.registered.append(hid)
            else:
                failed.append(hotkey_label(combo))
        txt = "Kayıt sürerken herhangi bir kayıt kısayolu kaydı durdurur."
        if failed:
            txt += ("\nAtanamadı (Windows ya da başka bir program kullanıyor): "
                    + ", ".join(failed))
        self.lb_keys.setText(txt)
        self._refresh_capture()

    def _hotkey_changed(self, hid, combo):
        """Yeni kisayol; ayni birlesim baska bir isteyse o is kisayolsuz kalir."""
        keys = self.cfg["hotkeys"]
        if combo:
            for other in keys:
                if other != str(hid) and keys[other] == combo:
                    keys[other] = None
        keys[str(hid)] = combo
        save_config(self.cfg)

    def reset_hotkeys(self):
        self.cfg["hotkeys"] = default_hotkeys()
        save_config(self.cfg)
        self._register_hotkeys()

    def _autostart_toggled(self, on):
        try:
            set_autostart(on)
        except OSError as e:
            self.notify("Açılışta başlatma ayarlanamadı: %s" % e, warning=True)

    # ---- ayarlar
    def store_settings(self, *_):
        c = self.cfg
        if self.format_group.checkedId() >= 0:
            c["image_format"] = self.format_keys[self.format_group.checkedId()]
        c["jpg_quality"] = self.sl_jpg.value()
        c["delay"] = self.cb_delay.currentData()
        c["video_format"] = self.cb_video.currentData()
        c["gif_size"] = self.cb_size.currentData()
        c["gif_preset"] = self.cb_preset.currentData()
        c["gif_fps"] = self.sp_fps.value()
        c["gif_quality"] = self.sl_gifq.value()
        c["gif_max_seconds"] = self.sp_max.value()
        for key, sw in self.switches.items():
            c[key] = sw.isChecked()
        if not c["remember_region"]:
            c["region"] = None
        is_gif = c["video_format"] == "gif"
        if is_gif and c["gif_fps"] > GIF_MAX_FPS:
            self.lb_fps.setText("GIF en fazla %d kare/sn oynatılabilir; kayıt %d ile "
                                "yapılır. Daha yükseği için MP4 seç."
                                % (GIF_MAX_FPS, GIF_MAX_FPS))
        else:
            self.lb_fps.setText("Gerçek hız, alanın büyüklüğüne ve bilgisayarına bağlıdır.")
        self.sl_gifq.setEnabled(c["video_format"] != "mp4")
        self.lb_gifq.setText(
            gif_profile(c["gif_quality"])[3] if is_gif else
            "WEBP: %100 kayıpsız, altı kayıplı sıkıştırmadır." if c["video_format"] == "webp"
            else "MP4 her zaman yüksek kaliteyle yazılır; bu ayar onu etkilemez.")
        lossy = IMAGE_FORMATS[c["image_format"]][3]
        self.sl_jpg.setEnabled(lossy)
        self.lb_jpg.setText("Düşürdükçe dosya küçülür, ayrıntı azalır." if lossy else
                            "%s kayıpsızdır; kalite ayarı gerekmez. Ayar JPG, JPEG ve "
                            "WEBP için geçerlidir." % IMAGE_FORMATS[c["image_format"]][0])
        save_config(c)
        self._refresh_capture()

    def _refresh_capture(self, *_):
        """Yakala sayfasindaki yazilari secili ture ve ayarlara gore gunceller."""
        c = self.cfg
        region = self.saved_region()
        fps = min(c["gif_fps"], GIF_MAX_FPS) if c["video_format"] == "gif" else c["gif_fps"]
        self.mode_subs["shot"].setText("Tek kare, " + IMAGE_FORMATS[c["image_format"]][0])
        self.mode_subs["gif"].setText("%s · %d kare/sn" % (c["video_format"].upper(), fps))
        names = {"select": "Alan seç", "full": "Tam ekran", "last": "Son alan"}
        for hid, b in self.action_btns.items():
            key = self.cfg["hotkeys"].get(str(hid))
            target = HOTKEYS[hid][4]
            b.set_texts(names[target], hotkey_label(key) if key else "")
            if target == "last":      # kayitli alanin boyutu ipucunda
                b.setToolTip(b.toolTip() + ("\nKayıtlı alan: %d × %d piksel"
                                            % (region.width(), region.height()) if region
                                            else "\nKayıtlı alan yok; önce alan seçtirir."))
        self.btn_open_dir.setToolTip(c["save_dir"])
        self.lb_dir2.setText(c["save_dir"])
        if region:
            self.lb_region.setText("Kayıtlı alan: %d × %d piksel (konum %d, %d)"
                                   % (region.width(), region.height(), region.x(), region.y()))
        else:
            self.lb_region.setText("Kayıtlı alan yok.")
        self.btn_forget.setEnabled(region is not None)

    def forget_region(self):
        self.cfg["region"] = None
        save_config(self.cfg)
        self._refresh_capture()

    def choose_dir(self):
        d = QFileDialog.getExistingDirectory(self, "Kayıt klasörü", self.cfg["save_dir"])
        if d:
            self.cfg["save_dir"] = os.path.normpath(d)
            save_config(self.cfg)
            self._refresh_capture()

    def open_dir(self):
        os.makedirs(self.cfg["save_dir"], exist_ok=True)
        QDesktopServices.openUrl(QUrl.fromLocalFile(self.cfg["save_dir"]))

    def open_last(self):
        if self.last_file and os.path.exists(self.last_file):
            QDesktopServices.openUrl(QUrl.fromLocalFile(self.last_file))

    def saved_region(self):
        r = self.cfg.get("region")
        if not self.cfg["remember_region"] or not r or len(r) != 4:
            return None
        rect = QRect(*[int(v) for v in r])
        try:
            vd = virtual_desktop()
        except Exception:
            return None
        if rect.width() < 5 or rect.height() < 5 or not vd.contains(rect):
            return None
        return rect

    def status(self, text):
        self.lb_status.setText(text)

    def notify(self, text, warning=False):
        self.status(text)
        self.tray.showMessage(APP_NAME, text, QSystemTrayIcon.Warning if warning
                              else QSystemTrayIcon.Information, 3500)

    def out_path(self, prefix, ext):
        os.makedirs(self.cfg["save_dir"], exist_ok=True)
        stamp = datetime.now().strftime("%Y-%m-%d_%H-%M-%S")
        path = os.path.join(self.cfg["save_dir"], "%s_%s.%s" % (prefix, stamp, ext))
        n = 2
        while os.path.exists(path):
            path = os.path.join(self.cfg["save_dir"],
                                "%s_%s_%d.%s" % (prefix, stamp, n, ext))
            n += 1
        return path

    # ---- akis
    def busy(self):
        return bool(self.overlays) or self.recorder is not None or self.pending

    def trigger(self, hid):
        """Dugme, tepsi ve kisayollarin ortak girisi."""
        if hid not in HOTKEYS or self.busy():
            return
        _, _, _, kind, target = HOTKEYS[hid]
        {"select": self.start_select, "last": self.use_last,
         "full": self.fullscreen}[target](kind)

    def on_hotkey(self, hid):
        if self.recorder is not None:
            if HOTKEYS.get(hid, (None,) * 4)[3] == "gif":
                self.stop_recording()
            return
        self.trigger(hid)

    def _hide_then(self, fn):
        self.pending = True
        self.was_visible = self.isVisible() and not self.isMinimized()
        if self.was_visible:
            self.hide()
        QTimer.singleShot(120 if self.was_visible else 0, fn)

    def _restore(self):
        self.pending = False
        if self.was_visible:
            self.show()

    def start_select(self, mode):
        self.mode = mode
        self._hide_then(self._open_overlays)

    def _open_overlays(self):
        last = self.saved_region()
        default = "rec:" + self.cfg["video_format"] if self.mode != "shot" else \
            "edit" if self.cfg["edit_after"] else "save"
        for s in QGuiApplication.screens():
            o = Overlay(s, last, self.mode, default, bool(self.cfg["quick_shot"]))
            o.began.connect(lambda o=o: self._selection_began(o))
            o.selected.connect(self._on_selected)
            o.cancelled.connect(self._on_cancelled)
            o.show()
            self.overlays.append(o)
        cur = QGuiApplication.screenAt(QCursor.pos())
        for o in self.overlays:
            if o._screen is cur or cur is None:
                o.raise_()
                o.activateWindow()
                o.setFocus()
                break

    def _selection_began(self, source):
        """Bir ekranda yeni secim baslayinca diger ekranlardaki secim kalkar."""
        for o in self.overlays:
            if o is not source:
                o.clear_selection()

    def _close_overlays(self):
        for o in self.overlays:
            o.close()
        self.overlays = []

    def _on_cancelled(self):
        self._close_overlays()
        self._restore()

    def _on_selected(self, rect, action):
        self._close_overlays()
        if self.cfg["remember_region"]:
            self.cfg["region"] = [rect.x(), rect.y(), rect.width(), rect.height()]
            save_config(self.cfg)
            self._refresh_capture()
        # Eylem turu belirler: "rec:gif" gibi olanlar kayit, digerleri goruntu
        fmt = action[4:] if action.startswith("rec:") else None
        mode = "gif" if fmt else "shot"
        QTimer.singleShot(200, lambda: self._run(mode, rect, False,
                                                 None if fmt else action, fmt))

    def use_last(self, mode):
        rect = self.saved_region()
        if rect is None:
            self.start_select(mode)
            return
        self._hide_then(lambda: self._run(mode, rect, False))

    def fullscreen(self, mode):
        screen = QGuiApplication.screenAt(QCursor.pos()) or QGuiApplication.primaryScreen()
        rect = screen_phys_rect(screen)
        try:
            with mss.mss() as sct:
                for m in sct.monitors[1:]:
                    if m["left"] == rect.x() and m["top"] == rect.y():
                        rect = QRect(m["left"], m["top"], m["width"], m["height"])
                        break
        except Exception:
            pass
        self._hide_then(lambda: self._run(mode, rect, True))

    def _run(self, mode, rect, fullscreen, action=None, fmt=None):
        def go():
            self.countdown = None
            if mode == "shot":
                self.take_shot(rect, action)
            else:
                self.start_recording(rect, fullscreen, fmt)
        delay = int(self.cfg["delay"])
        if delay <= 0:
            go()
            return
        self.countdown = Countdown(rect, delay)
        # sayac kapandiktan sonra ekranin temizlenmesi icin kisa bekleme
        self.countdown.done.connect(lambda: QTimer.singleShot(180, go))
        self.countdown.show()

    # ---- ekran goruntusu
    def take_shot(self, rect, action=None):
        """action: save = yalnizca kaydet, edit = kaydet ve duzenleyiciyi ac,
        copy = dosya yazmadan panoya al. None ise ayara gore save ya da edit."""
        action = action or ("edit" if self.cfg["edit_after"] else "save")
        try:
            img = grab(rect)
            if action == "copy":
                QGuiApplication.clipboard().setImage(img)
                self.status("Görüntü panoya kopyalandı.")
                self.show_result("Panoya kopyalandı", image=img,
                                 detail="%d × %d piksel" % (img.width(), img.height()))
                self._restore()
                return
            path = self.out_path("Ekran", IMAGE_FORMATS[self.cfg["image_format"]][1])
            save_image(img, path, self.cfg)
            if self.cfg["copy_clipboard"]:
                QGuiApplication.clipboard().setImage(img)
            self.last_file = path
            self.status("Görüntü kaydedildi: " + path)
        except Exception as e:  # noqa
            self.notify("Görüntü alınamadı: %s" % e, warning=True)
            self._restore()
            return
        if action != "edit":
            self.show_result("Görüntü kaydedildi", path, img, editable=True)
            self._restore()
            return
        self.open_editor(img, path)

    def show_result(self, title, path=None, image=None, detail="", busy=False,
                    editable=False):
        """Ekranin kosesinde sonuc kartini gosterir; oncekini kapatir."""
        self.close_result()
        card = ResultCard(title, path, image, detail, busy, editable)
        card.edit_requested.connect(self._edit_file)
        card.closed.connect(lambda c=card: self._result_gone(c))
        self.result_card = card
        card.show()

    def _result_gone(self, card):
        if self.result_card is card:
            self.result_card = None

    def close_result(self):
        if self.result_card is not None:
            card, self.result_card = self.result_card, None
            card.close()

    def _edit_file(self, path):
        img = QImage(path)
        if img.isNull():
            self.notify("Dosya açılamadı: " + path, warning=True)
            return
        self.was_visible = False
        self.open_editor(img, path)

    def open_editor(self, img, path):
        editor = Editor(img, path, self.cfg)
        editor.setWindowIcon(self.windowIcon())
        editor.finished.connect(lambda code, ed=editor: self._editor_closed(ed, code))
        self.editors.append(editor)
        editor.show()
        editor.raise_()
        editor.activateWindow()

    def _editor_closed(self, editor, code):
        if code == QDialog.Accepted:
            self.status("Düzenlenmiş görüntü kaydedildi: " + editor.path)
        if editor in self.editors:
            self.editors.remove(editor)
        editor.deleteLater()
        self._restore()

    # ---- ekran kaydi
    def start_recording(self, rect, fullscreen, fmt=None):
        try:
            ffmpeg_exe()
        except Exception as e:  # noqa
            self._restore()
            QMessageBox.warning(self, APP_NAME, "ffmpeg bulunamadı: %s" % e)
            return
        self.close_result()
        screen = screen_for_phys(rect)
        scale = round(screen.devicePixelRatio()) if screen else 1
        fmt = fmt or self.cfg["video_format"]
        fps = int(self.cfg["gif_fps"])
        if fmt == "gif":
            fps = min(fps, GIF_MAX_FPS)
        self.recorder = Recorder(rect, self.out_path("Kayit", fmt), fmt,
                                 fps, int(self.cfg["gif_size"]),
                                 int(self.cfg["gif_quality"]), bool(self.cfg["gif_cursor"]),
                                 scale, int(self.cfg["gif_max_seconds"]),
                                 bool(self.cfg["gif_compress"]),
                                 bool(self.cfg["gif_clicks"]))
        self.recorder.progress.connect(self._on_progress)
        self.recorder.recorded.connect(self._on_recorded)
        self.recorder.finished.connect(self._on_record_done)
        self.recorder.failed.connect(self._on_record_failed)
        self.rec_cancelled = False
        stop_key = next((self.key_text(h) for h in (4, 5, 6)
                         if self.cfg["hotkeys"].get(str(h))), "")
        self.rec_frame = RecordFrame(rect, fullscreen, stop_key)
        self.rec_frame.stop_clicked.connect(self.stop_recording)
        self.rec_frame.pause_clicked.connect(self.pause_recording)
        self.rec_frame.cancel_clicked.connect(self.cancel_recording)
        self._set_recording_ui(True)
        self.status("Kayıt sürüyor (%s). Durdurmak için %sekrandaki çubuğu ya da tepsi "
                    "simgesini kullan." % (fmt.upper(), stop_key + " tuşunu, " if stop_key else ""))
        self.recorder.start()
        self.rec_timer.start()

    def pause_recording(self):
        if self.recorder is not None:
            self.recorder.toggle_pause()
            self._tick()

    def cancel_recording(self):
        """Kaydi durdurur ve dosya olusturmadan siler."""
        if self.recorder is not None:
            self.rec_cancelled = True
            self.recorder.stop()

    def _set_recording_ui(self, on):
        for b in self.action_btns.values():
            b.setEnabled(not on)
        self.btn_stop.setVisible(on)
        self.btn_stop.setEnabled(on)
        self.act_stop.setEnabled(on)
        self.tray.setIcon(recording_icon() if on else make_icon())

    def _tick(self):
        if self.recorder is None:
            return
        s = int(self.recorder.clock())
        txt = "%02d:%02d" % (s // 60, s % 60)
        paused = self.recorder.paused()
        if self.rec_frame:
            self.rec_frame.set_time(txt, paused)
        self.tray.setToolTip("%s — %s %s" % (APP_NAME, "duraklatıldı" if paused
                                             else "kayıt", txt))

    def stop_recording(self):
        if self.recorder is not None:
            self.recorder.stop()

    def _close_rec_frame(self):
        self.rec_timer.stop()
        if self.rec_frame:
            self.rec_frame.close()
            self.rec_frame = None

    def _on_recorded(self, duration):
        self._close_rec_frame()
        self.btn_stop.setEnabled(False)
        self.act_stop.setEnabled(False)
        self._restore()
        self.pending = True
        if self.rec_cancelled:
            self.recorder.discard()
            self._end_recording()
            self.status("Kayıt iptal edildi.")
            return
        cut = (None, None)
        if self.cfg["trim_after"] and duration >= 1.0:
            dlg = TrimDialog(self.recorder, self if self.isVisible() else None,
                             self.cfg["gif_preset"], self.output_for)
            dlg.setWindowIcon(self.windowIcon())
            if dlg.exec() != QDialog.Accepted:
                self.recorder.discard()
                self._end_recording()
                self.status("Kayıt silindi.")
                return
            start, end = dlg.range()
            if start > 0.05 or end < duration - 0.05:
                cut = (start, end)
            fmt, preset = dlg.fmt(), dlg.preset()
            if fmt != self.recorder.fmt:      # onizlemede baska bicim secildi
                self.recorder.fmt = fmt
                self.recorder.out_path = self.out_path("Kayit", fmt)
            if fmt == "gif" and preset != self.cfg["gif_preset"]:
                self.cfg["gif_preset"] = preset     # sonraki kayitlar icin hatirla
                save_config(self.cfg)
                self.cb_preset.setCurrentIndex(self.cb_preset.findData(preset))
        r = self.recorder
        r.out_fps, r.max_width, r.quality = self.output_for(r.fmt, self.cfg["gif_preset"])
        self.tray.setToolTip(APP_NAME + " — dosya oluşturuluyor…")
        self.status("Dosya oluşturuluyor, biraz sürebilir…")
        self.show_result("Kayıt işleniyor…", image=self._record_thumb(),
                         detail="%s dosyası oluşturuluyor" % self.recorder.fmt.upper(),
                         busy=True)
        self.recorder.finish(*cut)

    def output_for(self, fmt, preset):
        """Dosyaya yazilacak (kare/sn, genislik siniri, kalite). GIF'te hazir boyut
        uygulanir; MP4 ve WEBP kayit hiziyla ve ayarlardaki cozunurlukle yazilir."""
        if fmt == "gif":
            width, fps, quality = gif_settings(self.cfg, preset)
            return min(fps, self.recorder.fps), width, quality
        return self.recorder.fps, int(self.cfg["gif_size"]), int(self.cfg["gif_quality"])

    def _on_progress(self, stage, percent):
        text = "%s… %%%d" % (stage, percent)
        self.lb_status.setText(text)
        if self.result_card is not None:
            self.result_card.set_detail(text)

    def _record_thumb(self):
        """Kaydin ilk karesinden kucuk onizleme."""
        if not self.recorder or not self.recorder.thumbs:
            return None
        _, data, w, h = self.recorder.thumbs[0]
        return QImage(data, w, h, w * 4, QImage.Format_RGB32).copy()

    def _end_recording(self):
        self._close_rec_frame()
        self.recorder = None
        self.pending = False
        self._set_recording_ui(False)
        self.tray.setToolTip(APP_NAME)

    def _on_record_done(self, path):
        target, real = self.recorder.fps, self.recorder.real_fps
        compressed = self.recorder.compressed
        thumb, seconds = self._record_thumb(), self.recorder.duration
        self._end_recording()
        self.last_file = path
        size = size_text(os.path.getsize(path))
        self.status("Kayıt hazır (%s%s): %s"
                    % (size, ", akıllı sıkıştırma" if compressed else "", path))
        self.show_result("Kayıt hazır", path, thumb,
                         "%s · %s · %s" % (os.path.basename(path), fmt_time(seconds), size))
        if real and real < target * 0.9:
            self.status(self.lb_status.text() +
                        "\nBilgisayar bu alanı saniyede yaklaşık %d kare yakalayabildi "
                        "(hedef %d). Daha küçük alan daha akıcı olur."
                        % (round(real), target))

    def _on_record_failed(self, err):
        self.close_result()
        self._end_recording()
        self._restore()
        self.notify("Kayıt başarısız: " + err, warning=True)

    # ---- pencere
    def show_window(self):
        self.showNormal()
        self.raise_()
        self.activateWindow()

    def closeEvent(self, e):
        if self.really_quit or not self.tray.isVisible():
            e.accept()
            return
        e.ignore()
        self.hide()
        self.tray.showMessage(APP_NAME, "Arka planda çalışıyor. Çıkmak için tepsi "
                              "simgesine sağ tıkla → Çıkış.",
                              QSystemTrayIcon.Information, 3000)

    def quit_app(self):
        self.really_quit = True
        if self.recorder is not None:
            self.recorder.stop()
            self.recorder.discard()
        self._unregister_hotkeys()
        self.tray.hide()
        QApplication.instance().quit()


def instance_name():
    user = os.environ.get("USERNAME") or os.environ.get("USER") or "kullanici"
    return APP_ID + "-" + "".join(ch for ch in user if ch.isalnum())[:40]


def main():
    if IS_WIN:
        # Gorev cubugunda Python'in degil programin kendi simgesi ve adi gorunsun
        try:
            import ctypes
            ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("FMU.Kare")
        except Exception:   # noqa: eski Windows surumleri
            pass
    app = QApplication(sys.argv)
    app.setWindowIcon(make_icon())      # butun pencere ve iletisim kutulari icin
    app.setApplicationName(APP_ID)
    app.setApplicationDisplayName(APP_NAME)
    app.setQuitOnLastWindowClosed(False)
    # Tek kopya: ikinci kez acilirsa calisan kopyanin penceresini gosterir
    probe = QLocalSocket()
    probe.connectToServer(instance_name())
    if probe.waitForConnected(300):
        probe.write(b"show")
        probe.waitForBytesWritten(300)
        return 0
    QLocalServer.removeServer(instance_name())
    server = QLocalServer()
    server.listen(instance_name())

    app.setStyle("Fusion")
    try:  # arayuz acik renkli tasarlandi; sistem koyu temadaysa da okunur kalsin
        app.styleHints().setColorScheme(Qt.ColorScheme.Light)
    except AttributeError:
        pass
    app.setStyleSheet(STYLE)
    first_run = not (os.path.exists(config_path()) or os.path.exists(old_config_path()))
    migrate_autostart()
    win = MainWindow()

    def another_started():   # gelen veri okunmaz; baglanti yalnizca bir isarettir
        conn = server.nextPendingConnection()
        if conn is not None:
            conn.close()
        win.show_window()
    server.newConnection.connect(another_started)

    hidden = ("--tray" in sys.argv or win.cfg["start_hidden"]) and not first_run
    if hidden:
        key = win.cfg["hotkeys"].get("1")
        win.tray.showMessage(APP_NAME, "Arka planda hazır. Alan seçmek için %s"
                             "tepsi simgesine tıkla."
                             % (hotkey_label(key) + " tuşuna bas ya da " if key else ""),
                             QSystemTrayIcon.Information, 3000)
    elif win.cfg["splash"]:
        splash = Splash()
        splash.done.connect(win.show_window)
        splash.start()
    else:
        win.show()
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())

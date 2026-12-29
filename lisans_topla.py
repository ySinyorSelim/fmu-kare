# -*- coding: utf-8 -*-
"""Kurulum paketine girecek ucuncu taraf lisans metinlerini toplar.
Kullanim: python lisans_topla.py <hedef_klasor>"""
import shutil
import subprocess
import sys
from importlib import metadata
from pathlib import Path

PACKAGES = ["PySide6-Essentials", "shiboken6", "mss", "numpy",
            "imageio-ffmpeg", "pyinstaller"]
MARKERS = ("licen", "copying", "notice", "authors")


def collect(target):
    target.mkdir(parents=True, exist_ok=True)
    for name in PACKAGES:
        try:
            dist = metadata.distribution(name)
        except metadata.PackageNotFoundError:
            print("atlandi (kurulu degil):", name)
            continue
        count = 0
        for f in dist.files or []:
            if any(m in f.name.lower() for m in MARKERS):
                src = Path(dist.locate_file(f))
                if src.is_file():
                    out = target / name
                    out.mkdir(exist_ok=True)
                    shutil.copy2(src, out / "__".join(f.parts[-2:]))
                    count += 1
        print("%-20s %d dosya" % (name, count))
    # Python yorumlayicisinin lisansi
    for cand in (Path(sys.base_prefix) / "LICENSE.txt", Path(sys.base_prefix) / "LICENSE"):
        if cand.is_file():
            shutil.copy2(cand, target / "Python-LICENSE.txt")
            break
    # ffmpeg ikilisinin kendi lisans ve derleme bilgisi
    try:
        import imageio_ffmpeg
        exe = imageio_ffmpeg.get_ffmpeg_exe()
        text = ""
        for flag in ("-L", "-version"):
            res = subprocess.run([exe, "-hide_banner", flag], capture_output=True)
            text += res.stdout.decode("utf-8", "ignore") + "\n"
        (target / "ffmpeg-lisans-ve-surum.txt").write_text(text, encoding="utf-8")
    except Exception as e:  # noqa
        print("ffmpeg bilgisi alinamadi:", e)


def notice_page(target):
    """Kurulum sihirbazinda gosterilen sayfa: LICENSE + ucuncu taraf listesi."""
    here = Path(__file__).resolve().parent
    parts = [(here / n).read_text(encoding="utf-8")
             for n in ("LICENSE", "UCUNCU-TARAF-LISANSLARI.txt")]
    (target / "LISANS-VE-BILDIRIMLER.txt").write_text(
        "\n\n".join(parts), encoding="utf-8-sig")
    # Tam metinleri elle eklenen lisanslar (GPL/LGPL) varsa kopyala
    extra = here / "lisans_metinleri"
    if extra.is_dir():
        for f in extra.iterdir():
            if f.is_file() and f.name != "OKU.txt":
                shutil.copy2(f, target / f.name)
    missing = [n for n in ("GPL-3.0.txt", "LGPL-3.0.txt") if not (target / n).is_file()]
    if missing:
        print("UYARI: lisans_metinleri klasorunde eksik:", ", ".join(missing))


if __name__ == "__main__":
    out = Path(sys.argv[1] if len(sys.argv) > 1 else "dist/lisanslar")
    collect(out)
    notice_page(out)

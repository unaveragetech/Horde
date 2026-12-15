"""Package the desktop engine, cards, decks and Python app for the Android build.

Run after `mvn package` in bridge/.  Everything it writes is git-ignored.
"""
import os
import re
import shutil
import struct
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
APP = ROOT / "android" / "app"
BRIDGE = ROOT / "bridge"
SIZES = {3: 4, 4: 4, 5: 8, 6: 8, 7: 2, 8: 2, 9: 4, 10: 4, 11: 4, 12: 4, 15: 3, 16: 2, 17: 4, 18: 4, 19: 2, 20: 2}

# Rewrites of the constant pool of XMage classes, for what Android lacks or reads differently.
REWRITES = [
    (rb"^\{|}\{|}$", rb"^\{|\}\{|\}$"),                 # Android's regex wants a literal } escaped
    (b"jdbc:h2:file:./db/", b"jdbc:h2:file:~/db/"),     # an app cannot change its working folder
    (b"java/awt/Color", b"horde/awt/Color"),             # no java.awt on Android
    (b"java/awt/geom/Rectangle2D", b"horde/awt/geom/Rectangle2D"),
]
REPLACED = ("mage/util/JarVersion",)                     # re-implemented in app/src/main/java


def patch_class(data: bytes, hits: dict) -> bytes:
    count = struct.unpack_from(">H", data, 8)[0]
    out, p, i = bytearray(data[:10]), 10, 1
    while i < count:
        tag = data[p]
        if tag == 1:
            length = struct.unpack_from(">H", data, p + 1)[0]
            s = data[p + 3:p + 3 + length]
            for old, new in REWRITES:
                if old in s:
                    s = s.replace(old, new)
                    hits[old] = hits.get(old, 0) + 1
            out += bytes([1]) + struct.pack(">H", len(s)) + s
            p += 3 + length
        else:
            out += data[p:p + 1 + SIZES[tag]]
            p += 1 + SIZES[tag]
            if tag in (5, 6):
                i += 1
        i += 1
    return bytes(out) + data[p:]


def jars():
    libs = APP / "libs"
    shutil.rmtree(libs, ignore_errors=True)
    libs.mkdir(parents=True)
    pom = re.search(r"<artifactId>horde-xmage-bridge</artifactId>\s*<version>([^<]+)</version>", (BRIDGE / "pom.xml").read_text())
    own = BRIDGE / "target" / f"horde-xmage-bridge-{pom.group(1)}.jar"
    hits: dict = {}
    for jar in [own, *sorted((BRIDGE / "target" / "lib").glob("*.jar"))]:
        with zipfile.ZipFile(jar) as src, zipfile.ZipFile(libs / jar.name, "w", zipfile.ZIP_DEFLATED) as dst:
            for name in src.namelist():
                if name.endswith("/") or (name.endswith(".class") and name.split("$")[0].removesuffix(".class") in REPLACED):
                    continue
                if name.endswith("module-info.class") or name.startswith("META-INF/versions/"):
                    continue
                data = src.read(name)
                if name.endswith(".class") and jar.name.startswith("mage"):
                    data = patch_class(data, hits)
                dst.writestr(name, data)
    missing = [old for old, _ in REWRITES if old not in hits]
    if missing:
        sys.exit(f"patch target not found in the XMage jars: {missing}")


def assets():
    web = APP / "src" / "main" / "assets" / "web"     # the loading screen shows before the server is up
    shutil.rmtree(web, ignore_errors=True)
    web.mkdir(parents=True)
    for name in ("splash.html", "boot.js", "update.js", "apkship_update.js"):
        shutil.copy2(ROOT / "mtgengine" / "web" / name, web / name)
    out = APP / "src" / "main" / "assets" / "bridge"
    shutil.rmtree(out, ignore_errors=True)
    (out / "decks").mkdir(parents=True)
    (out / "db").mkdir()
    for f in (BRIDGE / "decks").iterdir():
        if not f.name.startswith(("my_", "zz")):       # your own decks stay on your computer
            shutil.copy(f, out / "decks" / f.name)
    # (locked while a desktop game is running: close it, or point HORDE_CARD_DB at a copy)
    shutil.copy(os.environ.get("HORDE_CARD_DB") or BRIDGE / "run" / "db" / "cards.h2.mv.db", out / "db" / "cards.h2.mv.db")
    with zipfile.ZipFile(next((BRIDGE / "target" / "lib").glob("mage-sets*.jar"))) as z:
        names = {n.split("/")[-1][:-6].lower() for n in z.namelist() if n.startswith("mage/cards/") and n.endswith(".class") and "$" not in n}
    (out / "playable.txt").write_text("\n".join(sorted(names)), encoding="utf-8")


def python():
    out = APP / "src" / "main" / "python" / "mtgengine"
    shutil.rmtree(out, ignore_errors=True)
    shutil.copytree(ROOT / "mtgengine", out,
                    ignore=shutil.ignore_patterns("__pycache__", "imgcache", "refdecks", "tools", "*.pyc"))
    for need in ("data/oracle.db", "web/index.html", "xmweb.py"):
        if not (out / need).exists():
            sys.exit(f"missing {need} - build the data first: python -m mtgengine.scryfall")


if __name__ == "__main__":
    jars()
    assets()
    python()
    print("Android inputs prepared.")

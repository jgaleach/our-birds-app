#!/usr/bin/env python3
"""Our Birds: a private home app for the bird mic, the e-ink frame and the
drawings. Runs on the mic Pi as the station user. Home network only."""
import base64
import hashlib
import hmac
import http.client
import io
import ipaddress
import json
import math
import os
import re
import secrets
import shutil
import socket
import sqlite3
import subprocess
import sys
import threading
import time
from datetime import date, datetime, timedelta
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, unquote, urlsplit

import numpy as np

import drawing

HERE = Path(__file__).resolve().parent
STATIC = HERE / "static"
DATA = Path(os.environ.get("BIRDAPP_DATA", HERE / "data"))
CFG = json.loads((DATA / "config.json").read_text())
REPO = Path(CFG["repo"])
ART = REPO / "avian/assets/illustrations"
SCRIPTS = REPO / "avian/scripts"
FRONT = REPO / "avian/frontend"
CONF = Path(CFG.get("birdnet_conf", "/etc/birdnet/birdnet.conf"))
CARD = CFG.get("card", "Device")
ROOT_HELPER = CFG.get("root_helper", ["sudo", "-n", "/usr/local/sbin/birdapp-root"])
COOKIE = "ourbirds"
YEAR = 365 * 86400
MAX_PHOTO = 25 * 1024 * 1024
SLUG = re.compile(r"[a-z0-9]+(?:-[a-z0-9]+)*")
ART_LOCK = threading.Lock()
PENDING, PENDING_LOCK = {}, threading.Lock()
for d in ("originals", "drawings"):
    (DATA / d).mkdir(parents=True, exist_ok=True)


class Oops(Exception):
    def __init__(self, msg, code=400):
        super().__init__(msg)
        self.code = code


def save_json(path, obj, mode=0o600):
    tmp = path.with_name(f".{path.name}.{secrets.token_hex(4)}")
    with open(os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL, mode), "w") as f:
        json.dump(obj, f, indent=1)
        f.flush()
        os.fsync(f.fileno())
    os.replace(tmp, path)


def load_json(path, default):
    try:
        return json.loads(path.read_text())
    except FileNotFoundError:
        return default


def run(cmd, timeout=60, **kw):
    try:
        return subprocess.run(cmd, capture_output=True, text=True, timeout=timeout, stdin=subprocess.DEVNULL, **kw)
    except subprocess.TimeoutExpired:
        raise Oops("That took too long. Please try again.", 504)
    except FileNotFoundError:
        raise Oops(f"{cmd[0]} isn't installed on the mic Pi.", 500)


def root(*args):
    p = run([*ROOT_HELPER, *args], 90)
    if p.returncode:
        raise Oops("The mic Pi refused that change: " + (p.stderr.strip()[-200:] or "unknown reason"), 500)


# ---- signing in ----------------------------------------------------------

AUTH = DATA / "auth.json"
AUTH_LOCK = threading.Lock()
FAILS = {}


def hash_password(pw, salt=None):
    salt = salt or secrets.token_bytes(16)
    return salt.hex(), hashlib.scrypt(pw.encode(), salt=salt, n=2 ** 14, r=8, p=1).hex()


def set_password(pw):
    salt, h = hash_password(pw)
    save_json(AUTH, {"salt": salt, "hash": h, "sessions": {}})


def token_id(tok):
    return hashlib.sha256(tok.encode()).hexdigest()


def login(ip, pw):
    now = time.time()
    recent = [t for t in FAILS.get(ip, []) if now - t < 300]
    if len(recent) >= 8:
        raise Oops("Too many tries. Please wait five minutes.", 429)
    with AUTH_LOCK:
        a = load_json(AUTH, None)
        if not a:
            raise Oops("No password has been set. Run the installer again.", 500)
        if not hmac.compare_digest(hash_password(pw, bytes.fromhex(a["salt"]))[1], a["hash"]):
            FAILS[ip] = recent + [now]
            raise Oops("That password isn't right.", 401)
        FAILS.pop(ip, None)
        tok = secrets.token_urlsafe(32)
        a["sessions"] = {k: v for k, v in a["sessions"].items() if v > now}
        a["sessions"][token_id(tok)] = int(now + YEAR)
        save_json(AUTH, a)
    return tok


def signed_in(tok):
    if not tok:
        return False
    a = load_json(AUTH, {"sessions": {}})
    return a["sessions"].get(token_id(tok), 0) > time.time()


def sign_out(tok, everyone=False):
    with AUTH_LOCK:
        a = load_json(AUTH, None)
        if a:
            if everyone:
                a["sessions"] = {}
            else:
                a["sessions"].pop(token_id(tok or ""), None)
            save_json(AUTH, a)


# ---- station -------------------------------------------------------------

def read_conf():
    out = {}
    for line in CONF.read_text(errors="replace").splitlines():
        m = re.match(r"\s*([A-Z_][A-Z0-9_]*)\s*=\s*(.*)$", line)
        if m:
            out[m[1]] = m[2].strip().strip('"')
    return out


def station_dir(key, default):
    v = read_conf().get(key, "")
    return Path(os.path.expandvars(v)) if v else default


def recs_dir():
    return station_dir("RECS_DIR", Path.home() / "BirdSongs")


def extracted_dir():
    return station_dir("EXTRACTED", recs_dir() / "Extracted")


def query(sql, args=()):
    path = Path(CFG.get("db", REPO / "scripts/birds.db"))
    con = sqlite3.connect(f"file:{path}?mode=ro", uri=True, timeout=10)
    try:
        return con.execute(sql, args).fetchall()
    finally:
        con.close()


def amixer(*args):
    p = run(["amixer", "-c", CARD, *args], 10)
    if p.returncode:
        raise Oops("The microphone's sound adapter isn't answering. Check that it's plugged in.", 503)
    return p.stdout


def get_gain():
    vol = amixer("cget", "name=Mic Capture Volume")
    agc = amixer("cget", "name=Auto Gain Control")
    v = re.search(r": values=(\d+)", vol)
    mx = re.search(r"max=(\d+)", vol)
    return {"gain": int(v[1]) if v else None, "gain_max": int(mx[1]) if mx else 35,
            "auto_gain": ": values=on" in agc}


def set_gain(gain=None, auto=None):
    if auto is not None:
        amixer("cset", "name=Auto Gain Control", "on" if auto else "off")
    if gain is not None:
        amixer("cset", "name=Mic Capture Volume", str(int(gain)))


def mic_settings():
    c = read_conf()

    def num(k):
        try:
            return float(c[k])
        except (KeyError, ValueError):
            return None
    out = {"confidence": num("CONFIDENCE"), "overlap": num("OVERLAP"),
           "sensitivity": num("SENSITIVITY"), "range": num("SF_THRESH"),
           "gain": None, "gain_max": 35, "auto_gain": None}
    try:
        out.update(get_gain())
    except Oops as e:
        out["gain_error"] = str(e)
    return out


MIC_KEYS = {"confidence": ("CONFIDENCE", 0.05, 0.99), "overlap": ("OVERLAP", 0, 2.5),
            "sensitivity": ("SENSITIVITY", 0.5, 1.5), "range": ("SF_THRESH", 0.0005, 0.5)}


def number(v, lo, hi, what):
    if isinstance(v, bool) or not isinstance(v, (int, float)) or not lo <= v <= hi:
        raise Oops(f"{what} must be between {lo} and {hi}.")
    return v


def change_mic(b):
    pairs = []
    for k, (key, lo, hi) in MIC_KEYS.items():
        if k in b:
            pairs.append(f"{key}={number(b[k], lo, hi, k.capitalize()):.4f}".rstrip("0").rstrip("."))
    gain, auto = b.get("gain"), b.get("auto_gain")
    if gain is not None:
        number(gain, 0, 35, "Gain")
    if auto is not None and not isinstance(auto, bool):
        raise Oops("Automatic gain must be on or off.")
    if gain is not None or auto is not None:
        set_gain(gain, auto)
        save_json(DATA / "mic.json", {k: v for k, v in get_gain().items() if k != "gain_max"})
        try:
            root("alsa-store")
        except Oops:
            pass        # the app re-applies its own saved copy after a restart
    if pairs:
        root("conf", *pairs)
    return mic_settings()


def keep_gain_after_boot():
    """USB sound cards can appear late and come back with their own defaults."""
    want = load_json(DATA / "mic.json", None)
    if not want:
        return
    for wait in (20, 40, 60, 120):
        time.sleep(wait)
        try:
            set_gain(load_json(DATA / "mic.json", want)["gain"], load_json(DATA / "mic.json", want)["auto_gain"])
        except Exception:
            pass


def mic_level():
    """Loudness of the last few seconds, from the file being recorded now."""
    files = sorted((recs_dir() / "StreamData").glob("*.wav"), key=lambda p: p.stat().st_mtime, reverse=True)
    if not files:
        return None
    f = files[0]
    age = time.time() - f.stat().st_mtime
    with open(f, "rb") as h:
        head = h.read(200)
        i = head.find(b"fmt ")
        j = head.find(b"data")
        if head[:4] != b"RIFF" or i < 0 or j < 0:
            return None
        ch = int.from_bytes(head[i + 10:i + 12], "little") or 1
        rate = int.from_bytes(head[i + 12:i + 16], "little") or 48000
        bits = int.from_bytes(head[i + 22:i + 24], "little")
        if bits != 16:
            return None
        start, size = j + 8, os.fstat(h.fileno()).st_size
        step = 2 * ch
        n = min((size - start) // step, rate * 3)
        if n < rate // 4:
            return None
        h.seek(start + ((size - start) // step - n) * step)
        x = np.frombuffer(h.read(n * step), "<i2").reshape(-1, ch)[:, 0].astype(np.float32) / 32768
    x = x - x.mean()
    db = lambda v: round(20 * math.log10(max(float(v), 1e-5)), 1)
    return {"peak": db(np.abs(x).max()), "rms": db(np.sqrt((x ** 2).mean())), "age": round(age, 1)}


def service_on(name):
    return run(["systemctl", "is-active", name], 10).stdout.strip() == "active"


def health():
    out = {"now": int(time.time())}
    try:
        out["temp"] = round(int(Path("/sys/class/thermal/thermal_zone0/temp").read_text()) / 1000, 1)
    except Exception:
        out["temp"] = None
    out["uptime"] = int(float(Path("/proc/uptime").read_text().split()[0]))
    du = shutil.disk_usage(recs_dir() if recs_dir().exists() else "/")
    out["disk_free_pct"] = round(du.free / du.total * 100)
    try:
        t = run(["vcgencmd", "get_throttled"], 5).stdout
        bits = int(re.search(r"0x([0-9a-f]+)", t)[1], 16)
        out["power_low"], out["too_hot"] = bool(bits & 0x1), bool(bits & 0xC)
        out["power_low_before"] = bool(bits & 0x10000)
    except Exception:
        pass
    out["recording"] = service_on("birdnet_recording")
    out["analysing"] = service_on("birdnet_analysis")
    try:
        out["level"] = mic_level()
    except Exception:
        out["level"] = None
    try:
        r = query("SELECT Date, Time, Com_Name FROM detections ORDER BY Date DESC, Time DESC LIMIT 1")
        out["last_bird"] = {"date": r[0][0], "time": r[0][1], "name": r[0][2]} if r else None
    except sqlite3.Error:
        out["last_bird"] = None
    return out


# ---- birds heard ---------------------------------------------------------

def slugify(sci):
    return re.sub(r"[^a-z0-9]+", "-", sci.lower()).strip("-")


def good_date(s):
    try:
        return date.fromisoformat(s).isoformat()
    except (TypeError, ValueError):
        raise Oops("That date isn't valid.")


def clip_path(day, com, name):
    if "/" in name or name.startswith("."):
        return None
    safe = com.replace("'", "").replace(" ", "_")
    p = extracted_dir() / "By_Date" / day / safe / name
    return p if p.is_file() else None


def birds_on(day):
    rows = query("SELECT rowid, Time, Sci_Name, Com_Name, Confidence, File_Name FROM detections "
                 "WHERE Date = ? ORDER BY Time DESC", (day,))
    birds = {}
    for rid, t, sci, com, conf, name in rows:
        b = birds.setdefault(sci, {"sci": sci, "name": com, "slug": slugify(sci), "count": 0, "last": t, "clips": []})
        b["count"] += 1
        if len(b["clips"]) < 6 and clip_path(day, com, name):
            b["clips"].append({"id": rid, "time": t[:5], "confidence": round(float(conf or 0) * 100)})
    out = list(birds.values())
    ver = art_versions()
    for b in out:
        b["art"] = ver.get(b["slug"])
    return {"date": day, "birds": out, "total": len(rows)}


# ---- the bird library ----------------------------------------------------

def names():
    if not hasattr(names, "cache"):
        got = {}
        for rel in ("model/labels.txt", "model/l18n/labels_en.json"):
            p = REPO / rel
            if not p.exists():
                continue
            if rel.endswith(".json"):
                pairs = json.loads(p.read_text()).items()
            else:
                pairs = (l.split("_", 1) for l in p.read_text(errors="replace").splitlines() if "_" in l)
            for sci, com in pairs:
                got.setdefault(slugify(sci), (sci, com))
        names.cache = got
    return names.cache


def art_versions():
    return {p.stem: int(p.stat().st_mtime) for p in ART.glob("*.png")}


def drawings_index():
    return load_json(DATA / "drawings.json", {})


def library():
    ver, idx, lab = art_versions(), drawings_index(), names()
    heard = {}
    try:
        for sci, com, n, last in query("SELECT Sci_Name, Com_Name, COUNT(*), MAX(Date) FROM detections GROUP BY Sci_Name"):
            heard[slugify(sci)] = (com, n, last)
    except sqlite3.Error:
        pass
    out = []
    for slug, v in ver.items():
        if slug.endswith("-2"):
            continue
        sci, com = lab.get(slug, (slug.replace("-", " ").capitalize(), None))
        h = heard.get(slug)
        d = idx.get(slug, {})
        out.append({"slug": slug, "sci": sci, "name": (h and h[0]) or com or sci, "art": v,
                    "heard": h[1] if h else 0, "last": h[2] if h else None,
                    "current": d.get("current"), "drawings": len(d.get("items", [])),
                    "original": (DATA / "originals" / f"{slug}.png").exists() or not d.get("items")})
    out.sort(key=lambda b: (-b["heard"], b["name"]))
    return out


def bird_detail(slug):
    d = drawings_index().get(slug, {"items": [], "current": None})
    return {"slug": slug, "current": d.get("current"), "items": list(reversed(d["items"])),
            "original": (DATA / "originals" / f"{slug}.png").exists()}


def need_bird(slug):
    if not isinstance(slug, str) or not SLUG.fullmatch(slug) or slug.endswith("-2") or not (ART / f"{slug}.png").is_file():
        raise Oops("That bird isn't in the library.", 404)
    return slug


def poses(slug):
    return [s for s in (slug, slug + "-2") if (ART / f"{s}.png").is_file()]


def bump_page_versions(slug, rev):
    """Tell browsers and the frame that this bird's picture has changed."""
    path = FRONT / "apt.js"
    s = path.read_text(encoding="utf-8")
    m = re.search(r"var TABLE_VERSION = '([a-z]*)(\d+)([^']*)';", s)
    if not m:
        raise RuntimeError("TABLE_VERSION not found in apt.js")
    new = s[:m.start()] + f"var TABLE_VERSION = '{m[1]}{int(m[2]) + 1}{m[3]}';" + s[m.end():]
    m = re.search(r"var ART_REVISIONS = \{(.*?)\n?\s*\};", new, re.S)
    if not m:
        raise RuntimeError("ART_REVISIONS not found in apt.js")
    entries = dict(re.findall(r"'([a-z0-9-]+)'\s*:\s*'([^']*)'", m[1]))
    entries[slug] = rev
    body = ",\n".join(f"    '{k}': '{v}'" for k, v in entries.items())
    new = new[:m.start()] + "var ART_REVISIONS = {\n" + body + "\n  };" + new[m.end():]
    with open(path, "r+", encoding="utf-8") as f:      # keep the file's owner and permissions
        f.write(new)
        f.truncate()
        f.flush()
        os.fsync(f.fileno())


def write_art(files):
    """Install PNGs with the station's own safe-write code, then rebuild shapes."""
    code = """
import sys, io
from pathlib import Path
sys.path.insert(0, sys.argv[1])
import build_masks
from PIL import Image
from image_files import save_png_atomic
for pair in sys.argv[2:]:
    slug, src = pair.split('=', 1)
    dst = build_masks.INCLUDED_ILLUSTRATIONS / (slug + '.png')
    guard = getattr(build_masks, 'included_art_write_transaction', None)
    im = Image.open(src).convert('RGBA')
    if guard:
        with guard(dst.parent, {dst: build_masks.regular_file_identity(dst)}):
            save_png_atomic(im, dst)
    else:
        save_png_atomic(im, dst)
"""
    p = run([sys.executable, "-c", code, str(SCRIPTS), *[f"{k}={v}" for k, v in files.items()]], 120)
    q = run([sys.executable, str(SCRIPTS / "build_masks.py"), "--add", *files], 180)
    for r in (p, q):
        if r.returncode:
            raise RuntimeError((r.stderr or r.stdout).strip()[-400:])


JOURNAL = DATA / "installing.json"
UNDO = DATA / "undo"


def copy_safely(src, dst):
    """Copy, and don't return until it's really on the card."""
    tmp = dst.with_name("." + dst.name)
    shutil.copy2(src, tmp)
    with open(tmp, "rb") as f:
        os.fsync(f.fileno())
    os.replace(tmp, dst)


PAGE_FILES = ("dims.json", "masks.json", "apt.js")


def put_back(slugs):
    # The shape tables first: a power cut can leave one half written, and the
    # station's own tools can't then read it to repair it.
    for name in PAGE_FILES:
        old = (UNDO / name).read_bytes()
        if (FRONT / name).read_bytes() != old:
            with open(FRONT / name, "r+b") as f:       # keep the file's owner and permissions
                f.write(old)
                f.truncate()
                f.flush()
                os.fsync(f.fileno())
    write_art({s: UNDO / f"{s}.png" for s in slugs})


def finish_install():
    JOURNAL.unlink(missing_ok=True)
    shutil.rmtree(UNDO, ignore_errors=True)


def install_art(slug, png_for, rev, record):
    """png_for maps each pose to a PNG file. If anything fails, or the power goes
    before `record` has saved the gallery, the old pictures are put back."""
    shutil.rmtree(UNDO, ignore_errors=True)
    UNDO.mkdir()
    for s in png_for:
        copy_safely(ART / f"{s}.png", UNDO / f"{s}.png")
    for name in PAGE_FILES:
        copy_safely(FRONT / name, UNDO / name)
    save_json(JOURNAL, list(png_for))
    try:
        write_art(png_for)
        bump_page_versions(slug, rev)
        record()
    except Exception as e:
        print("art install failed:", e, file=sys.stderr, flush=True)
        try:
            put_back(png_for)
            finish_install()
        except Exception as e2:      # the journal stays, so the next start tries again
            print("could not undo yet:", e2, file=sys.stderr, flush=True)
        raise Oops("The picture couldn't be installed, so the old one was kept. Details are in the app's log.", 500)
    finish_install()


def recover_install():
    """Runs at start-up: undo a picture change that a power cut interrupted."""
    slugs = load_json(JOURNAL, None)
    if slugs:
        print("undoing an interrupted picture change:", slugs[0], file=sys.stderr, flush=True)
        try:
            put_back(slugs)
        except Exception as e:
            print("could not undo yet:", e, file=sys.stderr, flush=True)
            return
    finish_install()


def keep_original(slug):
    """First replacement only: save the library's own pictures for ever."""
    for s in poses(slug):
        dst = DATA / "originals" / f"{s}.png"
        if not dst.exists():
            copy_safely(ART / f"{s}.png", dst)


def use_drawing(slug, cut, photo=None, drawn=None):
    with ART_LOCK:
        idx = drawings_index()
        d = idx.setdefault(slug, {"items": [], "current": None})
        if not d["items"]:
            keep_original(slug)
        did = datetime.now().strftime("%Y%m%d-%H%M%S")
        folder = DATA / "drawings" / slug
        folder.mkdir(parents=True, exist_ok=True)
        f = folder / f"{did}.png"
        f.write_bytes(drawing.png_bytes(cut))
        if photo is not None:
            photo.save(folder / f"{did}.jpg", quality=90)
        d["items"].append({"id": did, "date": drawn or date.today().isoformat(), "photo": photo is not None})
        d["current"] = did
        install_art(slug, {s: f for s in poses(slug)}, f"drawing-{did}", lambda: save_json(DATA / "drawings.json", idx))


# Each drawing can carry a "look": how much to strengthen it for the e-ink frame.
# The kept drawing never changes; a stronger copy is made from it when needed.

def read_look(b):
    return {k: round(number(b.get(k), 0, 100, k.capitalize())) for k in drawing.LOOK}


def find_drawing(d, did):
    for i in (d or {}).get("items", []):
        if i["id"] == did:
            return i
    raise Oops("That drawing wasn't found.", 404)


def with_look(slug, did, look, small=False):
    with drawing.Image.open(DATA / "drawings" / slug / f"{did}.png") as im:
        cut = im.convert("RGBA")
    if small:
        cut.thumbnail((560, 560), drawing.Image.LANCZOS)
    return drawing.adjust(cut, **look)


def preview_look(slug, b):
    did, look = b.get("id"), read_look(b)
    find_drawing(drawings_index().get(slug), did)
    cut = with_look(slug, did, look, small=True)
    return {k: "data:image/png;base64," + base64.b64encode(drawing.png_bytes(im)).decode()
            for k, im in (("frame", drawing.on_frame(cut)), ("screen", cut))}


def install_drawing(slug, item, rev, record):
    """Put a kept drawing on the collage, strengthened if it has a look. Needs ART_LOCK."""
    f, made = DATA / "drawings" / slug / f"{item['id']}.png", DATA / "adjusted.png"
    try:
        if item.get("look"):
            made.write_bytes(drawing.png_bytes(with_look(slug, item["id"], item["look"])))
            f = made
        install_art(slug, {s: f for s in poses(slug)}, rev, record)
    finally:
        made.unlink(missing_ok=True)


def save_look(slug, b):
    look = read_look(b)
    with ART_LOCK:
        idx = drawings_index()
        d = idx.get(slug)
        item = find_drawing(d, b.get("id"))
        if d["current"] != item["id"]:
            raise Oops("The picture for this bird has changed. Close this and open the bird again.", 409)
        item.pop("look", None)
        if any(look.values()):
            item["look"] = look
        install_drawing(slug, item, f"drawing-{datetime.now():%Y%m%d-%H%M%S}", lambda: save_json(DATA / "drawings.json", idx))


def switch_art(slug, to):
    with ART_LOCK:
        idx = drawings_index()
        d = idx.get(slug)
        if not d:
            raise Oops("That bird already uses its library picture.")
        stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
        if to == "original":
            files = {s: DATA / "originals" / f"{s}.png" for s in poses(slug)}
            files = {s: f for s, f in files.items() if f.exists()}
            if slug not in files:
                raise Oops("The library picture for this bird wasn't found.", 404)
            d["current"] = None
            install_art(slug, files, f"library-{stamp}", lambda: save_json(DATA / "drawings.json", idx))
        else:
            item = find_drawing(d, to)
            d["current"] = to
            install_drawing(slug, item, f"drawing-{stamp}", lambda: save_json(DATA / "drawings.json", idx))


def adopt(seed_dir, search_home):
    """List drawings that were put on the station by hand before this app, and find the
    pictures they replaced. The tests use it. By hand: app.py adopt PHOTO_FOLDER HOME"""
    page = (FRONT / "apt.js").read_text(encoding="utf-8")
    slugs = [k for k, v in re.findall(r"'([a-z0-9-]+)'\s*:\s*'([^']*)'", page[page.index('ART_REVISIONS = {'):][:20000].split('};')[0])
             if v.startswith('crayon') or (Path(seed_dir) / f'{k}.jpg').exists()]
    idx, report = drawings_index(), []
    for slug in dict.fromkeys(slugs):
        if slug.endswith("-2") or slug in idx or not (ART / f"{slug}.png").is_file():
            continue
        live = (ART / f"{slug}.png").read_bytes()
        found = {}
        cands = []
        for base, dirs, files in os.walk(search_home):
            depth = len(Path(base).relative_to(search_home).parts)
            dirs[:] = [d for d in dirs if d not in ("node_modules", ".git", "BirdSongs", ".venv", "birdnet") and depth < 5
                       and Path(base, d).resolve() != HERE]
            if "backup" in base.lower() or "original" in base.lower():
                if f"{slug}.png" in files and Path(base) != ART:
                    cands.append(Path(base))
        cands.sort(key=lambda b: (b / f"{slug}.png").stat().st_mtime)
        for c in cands:
            if (c / f"{slug}.png").read_bytes() != live:
                found = {s: (c / f"{s}.png").read_bytes() for s in (slug, slug + "-2") if (c / f"{s}.png").is_file()}
                where = str(c)
                break
        if not found:
            for s in (slug, slug + "-2"):
                p = subprocess.run(["git", "-C", str(REPO), "show", f"HEAD:avian/assets/illustrations/{s}.png"], capture_output=True)
                if p.returncode == 0 and p.stdout[:4] == b"\x89PNG" and p.stdout != live:
                    found[s] = p.stdout
            where = "the station's own library history"
        if slug in found:
            for s, data in found.items():
                (DATA / "originals" / f"{s}.png").write_bytes(data)
        did = datetime.fromtimestamp((ART / f"{slug}.png").stat().st_mtime).strftime("%Y%m%d-%H%M%S")
        folder = DATA / "drawings" / slug
        folder.mkdir(parents=True, exist_ok=True)
        (folder / f"{did}.png").write_bytes(live)
        seed = Path(seed_dir) / f"{slug}.jpg"
        if seed.exists():
            shutil.copyfile(seed, folder / f"{did}.jpg")
        idx[slug] = {"items": [{"id": did, "date": did[:4] + "-" + did[4:6] + "-" + did[6:8], "photo": seed.exists()}], "current": did}
        nm = names().get(slug, (slug, slug))[1]
        report.append(f"{nm}: drawing added to the gallery; " +
                      (f"library picture found in {where}" if slug in found else "LIBRARY PICTURE NOT FOUND, so it can't be put back yet"))
    save_json(DATA / "drawings.json", idx)
    return report


# ---- the frame -----------------------------------------------------------

FRAME_LOCK = threading.Lock()
FRAME_CACHE = {"t": 0, "v": None}


def frame(request, fresh=True):
    if not fresh and time.time() - FRAME_CACHE["t"] < 8 and FRAME_CACHE["v"]:
        return FRAME_CACHE["v"]
    f = CFG["frame"]
    last = ""
    with FRAME_LOCK:
        for host in f["hosts"]:
            cmd = [*CFG.get("ssh", ["ssh"]), "-i", str(DATA / "frame_key"), "-o", "BatchMode=yes", "-o", "ConnectTimeout=6",
                   "-o", "IdentitiesOnly=yes", "-o", "HostKeyAlias=birdframe", "-o", "StrictHostKeyChecking=yes",
                   "-o", f"UserKnownHostsFile={DATA / 'known_hosts'}", f"{f['user']}@{host}", request]
            p = run(cmd, 75)
            if p.returncode != 255:
                break
            last = p.stderr.strip()
        else:
            print("frame unreachable:", last, file=sys.stderr, flush=True)
            raise Oops("The frame isn't answering. Check that it's plugged in and on the Wi-Fi.", 503)
    try:
        v = json.loads(p.stdout.strip().splitlines()[-1])
    except Exception:
        print("frame said:", p.stdout[-300:], p.stderr[-300:], file=sys.stderr, flush=True)
        raise Oops("The frame gave an answer the app didn't understand.", 502)
    if not v.get("ok"):
        raise Oops("The frame said: " + str(v.get("error", "no"))[:200], 502)
    if "hours" in v:
        FRAME_CACHE.update(t=time.time(), v=v)
    return v


SUBTITLES = {1: "Heard This Hour", 24: "Heard Today", 48: "Heard In 2 Days", 168: "Heard This Week"}


def change_frame(b):
    words = []
    for k in ("hours", "interval", "quiet_start", "quiet_end"):
        if k in b:
            if isinstance(b[k], bool) or not isinstance(b[k], int):
                raise Oops("That setting isn't valid.")
            words.append(f"{k}={b[k]}")
            if k == "hours":
                words.append("subtitle=" + SUBTITLES.get(b[k], f"Heard In {b[k]} Hours").replace(" ", "_"))
    if not words:
        raise Oops("Nothing to change.")
    return frame("set " + " ".join(words))


# ---- photos on their way in ---------------------------------------------

def add_photo(data):
    photo = drawing.open_photo(data)
    photo.thumbnail((2400, 2400))
    if min(photo.size) < 150:
        raise Oops("That photo is too small. Please use a bigger one.")
    tok = secrets.token_urlsafe(12)
    with PENDING_LOCK:
        for k in sorted(PENDING, key=lambda k: PENDING[k]["t"])[:-3]:
            del PENDING[k]
        PENDING[tok] = {"t": time.time(), "photo": photo, "cut": None, "crop": None}
    return {"photo": tok, "width": photo.width, "height": photo.height}


def pending(tok):
    with PENDING_LOCK:
        p = PENDING.get(tok)
        if not p:
            raise Oops("That photo has expired. Please add it again.", 410)
        p["t"] = time.time()
        return p


def preview(b):
    p = pending(b.get("photo"))
    crop = b.get("crop")
    if not (isinstance(crop, list) and len(crop) == 4 and all(isinstance(v, (int, float)) for v in crop)):
        raise Oops("Draw a box around the bird first.")
    rot = b.get("rotate", 0)
    if rot not in (0, 90, 180, 270):
        raise Oops("That rotation isn't valid.")
    cut = drawing.cut_out(p["photo"].copy(), crop, rot, number(b.get("strength", 50), 0, 100, "Faint crayon"))
    ph = p["photo"].rotate(-rot, expand=True) if rot else p["photo"].copy()
    l, t, r, bt = [min(max(v, 0), 1) for v in crop]
    p["cropped"] = ph.crop((int(l * ph.width), int(t * ph.height), int(r * ph.width), int(bt * ph.height)))
    p["cropped"].thumbnail((1400, 1400))
    p["cut"] = cut
    return {"image": "data:image/png;base64," + base64.b64encode(drawing.png_bytes(cut)).decode(), "size": cut.size}


# ---- web server ----------------------------------------------------------

TYPES = {".html": "text/html; charset=utf-8", ".js": "text/javascript; charset=utf-8", ".css": "text/css; charset=utf-8",
         ".png": "image/png", ".jpg": "image/jpeg", ".webmanifest": "application/manifest+json", ".mp3": "audio/mpeg",
         ".wav": "audio/wav", ".flac": "audio/flac", ".ogg": "audio/ogg", ".svg": "image/svg+xml"}
OPEN = {"/": "index.html", "/app.js": "app.js", "/app.css": "app.css", "/manifest.webmanifest": "manifest.webmanifest",
        "/icon-180.png": "icon-180.png", "/icon-192.png": "icon-192.png", "/icon-512.png": "icon-512.png",
        "/apple-touch-icon.png": "icon-180.png", "/favicon.ico": "icon-192.png"}


def home_address(ip):
    try:
        a = ipaddress.ip_address(ip)
    except ValueError:
        return False
    return a.is_private or a.is_loopback or a.is_link_local


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    server_version = "OurBirds"
    sys_version = ""
    timeout = 60

    def log_message(self, *a):
        pass

    def send(self, code, body=b"", ctype="application/json", extra=None):
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("X-Frame-Options", "DENY")
        if ctype.startswith("text/html"):
            self.send_header("Content-Security-Policy", "default-src 'self'; img-src 'self' data: blob:; media-src 'self'; "
                             "style-src 'self' 'unsafe-inline'; frame-ancestors 'none'")
        extra = {"Cache-Control": "no-store", **(extra or {})}
        for k, v in extra.items():
            self.send_header(k, v)
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(body)

    def json(self, obj, code=200, extra=None):
        self.send(code, json.dumps(obj).encode(), extra=extra)

    def file(self, path, cache="private, max-age=31536000, immutable"):
        """Send a file, with the byte ranges iPhones need to play sound."""
        try:
            f = open(path, "rb")
        except OSError:
            raise Oops("Not found.", 404)
        with f:
            size = os.fstat(f.fileno()).st_size
            start, end, code = 0, size - 1, 200
            m = re.fullmatch(r"bytes=(\d*)-(\d*)", self.headers.get("Range", ""))
            if m and (m[1] or m[2]):
                if m[1]:
                    start, end = int(m[1]), min(int(m[2]) if m[2] else end, end)
                else:
                    start = max(size - int(m[2]), 0)
                if start > end:
                    return self.send(416, extra={"Content-Range": f"bytes */{size}"})
                code = 206
            self.send_response(code)
            self.send_header("Content-Type", TYPES.get(Path(path).suffix.lower(), "application/octet-stream"))
            self.send_header("Content-Length", str(end - start + 1))
            self.send_header("Accept-Ranges", "bytes")
            self.send_header("Cache-Control", cache)
            self.send_header("X-Content-Type-Options", "nosniff")
            if code == 206:
                self.send_header("Content-Range", f"bytes {start}-{end}/{size}")
            self.end_headers()
            if self.command == "HEAD":
                return
            f.seek(start)
            left = end - start + 1
            while left > 0:
                chunk = f.read(min(65536, left))
                if not chunk:
                    break
                self.wfile.write(chunk)
                left -= len(chunk)

    def stream(self):
        """Pass the live microphone through, only while someone is listening."""
        con = http.client.HTTPConnection("127.0.0.1", CFG.get("stream_port", 8000), timeout=15)
        try:
            con.request("GET", "/stream")
            r = con.getresponse()
        except OSError:
            raise Oops("The live sound isn't running.", 503)
        if r.status != 200:
            con.close()
            raise Oops("The live sound isn't running.", 503)
        self.close_connection = True
        self.send_response(200)
        self.send_header("Content-Type", r.getheader("Content-Type", "audio/mpeg"))
        self.send_header("Cache-Control", "no-store")
        self.send_header("Connection", "close")
        self.end_headers()
        try:
            while self.command != "HEAD":
                chunk = r.read1(16384)
                if not chunk:
                    break
                self.wfile.write(chunk)
        finally:
            con.close()

    def token(self):
        for part in self.headers.get("Cookie", "").split(";"):
            k, _, v = part.strip().partition("=")
            if k == COOKIE:
                return v
        return None

    def guard(self):
        if not home_address(self.client_address[0]):
            raise Oops("This app only works on the home network.", 403)
        if any(self.headers.get(h) for h in ("Forwarded", "X-Forwarded-For", "X-Forwarded-Host")):
            raise Oops("This app only works on the home network.", 403)
        host = re.sub(r":\d+$", "", self.headers.get("Host", "")).lower()
        if not (host == "localhost" or host.endswith(".local") or host == socket.gethostname().lower() or home_address(host)):
            raise Oops("Unknown address.", 403)

    def handle_any(self, fn):
        try:
            self.guard()
            fn()
        except (Oops, drawing.DrawingError) as e:
            code = getattr(e, "code", 422)
            self.close_connection = True
            self.json({"error": str(e)}, code)
        except (BrokenPipeError, ConnectionResetError, TimeoutError):
            self.close_connection = True
        except Exception as e:
            import traceback
            traceback.print_exc()
            self.close_connection = True
            try:
                self.json({"error": "Something went wrong on the mic Pi. Details are in the app's log."}, 500)
            except OSError:
                pass

    def do_HEAD(self):
        self.handle_any(self.get)

    def do_GET(self):
        self.handle_any(self.get)

    def do_POST(self):
        self.handle_any(self.post)

    def get(self):
        u = urlsplit(self.path)
        path, q = unquote(u.path), {k: v[0] for k, v in parse_qs(u.query).items()}
        if path in OPEN:
            return self.file(STATIC / OPEN[path], "no-cache")
        ok = signed_in(self.token())
        if path == "/api/me":
            return self.json({"signed_in": ok})
        if not ok:
            raise Oops("Please sign in.", 401)
        if path == "/stream":
            return self.stream()
        if path == "/api/health":
            return self.json(health())
        if path == "/api/frame":
            return self.json(frame("status", fresh="fresh" in q))
        if path == "/api/mic":
            return self.json(mic_settings())
        if path == "/api/level":
            return self.json({"level": mic_level()})
        if path == "/api/birds":
            return self.json(birds_on(good_date(q.get("date") or date.today().isoformat())))
        if path == "/api/library":
            return self.json({"birds": library()})
        m = re.fullmatch(r"/api/library/([a-z0-9-]+)", path)
        if m:
            return self.json(bird_detail(need_bird(m[1])))
        m = re.fullmatch(r"/clip/(\d+)", path)
        if m:
            r = query("SELECT Date, Com_Name, File_Name FROM detections WHERE rowid = ?", (int(m[1]),))
            p = r and clip_path(*r[0])
            if not p:
                raise Oops("That recording has been cleared.", 404)
            return self.file(p, "private, max-age=3600")
        m = re.fullmatch(r"/art/([a-z0-9-]+)\.png", path)
        if m:
            return self.file(ART / f"{need_bird(m[1])}.png")
        m = re.fullmatch(r"/original/([a-z0-9-]+)\.png", path)
        if m:
            kept = DATA / "originals" / f"{m[1]}.png"
            return self.file(kept if kept.exists() else ART / f"{need_bird(m[1])}.png", "private, max-age=60")
        m = re.fullmatch(r"/drawing/([a-z0-9-]+)/(\d{8}-\d{6})\.(png|jpg)", path)
        if m:
            f = DATA / "drawings" / m[1] / f"{m[2]}.{m[3]}"
            look = re.fullmatch(r"(\d{1,3})-(\d{1,3})-(\d{1,3})", q.get("look", ""))
            if look and m[3] == "png" and f.is_file():
                look = read_look(dict(zip(drawing.LOOK, map(int, look.groups()))))
                return self.send(200, drawing.png_bytes(with_look(m[1], m[2], look, small=True)), "image/png",
                                 {"Cache-Control": "private, max-age=31536000, immutable"})
            return self.file(f)
        raise Oops("Not found.", 404)

    def body(self, limit):
        try:
            n = int(self.headers.get("Content-Length", ""))
        except ValueError:
            raise Oops("Bad request.")
        if n > limit:
            raise Oops("That file is too big.", 413)
        return self.rfile.read(n)

    def post(self):
        path = urlsplit(self.path).path
        # Other web pages can't add this header, so they can't press our buttons.
        if self.headers.get("X-Our-Birds") != "1":
            raise Oops("Bad request.", 403)
        if path == "/api/photo":
            if not signed_in(self.token()):
                raise Oops("Please sign in.", 401)
            return self.json(add_photo(self.body(MAX_PHOTO)))
        try:
            b = json.loads(self.body(20000) or b"{}")
            assert isinstance(b, dict)
        except (ValueError, AssertionError):
            raise Oops("Bad request.")
        if path == "/api/login":
            tok = login(self.client_address[0], str(b.get("password", ""))[:200])
            return self.json({"ok": True}, extra={"Set-Cookie": f"{COOKIE}={tok}; Path=/; Max-Age={YEAR}; HttpOnly; SameSite=Strict"})
        if not signed_in(self.token()):
            raise Oops("Please sign in.", 401)
        if path == "/api/logout":
            sign_out(self.token(), b.get("everyone") is True)
            return self.json({"ok": True}, extra={"Set-Cookie": f"{COOKIE}=; Path=/; Max-Age=0; HttpOnly; SameSite=Strict"})
        if path == "/api/frame":
            return self.json(change_frame(b))
        if path == "/api/frame/refresh":
            return self.json(frame("refresh"))
        if path == "/api/mic":
            return self.json(change_mic(b))
        if path == "/api/sound/restart":
            root("restart-stream")
            return self.json({"ok": True})
        if path == "/api/listening/restart":
            root("restart-listening")
            return self.json({"ok": True})
        if path == "/api/preview":
            return self.json(preview(b))
        if path == "/api/use":
            slug = need_bird(b.get("slug"))
            p = pending(b.get("photo"))
            if p["cut"] is None:
                raise Oops("Check the preview first.")
            when = good_date(b["date"]) if b.get("date") else None
            with PENDING_LOCK:              # a second tap finds nothing left to install
                if PENDING.pop(b.get("photo"), None) is None:
                    raise Oops("That drawing is already being put in place.", 409)
            try:
                use_drawing(slug, p["cut"], p["cropped"], when)
            except Exception:
                with PENDING_LOCK:
                    PENDING[b.get("photo")] = p
                raise
            return self.json(bird_detail(slug))
        if path == "/api/look/preview":
            return self.json(preview_look(need_bird(b.get("slug")), b))
        if path == "/api/look":
            slug = need_bird(b.get("slug"))
            save_look(slug, b)
            return self.json(bird_detail(slug))
        if path == "/api/switch":
            slug = need_bird(b.get("slug"))
            switch_art(slug, str(b.get("to")))
            return self.json(bird_detail(slug))
        if path == "/api/power":
            what, who = b.get("action"), b.get("pi")
            if what not in ("reboot", "poweroff") or who not in ("mic", "frame"):
                raise Oops("Bad request.")
            root(what) if who == "mic" else frame(what)
            return self.json({"ok": True})
        raise Oops("Not found.", 404)


class Server(ThreadingHTTPServer):
    daemon_threads = True
    request_queue_size = 32


def main():
    if len(sys.argv) > 1 and sys.argv[1] == "set-password":
        pw = sys.stdin.readline().rstrip("\n")
        if len(pw) < 6:
            raise SystemExit("The password needs at least 6 characters.")
        set_password(pw)
        return
    if len(sys.argv) > 1 and sys.argv[1] == "adopt":
        print("\n".join("    " + l for l in adopt(sys.argv[2], sys.argv[3])) or "    Nothing new to add.")
        return
    if len(sys.argv) > 1 and sys.argv[1] == "frame-status":
        try:
            v = frame("status")
            print(f"    Frame answered: shows the last {v['hours']} hour(s), checks every {v['interval']} minutes.")
        except Oops as e:
            raise SystemExit(f"    {e}")
        return
    recover_install()
    threading.Thread(target=keep_gain_after_boot, daemon=True).start()
    Server((CFG.get("bind", "0.0.0.0"), CFG.get("port", 8095)), Handler).serve_forever()


if __name__ == "__main__":
    main()

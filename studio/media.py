"""Free visuals. Order: Pexels video/photo (free key, optional) -> Pollinations AI image (no key)
-> generated title card (always works)."""
import os, time, urllib.parse, zlib, requests
from PIL import Image, ImageDraw, ImageFont, ImageFilter


def _get(url, path, **kw):
    r = requests.get(url, timeout=120, **kw)
    r.raise_for_status()
    open(path, "wb").write(r.content)
    return path


def pexels(m, path, W, H):
    key = os.getenv("PEXELS_API_KEY")
    if not key:
        return None
    h = {"Authorization": key}
    if m["kind"] == "video":
        d = requests.get("https://api.pexels.com/videos/search", headers=h, timeout=30,
                         params={"query": m["query"], "orientation": "portrait", "per_page": 5}).json()
        for v in d.get("videos", []):
            fs = sorted([f for f in v["video_files"] if f.get("height")], key=lambda f: abs(f["height"] - H))
            if fs:
                return _get(fs[0]["link"], path + ".mp4"), "video"
    d = requests.get("https://api.pexels.com/v1/search", headers=h, timeout=30,
                     params={"query": m["query"], "orientation": "portrait", "per_page": 3}).json()
    if d.get("photos"):
        return _get(d["photos"][0]["src"]["large2x"], path + ".jpg"), "image"


def pollinations(m, path, W, H):
    url = "https://image.pollinations.ai/prompt/" + urllib.parse.quote(m["prompt"])
    for attempt in range(3):
        try:
            _get(url, path + ".jpg", params={"width": W, "height": H, "nologo": "true", "seed": zlib.crc32(m["prompt"].encode()) % 99999})
            Image.open(path + ".jpg").verify()
            return path + ".jpg", "image"
        except Exception:
            time.sleep(4 * (attempt + 1))


def card(m, path, W, H):
    img = Image.new("RGB", (W, H), (14, 20, 28))
    d = ImageDraw.Draw(img)
    for y in range(H):
        d.line([(0, y), (W, y)], fill=(14 + y * 20 // H, 20 + y * 26 // H, 28 + y * 40 // H))
    try:
        f = ImageFont.truetype("DejaVuSans-Bold.ttf", W // 18)
    except OSError:
        f = ImageFont.load_default()
    import textwrap
    d.multiline_text((W // 2, H // 2), textwrap.fill(m["query"].upper(), 16), fill=(235, 235, 235), font=f,
                     anchor="mm", align="center")
    img.save(path + ".jpg", quality=92)
    return path + ".jpg", "image"


def fetch(m, path, W, H, providers=("pexels", "pollinations")):
    """Returns (file, kind) or None if no provider worked (the moment is then simply skipped).
    Add "card" to providers to fall back to a plain text card instead."""
    fns = {"pexels": pexels, "pollinations": pollinations, "card": card}
    for p in providers:
        try:
            r = fns[p](m, path, W, H)
            if r:
                return r
        except Exception as e:
            print(f"  {p} failed: {e}")
    return None

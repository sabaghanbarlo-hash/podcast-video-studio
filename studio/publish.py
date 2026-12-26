"""Upload a finished video to YouTube as PRIVATE, with title, description, hashtags, tags and (for long
videos) chapter timestamps. Credentials come from env: YT_CLIENT_ID, YT_CLIENT_SECRET, YT_REFRESH_TOKEN.
Usage: python -m studio.publish video.mp4 [transcript.json] [--dry-run]"""
import argparse, collections, json, os, re, subprocess, sys, time
import requests
from . import planner

TOKEN_URL = os.getenv("YT_TOKEN_URL", "https://oauth2.googleapis.com/token")
UPLOAD_URL = os.getenv("YT_UPLOAD_URL", "https://www.googleapis.com/upload/youtube/v3/videos")
CHUNK = int(os.getenv("YT_CHUNK", 64 * 1024 * 1024))  # must be a multiple of 256 KB
LONG = 480  # seconds: videos at least this long get chapter timestamps
_FREE_LLM_DOWN = False


def fmt(t):
    t = int(t)
    h, m, s = t // 3600, t % 3600 // 60, t % 60
    return f"{h}:{m:02d}:{s:02d}" if h else f"{m}:{s:02d}"


def clean(s, n):
    return re.sub(r"[<>]", "", s or "").strip()[:n]


def ask(prompt):
    """Gemini/Groq if a key is set, else the free keyless Pollinations text API. Returns parsed JSON or None."""
    txt = None
    try:
        txt = planner._llm(prompt)
    except Exception as e:
        print("keyed LLM failed:", e)
    global _FREE_LLM_DOWN
    if not txt and not _FREE_LLM_DOWN:
        try:
            r = requests.post("https://text.pollinations.ai/openai", timeout=60,
                              json={"model": "openai", "temperature": 0.4, "messages": [{"role": "user", "content": prompt}]})
            r.raise_for_status()
            txt = r.json()["choices"][0]["message"]["content"]
        except Exception as e:
            print("free LLM failed (using simple fallback titles):", e)
            _FREE_LLM_DOWN = True
    if not txt:
        return None
    txt = re.sub(r"^```(?:json)?|```$", "", txt.strip()).strip()
    try:
        return json.loads(txt)
    except Exception:
        m = re.search(r"\{.*\}", txt, re.S)
        try:
            return json.loads(m.group(0)) if m else None
        except Exception:
            return None


def keywords(text, k=12):
    ws = [re.sub(r"\W+", "", w.lower()) for w in text.split()]
    c = collections.Counter(w for w in ws if len(w) > 4 and w not in planner.STOP)
    return [w for w, _ in c.most_common(k)]


def text_in(words, a, b):
    return " ".join(w["w"] for w in words if a <= w["start"] < b)


def chapters(words, dur):
    n = max(3, min(20, round(dur / 300)))
    sents = planner.sentences(words)
    bounds = [0.0]
    for i in range(1, n):
        target = dur * i / n
        s = min(sents, key=lambda x: abs(x["start"] - target))["start"] if sents else target
        if s - bounds[-1] >= 30 and dur - s >= 30:
            bounds.append(round(s))
    out = []
    for a, b in zip(bounds, bounds[1:] + [dur]):
        txt = " ".join(text_in(words, a, b).split()[:600])
        r = ask('Chapter of a video transcript. Give a chapter title (3-7 words, Title Case, no quotes, no emoji) and a one-sentence '
                'summary. Reply ONLY JSON: {"title": "...", "summary": "..."}\nTranscript: ' + txt) if txt else None
        kw = keywords(txt, 3)
        title = clean((r or {}).get("title"), 60) or (" ".join(k.capitalize() for k in kw) or "Next part")
        summ = clean((r or {}).get("summary"), 300) or " ".join(txt.split()[:25])
        out.append({"start": a, "title": title, "summary": summ})
    return out


def metadata(words, dur, stem):
    full = " ".join(w["w"] for w in words)
    chs = chapters(words, dur) if (dur >= LONG and words) else []
    digest = " ".join(c["summary"] for c in chs) if chs else " ".join(full.split()[:1500])
    r = ask('You write YouTube metadata for a talking-head video. Be specific and honest (no false clickbait, no emoji spam). '
            'Reply ONLY JSON: {"title": "max 80 chars", "description": "2-4 sentences, plain text", '
            '"hashtags": ["3 to 5 single-word hashtags without #"], "tags": ["10-15 short search keywords"]}\n'
            'Video content: ' + digest) if words else None
    r = r or {}
    first = next((s["text"] for s in planner.sentences(words) if len(s["text"]) > 25), stem.replace("_", " "))
    title = clean(r.get("title"), 100) or clean(first, 80)
    desc = clean(r.get("description"), 1500) or clean(" ".join(full.split()[:60]), 500)
    kws = keywords(full)
    tags = [clean(t, 30) for t in (r.get("tags") or kws) if clean(t, 30)]
    tag_budget, picked = 0, []
    for t in tags:
        if tag_budget + len(t) + 3 > 450:
            break
        picked.append(t)
        tag_budget += len(t) + 3
    hashtags = ["#" + re.sub(r"\W+", "", str(h).lstrip("#")) for h in (r.get("hashtags") or kws[:4])]
    hashtags = [h for h in hashtags if len(h) > 1][:5]
    parts = [desc]
    if chs:
        parts.append("Timestamps:\n" + "\n".join(f"{fmt(c['start'])} {c['title']}" for c in chs))
    if hashtags:
        parts.append(" ".join(hashtags))
    return {"title": title, "description": clean("\n\n".join(parts), 4900), "tags": picked, "chapters": chs}


def access_token():
    r = requests.post(TOKEN_URL, timeout=30, data={"client_id": os.environ["YT_CLIENT_ID"], "client_secret": os.environ["YT_CLIENT_SECRET"],
                                                   "refresh_token": os.environ["YT_REFRESH_TOKEN"], "grant_type": "refresh_token"})
    if r.status_code != 200:
        msg = ("YouTube login failed (" + r.text[:200] + "). The refresh token has probably expired (every 7 days while the Google app is in "
               "Testing mode). Make a new one and update the YT_REFRESH_TOKEN secret, then re-run 'Upload a finished video to YouTube'.")
        print("::error::" + msg)
        summary(msg)
        sys.exit(1)
    return r.json()["access_token"]


def summary(text):
    p = os.getenv("GITHUB_STEP_SUMMARY")
    if p:
        with open(p, "a") as f:
            f.write(text + "\n\n")


def _resume_pos(url, size, tok):
    r = requests.put(url, headers={"Authorization": "Bearer " + tok, "Content-Length": "0", "Content-Range": f"bytes */{size}"}, timeout=120)
    if r.status_code in (200, 201):
        return size, r
    rng = r.headers.get("Range")
    return (int(rng.split("-")[1]) + 1 if rng else 0), None


def upload(path, meta, privacy="private"):
    size = os.path.getsize(path)
    tok, t0 = access_token(), time.time()
    body = {"snippet": {"title": meta["title"], "description": meta["description"], "tags": meta["tags"], "categoryId": "22"},
            "status": {"privacyStatus": privacy, "selfDeclaredMadeForKids": False}}
    init = requests.post(UPLOAD_URL, params={"uploadType": "resumable", "part": "snippet,status"}, timeout=60, json=body,
                         headers={"Authorization": "Bearer " + tok, "X-Upload-Content-Length": str(size), "X-Upload-Content-Type": "video/mp4"})
    if init.status_code >= 400:
        print("::error::YouTube refused the upload:", init.text[:400])
        summary("YouTube refused the upload: " + init.text[:400])
        sys.exit(1)
    url, pos = init.headers["Location"], 0
    with open(path, "rb") as f:
        while pos < size:
            if time.time() - t0 > 2400:  # tokens last 1 hour
                tok, t0 = access_token(), time.time()
            f.seek(pos)
            chunk = f.read(CHUNK)
            end = pos + len(chunk) - 1
            for attempt in range(8):
                try:
                    r = requests.put(url, data=chunk, timeout=900, headers={"Authorization": "Bearer " + tok, "Content-Length": str(len(chunk)),
                                                                           "Content-Range": f"bytes {pos}-{end}/{size}"})
                except requests.RequestException as e:
                    print("network hiccup, retrying:", e)
                    time.sleep(2 ** attempt)
                    pos, done = _resume_pos(url, size, tok)
                    if done is not None:
                        return done.json()
                    f.seek(pos)
                    chunk = f.read(CHUNK)
                    end = pos + len(chunk) - 1
                    continue
                if r.status_code in (200, 201):
                    return r.json()
                if r.status_code == 308:
                    rng = r.headers.get("Range")
                    pos = int(rng.split("-")[1]) + 1 if rng else pos
                    break
                if r.status_code >= 500:
                    time.sleep(2 ** attempt)
                    pos, done = _resume_pos(url, size, tok)
                    if done is not None:
                        return done.json()
                    f.seek(pos)
                    chunk = f.read(CHUNK)
                    end = pos + len(chunk) - 1
                    continue
                print("::error::Upload failed:", r.status_code, r.text[:400])
                summary(f"Upload failed: {r.status_code} {r.text[:400]}")
                sys.exit(1)
            else:
                print("::error::Upload kept failing")
                sys.exit(1)
    return {}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("video")
    ap.add_argument("transcript", nargs="?")
    ap.add_argument("--privacy", default="private", choices=["private", "unlisted", "public"])
    ap.add_argument("--dry-run", action="store_true")
    a = ap.parse_args()
    words = json.load(open(a.transcript)) if a.transcript and os.path.exists(a.transcript) else []
    dur = float(subprocess.check_output(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", a.video]).decode().strip())
    meta = metadata(words, dur, os.path.splitext(os.path.basename(a.video))[0].replace("_edited", ""))
    print(json.dumps(meta, indent=1, ensure_ascii=False))
    if a.dry_run:
        return
    res = upload(a.video, meta, a.privacy)
    vid = res.get("id")
    link = f"https://studio.youtube.com/video/{vid}/edit"
    print("UPLOADED:", link)
    summary(f"## Uploaded to YouTube ({a.privacy})\n**{meta['title']}**\n\n{link}")


if __name__ == "__main__":
    main()

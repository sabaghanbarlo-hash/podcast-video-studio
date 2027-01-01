"""One function used by the CLI, the GitHub Action and the web app."""
import json, os
from concurrent.futures import ThreadPoolExecutor
from . import audio, transcribe as tr, planner, media, assemble

DEFAULTS = dict(noise="medium", whisper="auto", lang=None, format="auto", font="Inter", case="lower",
                caption_scale=1.0, broll=None, providers="pexels,pollinations", reuse=False,
                max_broll=150, chunk=240, fetch_workers=3, size=None,
                enhance=True, blur_bg=True, cozy=True, blur_strength=1.0)
MAX_ENHANCE_SECONDS = 4500  # picture upgrade is skipped on videos longer than 75 minutes (time limit of the free runner)


def process(video, out, work=None, log=None, **opt):
    log = log or (lambda m, f=None: print(m))
    o = {**DEFAULTS, **{k: v for k, v in opt.items() if v is not None or k in ("broll", "lang", "size")}}
    name = os.path.splitext(os.path.basename(video))[0]
    work = work or f"work/{name}"
    os.makedirs(work, exist_ok=True)
    os.makedirs(os.path.dirname(os.path.abspath(out)), exist_ok=True)

    sw, sh, _, dur = assemble.probe(video)
    fmt = o["format"] if o["format"] != "auto" else ("landscape" if sw > sh else "vertical")
    W, H = (1920, 1080) if fmt == "landscape" else (1080, 1920)
    if o["size"]:
        W, H = map(int, o["size"].split("x"))
    land = W > H
    ratio = o["broll"] if o["broll"] is not None else (0.2 if land else 0.4)
    lo, hi = (3.0, 6.5) if land else (1.8, 4.5)
    whisper = o["whisper"] if o["whisper"] != "auto" else ("base" if dur > 1200 else "small")
    log(f"{'Landscape 16:9' if land else 'Vertical 9:16'} · {dur / 60:.1f} min · voice model '{whisper}'", 0.01)

    clean, tpath, ppath = f"{work}/clean.wav", f"{work}/transcript.json", f"{work}/plan.json"
    log("Cleaning the voice…", 0.02)
    if not (o["reuse"] and os.path.exists(clean)):
        audio.clean_audio(video, clean, o["noise"])

    log("Listening and transcribing (the slow step for long videos)…", 0.10)
    if o["reuse"] and os.path.exists(tpath):
        words = json.load(open(tpath))
    else:
        words, _ = tr.transcribe(clean, whisper, o["lang"])
        json.dump(words, open(tpath, "w"), ensure_ascii=False, indent=1)

    log("Choosing where visuals should appear…", 0.50)
    if o["reuse"] and os.path.exists(ppath):
        plan = json.load(open(ppath))
    else:
        plan = planner.plan_broll(words, dur, ratio, lo, hi, max_n=o["max_broll"]) if ratio > 0 and words else []
        json.dump(plan, open(ppath, "w"), ensure_ascii=False, indent=1)

    providers = tuple(p for p in o["providers"].split(",") if p)

    def one(a):
        i, m = a
        return i, m, media.fetch(m, f"{work}/b{i}", W, H, providers)

    items = []
    with ThreadPoolExecutor(max_workers=o["fetch_workers"]) as ex:
        for n, (i, m, r) in enumerate(ex.map(one, enumerate(plan)), start=1):
            log(f"Getting visuals {n}/{len(plan)}", 0.55 + 0.10 * n / max(len(plan), 1))
            if r:
                items.append({**m, "file": os.path.relpath(r[0], work), "kind": r[1]})
    items.sort(key=lambda m: m["start"])

    # picture upgrade: clean + sharper picture, soft background, cozy warm lights (never stops the edit if it fails)
    src = video
    if o["enhance"] and dur <= MAX_ENHANCE_SECONDS:
        enh = f"{work}/enhanced.mp4"
        try:
            from . import enhance
            if not (o["reuse"] and os.path.exists(enh)):
                log("Improving the picture (cleaner, sharper, soft cozy background)…", 0.66)
                enhance.enhance(video, enh, W, H, dur=dur, blur=o["blur_bg"], cozy=o["cozy"], strength=o["blur_strength"],
                                crf=16 if dur <= 600 else 20, log=lambda m, f=None: log(m, 0.66 + 0.24 * (f or 0)))
            src = enh
        except Exception as e:
            log(f"Picture upgrade skipped ({str(e)[:120]}); using the original picture.", None)
    elif o["enhance"]:
        log("Video is over 75 minutes: skipping the picture upgrade so it finishes in time.", None)

    cap = dict(font=o["font"], case=o["case"], scale=o["caption_scale"])
    assemble.assemble(src, clean, items, words, out, W, H, dur, cap, chunk=o["chunk"], workdir=work,
                      log=lambda m, f=None: log(m, 0.90 + 0.10 * (f or 0)))
    log(f"Done: {len(items)} visuals added", 1.0)
    return out

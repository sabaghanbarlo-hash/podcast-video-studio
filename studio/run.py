"""python -m studio.run raw.mp4 -o finished.mp4"""
import argparse, json, os, shutil
from . import audio, transcribe as tr, captions, planner, media, assemble


def main():
    ap = argparse.ArgumentParser(description="Raw talking video -> clean voice + motion captions + auto B-roll")
    ap.add_argument("video")
    ap.add_argument("-o", "--out", default=None)
    ap.add_argument("--noise", choices=list(audio.DENOISE), default="medium", help="noise reduction strength")
    ap.add_argument("--whisper", default="small", help="tiny/base/small/medium/large-v3 (bigger = more accurate, slower)")
    ap.add_argument("--lang", default=None, help="e.g. en, fa, fr (auto-detect if omitted)")
    ap.add_argument("--size", default="1080x1920")
    ap.add_argument("--font", default="Inter")
    ap.add_argument("--case", choices=["lower", "original", "upper"], default="lower")
    ap.add_argument("--caption-scale", type=float, default=1.0)
    ap.add_argument("--broll-ratio", type=float, default=0.4, help="share of the video covered by visuals (0 = none)")
    ap.add_argument("--providers", default="pexels,pollinations,card")
    ap.add_argument("--reuse", action="store_true", help="reuse transcript.json / plan.json in the work folder (edit them, then re-render)")
    a = ap.parse_args()

    name = os.path.splitext(os.path.basename(a.video))[0]
    out = a.out or f"output/{name}_edited.mp4"
    work = f"work/{name}"
    os.makedirs(work, exist_ok=True)
    os.makedirs(os.path.dirname(out) or ".", exist_ok=True)
    W, H = map(int, a.size.split("x"))
    _, _, _, dur = assemble.probe(a.video)

    clean = f"{work}/clean.wav"
    print("1/5 cleaning voice...")
    if not (a.reuse and os.path.exists(clean)):
        audio.clean_audio(a.video, clean, a.noise)

    tpath, ppath = f"{work}/transcript.json", f"{work}/plan.json"
    print("2/5 transcribing...")
    if a.reuse and os.path.exists(tpath):
        words = json.load(open(tpath))
    else:
        words, _ = tr.transcribe(clean, a.whisper, a.lang)
        json.dump(words, open(tpath, "w"), ensure_ascii=False, indent=1)

    print("3/5 planning visuals...")
    if a.reuse and os.path.exists(ppath):
        plan = json.load(open(ppath))
    else:
        plan = planner.plan_broll(words, dur, a.broll_ratio) if a.broll_ratio > 0 else []
        json.dump(plan, open(ppath, "w"), ensure_ascii=False, indent=1)

    print(f"4/5 fetching {len(plan)} visuals...")
    items = []
    for i, m in enumerate(plan):
        f, kind = media.fetch(m, f"{work}/b{i}", W, H, tuple(a.providers.split(",")))
        items.append({**m, "file": os.path.relpath(f, work), "kind": kind})
        print(f"  [{m['start']:.1f}-{m['end']:.1f}] {m['query']} -> {kind}")

    ass = f"{work}/captions.ass"
    open(ass, "w", encoding="utf-8").write(captions.build_ass(words, W, H, a.font, 0.62, a.case, a.caption_scale))
    print("5/5 rendering...")
    assemble.assemble(a.video, clean, items, "captions.ass", out, W, H, workdir=work)
    print("done ->", out)


if __name__ == "__main__":
    main()

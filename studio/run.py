"""python -m studio.run raw.mp4 -o finished.mp4"""
import argparse, os
from . import audio, pipeline


def main():
    ap = argparse.ArgumentParser(description="Raw talking video -> clean voice + motion captions + auto B-roll (shorts or long-form)")
    ap.add_argument("video")
    ap.add_argument("-o", "--out", default=None)
    ap.add_argument("--format", choices=["auto", "vertical", "landscape"], default="auto", help="auto = match the source")
    ap.add_argument("--noise", choices=list(audio.DENOISE), default="medium")
    ap.add_argument("--whisper", default="auto", help="auto/tiny/base/small/medium/large-v3 (bigger = more accurate, slower)")
    ap.add_argument("--lang", default=None, help="e.g. en, fa, fr (auto-detect if omitted)")
    ap.add_argument("--size", default=None, help="override output size, e.g. 1280x720")
    ap.add_argument("--font", default="Inter")
    ap.add_argument("--case", choices=["lower", "original", "upper"], default="lower")
    ap.add_argument("--caption-scale", type=float, default=1.0)
    ap.add_argument("--broll-ratio", type=float, default=None, help="share of video covered by visuals; default 0.4 vertical / 0.2 landscape; 0 = none")
    ap.add_argument("--max-broll", type=int, default=150)
    ap.add_argument("--providers", default="pexels,pollinations", help="add ',card' for a text-card fallback")
    ap.add_argument("--reuse", action="store_true", help="reuse transcript.json / plan.json (edit them, then re-render)")
    ap.add_argument("--no-enhance", action="store_true", help="skip the picture upgrade (denoise, sharpen, background blur, cozy lights)")
    ap.add_argument("--no-blur", action="store_true", help="keep the background sharp (no blur, no lights)")
    ap.add_argument("--no-cozy", action="store_true", help="no warm colours / lights")
    ap.add_argument("--blur-strength", type=float, default=1.0, help="1 = default, 0.5 = gentler, 1.5 = stronger")
    a = ap.parse_args()
    name = os.path.splitext(os.path.basename(a.video))[0]
    pipeline.process(a.video, a.out or f"output/{name}_edited.mp4", format=a.format, noise=a.noise, whisper=a.whisper,
                     lang=a.lang, size=a.size, font=a.font, case=a.case, caption_scale=a.caption_scale, broll=a.broll_ratio,
                     max_broll=a.max_broll, providers=a.providers, reuse=a.reuse, enhance=not a.no_enhance,
                     blur_bg=not a.no_blur, cozy=not a.no_cozy, blur_strength=a.blur_strength)


if __name__ == "__main__":
    main()

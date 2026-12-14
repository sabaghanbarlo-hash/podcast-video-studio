"""Word-by-word motion captions (ASS). Current word = big, bold, pops in; earlier words of the
phrase sit above it small and faded - the style of the reference video."""
import re


def ts(t):
    t = max(t, 0)
    return f"{int(t // 3600)}:{int(t % 3600 // 60):02d}:{t % 60:05.2f}"


def phrases(words, max_words=6, gap=0.6):
    out, cur = [], []
    for i, w in enumerate(words):
        cur.append(w)
        nxt = words[i + 1] if i + 1 < len(words) else None
        if len(cur) >= max_words or re.search(r"[.!?]$", w["w"]) or not nxt or nxt["start"] - w["end"] > gap:
            out.append(cur)
            cur = []
    return out


def build_ass(words, W, H, font="Inter", y_ratio=None, case="lower", scale=1.0, offset=0.0, clip=None):
    """offset/clip let the renderer build captions for one chunk of a long video (times become chunk-relative)."""
    land = W > H  # long-form / landscape: bigger type in the lower third
    big, small = round(H * (0.052 if land else 0.034) * scale), round(H * (0.030 if land else 0.021) * scale)
    if y_ratio is None:
        y_ratio = 0.88 if land else 0.62

    def disp(w):
        t = re.sub(r"[^\w'’\-%$]+$", "", w["w"]).strip()
        t = re.sub(r"^[^\w'’\-%$]+", "", t)
        return {"lower": t.lower(), "upper": t.upper()}.get(case, t)

    head = (f"[Script Info]\nScriptType: v4.00+\nPlayResX: {W}\nPlayResY: {H}\nWrapStyle: 2\nScaledBorderAndShadow: yes\n\n"
            "[V4+ Styles]\nFormat: Name,Fontname,Fontsize,PrimaryColour,SecondaryColour,OutlineColour,BackColour,Bold,Italic,"
            "Underline,StrikeOut,ScaleX,ScaleY,Spacing,Angle,BorderStyle,Outline,Shadow,Alignment,MarginL,MarginR,MarginV,Encoding\n"
            f"Style: Main,{font},{big},&H00FFFFFF,&H00FFFFFF,&H00000000,&H80000000,-1,0,0,0,100,100,0,0,1,0,0,2,40,40,40,1\n\n"
            "[Events]\nFormat: Layer,Start,End,Style,Name,MarginL,MarginR,MarginV,Effect,Text\n")
    rows = []
    nxt_start = {id(w): (words[i + 1]["start"] if i + 1 < len(words) else 1e9) for i, w in enumerate(words)}
    shadow = r"\bord2\3c&H000000&\3a&HA0&\shad2\4a&H80&\blur1.5"
    pos = rf"{{\an2\pos({W // 2},{round(H * y_ratio)})}}"
    for ch in phrases(words):
        for i, w in enumerate(ch):
            start = w["start"]
            end = ch[i + 1]["start"] if i + 1 < len(ch) else w["end"] + 0.35
            end = max(min(end, nxt_start[id(w)]), start + 0.08)
            start, end = start - offset, end - offset
            if clip is not None:
                end = min(end, clip)
            if end <= start:
                continue
            prev = " ".join(disp(x) for x in ch[:i])
            txt = pos
            if prev:
                txt += rf"{{\fs{small}\b0\alpha&H66&{shadow}}}{prev}\N"
            txt += rf"{{\fs{big}\b1\alpha&H00&{shadow}\fscx86\fscy86\t(0,120,\fscx100\fscy100)}}{disp(w)}"
            rows.append(f"Dialogue: 0,{ts(start)},{ts(end)},Main,,0,0,0,,{txt}")
    return head + "\n".join(rows) + "\n"

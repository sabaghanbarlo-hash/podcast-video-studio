"""Finds the moments that need a visual. Uses a free LLM (Gemini or Groq free tier) when a key is
set; otherwise a keyword heuristic so the pipeline always works with zero keys."""
import json, os, re, time, requests

STOP = set("""the a an and or but if so to of in on at for with from by is are was were be been it this that these those
i you he she we they my your our their me him her them as not no yes do does did have has had will would can could just very
really like then than there here what which who when where why how about into out up down over also because going gonna
know think thing things want need get got one more some any all much many way even still only""".split())

STYLE = os.getenv("BROLL_STYLE", "cinematic photo, moody lighting, shallow depth of field, ultra detailed, vertical 9:16")

PROMPT = """You are a short-form video editor. Below is a timestamped transcript of a talking-head video.
Pick {n} moments where a visual (image or short video) would make the idea easier to understand: concrete scenes,
metaphors, examples, objects, places, processes, data. Do not pick moments that are only opinions or filler.
Each moment must last {lo}-{hi} seconds, start at a sentence/phrase start, not overlap, and not start before {min_start}s.
Return ONLY JSON: {{"moments":[{{"start":float,"end":float,"kind":"image"|"video","query":"2-4 word stock-footage search","prompt":"one vivid sentence describing the image to generate"}}]}}
Transcript:
{transcript}"""


def sentences(words, gap=0.55):
    out, cur = [], []
    for i, w in enumerate(words):
        cur.append(w)
        nxt = words[i + 1] if i + 1 < len(words) else None
        if re.search(r"[.!?]$", w["w"]) or not nxt or nxt["start"] - w["end"] > gap:
            out.append({"start": cur[0]["start"], "end": cur[-1]["end"], "text": " ".join(x["w"] for x in cur)})
            cur = []
    return out


def _llm(prompt):
    if os.getenv("GEMINI_API_KEY"):
        model = os.getenv("GEMINI_MODEL", "gemini-2.5-flash")
        r = requests.post(f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent",
                          params={"key": os.environ["GEMINI_API_KEY"]}, timeout=120,
                          json={"contents": [{"parts": [{"text": prompt}]}],
                                "generationConfig": {"responseMimeType": "application/json"}})
        r.raise_for_status()
        return r.json()["candidates"][0]["content"]["parts"][0]["text"]
    if os.getenv("GROQ_API_KEY"):
        r = requests.post("https://api.groq.com/openai/v1/chat/completions", timeout=120,
                          headers={"Authorization": "Bearer " + os.environ["GROQ_API_KEY"]},
                          json={"model": os.getenv("GROQ_MODEL", "llama-3.3-70b-versatile"),
                                "response_format": {"type": "json_object"},
                                "messages": [{"role": "user", "content": prompt}]})
        r.raise_for_status()
        return r.json()["choices"][0]["message"]["content"]
    return None


def _keywords(text, k=3):
    ws = [re.sub(r"\W+", "", w.lower()) for w in text.split()]
    ws = [w for w in ws if len(w) > 4 and w not in STOP]
    return sorted(set(ws), key=lambda w: -len(w))[:k]


def _heuristic(sents, n, lo, hi, min_start):
    cands = []
    for s in sents:
        kws = _keywords(s["text"])
        if s["end"] - s["start"] >= 1.0 and s["start"] >= min_start and kws:
            cands.append((len(kws) + len(s["text"]) / 80, s, kws))
    out = []
    for _, s, kws in sorted(cands, key=lambda c: -c[0])[:n]:
        q = " ".join(kws)
        out.append({"start": s["start"], "end": min(s["end"], s["start"] + hi), "kind": "image", "query": q, "prompt": q})
    return out


def _normalize(ms, words, duration, lo, hi, min_start, max_cover):
    starts = [w["start"] for w in words]
    ends = [w["end"] for w in words]
    fixed = []
    for m in ms:
        try:
            s = min(starts, key=lambda x: abs(x - float(m["start"])))
            e = min([x for x in ends if x > s + 0.5] or [s + lo], key=lambda x: abs(x - float(m["end"])))
        except (KeyError, ValueError, TypeError):
            continue
        s = max(s, min_start)
        e = min(max(e, s + lo), s + hi, duration - 0.8)
        if e - s >= lo * 0.8:
            fixed.append({**m, "start": round(s, 2), "end": round(e, 2)})
    fixed.sort(key=lambda m: m["start"])
    out, last, cover = [], -9, 0.0
    for m in fixed:
        if m["start"] - last >= 0.8 and cover + (m["end"] - m["start"]) <= max_cover:
            out.append(m)
            last = m["end"]
            cover += m["end"] - m["start"]
    for m in out:
        m["kind"] = m.get("kind") if m.get("kind") in ("image", "video") else "image"
        m["query"] = m.get("query") or "abstract background"
        m["prompt"] = f'{m.get("prompt") or m["query"]}, {STYLE}'
    return out


def plan_broll(words, duration, ratio=0.4, lo=1.8, hi=4.5, min_start=1.8, max_n=150, window=480):
    """Plans in ~8-minute windows so hour-long videos fit a free LLM's limits."""
    sents = sentences(words)
    use_llm = bool(os.getenv("GEMINI_API_KEY") or os.getenv("GROQ_API_KEY"))
    ms, t0 = [], 0.0
    while t0 < duration:
        t1 = min(t0 + window, duration)
        part = [s for s in sents if t0 <= s["start"] < t1]
        n = max(1, round((t1 - t0) * ratio / ((lo + hi) / 2)))
        ms_start = max(min_start, t0)
        got = None
        if use_llm and part:
            try:
                tr = "\n".join(f'[{s["start"]:.1f}-{s["end"]:.1f}] {s["text"]}' for s in part)
                raw = _llm(PROMPT.format(n=n, lo=lo, hi=hi, min_start=ms_start, transcript=tr))
                raw = re.sub(r"^```(?:json)?|```$", "", raw.strip()).strip()
                data = json.loads(raw)
                got = data["moments"] if isinstance(data, dict) else data
                time.sleep(1.5)  # stay inside free-tier rate limits
            except Exception as e:  # never fail the whole run because the free LLM hiccuped
                print("LLM planning failed for this window, using heuristic:", e)
        ms += got or _heuristic(part, n, lo, hi, ms_start)
        t0 = t1
    out = _normalize(ms, words, duration, lo, hi, min_start, duration * ratio * 1.15)
    if len(out) > max_n:
        step = len(out) / max_n
        out = [out[int(i * step)] for i in range(max_n)]
    return out

"""Free local transcription with word-level timestamps (faster-whisper). Uses a GPU when one works,
and falls back to CPU automatically (set WHISPER_DEVICE=cpu to force it)."""
import os


def _run(model, device, compute, wav, lang):
    from faster_whisper import WhisperModel
    m = WhisperModel(model, device=device, compute_type=compute)
    segs, info = m.transcribe(wav, language=lang, word_timestamps=True, vad_filter=True, beam_size=5)
    words = []
    for s in segs:
        for w in (s.words or []):
            t = w.word.strip()
            if t:
                words.append({"w": t, "start": round(w.start, 2), "end": round(w.end, 2)})
    return words, info.duration


def transcribe(wav, model="small", lang=None):
    device = os.getenv("WHISPER_DEVICE", "auto")
    if device == "cpu":
        return _run(model, "cpu", "int8", wav, lang)
    try:
        return _run(model, device, "auto", wav, lang)
    except Exception as e:
        print("GPU transcription failed, retrying on CPU:", e)
        return _run(model, "cpu", "int8", wav, lang)

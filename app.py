"""Web app. Free hosting: Hugging Face Space (deployed by the GitHub Action) or Colab with --share."""
import argparse, html, os, shutil, threading, time, uuid
import gradio as gr
from studio import pipeline

ROOT = os.environ.get("JOBS_DIR", "/tmp/studio_jobs")
JOBS, SLOT = {}, threading.Semaphore(1)  # one video at a time keeps free hardware from running out of memory
AMOUNT = {"auto": None, "none": 0.0, "few": 0.15, "normal": 0.3, "lots": 0.5}


def _bar(frac, msg, err=False):
    color = "#dc2626" if err else "#4f46e5"
    return (f'<div style="font-weight:600;margin-bottom:6px">{html.escape(msg)}</div>'
            f'<div style="background:#e5e7eb;border-radius:8px;height:14px"><div style="width:{int(frac * 100)}%;'
            f'background:{color};height:14px;border-radius:8px"></div></div>')


def _gc():
    if not os.path.isdir(ROOT):
        return
    for d in os.listdir(ROOT):
        p = os.path.join(ROOT, d)
        if time.time() - os.path.getmtime(p) > 86400 and JOBS.get(d, {}).get("status") not in ("running", "queued"):
            shutil.rmtree(p, ignore_errors=True)


def _worker(jid, src, opts, keys):
    j = JOBS[jid]
    with SLOT:
        j.update(status="running", msg="Starting…")
        old = {k: os.environ.get(k) for k in keys}
        for k, v in keys.items():
            if v:
                os.environ[k] = v
        try:
            d = os.path.join(ROOT, jid)
            out = os.path.join(d, "edited.mp4")

            def log(m, f=None):
                j["msg"] = m
                if f is not None:
                    j["frac"] = f

            pipeline.process(src, out, work=os.path.join(d, "work"), log=log, **opts)
            extras = [p for p in (os.path.join(d, "work", "transcript.json"), os.path.join(d, "work", "plan.json")) if os.path.exists(p)]
            j.update(status="done", frac=1.0, msg="Finished ✅", out=out, files=[out] + extras)
        except Exception as e:
            j.update(status="error", msg=f"Something went wrong: {e}")
        finally:
            for k, v in old.items():
                if v is None:
                    os.environ.pop(k, None)
                else:
                    os.environ[k] = v
            try:
                os.remove(src)
            except OSError:
                pass


def submit(file, fmt, noise, amount, whisper, lang, case, capscale, gemini, pexels):
    if not file:
        raise gr.Error("Upload a video first.")
    os.makedirs(ROOT, exist_ok=True)
    _gc()
    jid = uuid.uuid4().hex[:8]
    d = os.path.join(ROOT, jid)
    os.makedirs(d)
    src = os.path.join(d, "input" + os.path.splitext(file)[1])
    shutil.move(file, src)
    opts = dict(format=fmt, noise=noise, broll=AMOUNT[amount], whisper=whisper, lang=(lang or "").strip() or None,
                case=case, caption_scale=capscale)
    keys = {"GEMINI_API_KEY": (gemini or "").strip(), "PEXELS_API_KEY": (pexels or "").strip()}
    JOBS[jid] = {"status": "queued", "frac": 0.0, "msg": "Waiting in line…"}
    threading.Thread(target=_worker, args=(jid, src, opts, keys), daemon=True).start()
    return jid, gr.Timer(active=True)


def poll(jid):
    j = JOBS.get((jid or "").strip())
    if not j:
        msg = "No job with that ID (the server may have restarted)." if jid else "Upload a video and press Start."
        return _bar(0, msg), None, None, gr.Timer(active=False)
    done, err = j["status"] == "done", j["status"] == "error"
    return (_bar(j["frac"], j["msg"], err), j["out"] if done else None, j["files"] if done else None,
            gr.Timer(active=not (done or err)))


with gr.Blocks(title="Podcast Video Studio") as demo:
    gr.Markdown("# 🎙️ Podcast Video Studio\nUpload raw footage → clean pro voice, motion captions, and auto images/video where they help. "
                "Works for Reels/Shorts **and** long-form. Long videos take a while: you can close the page and come back with your Job ID.")
    with gr.Row():
        with gr.Column():
            vid = gr.File(label="Raw video", file_types=["video"], type="filepath")
            fmt = gr.Radio([("Auto (match my video)", "auto"), ("Vertical 9:16 – Reels / Shorts", "vertical"),
                            ("Landscape 16:9 – YouTube long-form", "landscape")], value="auto", label="Format")
            noise = gr.Radio(["light", "medium", "strong"], value="medium", label="Noise removal")
            amount = gr.Radio([("Auto", "auto"), ("None", "none"), ("A few", "few"), ("Normal", "normal"), ("Lots", "lots")],
                              value="auto", label="Images / video cut-ins")
            with gr.Accordion("More options", open=False):
                whisper = gr.Dropdown(["auto", "tiny", "base", "small", "medium"], value="auto", label="Speech model (bigger = more accurate, slower)")
                lang = gr.Textbox(label="Language code (blank = auto-detect), e.g. en, fa, fr")
                case = gr.Radio(["lower", "original", "upper"], value="lower", label="Caption letters")
                capscale = gr.Slider(0.7, 1.8, value=1.0, step=0.1, label="Caption size")
                gemini = gr.Textbox(label="Free Gemini key (smarter visual picks) – optional", type="password")
                pexels = gr.Textbox(label="Free Pexels key (real stock footage) – optional", type="password")
            go = gr.Button("Start editing", variant="primary")
        with gr.Column():
            status = gr.HTML(_bar(0, "Upload a video and press Start."))
            jid = gr.Textbox(label="Job ID (save it – paste it later and press “Check job”)")
            check = gr.Button("Check job")
            result = gr.Video(label="Finished video")
            files = gr.File(label="Downloads (video, transcript, visuals plan)", file_count="multiple")
    timer = gr.Timer(4, active=False)
    outs = [status, result, files, timer]
    go.click(submit, [vid, fmt, noise, amount, whisper, lang, case, capscale, gemini, pexels], [jid, timer]).then(poll, jid, outs)
    check.click(poll, jid, outs)
    timer.tick(poll, jid, outs)

if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--share", action="store_true", help="make a temporary public link (use in Colab)")
    a = ap.parse_args()
    os.makedirs(ROOT, exist_ok=True)
    kw = dict(server_name="0.0.0.0", server_port=int(os.environ.get("PORT", 7860)), share=a.share, allowed_paths=[ROOT])
    try:
        demo.launch(max_file_size="10gb", **kw)
    except TypeError:
        demo.launch(**kw)

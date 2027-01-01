"""FFmpeg assembly in chunks (so hour-long videos stay light on memory): cover-crop, cut to visuals
at planned moments (Ken-Burns on images), burn in captions, then mux the cleaned voice."""
import json, math, os, subprocess
from . import captions


def probe(path):
    o = json.loads(subprocess.check_output(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries",
                    "stream=width,height,r_frame_rate:format=duration", "-of", "json", path]))
    n, d = o["streams"][0]["r_frame_rate"].split("/")
    return int(o["streams"][0]["width"]), int(o["streams"][0]["height"]), min(float(n) / float(d), 60), float(o["format"]["duration"])


def split_points(dur, items, fps, chunk):
    """Chunk boundaries on exact frames, never inside a visual."""
    pts, t = [0.0], 0.0
    while dur - t > chunk * 1.5:
        b = t + chunk
        for it in items:
            if it["start"] < b < it["end"]:
                b = it["end"]
        b = math.ceil(b * fps) / fps
        pts.append(b)
        t = b
    pts.append(dur)
    return pts


def render_chunk(src, items, ass, out, t0, t1, W, H, fps, crf, preset, workdir):
    cover = f"scale={W}:{H}:force_original_aspect_ratio=increase,crop={W}:{H},setsar=1"
    cmd = ["ffmpeg", "-y", "-v", "error", "-ss", f"{t0:.3f}", "-i", os.path.abspath(src)]
    fc = [f"[0:v]{cover},fps={fps},format=yuv420p[v0]"]
    for i, it in enumerate(items, start=1):
        s, e = it["start"] - t0, it["end"] - t0
        if it["kind"] == "video":
            cmd += ["-stream_loop", "-1", "-t", f"{e - s:.2f}", "-i", it["file"]]
            core = f"{cover},fps={fps}"
        else:
            cmd += ["-loop", "1", "-t", f"{e - s:.2f}", "-i", it["file"]]
            frames = max(int((e - s) * fps), 1)
            bw, bh = int(W * 1.3), int(H * 1.3)
            core = (f"scale={bw}:{bh}:force_original_aspect_ratio=increase,crop={bw}:{bh},"
                    f"zoompan=z='1+0.14*on/{frames}':x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':d=1:s={W}x{H}:fps={fps}")
        fc.append(f"[{i}:v]{core},format=yuva420p,setpts=PTS-STARTPTS+{s:.3f}/TB,"
                  f"fade=t=in:st={s:.3f}:d=0.18:alpha=1,fade=t=out:st={e - 0.18:.3f}:d=0.18:alpha=1[b{i}]")
        fc.append(f"[v{i - 1}][b{i}]overlay=enable='between(t,{s:.3f},{e:.3f})':format=auto[v{i}]")
    fc.append(f"[v{len(items)}]ass={ass}[vout]")
    cmd += ["-filter_complex", ";".join(fc), "-map", "[vout]", "-an", "-frames:v", str(int(round((t1 - t0) * fps))),
            "-c:v", "libx264", "-preset", preset, "-crf", str(crf), "-pix_fmt", "yuv420p", out]
    subprocess.run(cmd, check=True, cwd=workdir)


def assemble(src, clean_wav, items, words, out, W, H, dur, cap=None, fps=30, chunk=240, workdir=".", log=None):
    log = log or (lambda m, f=None: None)
    cap = cap or {}
    pts = split_points(dur, items, fps, chunk)
    # best quality for normal videos; longer ones get gradually smaller files so an hour of 1080p stays under GitHub's 2 GB release-file limit
    preset, crf = ("medium", 16) if dur <= 600 else (("veryfast", 19) if dur <= 1800 else ("veryfast", 23))
    parts = []
    for k, (t0, t1) in enumerate(zip(pts, pts[1:])):
        its = [it for it in items if it["start"] >= t0 - 1e-6 and it["end"] <= t1 + 1e-6]
        ws = [w for w in words if t0 <= w["start"] < t1]
        ass = f"cap{k}.ass"
        open(os.path.join(workdir, ass), "w", encoding="utf-8").write(captions.build_ass(ws, W, H, offset=t0, clip=t1 - t0, **cap))
        render_chunk(src, its, ass, f"part{k}.mp4", t0, t1, W, H, fps, crf, preset, workdir)
        parts.append(f"part{k}.mp4")
        log(f"Rendering video {k + 1}/{len(pts) - 1}", (k + 1) / (len(pts) - 1))
    with open(os.path.join(workdir, "parts.txt"), "w") as f:
        f.write("".join(f"file '{p}'\n" for p in parts))
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "concat", "-safe", "0", "-i", "parts.txt", "-c", "copy", "video_only.mp4"],
                   check=True, cwd=workdir)
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-i", "video_only.mp4", "-i", os.path.abspath(clean_wav), "-map", "0:v", "-map", "1:a",
                    "-c:v", "copy", "-c:a", "aac", "-b:a", "192k", "-shortest", "-movflags", "+faststart", os.path.abspath(out)],
                   check=True, cwd=workdir)
    for p in parts + ["video_only.mp4"]:
        try:
            os.remove(os.path.join(workdir, p))
        except OSError:
            pass

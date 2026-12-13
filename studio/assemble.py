"""FFmpeg assembly: cover-crop to 9:16, cut to visuals at planned moments (Ken-Burns on images),
keep the cleaned voice running underneath, burn in captions."""
import json, os, subprocess


def probe(path):
    o = json.loads(subprocess.check_output(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries",
                    "stream=width,height,r_frame_rate:format=duration", "-of", "json", path]))
    n, d = o["streams"][0]["r_frame_rate"].split("/")
    return int(o["streams"][0]["width"]), int(o["streams"][0]["height"]), min(float(n) / float(d), 60), float(o["format"]["duration"])


def assemble(src, clean_wav, items, ass, out, W=1080, H=1920, fps=30, crf=18, workdir="."):
    """items: [{start,end,file,kind}] - paths relative to workdir."""
    cover = f"scale={W}:{H}:force_original_aspect_ratio=increase,crop={W}:{H},setsar=1"
    cmd = ["ffmpeg", "-y", "-v", "error", "-i", os.path.abspath(src), "-i", os.path.abspath(clean_wav)]
    fc = [f"[0:v]{cover},fps={fps},format=yuv420p[v0]"]
    for i, it in enumerate(items, start=2):
        dur = it["end"] - it["start"]
        if it["kind"] == "video":
            cmd += ["-stream_loop", "-1", "-t", f"{dur:.2f}", "-i", it["file"]]
            core = f"{cover},fps={fps}"
        else:
            cmd += ["-loop", "1", "-t", f"{dur:.2f}", "-i", it["file"]]
            frames = int(dur * fps)
            core = (f"scale={int(W * 1.3)}:{int(H * 1.3)}:force_original_aspect_ratio=increase,crop={int(W * 1.3)}:{int(H * 1.3)},"
                    f"zoompan=z='1+0.14*on/{frames}':x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':d=1:s={W}x{H}:fps={fps}")
        s, e = it["start"], it["end"]
        fc.append(f"[{i}:v]{core},format=yuva420p,setpts=PTS-STARTPTS+{s}/TB,"
                  f"fade=t=in:st={s}:d=0.18:alpha=1,fade=t=out:st={e - 0.18:.2f}:d=0.18:alpha=1[b{i}]")
        fc.append(f"[v{i - 2}][b{i}]overlay=enable='between(t,{s},{e})':format=auto[v{i - 1}]")
    last = f"v{len(items)}"
    fc.append(f"[{last}]ass={ass}[vout]")
    cmd += ["-filter_complex", ";".join(fc), "-map", "[vout]", "-map", "1:a", "-c:v", "libx264", "-preset", "medium",
            "-crf", str(crf), "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "192k", "-movflags", "+faststart",
            "-shortest", os.path.abspath(out)]
    subprocess.run(cmd, check=True, cwd=workdir)

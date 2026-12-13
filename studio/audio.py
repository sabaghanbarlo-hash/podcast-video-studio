"""Free voice cleanup: FFmpeg filter chain (denoise, EQ, de-ess, compress, loudness)."""
import subprocess

DENOISE = {
    "light": "afftdn=nr=8:nf=-35",
    "medium": "afftdn=nr=14:nf=-32:tn=1",
    "strong": "afftdn=nr=22:nf=-30:tn=1,anlmdn=s=6:p=0.002:m=11",
}


def voice_chain(level="medium"):
    return ",".join([
        "highpass=f=80",                       # rumble
        "lowpass=f=14000",
        DENOISE[level],                        # background noise / hiss
        "equalizer=f=250:t=q:w=1.2:g=-2.5",    # less boxy
        "equalizer=f=3200:t=q:w=1:g=2.5",      # presence / clarity
        "deesser=i=0.25",
        "acompressor=threshold=0.125:ratio=3:attack=8:release=120:makeup=2",
        "loudnorm=I=-16:TP=-1.5:LRA=9",        # broadcast / social loudness
    ])


def clean_audio(src, out_wav, level="medium"):
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-i", src, "-vn", "-ac", "1", "-ar", "48000",
                    "-af", voice_chain(level), out_wav], check=True)
    return out_wav

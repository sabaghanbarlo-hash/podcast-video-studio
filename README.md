# Podcast Video Studio

Upload raw footage of yourself talking → get back a finished vertical video:

1. **Clean, professional voice** – noise reduction, rumble/boxiness removal, de-essing, compression, loudness-normalised (FFmpeg).
2. **Motion captions** – word-by-word: the current word pops in big and bold, earlier words of the phrase sit above it small and faded.
3. **Auto visuals** – finds the moments that need an image/video, fetches one, and cuts to it (slow zoom on images) while your voice keeps playing.

100% free: FFmpeg, faster-whisper (local), Pollinations AI images (no key), optional free Gemini/Groq/Pexels keys.

## Three ways to use it

**A. GitHub (no install).** Upload your video into `inbox/` (GitHub → *Add file → Upload files*, up to 25 MB; bigger files via git).
The *Process video* Action runs automatically; download the result from the repo's **Releases** (or the run's Artifacts).
You can also run it by hand: *Actions → Process video → Run workflow* and paste a direct video link.

**B. Google Colab (big files, free GPU).** Open `colab/Podcast_Video_Studio.ipynb` in Colab, run the cells, upload, download.

**C. Your computer.** Install FFmpeg, then:
```bash
pip install -r requirements.txt
python -m studio.run my_raw_video.mp4          # -> output/my_raw_video_edited.mp4
```

## Free keys (optional, recommended)
Add as repo **Settings → Secrets → Actions** (or paste in Colab):

| Secret | What it improves | Where (free) |
|---|---|---|
| `GEMINI_API_KEY` (or `GROQ_API_KEY`) | Smart choice of *which* moments get visuals and what they show. Without a key a keyword heuristic is used. | aistudio.google.com / console.groq.com |
| `PEXELS_API_KEY` | Real stock **videos/photos** instead of AI images | pexels.com/api |

Models can be changed with `GEMINI_MODEL` / `GROQ_MODEL` env vars.

## Useful options
`--noise light|medium|strong` · `--whisper tiny|base|small|medium|large-v3` · `--lang en|fa|fr…` · `--broll-ratio 0.4` (0 = none)
· `--case lower|original|upper` · `--caption-scale 1.2` · `--font Inter` · `--providers pexels,pollinations,card`
· env `BROLL_STYLE="your look for AI images"`

## Edit and re-render
Each run saves `work/<name>/transcript.json` and `plan.json`. Fix a word, change a visual's time or `prompt`/`query`, then:
```bash
python -m studio.run my_raw_video.mp4 --reuse
```

## How it works
`audio.py` (cleanup) → `transcribe.py` (word timings) → `planner.py` (where visuals go) → `media.py` (fetch) → `captions.py` (ASS motion captions) → `assemble.py` (FFmpeg render).

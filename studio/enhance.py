"""Picture upgrade for talking-head footage (all free, CPU):
denoise + sharpen, soft blur of the background behind the speaker, warm "cozy" grade and twinkling
out-of-focus lights in the background only. Uses MediaPipe's selfie segmenter to find the speaker;
if that cannot start, it still denoises/sharpens/warms the picture and skips the blur and lights."""
import os, subprocess, urllib.request
import numpy as np
import cv2

MODEL_URL = "https://storage.googleapis.com/mediapipe-models/image_segmenter/selfie_segmenter/float16/latest/selfie_segmenter.tflite"


class Segmenter:
    """Returns a soft 0..1 'this pixel is the speaker' mask for a small RGB frame."""

    def __init__(self):
        self.ok, self.prev, self.flip, self.legacy, self.seg = False, None, None, False, None
        try:
            import mediapipe as mp
            self.mp = mp
            if hasattr(mp, "solutions"):  # MediaPipe 0.10.21: model is bundled, nothing to download
                self.seg = mp.solutions.selfie_segmentation.SelfieSegmentation(model_selection=0)
                self.legacy, self.ok = True, True
                return
            from mediapipe.tasks import python as mpt
            from mediapipe.tasks.python import vision
            path = os.path.join(os.path.expanduser("~"), ".cache", "studio", "selfie_segmenter.tflite")
            if not os.path.exists(path) or os.path.getsize(path) < 10000:
                os.makedirs(os.path.dirname(path), exist_ok=True)
                urllib.request.urlretrieve(MODEL_URL, path)
            opts = vision.ImageSegmenterOptions(base_options=mpt.BaseOptions(model_asset_path=path),
                                                running_mode=vision.RunningMode.IMAGE,
                                                output_confidence_masks=True, output_category_mask=False)
            self.seg, self.ok = vision.ImageSegmenter.create_from_options(opts), True
        except Exception as e:
            print("Background blur unavailable (person detection could not start):", repr(e)[:300])

    def __call__(self, rgb):
        rgb = np.ascontiguousarray(rgb)
        if self.legacy:
            m = np.array(self.seg.process(rgb).segmentation_mask, dtype=np.float32)
        else:
            img = self.mp.Image(image_format=self.mp.ImageFormat.SRGB, data=rgb)
            masks = self.seg.segment(img).confidence_masks
            m = np.array(masks[1 if len(masks) > 1 else 0].numpy_view(), dtype=np.float32)
        if self.flip is None:  # decide once whether the model marks the speaker or the background
            h, w = m.shape
            centre = m[h // 4: 3 * h // 4, w // 4: 3 * w // 4].mean()
            border = np.concatenate([m[:h // 10].ravel(), m[-h // 10:].ravel(), m[:, :w // 10].ravel(), m[:, -w // 10:].ravel()]).mean()
            self.flip = bool(border > centre)
        if self.flip:
            m = 1.0 - m
        m = np.clip((m - 0.3) / 0.4, 0, 1)  # firmer edges
        self.prev = m if self.prev is None else 0.6 * m + 0.4 * self.prev  # less flicker
        return self.prev


class Lights:
    """Soft, twinkling warm bokeh lights (more toward the top, like string lights out of focus)."""

    def __init__(self, w, h, n=34, seed=7):
        rng = np.random.default_rng(seed)
        self.w, self.h = w, h
        self.x, self.y = rng.uniform(0, w, n), rng.beta(1.3, 2.0, n) * h
        size = rng.choice([0.016, 0.032, 0.055, 0.08], n, p=[0.35, 0.4, 0.2, 0.05]) * w
        self.r = np.maximum(size * rng.uniform(0.8, 1.2, n), 3).astype(int)
        self.base, self.ph, self.sp = rng.uniform(0.35, 0.9, n), rng.uniform(0, 6.28, n), rng.uniform(0.15, 0.55, n)
        pal = np.array([[1.0, 0.84, 0.58], [1.0, 0.74, 0.46], [1.0, 0.90, 0.70]], np.float32)
        self.col = pal[rng.integers(0, 3, n)]
        self.sprites = []
        for r in self.r:
            yy, xx = np.mgrid[-r:r + 1, -r:r + 1].astype(np.float32)
            d = np.sqrt(xx ** 2 + yy ** 2) / r
            disc = np.clip((1 - d) / 0.25, 0, 1)                    # soft edge
            rim = np.exp(-((d - 0.85) / 0.12) ** 2) * 0.25          # slightly brighter rim like real bokeh
            self.sprites.append(np.clip(disc * 0.75 + rim * disc, 0, 1))

    def frame(self, t):
        canvas = np.zeros((self.h, self.w, 3), np.float32)
        for i, sp in enumerate(self.sprites):
            r = self.r[i]
            b = self.base[i] * (0.78 + 0.22 * np.sin(6.283 * self.sp[i] * t + self.ph[i]))
            cx, cy = int(self.x[i]), int(self.y[i])
            x0, y0, x1, y1 = max(cx - r, 0), max(cy - r, 0), min(cx + r + 1, self.w), min(cy + r + 1, self.h)
            if x1 <= x0 or y1 <= y0:
                continue
            s = sp[y0 - (cy - r): y1 - (cy - r), x0 - (cx - r): x1 - (cx - r)]
            canvas[y0:y1, x0:x1] += s[..., None] * self.col[i] * b
        return np.clip(canvas, 0, 1)


def _fg_lut():
    x = np.arange(256, dtype=np.float32) / 255
    y = x ** 0.95  # lift shadows a touch
    lut = np.stack([np.clip(y * 1.035, 0, 1), y, np.clip(y * 0.965, 0, 1)], axis=-1) * 255
    return lut.astype(np.uint8).reshape(256, 1, 3)


def enhance(src, out, W, H, fps=30, dur=None, blur=True, cozy=True, strength=1.0, crf=16, log=None, segmenter=None):
    log = log or (lambda m, f=None: None)
    seg = segmenter or (Segmenter() if (blur or cozy) else None)
    use_seg = bool(seg) and (segmenter is not None or seg.ok)
    W2, H2 = W // 2, H // 2
    SW = 256
    SH = int(round(SW * H / W / 2)) * 2
    sigma = 7.0 * strength
    lights = Lights(W2, H2) if (cozy and use_seg) else None
    yy, xx = np.mgrid[0:H2, 0:W2].astype(np.float32)
    r2 = ((xx - W2 / 2) / (W2 / 2)) ** 2 + ((yy - H2 / 2) / (H2 / 2)) ** 2
    vign = (1 - 0.22 * np.clip(r2, 0, 1.6))[..., None].astype(np.float32)
    tint = np.array([1.10, 0.98, 0.82], np.float32)
    lift = np.array([12, 8, 4], np.float32)
    lut = _fg_lut()

    vf = (f"scale={W}:{H}:force_original_aspect_ratio=increase:flags=lanczos,crop={W}:{H},fps={fps},"
          "hqdn3d=2:1.5:4:3,unsharp=5:5:0.6:3:3:0.25,format=rgb24")
    dec = subprocess.Popen(["ffmpeg", "-v", "error", "-i", src, "-an", "-vf", vf, "-f", "rawvideo", "-pix_fmt", "rgb24", "-"],
                           stdout=subprocess.PIPE)
    enc = subprocess.Popen(["ffmpeg", "-y", "-v", "error", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{W}x{H}", "-r", str(fps),
                            "-i", "-", "-c:v", "libx264", "-preset", "veryfast", "-crf", str(crf), "-pix_fmt", "yuv420p",
                            "-g", "60", out], stdin=subprocess.PIPE)
    size, n = W * H * 3, 0
    total = max(int((dur or 0) * fps), 1)
    while True:
        buf = dec.stdout.read(size)
        if len(buf) < size:
            break
        frame = np.frombuffer(buf, np.uint8).reshape(H, W, 3)
        fg = cv2.LUT(frame, lut) if cozy else frame
        if use_seg:
            m = seg(cv2.resize(frame, (SW, SH), interpolation=cv2.INTER_AREA))
            a_half = cv2.resize(m, (W2, H2), interpolation=cv2.INTER_LINEAR)
            small = cv2.resize(frame, (W2, H2), interpolation=cv2.INTER_AREA).astype(np.float32)
            inv = 1.0 - a_half
            # blur only from background pixels so the speaker's colours never bleed into the background
            num = cv2.GaussianBlur(small * inv[..., None], (0, 0), sigma)
            den = cv2.GaussianBlur(inv, (0, 0), sigma)[..., None] + 1e-3
            bg = num / den
            if cozy:
                bg = bg * tint * 0.86 * vign + lift
                L = lights.frame(n / fps) * 1.0 * min(strength, 1.5)
                bg = 255 - (255 - bg) * (1 - L)
            bg_full = cv2.resize(np.clip(bg, 0, 255).astype(np.uint8), (W, H), interpolation=cv2.INTER_LINEAR)
            a_full = cv2.GaussianBlur(cv2.resize(a_half, (W, H), interpolation=cv2.INTER_LINEAR), (0, 0), 1.2)
            res = cv2.blendLinear(fg, bg_full, a_full.astype(np.float32), (1.0 - a_full).astype(np.float32))
        else:
            res = fg
        enc.stdin.write(np.ascontiguousarray(res).tobytes())
        n += 1
        if n % 150 == 0:
            log(f"Improving the picture… {min(99, int(100 * n / total))}%", min(0.99, n / total))
    enc.stdin.close()
    dec.stdout.close()
    if enc.wait() != 0 or n == 0:
        raise RuntimeError("picture upgrade failed")
    dec.wait()
    return out

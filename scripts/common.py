"""Shared helpers: paths, tool lookup, yt-dlp and ffmpeg wrappers."""
import hashlib, json, os, re, shutil, subprocess, sys
from pathlib import Path

ROOT = Path(os.environ.get("CLIP_DESK_HOME", Path.cwd()))
JOBS = ROOT / "jobs"


def tool(name):
    p = shutil.which(name)
    if not p:
        sys.exit(f"{name} not found. Run the setup skill first (it installs ffmpeg and yt-dlp).")
    return p


def run(cmd, check=True, capture=False):
    r = subprocess.run(cmd, check=False, text=True, encoding="utf-8", errors="replace",
                       stdout=subprocess.PIPE if capture else None, stderr=subprocess.PIPE if capture else None)
    if check and r.returncode != 0:
        msg = (r.stderr or "")[-1500:] if capture else ""
        sys.exit(f"command failed ({r.returncode}): {' '.join(map(str, cmd))[:200]}\n{msg}")
    return r


YTDLP_MAX_AGE_DAYS = 30  # YouTube changes often; an older yt-dlp starts failing with 403s or missing formats
_ytdlp_checked = False


def ytdlp_check():
    """Warn once per run when yt-dlp is stale or YouTube has no JavaScript runtime (formats go missing without one)."""
    global _ytdlp_checked
    if _ytdlp_checked:
        return
    _ytdlp_checked = True
    import datetime, importlib.util
    ver = None
    try:
        from yt_dlp.version import __version__ as ver
    except Exception:
        r = subprocess.run([tool("yt-dlp"), "--version"], text=True, capture_output=True)
        ver = r.stdout.strip()
    m = re.match(r"(\d{4})\.(\d{1,2})\.(\d{1,2})", ver or "")
    if m:
        age = (datetime.date.today() - datetime.date(*map(int, m.groups()))).days
        if age > YTDLP_MAX_AGE_DAYS:
            print(f"warning: yt-dlp {ver} is {age} days old. Update it: python -m pip install -U \"yt-dlp[default]\"",
                  file=sys.stderr)
    if not importlib.util.find_spec("yt_dlp_ejs") and importlib.util.find_spec("yt_dlp"):
        print("warning: yt-dlp-ejs is missing, YouTube may fail. Install: python -m pip install -U \"yt-dlp[default]\"",
              file=sys.stderr)
    if not js_runtime():
        print("warning: no JavaScript runtime (deno, node or bun) found; YouTube downloads may fail or miss formats. "
              "Run the setup skill to install deno.", file=sys.stderr)


def js_runtime():
    """yt-dlp needs a JS runtime for full YouTube support and only enables deno by default.
    Returns extra args: [] for deno (default), ["--js-runtimes", "node"] / bun as fallback, None when there is none."""
    if shutil.which("deno"):
        return []
    for name in ("node", "bun"):
        if shutil.which(name):
            return ["--js-runtimes", name]
    return None


def ytdlp_base():
    import importlib.util
    ytdlp_check()
    exe = [sys.executable, "-m", "yt_dlp"] if importlib.util.find_spec("yt_dlp") else [tool("yt-dlp")]
    base = exe + ["--no-warnings", "--no-progress"] + (js_runtime() or [])
    if sys.platform == "win32":
        base += ["--compat-options", "no-certifi"]  # use the Windows certificate store
    return base


def ytdlp_json(url, extra=()):
    r = run(ytdlp_base() + ["-J", *extra, url], capture=True)
    return json.loads(r.stdout)


def is_url(s):
    return bool(re.match(r"https?://", s))


def job_dir(src):
    key = hashlib.sha1(src.encode()).hexdigest()[:8]
    stem = re.sub(r"[^a-z0-9]+", "-", Path(src).stem.lower() if not is_url(src) else src.split("v=")[-1].split("/")[-1].lower())[:24].strip("-")
    d = JOBS / f"{stem or 'job'}-{key}"
    d.mkdir(parents=True, exist_ok=True)
    return d


def ffprobe(path):
    r = run([tool("ffprobe"), "-v", "error", "-show_entries", "format=duration:stream=codec_type,width,height,r_frame_rate",
             "-of", "json", str(path)], capture=True)
    return json.loads(r.stdout)


def save_json(path, obj):
    Path(path).write_text(json.dumps(obj, ensure_ascii=False, indent=1), encoding="utf-8")


def load_json(path):
    return json.loads(Path(path).read_text(encoding="utf-8"))


# --- clip sources -----------------------------------------------------------------------------------------------
# moments.py downloads only the audio of a URL, scores it, then downloads just the picked windows in 1080p
# ("sections"). Each section records `offset`: the time in the original video at the section's t=0, measured by
# matching its audio against the full audio track (yt-dlp cuts at keyframes, so the requested start is only a guess).

SECTION_PAD = 8.0        # seconds of extra video on each side of a pick, so small --start/--end tweaks still fit
VIDEO_FORMAT = "bv*[height<=1080][ext=mp4]+ba[ext=m4a]/b[height<=1080]/b"


def _pcm(path, start=None, secs=None, sr=16000):
    import numpy as np
    cmd = [tool("ffmpeg"), "-v", "error"] + (["-ss", f"{start:.3f}"] if start else []) + ["-i", str(path)]
    cmd += (["-t", f"{secs:.3f}"] if secs else []) + ["-vn", "-ac", "1", "-ar", str(sr), "-f", "s16le", "-"]
    r = subprocess.run(cmd, capture_output=True)
    return np.frombuffer(r.stdout, dtype=np.int16).astype(np.float32) / 32768


def align_offset(section, full_wav, guess, search=12.0, probe=20.0, sr=16000):
    """Where (in seconds of the original) the section's t=0 sits, by cross-correlating its first `probe` seconds of
    audio against the full 16 kHz wav around `guess`. Returns (offset, confidence 0..1)."""
    import numpy as np, wave
    with wave.open(str(full_wav)) as w:
        a0 = max(0, int((guess - search) * sr))
        w.setpos(min(a0, w.getnframes()))
        ref = np.frombuffer(w.readframes(int((2 * search + probe) * sr)), dtype=np.int16).astype(np.float32) / 32768
    sig = _pcm(section, secs=probe, sr=sr)
    if len(sig) < sr * 2 or len(ref) < len(sig):
        return guess, 0.0
    n = 1 << int(np.ceil(np.log2(len(ref) + len(sig))))
    corr = np.fft.irfft(np.fft.rfft(ref, n) * np.conj(np.fft.rfft(sig, n)), n)[: len(ref) - len(sig) + 1]
    k = int(np.argmax(corr))
    seg = ref[k:k + len(sig)]
    conf = float(corr[k] / (np.linalg.norm(seg) * np.linalg.norm(sig) + 1e-9))
    return a0 / sr + k / sr, max(0.0, min(1.0, conf))


def download_section(url, d, s0, e0, name=None):
    """Download [s0 - pad, e0 + pad] of a URL in 1080p and align it. Returns a section dict."""
    a, b = max(0.0, s0 - SECTION_PAD), e0 + SECTION_PAD
    out = d / (name or f"src_{int(a)}_{int(b)}.mp4")
    if not out.exists():
        run(ytdlp_base() + ["-f", VIDEO_FORMAT, "--merge-output-format", "mp4", "--download-sections", f"*{a:.2f}-{b:.2f}",
                            "-o", str(out), url])
    dur = float(ffprobe(out)["format"]["duration"])
    off, conf = (a, 0.0)
    if (d / "audio.wav").exists():
        off, conf = align_offset(out, d / "audio.wav", a)
        if conf < 0.5:  # silence or music-only: trust yt-dlp's cut point
            print(f"note: could not confirm the cut point of {out.name} from audio (match {conf:.2f}), using {a:.2f}s")
            off = a
    return {"file": str(out), "offset": round(off, 3), "start": round(off, 3), "end": round(off + dur, 3), "align": round(conf, 2)}


def clip_source(d, c, s0, e0):
    """Local file + offset that covers [s0, e0] (original-video seconds) for a job's candidates.json `c`.
    Uses a downloaded section if one covers the range, otherwise downloads it now (e.g. after --start/--end edits).
    Returns (path, offset): use s0 - offset and e0 - offset as times inside the file."""
    d = Path(d)
    for s in c.get("sections") or []:
        if s["start"] <= s0 + 0.05 and s["end"] >= e0 - 0.05:
            return s["file"], s["offset"]
    if c.get("source") and Path(c["source"]).exists():  # full local file or full download
        return c["source"], 0.0
    url = (c.get("info") or {}).get("webpage_url")
    if not url or not is_url(url):
        sys.exit(f"no video covers {s0:.1f}-{e0:.1f}s and there is no source URL to download it from")
    print(f"downloading {s0:.1f}-{e0:.1f}s in 1080p...")
    s = download_section(url, d, s0, e0)
    c.setdefault("sections", []).append(s)
    save_json(d / "candidates.json", c)
    return s["file"], s["offset"]

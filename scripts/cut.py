"""Cut one candidate into a finished vertical clip.

1080x1920, 30 fps, word-by-word burned captions (slurs and swears masked), hook box in the first seconds,
loudness normalised to -14 LUFS. Writes jobs/<id>/edits/clip_<n>.mp4 + .json (metadata for check.py).

usage: python cut.py jobs/<id> --pick 1 [--layout fill|blur|facecam|react] [--hook "TEXT"]
                     [--cam auto|x:y:w:h] [--title "TEXT" --title-style box|outline --title-secs 0] [--captions word|bubble|none]
"""
import argparse, subprocess, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent))
from common import load_json, run, save_json, tool

W, H = 1080, 1920


def ts(t):
    t = max(0, t); h = int(t // 3600); m = int(t % 3600 // 60); s = t % 60
    return f"{h}:{m:02d}:{s:05.2f}"


import re as _re
_SLURS = _re.compile(r"\b(nigg\w*|n[i1]gg?a\w*|f[a@]gg?\w*|retard\w*|tranny\w*|chink\w*|spic\w*|kike\w*)\b", _re.I)


_SWEARS = _re.compile(r"\b(fuck\w*|motherfuck\w*|shit\w*|bitch\w*|cunt\w*|dick\w*|pussy\w*|asshole\w*|bastard\w*|whore\w*|slut\w*)\b", _re.I)


def _mask(m):
    w = m.group(0)
    return w[0] + '*' * (len(w) - 1)


def clean(s, profanity=False):
    """Slurs are always masked (n-word -> n****); hard swears too unless profanity=True."""
    s = _SLURS.sub(_mask, s)
    return s if profanity else _SWEARS.sub(_mask, s)


def esc(s):
    return s.replace("\\", "").replace("{", "(").replace("}", ")").replace("\n", " ")


def wrap(text, width):
    lines, cur = [], ''
    for wd in text.split():
        if cur and len(cur) + 1 + len(wd) > width:
            lines.append(cur); cur = wd
        else:
            cur = (cur + ' ' + wd).strip()
    return lines + ([cur] if cur else [])


# Caption colour candidates (RGB). The one with the best contrast against the scene behind the captions wins.
CAP_PALETTE = [("white", (255, 255, 255)), ("yellow", (255, 230, 0)), ("cyan", (0, 229, 255)),
               ("lime", (120, 255, 60)), ("orange", (255, 150, 0)), ("pink", (255, 105, 180)), ("black", (0, 0, 0))]


def _lum(rgb):
    def f(c):
        c /= 255
        return c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4
    r, g, b = (f(c) for c in rgb)
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def _contrast(a, b):
    la, lb = sorted((_lum(a), _lum(b)), reverse=True)
    return (la + 0.05) / (lb + 0.05)


def pick_caption_colors(video, s0, e0, y0=0.55, y1=0.85, n=8):
    """Sample the scene where the captions sit (y0..y1 of the source frame) and pick a text colour.
    Returns (name, text_rgb, outline_rgb). Scores each candidate by its WORST contrast over the sampled frames
    (so one bright flash doesn't wash it out) and prefers white/yellow on ties. Dark text gets a white outline."""
    try:
        import cv2
        cap = cv2.VideoCapture(str(video))
        fps = cap.get(cv2.CAP_PROP_FPS) or 30
        patches = []
        for i in range(n):
            cap.set(cv2.CAP_PROP_POS_FRAMES, int((s0 + (e0 - s0) * (i + 0.5) / n) * fps))
            ok, fr = cap.read()
            if ok:
                h = fr.shape[0]
                band = fr[int(h * y0):int(h * y1)]
                b, g, r = band.reshape(-1, 3).mean(0)
                patches.append((r, g, b))
        cap.release()
    except Exception:
        patches = []
    if not patches:
        return "white", (255, 255, 255), (0, 0, 0)
    best = None
    for i, (name, rgb) in enumerate(CAP_PALETTE):
        score = min(_contrast(rgb, p) for p in patches) - i * 0.15  # small bias toward the front of the list
        if best is None or score > best[0]:
            best = (score, name, rgb)
    _, name, rgb = best
    return name, rgb, ((255, 255, 255) if name == "black" else (0, 0, 0))


def _ass_rgb(rgb):
    return "&H00%02X%02X%02X" % (rgb[2], rgb[1], rgb[0])


def build_ass(words, s0, e0, hook, cap_y, title=None, caps='word', profanity=False, colors=None):
    txt_c, out_c = (colors[1], colors[2]) if colors else ((255, 255, 255), (0, 0, 0))
    hl_c = "&H0000E5FF" if txt_c != (255, 230, 0) else "&H00FFFFFF"  # highlight: yellow, or white if text is yellow
    hdr = f"""[Script Info]
ScriptType: v4.00+
PlayResX: {W}
PlayResY: {H}
WrapStyle: 0

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Cap,Arial Black,92,{_ass_rgb(txt_c)},&H0000E5FF,{_ass_rgb(out_c)},&H64000000,-1,0,0,0,100,100,0,0,1,7,3,5,60,60,0,1
Style: Hook,Arial Black,68,&H00000000,&H00000000,&H00FFFFFF,&H00FFFFFF,-1,0,0,0,100,100,0,0,3,18,0,8,70,70,170,1
Style: TitleBox,Arial Black,66,&H00000000,&H00000000,&H00FFFFFF,&H00FFFFFF,-1,0,0,0,100,100,0,0,1,0,0,5,40,40,0,1
Style: TitleOut,Arial Black,80,&H00FFFFFF,&H00FFFFFF,&H00000000,&H64000000,-1,0,0,0,100,100,0,0,1,9,2,8,50,50,0,1
Style: Bubble,Arial Black,72,{_ass_rgb(txt_c)},{_ass_rgb(txt_c)},{_ass_rgb(out_c)},&H80000000,0,0,0,0,100,100,0,0,1,8,3,5,60,60,0,1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""
    ev = []
    ws = [dict(w, w=clean(w["w"], profanity)) for w in words if s0 <= w["s"] < e0 and w["w"]]
    # groups of up to 3 words, break on punctuation or pauses
    groups, cur = [], []
    for w in ws:
        if cur and (len(cur) == 3 or w["s"] - cur[-1]["e"] > 0.6 or cur[-1]["w"][-1:] in ".?!,"):
            groups.append(cur); cur = []
        cur.append(w)
    if cur:
        groups.append(cur)
    hook_end = 2.6 if hook else 0
    for gi, g in enumerate(groups):
        g_end = groups[gi + 1][0]["s"] if gi + 1 < len(groups) else g[-1]["e"] + 0.4
        g_end = min(g_end, g[-1]["e"] + 0.8)
        for k, w in enumerate(g):
            a = w["s"] - s0; b = (g[k + 1]["s"] - s0) if k + 1 < len(g) else g_end - s0
            if b <= a:
                continue
            parts = []
            for j, x in enumerate(g):
                t = esc(x["w"].upper())
                parts.append("{\\c" + hl_c + "&}" + t + "{\\c" + _ass_rgb(txt_c) + "&}" if j == k else t)
            pop = "{\\fscx112\\fscy112\\t(0,90,\\fscx100\\fscy100)}" if k == 0 else ""
            if caps == 'bubble':
                if k == 0:
                    txt = esc(' '.join(x['w'] for x in g)).strip()
                    txt = txt[:1].upper() + txt[1:]
                    ev.append(f"Dialogue: 0,{ts(a)},{ts(g_end - s0)},Bubble,,0,0,0,,{{\\pos({W // 2},{cap_y})}}{pop}{txt}")
                continue
            ev.append(f"Dialogue: 0,{ts(a)},{ts(b)},Cap,,0,0,0,,{{\\pos({W // 2},{cap_y})}}{pop}{' '.join(parts)}")
    if title:  # reaction title: (style, text, y, seconds)
        st, text, ty, secs = title
        end = (e0 - s0) if secs <= 0 else secs
        lines = wrap(esc(text), 26 if st == 'box' else 24)
        body = '\\N'.join(lines)
        if st == 'box':
            ev.append(f"Dialogue: 2,{ts(0)},{ts(end)},TitleBox,,0,0,0,,{{\\pos({W // 2},{ty})}}{body}")
        else:
            ev.append(f"Dialogue: 2,{ts(0)},{ts(end)},TitleOut,,0,0,0,,{{\\pos({W // 2},{ty})\\an8}}{body}")
        hook = ''
    if hook:
        ev.append(f"Dialogue: 1,{ts(0)},{ts(hook_end)},Hook,,0,0,0,,{{\\fad(0,180)\\fscx92\\fscy92\\t(0,120,\\fscx100\\fscy100)}}{esc(hook)}")
    return hdr + "\n".join(ev) + "\n"


CAP_Y = {"fill": 1380, "blur": 1460, "facecam": 1120, "react": 1560}
TOP = 730  # react layout: face panel height = seam y (even)
GAME_H = H - TOP  # 1190


def even(n):
    return int(n) // 2 * 2


COLD_OPEN = (0.6, 1.6)  # seconds before / after the peak shown first, as a teaser
COLD_MIN_LEAD = 5.0     # only when the peak is at least this far into the clip (else it is already the opening)
GAP_MIN = 0.8           # a pause between words longer than this ...
GAP_KEEP = 0.2          # ... keeps this much on each side; the rest is cut if it is also quiet


def plan_segments(words, s0, e0, peak=None, quiet=None, cold_open=True, trim=True):
    """Source time ranges [(a, b), ...] in play order: optional cold open, then [s0, e0] minus quiet pauses.
    quiet(a, b) -> True when that stretch of audio is quiet (no game action); None = treat every pause as quiet."""
    segs = []
    if cold_open and peak is not None and peak - s0 >= COLD_MIN_LEAD and peak + COLD_OPEN[1] <= e0:
        segs.append((round(peak - COLD_OPEN[0], 2), round(peak + COLD_OPEN[1], 2)))
    body, cur = [], s0
    ws = sorted((w for w in words if s0 <= w["s"] < e0), key=lambda w: w["s"])
    if trim:
        for x, y in zip(ws, ws[1:]):
            g0, g1 = x["e"] + GAP_KEEP, y["s"] - GAP_KEEP
            if y["s"] - x["e"] > GAP_MIN and g1 > g0 and (quiet is None or quiet(g0, g1)):
                if g0 > cur:
                    body.append((cur, g0))
                cur = g1
    body.append((cur, e0))
    segs += [(round(a, 2), round(b, 2)) for a, b in body if b - a > 0.05]
    return segs


def remap_words(words, segs):
    """Words on the output timeline (a word inside the cold open appears twice)."""
    out, off = [], 0.0
    for a, b in segs:
        for w in words:
            if a <= w["s"] < b:
                out.append(dict(w, s=off + w["s"] - a, e=off + min(w["e"], b) - a))
        off += b - a
    return out


def quiet_fn(wav, margin_db=6.0):
    """quiet(a, b): mean level of [a, b] is margin_db below the clip's typical level. Needs the job's audio.wav."""
    import wave, numpy as np
    try:
        with wave.open(str(wav)) as w:
            sr = w.getframerate()
            x = np.frombuffer(w.readframes(w.getnframes()), dtype=np.int16).astype(np.float32) / 32768
    except Exception:
        return None
    db = lambda a, b: 20 * np.log10(np.sqrt((x[int(a * sr):int(b * sr)] ** 2).mean() + 1e-9))
    ref = {}

    def quiet(a, b):
        if "v" not in ref:  # median 1 s level around the clip, computed once
            c = (a + b) / 2
            ref["v"] = float(np.median([db(t, t + 1) for t in np.arange(max(0, c - 30), c + 30, 1.0)]))
        return db(a, b) < ref["v"] - margin_db
    return quiet


def video_filter(layout, cam, ass, band=None, cam_side='right', src=None, game_x=None, face_expr=None):
    """Layout + burned-caption filter graph ending in [vo]. Reused by translate.py."""
    if layout == "fill":
        v = f"[0:v]scale=-2:{H},crop={W}:{H}[v]"
    elif layout == "blur":
        v = (f"[0:v]split[a][b];[a]scale=-2:{H},crop={W}:{H},boxblur=24:2,eq=brightness=-0.08[bg];"
             f"[b]scale={W}:-2[fg];[bg][fg]overlay=(W-w)/2:(H-h)/2-80[v]")
    elif layout == 'react':
        sw, sh = src
        if face_expr:  # tracked face crop (no cam frame)
            cw, chh, ex, ey = face_expr
            top = f"crop={cw}:{chh}:{ex}:{ey}"
        else:
            x, y, w, h = map(float, cam.split(':'))
            cw, chh = even(sw * w), even(sh * h)
            top = f"crop={cw}:{chh}:{even(sw * x)}:{even(sh * y)}"
        gw = even(sw * GAME_H / sh) if sw * GAME_H / sh >= W else W
        gx = game_x if game_x is not None else ((gw - W) if cam_side == 'left' else 0)
        v = (f"[0:v]split[a][b];[a]{top},scale={W}:{TOP}:force_original_aspect_ratio=increase,crop={W}:{TOP},setsar=1[cam];"
             f"[b]scale={gw}:{GAME_H},crop={W}:{GAME_H}:{even(gx)}:0,setsar=1[game];[cam][game]vstack[v]")
        if band:
            y0, bh, secs = band
            en = f":enable='lte(t,{secs})'" if secs > 0 else ''
            v = v[:-3] + f"[v0];[v0]drawbox=x=0:y={y0}:w=iw:h={bh}:color=white@1:t=fill{en}[v]"
    else:
        x, y, w, h = map(float, cam.split(":"))
        v = (f"[0:v]split[a][b];[a]crop=iw*{w}:ih*{h}:iw*{x}:ih*{y},scale={W}:{int(H * 0.38)}:force_original_aspect_ratio=increase,"
             f"crop={W}:{int(H * 0.38)}[cam];[b]scale=-2:{H - int(H * 0.38)},crop={W}:{H - int(H * 0.38)}[game];[cam][game]vstack[v]")
    sub = str(ass).replace("\\", "/").replace(":", "\\:")
    return v + f";[v]fps=30,subtitles='{sub}'[vo]"


def game_offset(video, s0, e0, src, cam_box):
    """Pick the x offset of the 1080-wide game crop that avoids static overlays (viewer counters,
    alerts, chat boxes) and the webcam. Static = pixels that barely change across sampled frames
    but carry edges (text/graphics)."""
    try:
        import cv2, numpy as np
    except ImportError:
        return None
    sw, sh = src
    gw = even(sw * GAME_H / sh)
    if gw <= W:
        return 0
    cap = cv2.VideoCapture(str(video)); frames = []
    for k in range(12):
        cap.set(cv2.CAP_PROP_POS_MSEC, (s0 + (e0 - s0) * (k + 0.5) / 12) * 1000)
        ok, f = cap.read()
        if ok:
            frames.append(cv2.resize(cv2.cvtColor(f, cv2.COLOR_BGR2GRAY), (gw, GAME_H)).astype(np.float32))
    cap.release()
    if len(frames) < 4:
        return None
    st = np.stack(frames)
    std = st.std(0); med = np.median(st, 0)
    edges = cv2.Canny(med.astype(np.uint8), 60, 160) > 0
    bad = (std < 6) & cv2.dilate(edges.astype(np.uint8), np.ones((9, 9), np.uint8)).astype(bool)
    x, y, w, h = cam_box  # the cam itself also counts as overlay
    bad[int(y * GAME_H):int((y + h) * GAME_H), int(x * gw):int((x + w) * gw)] = True
    col = bad.sum(0).astype(np.float64); cs = np.concatenate([[0], np.cumsum(col)])
    best, bx = None, 0
    camcols = np.zeros(gw); camcols[int(x * gw):int((x + w) * gw)] = 1; cc = np.concatenate([[0], np.cumsum(camcols)])
    for ox in range(0, gw - W + 1, 8):
        # never show the cam twice; otherwise stay near the centre (game subtitles and action sit there),
        # moving off-centre only when that clearly removes a static overlay (counters, alerts, chat)
        if cc[ox + W] - cc[ox] > 0 and (cc[-1] < gw - W):
            continue
        cost = (cs[ox + W] - cs[ox]) * 0.2 + abs(ox - (gw - W) / 2) * GAME_H * 0.05
        if best is None or cost < best:
            best, bx = cost, ox
    return bx


_NVENC_OK = None


def nvenc_works():
    """True if ffmpeg can really open h264_nvenc (an old driver fails even though the encoder is listed)."""
    global _NVENC_OK
    if _NVENC_OK is None:
        r = subprocess.run([tool("ffmpeg"), "-v", "error", "-f", "lavfi", "-i", "color=black:s=256x256:d=0.1",
                            "-c:v", "h264_nvenc", "-f", "null", "-"], capture_output=True)
        _NVENC_OK = r.returncode == 0
        if not _NVENC_OK:
            print("h264_nvenc unavailable (driver too old for this ffmpeg), using libx264")
    return _NVENC_OK


def venc():
    """Video encoder args. CLIP_DESK_ENCODER=h264_nvenc uses the NVIDIA hardware encoder (Turing and newer)."""
    import os
    if os.environ.get("CLIP_DESK_ENCODER", "").lower() == "h264_nvenc" and nvenc_works():
        return ["-c:v", "h264_nvenc", "-preset", "p5", "-rc", "vbr", "-cq", "21", "-b:v", "0"]
    return ["-c:v", "libx264", "-preset", "medium", "-crf", "20"]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("job"); ap.add_argument("--pick", type=int, default=1)
    ap.add_argument("--layout", choices=["fill", "blur", "facecam", "react"], default="blur")
    ap.add_argument("--title", default="", help="reaction title, e.g. 'Speed REALIZED why GTA 6 took 13 YEARS'")
    ap.add_argument("--title-style", choices=["box", "outline"], default="box")
    ap.add_argument("--title-secs", type=float, default=0, help="0 = whole clip")
    ap.add_argument("--captions", choices=["word", "bubble", "none"], default="word")
    ap.add_argument("--hook", default="")
    ap.add_argument("--allow-profanity", action="store_true", help="keep swear words in captions (slurs are always masked)")
    ap.add_argument("--cam", default="auto", help="auto (find the webcam) or x:y:w:h fractions")
    ap.add_argument("--start", type=float); ap.add_argument("--end", type=float)
    ap.add_argument("--peak", type=float, help="the payoff second (source time) for the cold open")
    ap.add_argument("--no-cold-open", action="store_true", help="don't open with the peak moment")
    ap.add_argument("--no-trim", action="store_true", help="keep quiet pauses between words")
    a = ap.parse_args()
    d = Path(a.job); c = load_json(d / "candidates.json")
    pick = next(x for x in c["candidates"] if x["n"] == a.pick)
    s0 = a.start if a.start is not None else pick["start"]; e0 = a.end if a.end is not None else pick["end"]
    words = load_json(d / "transcript.json")
    peak = a.peak if a.peak is not None else (pick.get("peak") if a.start is None else None)
    segs = plan_segments(words, s0, e0, peak=peak, quiet=quiet_fn(d / "audio.wav") if not a.no_trim else None,
                         cold_open=not a.no_cold_open, trim=not a.no_trim)
    total = sum(b - x for x, b in segs)
    print(f"edit: {len(segs)} segment(s), {e0 - s0:.1f}s -> {total:.1f}s" + (" (cold open)" if segs[0][1] <= segs[-1][0] and len(segs) > 1 and segs[0][0] > s0 else ""))
    out = d / "edits"; out.mkdir(exist_ok=True)
    layout, cam, side = a.layout, a.cam, 'right'
    face_expr = None
    cam_real = None
    if layout in ('react', 'facecam') and cam == 'auto':
        from facecam import find_cam
        r = find_cam(c['source'], s0, e0)
        if layout == 'react' and r.get('mode') not in ('cam', 'face'):
            sys.exit(f"skipped: no streamer face over gameplay in this moment ({r.get('mode')}: {r.get('reason', '')}). "
                     "React clips need the game on screen with the cam as a separate box. Pick another moment or stream.")
        if layout == 'react':
            from facecam import has_gameplay, face_crop_expr
            if not has_gameplay(c['source'], s0, e0, r['box']):
                sys.exit("skipped: the area outside the webcam is not gameplay (same scene or no game on screen). "
                         "Pick a moment where GTA 6 is on screen.")
            if r.get('mode') == 'face' and r.get('face_track'):
                from common import ffprobe as _fp
                _vs = [x for x in _fp(c['source'])['streams'] if x.get('codec_type') == 'video'][0]
                from facecam import inner_edges
                sw_, sh_ = int(_vs['width']), int(_vs['height'])
                bnd = inner_edges(c['source'], s0, e0, r['face'], sw_, sh_)
                print(f'facecam: cam borders L{bnd[0]} T{bnd[1]} R{bnd[2]} B{bnd[3]} px')
                fe = face_crop_expr(r['face_track'], sw_, sh_, W, TOP, bounds=bnd)
                face_expr = (fe['w'], fe['h'], fe['x'], fe['y'])
                print(f"facecam: no clean cam frame, tracking the face ({r.get('summary', '')})")
        if r.get('mode') in ('cam', 'face'):
            bx = list(r['box'])
            if r['mode'] == 'face':  # no webcam frame: widen the face crop so it is not a blurry close-up
                cx, cy = bx[0] + bx[2] / 2, bx[1] + bx[3] / 2
                bw, bh = min(1.0, bx[2] * 2.6), min(1.0, bx[3] * 2.2)
                bx = [min(max(0.0, cx - bw / 2), 1 - bw), min(max(0.0, cy - bh / 2), 1 - bh), bw, bh]
            cam = ':'.join(f'{v:.4f}' for v in bx)
            cam_real = list(r['box'])  # un-widened: only the real webcam area is kept out of the game crop
            side = 'left' if r['box'][0] + r['box'][2] / 2 < 0.5 else 'right'
            print(f"facecam: {r.get('mode')} box {cam} ({r.get('summary', '')})")
        else:
            print(f"facecam: no stable face found ({r.get('reason', '')}), using the blur layout")
            layout = 'blur'
    elif layout in ('react', 'facecam') and cam != 'auto':
        side = 'left' if float(cam.split(':')[0]) + float(cam.split(':')[2]) / 2 < 0.5 else 'right'
    cap_y = CAP_Y[layout]
    title, band = None, None
    if a.title and layout == 'react':
        n = len(wrap(a.title, 26 if a.title_style == 'box' else 24))
        if a.title_style == 'box':
            bh = n * 78 + 44
            band = (TOP - bh // 2, bh, a.title_secs)
            title = ('box', a.title, TOP, a.title_secs)
        else:
            title = ('outline', a.title, TOP + 40, a.title_secs)
    elif a.title:  # full-frame layouts (IRL / Just Chatting): context line near the top
        title = ('outline', a.title, 230, a.title_secs)
    ass = out / f"clip_{a.pick}.ass"
    caps = a.captions
    cap_words = words if caps != 'none' else []
    ccol = pick_caption_colors(c["source"], s0, e0) if caps != 'none' else None
    if ccol:
        print(f"captions: {ccol[0]} text for this scene")
    ass.write_text(build_ass(remap_words(cap_words, segs), 0, total, a.hook, cap_y, title=title, caps=caps, profanity=a.allow_profanity, colors=ccol), encoding="utf-8")
    src = None; gx = None
    if layout == 'react':
        from common import ffprobe
        vs = [x for x in ffprobe(c['source'])['streams'] if x.get('codec_type') == 'video'][0]
        src = (int(vs['width']), int(vs['height']))
        gx = game_offset(c['source'], s0, e0, src, cam_real or [float(t) for t in cam.split(':')])
    v = video_filter(layout, cam, ass, band=band, cam_side=side, src=src, game_x=gx, face_expr=face_expr)
    # cut the segments out of [s0, e0] (input timestamps start at 0 = s0) and join them before the layout
    parts = "".join(f"[0:v]trim={x - s0:.3f}:{b - s0:.3f},setpts=PTS-STARTPTS[v{i}];"
                    f"[0:a]atrim={x - s0:.3f}:{b - s0:.3f},asetpts=PTS-STARTPTS[a{i}];" for i, (x, b) in enumerate(segs))
    joins = "".join(f"[v{i}][a{i}]" for i in range(len(segs)))
    v = (parts + f"{joins}concat=n={len(segs)}:v=1:a=1[cv][ca];[ca]loudnorm=I=-14:TP=-1.5:LRA=11[ao];"
         + v.replace("[0:v]", "[cv]", 1))
    mp4 = out / f"clip_{a.pick}.mp4"
    run([tool("ffmpeg"), "-y", "-v", "error", "-ss", f"{s0:.2f}", "-to", f"{e0:.2f}", "-i", c["source"],
         "-filter_complex", v, "-map", "[vo]", "-map", "[ao]",
         *venc(), "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "160k",
         "-ar", "48000", "-movflags", "+faststart", str(mp4)])
    info = c.get("info", {})
    save_json(out / f"clip_{a.pick}.json", {"file": str(mp4), "start": s0, "end": e0, "segments": segs, "layout": layout, "hook": a.hook or a.title, "title": a.title, "cam": cam,
                                            "source_url": info.get("webpage_url"), "source_title": info.get("title"),
                                            "source_channel": info.get("channel") or info.get("uploader"),
                                            "source_handle": info.get("uploader_id")})
    print(mp4)


if __name__ == "__main__":
    main()

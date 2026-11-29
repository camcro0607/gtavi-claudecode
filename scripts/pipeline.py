"""Headless clip pipeline. One source in, review-queue entries out. No human step until 06-review.

usage:
  python pipeline.py run [--overnight] [--ignore-window] [--ignore-idle] [--max-jobs N]   discover, then process what is new
  python pipeline.py source <url-or-file> --login <allowlisted login> [--start-min N]       run one source through every stage
  python pipeline.py live <login> [--minutes 90]                                            record live, then process the spike clips
  python pipeline.py status
  python pipeline.py picks                                                                  jobs waiting for hand picks
  python pipeline.py cut <job>                                                              cut/gate/queue a job's picks.json

Hand-pick mode (config "pick": {"mode": "hand"}): stages stop after 02-moments. Read jobs/<job>/candidates.md,
write jobs/<job>/picks.json, then run `pipeline.py cut <job>`. picks.json:
  {"picks": [{"n": 3, "start": 812.4, "end": 834.0, "peak": 829, "context": "on-screen line, no emoji",
              "title": "post title, 1-2 emoji ok", "why": "reason",
              "layout": "fill", "hashtags": ["#kaicenat"]}],   (layout/hashtags optional: IRL clips, no #gta6)
   "rejected": [{"n": 1, "why": "reason"}]}
start/end/peak are optional (default: the candidate's window and peak).

Stages write a manifest to NN-stage/output/<job>.json and later stages read it, so a crashed or interrupted
run resumes where it stopped. See CLAUDE.md and each stage's CONTEXT.md.
"""
import argparse, json, os, subprocess, sys, time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
import desk, llm, pick
from common import is_url, load_json, save_json, ytdlp_base, ytdlp_json

SCRIPTS = Path(__file__).parent


def py(script, *args, timeout=3600, env=None):
    r = subprocess.run([sys.executable, str(SCRIPTS / script), *map(str, args)], text=True, encoding="utf-8",
                       errors="replace", capture_output=True, timeout=timeout, cwd=str(desk.root()),
                       env={**os.environ, **env} if env else None)
    return r.returncode, (r.stdout or ""), (r.stderr or "")


def say(msg):
    print(time.strftime("%H:%M:%S ") + msg, flush=True)


# ---------- 01 discover ----------
def vod_list(login, n, url=None):
    """Newest videos of a creator. url: the allowlist entry's "videos" page (e.g. a YouTube @channel/videos); default Twitch past broadcasts."""
    url = url or f"https://www.twitch.tv/{login}/videos?filter=archives&sort=time"
    try:
        info = ytdlp_json(url, ["--flat-playlist", "--playlist-end", str(n)])
    except BaseException as ex:  # common.run() exits on failure
        say(f"discover: could not list VODs for {login}: {ex}")
        return []
    return [{"id": e.get("id"), "url": e.get("url") or e.get("webpage_url"), "title": e.get("title") or "",
             "duration": e.get("duration"), "timestamp": e.get("timestamp")} for e in info.get("entries") or [] if e]


def topic_ok(title, kws):
    return not kws or any(k.lower() in title.lower() for k in kws)


def vod_games(url):
    """Twitch game chapters of a VOD (e.g. 'Grand Theft Auto VI'); streamers rarely put the game in the title."""
    try:
        info = ytdlp_json(url, ["--skip-download", "--no-playlist"])
    except BaseException:
        return []
    return [c.get("title") or "" for c in info.get("chapters") or []]


def discover(cfg):
    """Return work items [{login, entry, vod_id, url, title, start_min}] for the next chunk of each fresh VOD."""
    st = desk.load_state()
    lim = cfg["limits"]
    items = []
    for entry in cfg["allowlist"]:
        kws = entry["topics"] if "topics" in entry else cfg["topic_keywords"]  # per-creator override; [] = any game
        for v in vod_list(entry["login"], lim["vods_per_streamer"], entry.get("videos")):
            if not v["url"]:
                continue
            if not topic_ok(v["title"], kws) and not topic_ok(" ".join(vod_games(v["url"])), kws):
                continue
            if v["timestamp"] and time.time() - v["timestamp"] > lim["max_age_hours"] * 3600:
                continue
            rec = st["vods"].setdefault(v["id"], {"chunks_done": 0})
            chunk = lim["chunk_minutes"]
            start = rec["chunks_done"] * chunk
            if rec["chunks_done"] >= lim["max_chunks_per_vod"] or (v["duration"] and start >= v["duration"]):
                continue
            items.append({"login": entry["login"], "vod_id": v["id"], "url": v["url"], "title": v["title"], "start_min": start})
    desk.save_state(st)
    desk.write_manifest("01-discover", time.strftime("%Y%m%d-%H%M"), {"items": items})
    return items


# ---------- one source through stages 02-06 ----------
def process_source(src, login, cfg, start_min=0, llm_on=True):
    entry = desk.allow_entry(cfg, login)
    if not entry:
        say(f"REFUSED: {login!r} is not on the allowlist (config/desk.json). Nothing downloaded.")
        return []
    lim = cfg["limits"]
    # 02 moments
    args = [src, "--top", lim["moments_top"], "--max-minutes", lim["chunk_minutes"],
            "--min", lim["clip_min_seconds"], "--max", lim["clip_max_seconds"]]
    if start_min:
        args += ["--start-min", start_min]
    for attempt in (1, 2, 3):  # whisper can die natively (0xC0000409, no traceback), on GPU and now and then on CPU; retry on CPU. Download + audio are cached.
        rc, out, err = py("moments.py", *args, env={"CUDA_VISIBLE_DEVICES": ""} if attempt >= 2 else None)
        job = next((ln.split("job:", 1)[1].strip() for ln in out.splitlines() if ln.startswith("job:")), None)
        if rc == 0 and job:
            break
        say(f"moments failed for {src} (exit {rc}, try {attempt}/3): {(err or out)[-300:]}")
    else:
        return []
    key = Path(job).name
    c = load_json(Path(job) / "candidates.json")
    desk.write_manifest("02-moments", key, {"job": job, "source": src, "login": entry["login"], "start_min": start_min,
                                           "candidates": len(c["candidates"]), "signals": c["signals"]})
    # the channel in the metadata must match the allowlist entry (guards against a wrong URL for a login)
    info = c.get("info") or {}
    chan = info.get("channel") or info.get("uploader") or ""
    # a display name can differ from the handle (YouTube "42 LIVE" is @42ceo); the handle is unique, so either may match
    if chan and not desk.allow_entry(cfg, chan) and not desk.allow_entry(cfg, info.get("uploader_id") or ""):
        say(f"REFUSED: source channel {chan!r} is not on the allowlist.")
        return []
    return pick_and_cut(Path(job), key, c, entry, cfg, llm_on)


def hand_picks(job, c, entry):
    """Picks from jobs/<job>/picks.json (written by a person or Claude), in the pipeline's pick format."""
    js = load_json(job / "picks.json")
    by_n = {x["n"]: x for x in c["candidates"]}
    out = []
    for h in js.get("picks") or []:
        cand = by_n.get(h.get("n"))
        if not cand:
            say(f"  picks.json: candidate {h.get('n')} does not exist, skipped")
            continue
        post = (h.get("title") or "").strip()
        ent = dict(entry, hashtags=h["hashtags"]) if h.get("hashtags") is not None else entry  # e.g. no #gta6 on Just Chatting
        out.append({"n": cand["n"], "title": (h.get("context") or "").strip(), "post_title": post,
                    "caption": pick.build_caption(post, ent, entry["login"]),
                    "why": [h.get("why") or "hand pick"] + cand["why"],
                    "start": h.get("start"), "end": h.get("end"), "peak": h.get("peak"),
                    "layout": h.get("layout"), "hashtags": h.get("hashtags")})
    return out


def pick_and_cut(job, key, c, entry, cfg, llm_on=True):
    lim = cfg["limits"]
    # 03 pick
    if cfg["pick"]["mode"] == "hand":
        if not (job / "picks.json").exists():
            desk.write_manifest("03-pick", key, {"job": str(job), "by": "hand", "waiting": True})
            say(f"{key}: {len(c['candidates'])} candidates, waiting for hand picks ({job / 'candidates.md'})")
            return []
        picks, how = hand_picks(job, c, entry), "hand"
    else:
        lcfg = cfg["llm"]
        call = (lambda s, u: llm.chat_json(lcfg, s, u)) if llm_on and lcfg["backend"] == "ollama" and llm.available(lcfg) else None
        picks, how = pick.select(c["candidates"], entry, entry["login"], cfg, limit=lim["picks_per_chunk"], llm_call=call)
    desk.write_manifest("03-pick", key, {"job": str(job), "by": how, "picks": picks})
    say(f"{key}: {len(c['candidates'])} candidates, {len(picks)} picked ({how})")
    # 04 cut + 05 gate + 06 review
    queued = []
    for p in picks:
        item = cut_gate_queue(job, key, p, entry, cfg)
        if item:
            queued.append(item)
    return queued


def cut_gate_queue(job, key, p, entry, cfg):
    cc = cfg["cut"]
    n = p["n"]
    args = [job, "--pick", n, "--layout", p.get("layout") or cc["layout"], "--cam", "auto", "--captions", cc["captions"]]
    if p["title"]:
        args += ["--title", p["title"], "--title-style", cc["title_style"]]
    for k in ("start", "end", "peak"):  # hand picks may tighten the window
        if p.get(k) is not None:
            args += [f"--{k}", p[k]]
    rc, out, err = py("cut.py", *args, timeout=cc["timeout"])
    cid = f"{key}-{n}"
    clip = job / "edits" / f"clip_{n}.mp4"
    if rc != 0 or not clip.exists():
        reason = (err.strip() or out.strip()).splitlines()[-1][:200] if (err.strip() or out.strip()) else "cut failed"
        desk.write_manifest("04-cut", cid, {"clip": None, "skipped": reason})
        say(f"  {cid}: skipped ({reason})")
        return None
    desk.write_manifest("04-cut", cid, {"clip": str(clip), "pick": p})
    # 05 gate
    cap_file = job / "edits" / f"clip_{n}.caption.txt"
    cap_file.write_text(p["caption"], encoding="utf-8")
    cargs = [clip, "--caption", p["caption"], "--max", cfg["limits"]["clip_max_seconds"]]
    rules = entry.get("rules")
    if rules and (desk.root() / rules).exists():
        cargs += ["--campaign", desk.root() / rules]
    rc, out, _ = py("check.py", *cargs)
    meta = load_json(clip.with_suffix(".json"))
    chan_ok = bool(desk.allow_entry(cfg, meta.get("source_channel") or entry["login"]) or desk.allow_entry(cfg, meta.get("source_handle") or ""))
    credit_ok = (entry.get("credit") or "@" + entry["login"]).lower() in p["caption"].lower()
    passed = rc == 0 and chan_ok and credit_ok
    desk.write_manifest("05-gate", cid, {"clip": str(clip), "passed": passed, "allowlisted": chan_ok, "credit_in_caption": credit_ok,
                                        "check": out.strip().splitlines()})
    if not passed:
        say(f"  {cid}: gate FAIL")
        return None
    q = {"id": cid, "login": entry["login"], "clip": str(clip), "caption": p["caption"], "credit": entry.get("credit") or "@" + entry["login"],
         "source_url": meta.get("source_url"), "start": meta.get("start"), "end": meta.get("end"), "why": p["why"],
         "campaign": entry.get("campaign"), "status": "pending", "created": time.strftime("%Y-%m-%d %H:%M"),
         "post_title": p.get("post_title") or "", "context": p.get("title") or ""}
    if p.get("hashtags") is not None:
        q["hashtags"] = p["hashtags"]
    desk.write_manifest("06-review", cid, q)
    synced = desk.sync_clip(cfg, q)
    say(f"  {cid}: queued" + (" (synced)" if synced else ""))
    return q


def pending_count():
    n = 0
    for f in desk.list_manifests("06-review"):
        if load_json(f).get("status") == "pending":
            n += 1
    return n


# ---------- commands ----------
def cmd_run(a):
    cfg = desk.load_config(a.config)
    ok, why = desk.may_run(cfg, ignore_window=a.ignore_window or not a.overnight, ignore_idle=a.ignore_idle or not a.overnight)
    if not ok:
        say(f"not starting: {why}")
        return
    with desk.RunLock() as lock:
        items = discover(cfg)
        say(f"discover: {len(items)} chunk(s) to process")
        done = 0
        for it in items:
            if a.max_jobs and done >= a.max_jobs:
                break
            if pending_count() >= cfg["limits"]["queue_max"]:
                say("review queue is full, stopping. Run review.py to clear it.")
                break
            ok, why = desk.may_run(cfg, ignore_window=a.ignore_window or not a.overnight, ignore_idle=a.ignore_idle or not a.overnight)
            if not ok:
                say(f"stopping: {why}")
                break
            lock.beat()
            process_source(it["url"], it["login"], cfg, it["start_min"])
            st = desk.load_state(); st["vods"][it["vod_id"]]["chunks_done"] += 1; desk.save_state(st)
            done += 1
        say(f"finished: {done} chunk(s), {pending_count()} clip(s) waiting for review")


def cmd_source(a):
    cfg = desk.load_config(a.config)
    q = process_source(a.src, a.login, cfg, a.start_min, llm_on=not a.no_llm)
    say(f"{len(q)} clip(s) queued")


def cmd_live(a):
    cfg = desk.load_config(a.config)
    if not desk.allow_entry(cfg, a.login):
        sys.exit(f"{a.login!r} is not on the allowlist")
    rc, out, err = py("live.py", f"https://twitch.tv/{a.login}", "--minutes", a.minutes, timeout=int(a.minutes * 60 + 600))
    print(out[-800:])
    from common import job_dir
    ld = job_dir(f"https://twitch.tv/{a.login}") / "live"
    for f in sorted(ld.glob("spike_*.mp4")):
        process_source(str(f), a.login, cfg, llm_on=not a.no_llm)


def cmd_picks(a):
    for f in desk.list_manifests("03-pick"):
        m = load_json(f)
        if m.get("waiting") and not (Path(m["job"]) / "picks.json").exists():
            print(f"{f.stem}: {Path(m['job']) / 'candidates.md'}")


def cmd_cut(a):
    cfg = desk.load_config(a.config)
    job = Path(a.job) if Path(a.job).is_absolute() else desk.root() / "jobs" / a.job
    m = load_json(desk.stage_out("02-moments") / f"{job.name}.json")
    entry = desk.allow_entry(cfg, m["login"])
    if not entry:
        sys.exit(f"{m['login']!r} is not on the allowlist")
    q = pick_and_cut(job, job.name, load_json(job / "candidates.json"), entry, cfg)
    say(f"{len(q)} clip(s) queued")


def cmd_status(a):
    cfg = desk.load_config(a.config)
    ok, why = desk.may_run(cfg)
    print(f"allowlist: {', '.join(e['login'] for e in cfg['allowlist']) or '(empty)'}")
    print(f"run window {cfg['schedule']['window']}: {'can run now' if ok else why}")
    print(f"llm: {cfg['llm']['backend']} {cfg['llm']['model']} -> {'up' if llm.available(cfg['llm']) else 'NOT available (score-only fallback)'}")
    for s in desk.STAGES:
        print(f"{s}: {len(list(desk.stage_out(s).glob('*.json')))} item(s)")
    print(f"waiting for review: {pending_count()}")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--config")
    sub = ap.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("run"); r.add_argument("--overnight", action="store_true"); r.add_argument("--ignore-window", action="store_true")
    r.add_argument("--ignore-idle", action="store_true"); r.add_argument("--max-jobs", type=int, default=0); r.set_defaults(f=cmd_run)
    s = sub.add_parser("source"); s.add_argument("src"); s.add_argument("--login", required=True)
    s.add_argument("--start-min", type=int, default=0); s.add_argument("--no-llm", action="store_true"); s.set_defaults(f=cmd_source)
    l = sub.add_parser("live"); l.add_argument("login"); l.add_argument("--minutes", type=float, default=90)
    l.add_argument("--no-llm", action="store_true"); l.set_defaults(f=cmd_live)
    t = sub.add_parser("status"); t.set_defaults(f=cmd_status)
    sub.add_parser("picks").set_defaults(f=cmd_picks)
    c = sub.add_parser("cut"); c.add_argument("job"); c.set_defaults(f=cmd_cut)
    a = ap.parse_args()
    a.f(a)


if __name__ == "__main__":
    main()

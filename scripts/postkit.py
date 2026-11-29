"""Post kit: per-platform title, description and hashtags for an approved clip. Nothing is uploaded.

usage:
  python postkit.py <clip id> [<clip id>...]     (re)write the kit for approved clips
  python postkit.py --all                         every approved clip without a kit

Ollama writes the hook title and description from the transcript. Code enforces the rest, so a weak model cannot
break it: the creator credit is always added, hashtags are trimmed to each platform's count, lengths are capped,
banned terms and invented-sounding claims are rejected (fallback text is used instead).
Writes approved/<id>.post.json, approved/<id>.post.md (all platforms) and one paste-ready file per platform:
<id>.tiktok.txt, <id>.reels.txt, <id>.x.txt, <id>.shorts.txt (description) + <id>.shorts-title.txt; copied to the sync folder.
"""
import argparse, json, re, sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
import desk, llm
from check import banned_in
from pick import LABEL_LEAK
from common import load_json, save_json

# per-platform limits. Hashtag counts are a starting point; tune with the learning loop.
PLATFORMS = {
    "tiktok": {"title_max": 0, "text_max": 2200, "tags": 4, "always": []},
    "shorts": {"title_max": 100, "text_max": 5000, "tags": 3, "always": ["#shorts"]},
    "reels":  {"title_max": 0, "text_max": 2200, "tags": 5, "always": []},
    "x":      {"title_max": 0, "text_max": 280, "tags": 2, "always": []},
}
BASE_TAGS = ["#gta6", "#gtavi", "#grandtheftauto6", "#gaming", "#twitch", "#streamer", "#viral"]
MAX_MOMENT_TAGS = 1  # model-written tags are hit and miss; keep one, fill the rest with proven ones
# swears are fine in the clip's audio, not in the hook text (platform reach); slurs are never fine
_ROUGH = re.compile(r"\b(fuck\w*|shit\w*|bitch\w*|cunt\w*|dick\w*|pussy\w*|ass|asshole\w*|bastard\w*|whore\w*|slut\w*|"
                    r"nigg\w*|f[a@]gg?\w*|retard\w*)\b", re.I)

SYSTEM = """You write social posts for a GTA 6 reaction-clip page. You get the streamer, the clip's current title and the transcript.
Return JSON only: {"hook":"...", "description":"...", "tags":["#..."]}
Rules:
- hook: <=70 characters that make a scroller stop: tease the payoff, don't summarise it ("He did NOT expect the truck to do that",
  "Nobody warned Kai about this car"). A plain label like "Kai calms down a girl" is too weak. One or two emotion emoji at the end are fine (😭💀). No quotation marks.
- description: one or two short sentences about what happens. Only facts from the transcript. Never invent quotes, numbers or events.
- tags: up to 4 extra lowercase hashtags about this moment (e.g. #carchase). No streamer names (code adds the credit).
- No story spoilers (character deaths, endings, twists). No leaks, piracy, "play early" or GTA Online money.
- Never make the streamer look bad: no insults, mocking, body or intelligence jokes about them. Hype them up instead."""
# campaigns forbid clips that portray the client negatively: conservative word check, the hook falls back to the title
_NEGATIVE = re.compile(r"\b(fat|dumb|stupid|idiot\w*|loser\w*|cringe\w*|worst|trash|clown\w*|pathetic|ugly|lazy|fail\w*|embarrass\w*|"
                       r"humiliat\w*|roast\w*|exposed|meltdown|cries|crying)\b", re.I)


def _clean(t, n):
    t = re.sub(r"\s+", " ", (t or "").replace('"', "").replace("“", "").replace("”", "")).strip()
    return t[:n].rstrip() if n else t


def _tag_ok(t):
    return bool(re.fullmatch(r"#[a-z0-9_]{2,30}", t)) and not banned_in(t)


def clip_context(item):
    """Transcript text and title for a queued clip id like <job>-<n>."""
    job_key, n = item["id"].rsplit("-", 1)
    job = Path(item["clip"]).parent.parent
    text, title = "", ""
    try:
        c = next(x for x in load_json(job / "candidates.json")["candidates"] if str(x["n"]) == n)
        text = c.get("text", "")
    except Exception:
        pass
    try:
        title = load_json(Path(item["clip"]).with_suffix(".json")).get("title") or ""
    except Exception:
        pass
    return title, text


def generate(item, entry, cfg, llm_call=None):
    """Return the kit dict. llm_call(system, user) -> dict|None; None = deterministic fallback."""
    title, text = clip_context(item)
    login = entry["login"]
    if item.get("post_title"):  # hand-written title (pick mode "hand"): use it, no model
        llm_call, title = None, item["post_title"]
    name = entry.get("display") or login
    credit = entry.get("credit") or f"@{login}"
    ans = llm_call(SYSTEM, f"streamer: {name}\ncurrent title: {title}\ntranscript: {text[:600]}") if llm_call else None
    ans = ans if isinstance(ans, dict) else {}
    hook = _clean(ans.get("hook"), 70) or _clean(item.get("post_title"), 70)
    if hook and _ROUGH.search(hook) and _clean(title, 70) and not _ROUGH.search(title):
        hook = _clean(title, 70)
    bad = lambda t: not t or banned_in(t) or _ROUGH.search(t) or _NEGATIVE.search(t) or re.search(r"#|http", t) or LABEL_LEAK.search(t)
    if bad(hook):
        hook = _clean(title, 70) if not bad(_clean(title, 70)) else f"{name} reacts in GTA 6"
    disclosure = (entry.get("disclosure") or "").strip()  # e.g. "#ad" when the campaign pays (FTC)
    # off by default: a 7B model invents names and events here, and invented facts break a hard rule
    desc = _clean(ans.get("description"), 300) if (cfg.get("posting") or {}).get("description") else ""
    if banned_in(desc) or _ROUGH.search(desc) or re.search(r"http", desc):
        desc = ""
    extra = [t.lower() for t in (ans.get("tags") or []) if isinstance(t, str)]
    extra = [t for t in extra if _tag_ok(t) and login.replace("_", "") not in t][:MAX_MOMENT_TAGS]
    own = [t.lower() for t in (item["hashtags"] if item.get("hashtags") is not None else entry.get("hashtags", []))]
    base = [] if item.get("hashtags") is not None else BASE_TAGS  # hand-set tags (e.g. a non-GTA clip): no generic GTA tags
    credit_line = f"Credit: {credit} ({entry.get('link') or 'twitch.tv/' + login})"  # "link": where the creator streams, if not Twitch
    kit = {"id": item["id"], "campaign": item.get("campaign"), "clip": item["clip"], "hook": hook, "description": desc, "credit": credit, "platforms": {}}
    for plat in (cfg["page"].get("platforms") or PLATFORMS):
        lim = PLATFORMS.get(plat)
        if not lim:
            continue
        tags = []
        for t in lim["always"] + own + extra + base:  # campaign/own tags first, then moment tags, then generic
            if t not in tags and len(tags) < lim["tags"] + len(lim["always"]):
                tags.append(t)
        lead = [f"{hook} {disclosure}".strip()] if not lim["title_max"] else ([disclosure] if disclosure else [])
        body = list(lead)
        if desc:
            body.append(desc)
        body.append(credit_line)
        caption = "\n\n".join(body + [" ".join(tags)])
        if len(caption) > lim["text_max"]:  # X: drop the description first, then trim the hook
            lead = [f"{hook[:120]} {disclosure}".strip()] if not lim["title_max"] else lead
            caption = "\n\n".join(lead + [credit_line, " ".join(tags)])
        p = {"caption": caption, "hashtags": tags}
        if lim["title_max"]:
            p["title"] = _clean(" ".join(x for x in (hook, disclosure, "#shorts" if "#shorts" in lim["always"] else "") if x),
                                lim["title_max"])
        kit["platforms"][plat] = p
    assert all(credit in p["caption"] for p in kit["platforms"].values())  # credit is never optional
    assert all(disclosure in p["caption"] for p in kit["platforms"].values())  # nor the paid-promotion label
    return kit


def write_kit(kit, cfg):
    out = desk.root() / "approved"; out.mkdir(exist_ok=True)
    save_json(out / f"{kit['id']}.post.json", kit)
    md = [f"# {kit['hook']}", "", f"clip: {Path(kit['clip']).name}", ""]
    for plat, p in kit["platforms"].items():
        md += [f"## {plat}"] + ([f"**title:** {p['title']}", ""] if p.get("title") else []) + ["```", p["caption"], "```", ""]
    (out / f"{kit['id']}.post.md").write_text("\n".join(md), encoding="utf-8")
    files = [out / f"{kit['id']}.post.md"]
    for plat, p in kit["platforms"].items():  # one paste-ready file per field, for Buffer / TikTok Studio
        files.append(out / f"{kit['id']}.{plat}.txt")
        files[-1].write_text(p["caption"], encoding="utf-8")
        if p.get("title"):
            files.append(out / f"{kit['id']}.{plat}-title.txt")
            files[-1].write_text(p["title"], encoding="utf-8")
    desk.sync_files(cfg, files, sub=f"approved/{desk.campaign_slug(kit.get('campaign'))}")
    return out / f"{kit['id']}.post.md"


def make(ids, cfg, use_llm=True):
    import review
    lcfg = cfg["llm"]
    call = (lambda s, u: llm.chat_json(lcfg, s, u)) if use_llm and lcfg["backend"] == "ollama" and llm.available(lcfg) else None
    done = []
    for cid in ids:
        _, item = review.find(cid)
        login = item.get("login") or (item.get("credit") or "").lstrip("@")
        entry = desk.allow_entry(cfg, login) or next((e for e in cfg["allowlist"] if (e.get("credit") or "").lower() == (item.get("credit") or "").lower()), None)
        if not entry:
            print(f"{cid}: creator not on the allowlist, no kit")
            continue
        kit = generate(item, entry, cfg, call)
        print(f"{cid}: kit -> {write_kit(kit, cfg)}")
        done.append(kit)
    return done


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("ids", nargs="*"); ap.add_argument("--all", action="store_true"); ap.add_argument("--no-llm", action="store_true")
    a = ap.parse_args()
    cfg = desk.load_config()
    import review
    ids = a.ids
    if a.all:
        ids = [d["id"] for _, d in review.items("approved") if not (desk.root() / "approved" / f"{d['id']}.post.json").exists()]
    make(ids, cfg, use_llm=not a.no_llm)


if __name__ == "__main__":
    main()

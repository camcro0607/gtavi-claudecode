"""Posting schedule: spread approved clips over the day and across platforms. Nothing is uploaded.

usage:
  python schedule.py build        give every approved clip a slot per platform (keeps slots already given)
  python schedule.py build --fresh --from 2026-11-24 [--max-per-day 4]
                                  re-plan everything not yet posted, starting that day
  python schedule.py list         upcoming posts, soonest first
  python schedule.py today        what to post today

Rules (config "posting" in desk.json, all tunable):
  slots                 local times a post may go out, e.g. ["12:00","15:00","18:00","20:00","22:00"]
  max_per_day           per platform
  min_gap_minutes       between two posts on the same platform
  stagger_minutes       between the same clip on two different platforms (it goes out on the first platform first)
  lead_minutes          earliest a new slot may be, counted from now
Writes approved/schedule.json and approved/schedule.md (and copies schedule.md to the sync folder).
"""
import argparse, datetime as dt, sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
import desk
from common import load_json, save_json

FMT = "%Y-%m-%d %H:%M"


def plan(clips, platforms, rules, existing=None, now=None, horizon_days=14):
    """clips: ordered list of clip ids. existing: [{id, platform, at}] already given (kept as is).
    Returns the full list of slots [{id, platform, at}] sorted by time."""
    now = now or dt.datetime.now()
    out = list(existing or [])
    have = {(s["id"], s["platform"]) for s in out}
    gap = dt.timedelta(minutes=rules["min_gap_minutes"])
    stag = dt.timedelta(minutes=rules["stagger_minutes"])
    earliest = now + dt.timedelta(minutes=rules["lead_minutes"])
    times = sorted(dt.time.fromisoformat(t) for t in rules["slots"])
    cands = [dt.datetime.combine(now.date() + dt.timedelta(days=d), t) for d in range(horizon_days) for t in times]
    cands = [c for c in cands if c >= earliest]

    def taken(plat):
        return [dt.datetime.strptime(s["at"], FMT) for s in out if s["platform"] == plat]

    for cid in clips:
        prev = None  # time this clip went out on the previous platform
        mine = [dt.datetime.strptime(s["at"], FMT) for s in out if s["id"] == cid]
        if mine:
            prev = max(mine)
        for plat in platforms:
            if (cid, plat) in have:
                continue
            busy = taken(plat)
            for c in cands:
                if prev and c < prev + stag:
                    continue
                if any(abs(c - b) < gap for b in busy):
                    continue
                if sum(1 for b in busy if b.date() == c.date()) >= rules["max_per_day"]:
                    continue
                out.append({"id": cid, "platform": plat, "at": c.strftime(FMT)})
                have.add((cid, plat)); prev = c
                break
            else:
                print(f"{cid} on {plat}: no free slot in the next {horizon_days} days (raise max_per_day or add slots)")
    return sorted(out, key=lambda s: (s["at"], s["platform"]))


def path():
    return desk.root() / "approved" / "schedule.json"


def build(cfg, now=None, fresh=False, max_per_day=None, min_gap=None, slots=None):
    """fresh: throw away every slot not yet posted and plan again (e.g. after a missed day)."""
    import review
    rules = dict(cfg["posting"])
    if max_per_day:
        rules["max_per_day"] = max_per_day
    if min_gap is not None:
        rules["min_gap_minutes"] = min_gap
    if slots:
        rules["slots"] = slots
    platforms = rules.get("platforms") or cfg["page"]["platforms"]
    old = load_json(path()) if path().exists() else []
    approved = [d for _, d in review.items() if d.get("status") in ("approved", "posted")]  # posted on one platform, maybe not all
    approved.sort(key=lambda d: d.get("approved_at", ""))  # first approved, first posted
    ids = {d["id"] for d in approved}
    keep = [s for s in old if s.get("posted") or (s["id"] in ids and not fresh)]  # drop slots of clips no longer approved
    slots = plan([d["id"] for d in approved], platforms, rules, existing=keep, now=now)
    save_json(path(), slots)
    write_md(slots, cfg)
    return slots


def write_md(slots, cfg):
    lines = ["# Posting schedule", "", "Post each one yourself at its time. Caption: approved/<id>.post.md. Then log it:",
             "`py scripts/review.py posted <id> --platform <p> --url <post url>`", "",
             "| when | platform | campaign | clip | post kit |", "|---|---|---|---|---|"]
    import review
    camp = {d["id"]: desk.campaign_slug(d.get("campaign")) for _, d in review.items()}
    for s in slots:
        if s.get("posted"):
            continue
        lines.append(f"| {s['at']} | {s['platform']} | {camp.get(s['id'], '')} | {s['id']}.mp4 | {s['id']}.post.md |")
    p = desk.root() / "approved" / "schedule.md"
    p.write_text("\n".join(lines) + "\n", encoding="utf-8")
    desk.sync_files(cfg, [p], sub="approved")
    return p


def mark_posted(cid, platform):
    if not path().exists():
        return
    slots = load_json(path())
    for s in slots:
        if s["id"] == cid and s["platform"] == platform:
            s["posted"] = dt.datetime.now().strftime(FMT)
    save_json(path(), slots)


def main():
    ap = argparse.ArgumentParser(); ap.add_argument("cmd", choices=["build", "list", "today"])
    ap.add_argument("--fresh", action="store_true", help="build: re-plan every slot not yet posted")
    ap.add_argument("--from", dest="start", help="build: first day to use, YYYY-MM-DD (default: now)")
    ap.add_argument("--max-per-day", type=int, help="build: override posting.max_per_day for this run")
    ap.add_argument("--min-gap", type=int, help="build: override posting.min_gap_minutes for this run")
    ap.add_argument("--slots", help="build: override posting.slots for this run, e.g. 10:00,12:00,15:00")
    a = ap.parse_args()
    cfg = desk.load_config()
    now = dt.datetime.combine(dt.date.fromisoformat(a.start), dt.time()) if a.start else None
    if now and now < dt.datetime.now():
        now = None  # never plan in the past
    slots = build(cfg, now=now, fresh=a.fresh, max_per_day=a.max_per_day, min_gap=a.min_gap,
                                         slots=a.slots.split(",") if a.slots else None) if a.cmd == "build" else (load_json(path()) if path().exists() else [])
    today = dt.date.today().strftime("%Y-%m-%d")
    for s in slots:
        if s.get("posted") or (a.cmd == "today" and not s["at"].startswith(today)):
            continue
        print(f"{s['at']}  {s['platform']:<7} {s['id']}")
    if a.cmd == "build":
        print(f"-> {desk.root() / 'approved' / 'schedule.md'}")


if __name__ == "__main__":
    main()

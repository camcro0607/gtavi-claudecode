"""Post kit enforcement (credit, tag counts, lengths) and schedule spacing rules. No LLM, no video needed."""
import datetime as dt, sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
import postkit, schedule

CFG = {"page": {"platforms": ["tiktok", "shorts", "reels", "x"]}}
ENTRY = {"login": "caseoh_", "display": "CaseOh", "credit": "@caseoh_", "hashtags": ["#gta6"]}
ITEM = {"id": "job-1", "clip": "C:/nowhere/edits/clip_1.mp4"}


def test_kit_always_credits_and_respects_limits():
    long = "x" * 500
    llm = lambda s, u: {"hook": "He did NOT expect that truck", "description": long, "tags": ["#carchase", "#CaseOh", "bad tag", "#ok_tag"]}
    kit = postkit.generate(ITEM, ENTRY, dict(CFG, posting={"description": True}), llm)
    for plat, p in kit["platforms"].items():
        assert "@caseoh_" in p["caption"]
        assert len(p["caption"]) <= postkit.PLATFORMS[plat]["text_max"]
        lim = postkit.PLATFORMS[plat]
        assert len(p["hashtags"]) <= lim["tags"] + len(lim["always"])
        assert "#gta6" in p["hashtags"]  # the streamer's own tags come first
        assert all("caseoh" not in t for t in p["hashtags"])  # no name tags from the model
    assert kit["platforms"]["shorts"]["title"].endswith("#shorts")
    assert len(kit["platforms"]["shorts"]["title"]) <= 100


def test_kit_falls_back_without_llm():
    kit = postkit.generate(ITEM, ENTRY, CFG, None)
    assert kit["hook"] == "CaseOh reacts in GTA 6"
    assert all("@caseoh_" in p["caption"] for p in kit["platforms"].values())


def test_kit_rejects_banned_hook():
    kit = postkit.generate(ITEM, ENTRY, CFG, lambda s, u: {"hook": "GTA 6 free download here", "description": "", "tags": []})
    assert "free download" not in kit["hook"].lower()


RULES = {"slots": ["12:00", "15:00", "18:00", "20:00", "22:00"], "max_per_day": 3, "min_gap_minutes": 150,
         "stagger_minutes": 60, "lead_minutes": 30}


def test_schedule_spaces_posts():
    now = dt.datetime(2026, 11, 21, 9, 0)
    slots = schedule.plan(["a", "b", "c", "d"], ["tiktok", "shorts"], RULES, now=now)
    assert len(slots) == 8
    for plat in ("tiktok", "shorts"):
        ts = sorted(dt.datetime.strptime(s["at"], schedule.FMT) for s in slots if s["platform"] == plat)
        assert all(b - a >= dt.timedelta(minutes=150) for a, b in zip(ts, ts[1:]))
        per_day = {}
        for t in ts:
            per_day[t.date()] = per_day.get(t.date(), 0) + 1
        assert max(per_day.values()) <= 3
    for cid in "abcd":  # same clip: never at the same time on two platforms
        ts = sorted(dt.datetime.strptime(s["at"], schedule.FMT) for s in slots if s["id"] == cid)
        assert ts[1] - ts[0] >= dt.timedelta(minutes=60)
    assert min(s["at"] for s in slots) >= "2026-11-21 12:00"


def test_schedule_keeps_existing_slots():
    now = dt.datetime(2026, 11, 21, 9, 0)
    first = schedule.plan(["a"], ["tiktok"], RULES, now=now)
    again = schedule.plan(["a", "b"], ["tiktok"], RULES, existing=first, now=now + dt.timedelta(hours=1))
    assert [s for s in again if s["id"] == "a"] == first


def test_kit_drops_swears_and_descriptions_by_default():
    kit = postkit.generate(ITEM, ENTRY, CFG, lambda s, u: {"hook": "She demolished his ass", "description": "made up story", "tags": []})
    assert "ass" not in kit["hook"].split()
    assert kit["description"] == ""


def test_kit_credit_links_where_the_creator_streams():
    yt = {"login": "42ceo", "display": "42 CEO", "credit": "@42ceo", "link": "youtube.com/@42CEO"}
    kit = postkit.generate(ITEM, yt, CFG, None)
    assert all("(youtube.com/@42CEO)" in p["caption"] and "twitch.tv" not in p["caption"] for p in kit["platforms"].values())
    assert "(twitch.tv/caseoh_)" in postkit.generate(ITEM, ENTRY, CFG, None)["platforms"]["tiktok"]["caption"]


def test_kit_paid_label_and_no_negative_hooks():
    paid = dict(ENTRY, disclosure="#ad")
    kit = postkit.generate(ITEM, paid, CFG, lambda s, u: {"hook": "CaseOh is the worst driver ever", "tags": []})
    assert "worst" not in kit["hook"]
    for plat, p in kit["platforms"].items():
        assert "#ad" in p["caption"].split("\n")[0]  # label up front, not buried in the hashtags
    assert "#ad" in kit["platforms"]["shorts"]["title"]


def test_hand_written_title_is_used_and_the_model_is_not_called():
    called = []
    item = dict(ITEM, post_title="CaseOh Thought He Escaped The Cops 😭")
    kit = postkit.generate(item, ENTRY, CFG, lambda s, u: called.append(1) or {"hook": "model hook"})
    assert called == [] and kit["hook"] == "CaseOh Thought He Escaped The Cops 😭"
    assert kit["platforms"]["tiktok"]["caption"].startswith("CaseOh Thought He Escaped The Cops 😭")


def test_hand_set_hashtags_replace_the_gta_defaults():
    item = dict(ITEM, post_title="CaseOh explains the giveaway 😭", hashtags=["#caseoh", "#giveaway"])
    kit = postkit.generate(item, ENTRY, CFG, None)
    for p in kit["platforms"].values():
        assert not any("gta" in t for t in p["hashtags"])
        assert "#caseoh" in p["hashtags"]

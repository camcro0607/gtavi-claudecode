"""Cold open + quiet-pause trimming plan, and the title label-leak guard. Pure functions, no video."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
import cut, pick

W = lambda s, e, w="x": {"s": s, "e": e, "w": w}


def test_cold_open_comes_first_and_body_is_kept():
    words = [W(t, t + 0.4) for t in range(100, 130)]
    segs = cut.plan_segments(words, 100, 130, peak=120, quiet=None, trim=False)
    assert segs[0] == (119.4, 121.6)  # the payoff first
    assert segs[1] == (100, 130)


def test_no_cold_open_when_peak_is_already_the_opening():
    segs = cut.plan_segments([W(100, 101)], 100, 130, peak=102, trim=False)
    assert segs == [(100, 130)]


def test_quiet_pause_is_cut_loud_pause_is_kept():
    words = [W(100, 101), W(104, 105), W(110, 111)]  # 3 s pause, then 5 s pause
    loud_second = lambda a, b: a < 104  # first pause quiet, second has game action
    segs = cut.plan_segments(words, 100, 115, cold_open=False, quiet=loud_second)
    assert segs == [(100, 101.2), (103.8, 115)]
    total = sum(b - a for a, b in segs)
    assert abs(total - (15 - 2.6)) < 0.01


def test_words_follow_the_new_timeline():
    words = [W(100, 101, "a"), W(104, 105, "b")]
    segs = [(104, 105), (100, 101.2), (103.8, 106)]  # cold open on "b", then the body
    m = cut.remap_words(words, segs)
    assert [(x["w"], round(x["s"], 2)) for x in m] == [("b", 0.0), ("a", 1.0), ("b", 2.4)]


def test_titles_with_scoring_labels_are_rejected():
    assert not pick.valid_title("Hype words, advice")
    assert not pick.valid_title("Loudness spike in the car")
    assert pick.valid_title("42 finds the GTA 6 stadium and loses it")


def test_viewer_clips_weight_the_seconds_before_they_were_made():
    import moments
    vod_start = 1_000_000
    clips = [{"t": vod_start + 3600 + 100, "views": 20000}, {"t": vod_start + 10, "views": 5}]
    c, hits = moments.clip_series(clips, vod_start, offset=3600, n=600)  # second hour of the VOD, 10 min downloaded
    assert hits == 1  # the clip from the first minutes is outside this section
    assert c[90] > 0 and c[100 - moments.CLIP_LEAD] > 0 and c[100] == 0 and c[50] == 0

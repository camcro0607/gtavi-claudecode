# 03-pick
**Does:** choose up to `picks_per_chunk` moments, tighten each window, write the on-screen context line and the post title.
**Mode** (`config "pick": {"mode": ...}`):
- `hand` (current, since 2026-11-29): the run stops after 02-moments. Claude (or the human) reads
  `jobs/<job>/candidates.md` + `transcript.json`, writes `jobs/<job>/picks.json`, then runs `pipeline.py cut <job>`.
  `pipeline.py picks` lists jobs waiting. Every pick AND every rejection gets a one-line reason: that file is the
  training set for handing this stage back to the local model once the pattern is proven.
- `ollama`: the local model proposes (`scripts/pick.py`), code enforces. Ollama down = top scores, no title.

**How to pick (from 07-learn/playbook.md, update it as numbers come in):**
1. A story beat with a payoff: an ending, getting caught or escaping, a fail, a win, beef with another streamer,
   a big emotional reaction. Not a general "funny moment". If the transcript doesn't make the payoff clear, skip.
2. "viewers clipped this" is the strongest signal; then chat spike; loudness alone is weak.
3. Tighten to 12-40 s: start just before the setup, end right after the payoff. Set `peak` on the payoff second.
4. GTA must be on screen (react layout), no story spoilers, no leaks, never make the streamer look bad.
5. **Look at frames before writing the context line.** The transcript alone misleads ("he died" -> it was Kai on a
   WASTED screen, 2026-11-29). Whose screen is the big one, and what is on it at the peak?

**Writing:**
- `context`: the on-screen line, one plain sentence that sets up the moment (e.g. "Kai realized all he needed to do
  was surrender to get a good ending"). No emoji (the video font can't draw them). Max about 70 characters.
- `title`: the post title. Full name + situation + 1-2 emotion emoji: "Kai Cenat Thought He'd Escaped The Cops In
  GTA VI 😭". Tease the payoff. Only facts from the transcript. Code adds the credit and hashtags.

**Rules enforced in code either way:** no quotes/links/banned terms in titles, credit and hashtags appended by code,
spoiler/nsfw/leak/slur flags drop the moment.
**Output:** `output/<job>.json` with picks and captions.

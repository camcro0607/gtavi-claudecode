<div align="center">

<img src="docs/logo.png" width="300" alt="gtavi-claudecode logo">

<h1 align="center">gtavi-claudecode</h1>

<p align="center"><b>Rockstar made the game.<br>Claude Code makes you the money.</b></p>

<p align="center">GTA 6 is about to break the internet. Claude Code watches the biggest streams, catches the second chat explodes and hands you a ready-to-post vertical clip. Campaigns pay per 1,000 views. You just hit post.</p>

<p align="center"><img src="https://img.shields.io/badge/Claude_Code-plugin-e8457f" alt="Claude Code: plugin"> <img src="https://img.shields.io/badge/skills-16-e8457f" alt="skills: 16"> <img src="https://img.shields.io/badge/clips-1080x1920-e8457f" alt="clips: 1080x1920"> <img src="https://img.shields.io/badge/languages-5-e8457f" alt="languages: 5"></p>
<p align="center"><img src="https://img.shields.io/badge/GTA_6-Nov_19-e8457f" alt="GTA 6: Nov 19"> <img src="https://img.shields.io/badge/license-MIT-e8457f" alt="license: MIT"></p>
<p align="center"><sub>Unofficial fan project. Not affiliated with Rockstar Games, Take-Two or Anthropic.</sub></p>
<p align="center"><a href="#first-run-paste-this-into-claude-code">Quick start</a> · <a href="#two-ways-to-make-money">Make money</a> · <a href="#whats-inside">Skills</a> · <a href="#the-rules-that-make-clips-win">Clip rules</a> · <a href="#run-the-scripts-yourself">Scripts</a></p>

</div>

```
/plugin marketplace add Bodila51/gtavi-claudecode
/plugin install gtavi-claudecode@gtavi-claudecode
```

Two lines in Claude Code. In 10 minutes you have: the tools installed, your page folder, today's trending GTA 6 videos, the best moments picked and your first vertical clips ready to post.

## First run: paste this into Claude Code

```
Use gtavi-claudecode. Set up my GTA 6 clip page, ask me your 4 questions in one message,
then do everything after one "yes": find live clipping campaigns, show today's trending
GTA 6 videos and live streams, find the best moments in the top one, cut my first 3 clips
with hooks, check them against the campaign rules, and tell me what to post where.
```

## Two ways to make money

**1. Paid clipping campaigns (fastest).** Streamers and brands pay clippers per 1,000 views on approved clips. On Whop Content Rewards around $1 per 1K views is common; every campaign shows its own rate, budget left and rules. `campaign-finder` reads them live and never guesses a number. You read the rules, clip only that creator, post, submit the link.

**2. Your own faceless GTA 6 page (bigger, slower).** The built-in playbook runs it: daily content mix, credit rules, caption templates, the launch-day "be first" plan and a learning loop. Platforms don't pay for reposted clips, so the page grows on speed, useful tips and credited clips, then earns through campaigns and partnerships.

No income is promised. Your result depends on speed, picks and hooks, and the scoreboard shows what works.

## The rules that make clips win

- Hook in the first second. Say why to keep watching ("the hidden car nobody found").
- 7 to 30 seconds. Cut dead air at the start, end on the payoff.
- Big captions in the safe area. Most people watch muted.
- Make it yours: hook, tip, commentary. Never a plain re-upload. Credit the creator in your post.
- Launch day (Nov 19): players in New Zealand and Australia unlock first. Clip their streams, post to X first, then Reels, TikTok and Shorts, every 1 to 2 hours for 48 hours.
- Every repeated question in your comments becomes a HOW TO post.
- One test per day. No verdict before 24 hours, prefer the 72 h numbers.

## What's inside

| Skill | What you get |
|---|---|
| `setup` | Installs ffmpeg, yt-dlp and faster-whisper, asks 4 questions, builds your page folder |
| `campaign-finder` | Live campaigns: rate per 1K views, budget left, rules, link |
| `trend-radar` | GTA 6 videos from the last 24 h ranked by views per hour |
| `stream-finder` | Who is streaming GTA 6 right now, ranked by viewers |
| `moment-finder` | Best 15 to 40 s moments, scored by loudness spikes, hype words, YouTube "most replayed" and chat spikes |
| `live-mode` | Records a live stream and cuts a clip every time chat explodes |
| `twitch-reaction` | Reaction clips like the viral ones: the streamer's face on top, the game below, a big title on the seam. Finds the top GTA 6 Twitch streams with no account, reads chat and finds the webcam by itself |
| `clip-cutter` | 1080x1920 clip: word-by-word captions, hook box, -14 LUFS. Fill, blurred background or facecam on top |
| `hook-writer` | 3 hook options per clip |
| `rule-check` | Length, format, hashtags and banned content checked before you post |
| `multilang` | One clip in 5 languages: translated word-by-word captions and hook in ES, PT, DE, RU, optional stock-voice hook. Non-English GTA pages are almost empty |
| `questions-to-posts` | Pulls repeated questions from GTA subreddits and your comments, turns the answered ones into HOW TO posts |
| `secrets-map` | Builds a database of hidden spots, money, cars and collectibles from clips, with timestamp and credit. Verified ones become evergreen tip posts |
| `cheat-codes` | All reported GTA 6 cheat codes with unlock tasks and sources, turned into a 4-slide cheat carousel |
| `playbook` | Your full daily routine and launch-day plan |
| `learning-loop` | Scoreboard, one test per day, payouts from real numbers only |

Nothing is uploaded automatically. You approve every post.

## Automated pipeline (fork additions)

Two ways to use this repo now. The original skills run interactively in Claude Code. The pipeline runs **unattended**, mostly overnight, and leaves you one review step.

```
01-discover -> 02-moments -> 03-pick -> 04-cut -> 05-gate -> 06-review (you) -> 07-learn
 allowlist     Whisper+score  Ollama     ffmpeg    rules      approve/reject    real numbers
```

It follows the [Interpretable Context Methodology](https://github.com/RinDig/Interpretable-Context-Methodology): numbered stage folders, a `CONTEXT.md` in each, plain files as the hand-off, one agent reading only the current stage. Scripts do the heavy work (no tokens); a local Ollama model picks and titles moments; Claude Code is used for setup, the morning review and the weekly learning pass.

```
python scripts/init_desk.py C:\clipdesk          # workspace with stage folders + config\desk.json
# edit config\desk.json: your allowlist (streamer, credit handle, campaign/permission), Ollama model
set CLIP_DESK_HOME=C:\clipdesk
python scripts/pipeline.py status
python scripts/pipeline.py source <twitch vod url> --login <streamer>    # one source, all stages
python scripts/pipeline.py run                                            # everything new, now
python scripts/review.py list                                             # your one daily step
python scripts/review.py approve <id>   |   reject <id> --why "..."   |   posted <id> --platform tiktok --url ...
```

Allowlist entry fields: `login`, `display`, `credit`, `campaign`, `rules`, `hashtags`, plus optional `disclosure` (`"#ad"` when a campaign pays), `topics` (this creator's game filter, overrides `topic_keywords`; `[]` = any game), `videos` (their video list if not Twitch, e.g. `https://www.youtube.com/@name/videos`) and `link` (where they stream, used in the credit line; default `twitch.tv/<login>`).

Approving a clip also writes its **post kit** (`approved/<id>.post.md`: hook, per-platform caption and hashtags, creator credit added by code) and gives it **posting slots** spread across the day and platforms (`approved/schedule.md`, rules under `posting` in `desk.json`). `python scripts/schedule.py today` shows what to post now. Set `sync.dir` to a cloud-drive folder (e.g. `H:\My Drive\clipdesk\review`) to check clips, kits and the schedule from your phone. You still post by hand.

Overnight on Windows: edit and register `scripts/windows/run_overnight.cmd` with `scripts/windows/install_task.ps1`. It runs inside the window in `schedule.window` (default 23:00-07:00 local time), stops when the window ends, and pauses if you touch the PC (`idle_minutes`). Set `CLIP_DESK_ENCODER=h264_nvenc` to render on the GPU.

Safety built in: only allowlisted creators are ever downloaded or clipped, the creator credit is added to the caption by code, a gate blocks anything that fails campaign rules or banned-term checks, and nothing is uploaded.

## Hard rules

No leaks, no "play early" or "free download" posts, no piracy, no GTA Online money or AFK bots, no fake news, never pretends to be Rockstar. Every fact needs an official source.

## Run the scripts yourself

```
pip install -r requirements.txt
python scripts/trends.py --query "gta 6" --hours 24
python scripts/streams.py --query "gta 6"
python scripts/moments.py "https://www.youtube.com/watch?v=..." --top 8
python scripts/cut.py jobs/<id> --pick 2 --layout facecam --hook "Nobody noticed this"
python scripts/check.py jobs/<id>/edits/clip_2.mp4 --campaign campaigns.md
python scripts/live.py "https://www.youtube.com/watch?v=<live>" --minutes 60
```

Windows, macOS or Linux, Python 3.10+. An NVIDIA GPU makes transcription faster; on the CPU a 12-minute video takes about 5 minutes.

MIT license.

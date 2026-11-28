# Hub wish list (raw, from the user 2026-11-22)

## Day-to-day
- **Waiting for approval:** clips in `06-review` with hook, preview, gate notes; approve / reject (with reason) buttons.
- **Ready to schedule:** approved clips per campaign with their schedule slots and per-platform caption files,
  copy buttons for each caption / title.
- **Channel links:** one-click to TikTok Studio, YouTube Studio, Instagram, X, Buffer, Clip Money, the Discord.
- **Mark as posted:** log the post URL per platform (wraps `review.py posted`).

## Later
- **Posting automation:** Buffer (YouTube, Instagram, X) and TikTok via official APIs only. Human approval stays.
- **Campaign updates:** active Clip Money campaigns, rates, budget left, rule changes.
- **New campaigns that fit:** match new campaigns against the page (GTA 6 focus, platforms, audience tier).
- **Earnings tracking:** views and payouts per clip / campaign / platform, monthly totals.
- **Pipeline status:** what is running, last run, failures (e.g. Ollama down), disk space on H:.
- **Verification:** demographics status per platform, Instagram follower count toward 100.

## Open questions
- Desktop app or local web page in the browser?
- Where do views / earnings come from (Clip Money dashboard, platform analytics, typed in)?
- Phone access (read-only from H:/Drive) or PC only?

## Looked at (2026-11-27)
- **AutoClip** (github.com/zhouxiaoka/autoclip, MIT, v1.6.2): open-source OpusClip-style desktop app. Overlaps the desk
  (download, Whisper, LLM picks, 9:16, captions, titles). Ideas worth borrowing: auto cover images, vision check for
  "is gameplay on screen", per-platform publish via Upload-Post (third-party, paid above a free tier; official APIs).
  Not a business dashboard: no approval queue, campaigns, credit rules or earnings. Analytics (PostHog) and crash
  reports (Sentry) are on by default. Turn them off if it is ever installed.

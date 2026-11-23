# Afterburn Hub (ICM: idea parked, details to be worked out later)

A desktop or local web app that sits on top of the clip desk (`C:\clipdesk`) and shows the whole business
on one screen. Started 2026-11-22. Nothing is built yet; `01-ideas/features.md` is the wish list.

## Hard rules (same as the desk)
- **NEVER bot.** Organic only. No fake or bought engagement, no paid boosts, no pods, no extra accounts.
  The hub must never build, suggest or help with any of it.
- Posting automation only through each platform's official API or an official scheduler (Buffer), on the
  page's own accounts, one post per approved clip, with a human approving every clip first.
- Read Clip Money / Discord campaign info read-only. Never join, post or message from the hub.
- Secrets (API keys, tokens) live in a local file that is gitignored, never in the repo.
- The desk's files are the source of truth (`state.json`, `06-review`, `approved/`, `07-learn`, `campaigns.md`,
  `config/desk.json`). The hub reads them and calls the existing `scripts/*.py`; it does not keep a second copy.

## Stages
| Stage | Does | Output |
|---|---|---|
| 01-ideas | Capture what the hub should do | `features.md` |
| 02-design | Screens, data sources, tech choice | `design.md` |
| 03-build | Build in small slices, one screen at a time | code in `hub/app/` |
| 04-test | Tests against a copy of the desk, never the live one | `tests/` |
| 05-use | How to run it day to day | `run.md` |

Work one stage at a time. Each stage folder has a `CONTEXT.md` saying what it needs and what it produces.

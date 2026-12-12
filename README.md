# Fucking AI News

An automated editorial pipeline that turns AI-industry RSS coverage into concise, source-grounded, irreverent English-language Telegram posts.

**Channel:** [@FuckingAINews](https://t.me/FuckingAINews)  
**Repository:** [mohsenjahangir/ai-news-telegram](https://github.com/mohsenjahangir/ai-news-telegram)

> The tone is deliberately cheeky. The reporting is not: summaries are constrained to the supplied publisher headline and description, and unsupported details are prohibited.

## What it does

1. Collects stories from major reporting outlets (including Reuters via Google News, AP, CNBC, CNN, BBC, The Guardian, Wired, Ars Technica, TechCrunch and The Verge), specialist AI publications, official labs and targeted model-release searches for OpenAI, Anthropic, Google DeepMind, Meta, xAI and Mistral.
2. Scores and ranks stories by relevance and recency, with the primary editorial priority on new AI model releases, upgrades and concrete features (reasoning, coding, agents, computer use, voice, image/video generation, multimodality, context and APIs). Major controversies and safety incidents remain important secondary coverage.
3. Skips links already recorded in `posted.json`.
4. Generates a short editorial summary with Gemini, with Cloudflare Workers AI as a fallback.
5. Searches the selected article and RSS metadata for its own video first, then checks for a tightly title-matched, rights-cleared Wikimedia Commons video even when the publisher exposes no video URL. If no genuinely relevant clip is available, it uses a rights-cleared photo or generated artwork rather than attaching unrelated footage.
6. Builds story-specific hashtags and a Telegram caption.
7. Publishes one story per workflow run and persists publication and writing-history data.

## Stack

- Python 3.12
- GitHub Actions
- RSS / Atom via `feedparser`
- Gemini API with Cloudflare Workers AI fallback
- Telegram Bot API
- Pillow and FFmpeg for media processing
- Wikimedia Commons media search for rights-cleared assets

## Automation

The publishing workflow supports manual dispatch and runs on a four-times-daily UTC schedule. Each scheduled run publishes at most one new story.

GitHub Actions cron uses UTC. If you change posting hours, update the cron expression in `.github/workflows/news.yml` and document the intended timezone. Scheduled workflows can be delayed by GitHub during periods of high load.

## Required GitHub Actions secrets

| Secret | Purpose |
|---|---|
| `BOT_TOKEN` | Telegram bot token |
| `CHANNEL` | Telegram channel username or chat ID |
| `GEMINI_API_KEY` | Primary editorial summarization provider |
| `CLOUDFLARE_ACCOUNT_ID` | Optional fallback provider account |
| `CLOUDFLARE_API_TOKEN` | Optional fallback provider token |

Keep credentials in GitHub Actions secrets. Never commit tokens, API keys, or local `.env` files.

## Run locally

```bash
python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
export BOT_TOKEN="..."
export CHANNEL="@FuckingAINews"
export GEMINI_API_KEY="..."
python -u bot.py
```

FFmpeg is required for the video optimization path. Cloudflare credentials are optional; without them, a Gemini failure causes the article to be skipped rather than publishing an unverified summary.

## Editorial and media safeguards

- Editorial ranking prioritizes new AI model capabilities and product features first; major security incidents, deepfakes, fraud, lawsuits, regulatory action, safety failures and breakthroughs are the next tier. Allegations are never presented as proven facts.
- The summary prompt treats the selected headline and publisher description as its evidence boundary.
- The bot skips a story if neither AI provider produces a usable summary.
- Media selection order: relevant publisher video, relevant rights-cleared video, relevant rights-cleared photo, then generated artwork. The bot must not force an unrelated clip just to make a post look like a video.
- Hashtags are selected from story-specific entities and topics, not a fixed repeated list.
- Previously posted URLs and recent comedy-writing history are persisted to reduce duplicate stories and repetitive jokes.
- Video encoding uses fragmented MP4 output so FFmpeg can write to a non-seekable stdout pipe before Telegram upload.

## Repository map

```text
.
├── .github/workflows/
│   ├── ci.yml               # Python compile and FFmpeg pipe-output checks
│   ├── news.yml             # scheduled and manual publishing
│   └── test-telegram.yml    # manual Telegram connectivity test
├── bot.py                  # collection, ranking, editorial, media and publishing
├── posted.json             # published article URLs
├── comedy_history.json     # recent writing samples used to vary tone
└── requirements.txt
```

## Operational notes

- The workflow can publish multiple stories per run, subject to the configured cap in `bot.py`.
- A successful workflow means the script completed; always inspect the logs for the number of stories actually published.
- RSS feeds and third-party AI/media APIs can fail independently. The bot is designed to skip a story rather than fabricate details.
- This is a portfolio automation project, not a commercial newswire or a guarantee of uninterrupted delivery.

## License

No license has been added yet. All rights to third-party article content and media remain with their respective publishers and creators.

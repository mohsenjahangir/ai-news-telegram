import os
import json
import html
import base64
import re
import subprocess
import tempfile
import difflib
import unicodedata
from datetime import datetime, timezone
from io import BytesIO
from urllib.parse import urlparse

import requests
import feedparser
from PIL import Image, ImageDraw, ImageFont, ImageOps


# =========================================================
# CONFIGURATION
# =========================================================

BOT_TOKEN = os.environ["BOT_TOKEN"]
CHANNEL = os.environ["CHANNEL"]
GEMINI_API_KEY = os.environ["GEMINI_API_KEY"]

CLOUDFLARE_ACCOUNT_ID = os.getenv("CLOUDFLARE_ACCOUNT_ID")
CLOUDFLARE_API_TOKEN = os.getenv("CLOUDFLARE_API_TOKEN")

CHANNEL_NAME = "Fucking AI News"
CHANNEL_USERNAME = "@FuckingAINews"

GEMINI_MODEL = "gemini-3.8-flash"
IMAGE_MODEL = "@cf/black-forest-labs/flux-1-schnell"

MAX_POSTS = 3
POSTED_FILE = "posted.json"
COMEDY_HISTORY_FILE = "comedy_history.json"
SOURCE_HISTORY_FILE = "source_history.json"
ARTICLE_HISTORY_FILE = "article_history.json"
VIDEO_HISTORY_FILE = "video_history.json"
MAX_SOURCE_HISTORY = 12
MAX_COMEDY_HISTORY = 15
MAX_ARTICLE_HISTORY = 200
MAX_VIDEO_HISTORY = 100

GEMINI_API_URL = (
    "https://generativelanguage.googleapis.com/v1beta/"
    f"models/{GEMINI_MODEL}:generateContent"
)

session = requests.Session()

session.headers.update({
    "User-Agent": "FuckingAINewsBot/1.0"
})


# =========================================================
# RSS SOURCES
# =========================================================

# Broad independent reporting, specialist AI outlets, primary labs,
# research institutions, developer ecosystem and AI security coverage.
FEEDS = [
    # Dedicated model-release and feature tracking across major AI labs
    "https://news.google.com/rss/search?q=when:7d+(OpenAI+OR+ChatGPT)+ (new+model+OR+new+feature+OR+voice+OR+image+OR+video+OR+reasoning+OR+coding)&ceid=US:en&hl=en-US&gl=US",
    "https://news.google.com/rss/search?q=when:7d+(Anthropic+OR+Claude)+ (new+model+OR+new+feature+OR+Claude+Code+OR+computer+use+OR+voice)&ceid=US:en&hl=en-US&gl=US",
    "https://news.google.com/rss/search?q=when:7d+(Google+Gemini+OR+DeepMind)+ (new+model+OR+new+feature+OR+video+generation+OR+reasoning+OR+agents)&ceid=US:en&hl=en-US&gl=US",
    "https://news.google.com/rss/search?q=when:7d+(Meta+AI+OR+Llama)+ (new+model+OR+new+feature+OR+release)&ceid=US:en&hl=en-US&gl=US",
    "https://news.google.com/rss/search?q=when:7d+(xAI+OR+Grok+OR+Mistral+AI)+ (new+model+OR+new+feature+OR+release)&ceid=US:en&hl=en-US&gl=US",

    # Independent reporting
    "https://www.theverge.com/rss/ai-artificial-intelligence/index.xml",
    "https://techcrunch.com/category/artificial-intelligence/feed/",
    "https://feeds.bbci.co.uk/news/technology/rss.xml",
    "https://www.theguardian.com/technology/artificialintelligenceai/rss",
    "https://feeds.arstechnica.com/arstechnica/technology-lab",
    "https://www.wired.com/feed/tag/ai/latest/rss",
    "https://www.bleepingcomputer.com/feed/",
    "https://the-decoder.com/feed/",
    "https://marktechpost.com/feed/",
    "https://spectrum.ieee.org/feeds/topic/artificial-intelligence.rss",
    "https://www.technologyreview.com/topic/artificial-intelligence/feed/",
    "https://www.cnbc.com/id/19854910/device/rss/rss.html",
    "https://flipboard.com/@associatedpress/technology-uvt65hdqz.rss",
    "https://news.google.com/rss/search?q=when:7d+site:reuters.com/technology+(AI+OR+artificial+intelligence)&ceid=US:en&hl=en-US&gl=US",
    "https://rss.cnn.com/rss/edition_technology.rss",

    # Official AI labs and technology companies
    "https://openai.com/news/rss.xml",
    "https://blog.google/technology/ai/rss/",
    "https://deepmind.google/blog/rss.xml",
    "https://research.google/blog/rss/",
    "https://huggingface.co/blog/feed.xml",
    "https://blogs.nvidia.com/feed/",
    "https://aws.amazon.com/blogs/machine-learning/feed/",
    "https://machinelearning.apple.com/rss.xml",
    "https://www.microsoft.com/en-us/research/feed/",

    # Research and technical analysis
    "https://news.mit.edu/rss/topic/artificial-intelligence2",
    "https://www.nature.com/subjects/machine-learning.rss",
    "https://rss.arxiv.org/rss/cs.AI",
    "https://rss.arxiv.org/rss/cs.LG",
    "https://rss.arxiv.org/rss/cs.CL",
    "https://rss.arxiv.org/rss/cs.CR",
    "https://simonwillison.net/atom/everything/",
]


# =========================================================
# TEXT CLEANING
# =========================================================

def clean_text(text):
    text = re.sub(r"<[^>]+>", " ", text or "")
    text = html.unescape(text)
    text = re.sub(r"\s+", " ", text)
    return text.strip()


# =========================================================
# NEWS IMPORTANCE SCORING
# =========================================================

def score_article(article):
    title = clean_text(article["title"]).lower()
    description = clean_text(article["description"]).lower()
    combined = f"{title} {description}"
    score = 0

    # The channel's primary beat: newly released model capabilities and product features.
    # These outrank generic AI coverage and routine corporate announcements.
    model_feature_signals = [
        "new model", "new ai model", "model release", "model update",
        "new feature", "feature update", "rolls out", "rolling out",
        "reasoning", "thinking mode", "agent mode", "ai agent",
        "computer use", "coding agent", "code generation", "claude code",
        "voice mode", "real-time voice", "voice chat", "image generation",
        "video generation", "text-to-video", "text-to-image",
        "multimodal", "context window", "long context", "memory feature",
        "web search", "deep research", "browser use", "screen sharing",
        "function calling", "tool calling", "api update", "open weights",
        "open-source model", "benchmark", "faster inference",
    ]
    model_feature_brands = [
        "gpt-", "chatgpt", "claude", "gemini", "grok", "llama",
        "mistral", "deepseek", "qwen", "command r", "phi-",
    ]

    # Prioritize consequential incidents and developments over routine launches.
    shock_signals = [
        "data breach", "security breach", "hacked", "cyberattack",
        "critical vulnerability", "zero-day", "exposed", "leaked",
        "deepfake", "voice clone", "identity theft", "fraud", "scam",
        "blackmail", "surveillance", "mass layoffs", "job cuts",
        "lawsuit", "sued", "investigation", "regulator", "banned",
        "shutdown", "collapse", "resigns", "fired", "safety failure",
        "dangerous", "catastrophic", "misinformation", "election interference",
        "copyright infringement", "military", "national security", "weaponized",
    ]
    breakthrough_signals = [
        "breakthrough", "world first", "record-breaking", "beats human",
        "surpasses human", "major discovery", "scientific discovery",
        "frontier model", "artificial general intelligence", "agi",
        "autonomous robot", "humanoid robot",
    ]
    ordinary_launch_signals = [
        "launches", "announces", "introduces", "unveils", "new feature",
        "rolls out", "available today", "partnership", "integration",
    ]
    low_value_signals = [
        "opinion", "podcast", "interview", "weekly roundup", "newsletter",
        "how to", "hands-on", "review",
    ]

    for keyword in model_feature_signals:
        if keyword in title:
            score += 11
        elif keyword in description:
            score += 4
    if any(brand in combined for brand in model_feature_brands):
        score += 4

    for keyword in shock_signals:
        if keyword in title:
            score += 12
        elif keyword in description:
            score += 4
    for keyword in breakthrough_signals:
        if keyword in title:
            score += 9
        elif keyword in description:
            score += 3
    for keyword in ordinary_launch_signals:
        if keyword in title:
            score += 1
        elif keyword in description:
            score += 0.25
    for keyword in low_value_signals:
        if keyword in title:
            score -= 5

    ai_relevance = [
        "artificial intelligence", " ai ", "machine learning", "generative ai",
        "language model", "llm", "chatgpt", "openai", "anthropic", "claude",
        "gemini", "deepmind", "nvidia", "robot", "automation", "deepfake",
    ]
    if any(term in f" {combined} " for term in ai_relevance):
        score += 5
    else:
        score -= 8

    published = article.get("published_parsed")
    if published:
        try:
            age_hours = max(0, (datetime.now(timezone.utc) - datetime(*published[:6], tzinfo=timezone.utc)).total_seconds() / 3600)
            if age_hours <= 12:
                score += 6
            elif age_hours <= 24:
                score += 4
            elif age_hours <= 48:
                score += 2
            elif age_hours > 120:
                score -= 8
        except (TypeError, ValueError, OverflowError):
            pass
    return score

# =========================================================
# POSTED NEWS HISTORY
# =========================================================

def load_posted():
    try:
        with open(POSTED_FILE, "r", encoding="utf-8") as file:
            data = json.load(file)

            if isinstance(data, list):
                return set(data)

            return set()

    except (FileNotFoundError, json.JSONDecodeError):
        return set()


def load_source_history():
    try:
        with open(SOURCE_HISTORY_FILE, "r", encoding="utf-8") as file:
            data = json.load(file)
            return data if isinstance(data, list) else []
    except (FileNotFoundError, json.JSONDecodeError):
        return []


def save_source_history(history):
    with open(SOURCE_HISTORY_FILE, "w", encoding="utf-8") as file:
        json.dump(history[-MAX_SOURCE_HISTORY:], file, ensure_ascii=False, indent=2)


def load_json_list(path):
    try:
        with open(path, "r", encoding="utf-8") as file:
            data = json.load(file)
            return data if isinstance(data, list) else []
    except (FileNotFoundError, json.JSONDecodeError):
        return []


def save_json_list(path, values, limit):
    with open(path, "w", encoding="utf-8") as file:
        json.dump(values[-limit:], file, ensure_ascii=False, indent=2)


def normalize_story_title(value):
    value = unicodedata.normalize("NFKD", clean_text(value).lower())
    value = re.sub(r"https?://\S+", " ", value)
    value = re.sub(r"[^a-z0-9]+", " ", value)
    stop_words = {"the", "a", "an", "and", "or", "to", "of", "in", "on", "for", "with", "by", "as", "is", "are", "at", "from", "after", "over", "new", "says", "said"}
    return " ".join(word for word in value.split() if word not in stop_words)


def is_repeated_story(article, article_history):
    current = normalize_story_title(article.get("title", ""))
    if not current:
        return False
    current_tokens = set(current.split())
    for previous in article_history[-MAX_ARTICLE_HISTORY:]:
        previous_title = normalize_story_title(previous.get("title", "") if isinstance(previous, dict) else str(previous))
        if not previous_title:
            continue
        previous_tokens = set(previous_title.split())
        overlap = len(current_tokens & previous_tokens) / max(1, len(current_tokens | previous_tokens))
        sequence = difflib.SequenceMatcher(None, current, previous_title).ratio()
        if sequence >= 0.82 or overlap >= 0.72:
            print(f"Skipping likely duplicate story: {article.get('title')} ~= {previous_title}", flush=True)
            return True
    return False


def choose_article(articles, posted, attempted, source_history, article_history):
    """Avoid URL duplicates and near-identical stories across publishers."""
    candidates = [
        item for item in articles
        if item["link"] not in posted
        and item["link"] not in attempted
        and not is_repeated_story(item, article_history)
    ]
    if not candidates:
        return None

    recent_sources = source_history[-5:]

    def rank(item):
        source = item.get("source", "")
        penalty = recent_sources.count(source) * 7
        return (
            item.get("score", 0) - penalty,
            item.get("published_parsed") or (0,),
        )

    candidates.sort(key=rank, reverse=True)
    selected = candidates[0]
    print(
        f"Source rotation: {selected.get('source', 'unknown')} "
        f"(score {selected.get('score', 0)})",
        flush=True,
    )
    return selected


def load_comedy_history():
    try:
        with open(COMEDY_HISTORY_FILE, "r", encoding="utf-8") as file:
            data = json.load(file)
            return data if isinstance(data, list) else []
    except (FileNotFoundError, json.JSONDecodeError):
        return []


def save_comedy_history(history):
    with open(COMEDY_HISTORY_FILE, "w", encoding="utf-8") as file:
        json.dump(history[-MAX_COMEDY_HISTORY:], file, ensure_ascii=False, indent=2)


def save_posted(posted):
    with open(POSTED_FILE, "w", encoding="utf-8") as file:
        json.dump(sorted(posted), file, indent=2)


# =========================================================
# FETCH AND RANK NEWS
# =========================================================

def fetch_news():
    print("Checking RSS feeds...", flush=True)

    articles = []
    seen_urls = set()

    for feed_url in FEEDS:
        print(f"Checking: {feed_url}", flush=True)

        try:
            response = session.get(
                feed_url,
                timeout=(5, 15),
            )

            response.raise_for_status()

            feed = feedparser.parse(response.content)

            for entry in feed.entries:
                link = entry.get("link")

                if not link or link in seen_urls:
                    continue

                seen_urls.add(link)

                description = (
                    entry.get("summary")
                    or entry.get("description")
                    or ""
                )

                article = {
                    "title": entry.get("title", "Untitled"),
                    "link": link,
                    "source": re.sub(r"^www\.", "", urlparse(feed_url).netloc.lower()),
                    "description": description,
                    "published_parsed": entry.get("published_parsed"),
                    "image_candidates": rss_image_candidates(entry),
                    "video_candidates": rss_video_candidates(entry),
                }

                article["score"] = score_article(article)

                articles.append(article)

            print(
                f"Feed processed: {len(feed.entries)} entries",
                flush=True,
            )

        except requests.RequestException as error:
            print(f"Skipping unavailable RSS feed: {error}", flush=True)

        except Exception as error:
            print(f"RSS parsing error: {error}", flush=True)

    articles.sort(
        key=lambda article: (
            article["score"],
            article["published_parsed"] or (0,),
        ),
        reverse=True,
    )

    print(f"Found {len(articles)} articles.", flush=True)

    for article in articles[:5]:
        print(
            f"Score: {article['score']} | {article['title']}",
            flush=True,
        )

    return articles


# =========================================================
# AI NEWS SUMMARY - GEMINI PRIMARY, CLOUDFLARE BACKUP
# =========================================================

import time

CLOUDFLARE_TEXT_MODEL = "@cf/meta/llama-3.3-70b-instruct-fp8-fast"


def build_summary_prompt(title, description, recent_posts=None):
    recent_posts = recent_posts or []
    recent_examples = "\\n".join(f"- {post[:220]}" for post in recent_posts[-MAX_COMEDY_HISTORY:]) or "- No previous posts supplied."
    return f"""
You are the editor and comedy writer for FUCKING AI NEWS, an irreverent adult AI-news channel.
Write like a sharp, well-informed human journalist with a wicked sense of humour.
The channel is bold, but credibility comes first: readers must understand the news accurately.

RECENT POSTS — AVOID THEIR OPENINGS, JOKE DEVICES, RHYTHMS, AND PUNCHLINES:
{recent_examples}

SOURCE MATERIAL — THIS IS THE ONLY EVIDENCE YOU MAY USE:
HEADLINE: {title}
PUBLISHER DESCRIPTION: {description[:4000]}

EDITORIAL PRIORITIES — IN THIS ORDER:
1. PRIORITY: genuinely new AI model releases, upgrades, and concrete features from OpenAI, Anthropic, Google DeepMind, xAI, Meta, Microsoft, NVIDIA, Mistral, DeepSeek, Alibaba/Qwen and other serious labs. Focus on what the model can newly do: reasoning, coding, agents, computer use, voice, image/video generation, multimodality, context, speed, APIs and pricing/availability.
2. Explain the practical feature change: what is new, who gets it, where it works, and whether it is a preview, beta, rollout or generally available — but only when the source says so.
3. Use major controversies, failures, lawsuits, safety incidents and breakthroughs as the next priority when they are genuinely consequential. Do not let generic controversy crowd out important model-feature news.
4. Preserve names, numbers, dates, product names, availability status, and important qualifications exactly.
5. Attribute claims to the company or researchers when the source presents them as claims. Never turn marketing claims into established facts.
6. If the description is vague, stay general. Never fill gaps with guesses, outside knowledge, invented quotes, motives, features, or consequences.
7. Make the post understandable to a reader who has not seen the article.

VOICE AND STRUCTURE:
- Write 55–80 words in 3–5 short, natural sentences.
- Start with the news itself or a specific observation about it. Do not use a generic joke setup.
- Add one original, story-specific comedic angle. A clever aside or dry observation is better than several forced jokes.
- End with a memorable punchline that follows naturally from the actual story.
- Sound like a real, sharp-tongued native English speaker chatting with friends: relaxed contractions, punchy phrasing, everyday slang, phrasal verbs, and well-placed idioms. Prefer natural expressions such as “pull it off”, “mess around”, “a load of crap”, “screw up”, “what a bloody mess”, or “that’s one hell of…” when the story genuinely calls for them. These are examples, not phrases to recycle.
- Be cheeky, confident, irreverent, and occasionally savage. Roast corporate hype, absurd processes, bureaucracy, and questionable decisions — not ordinary people.
- The channel can be rude, cheeky, and occasionally profane. Use 0–2 swear words when they make the joke land; clean posts are fine too. Mix mild and strong language naturally (for example: damn, hell, crap, bullshit, shit, fuck), but never force profanity into every post or use it as a substitute for an actual joke.
- Vary the structure. Do not repeatedly personify companies or products, and do not open with "Why did X..." or a rhetorical question.
- Avoid stale phrases and templates, including "because apparently", "about damn time", "game changer", "the future is here", "what could possibly go wrong", "next level", and "that's wild".
- Avoid fake internet slang, forced idioms, obscure references, and imitation of any regional or ethnic dialect. Do not make the writing sound like a learner stuffing slang into every sentence: native-like rhythm and word choice matter more than the number of slang terms.

NEVER:
- Invent or exaggerate facts to make the joke work.
- Present previews, betas, pilots, or limited rollouts as generally available.
- Confuse a partnership, investment, or announcement with a released product.
- Make up technical capabilities or imply independent verification that the source does not provide.
- Make jokes about patients, victims, vulnerable people, illness, injury, or real suffering.
- Sound like a press release, school essay, LinkedIn influencer, or generic AI-generated social post.

FINAL SILENT EDIT:
Check every factual statement against the supplied source material. Remove any unsupported detail.
Then check that the joke is specific to this story, the opening is not a recycled template, the English sounds natural, and every swear word earns its place.
Return ONLY the finished mini-story. No headline, links, hashtags, greeting, or call to action.
"""

def generate_with_cloudflare(prompt):
    if not CLOUDFLARE_ACCOUNT_ID or not CLOUDFLARE_API_TOKEN:
        print("Cloudflare backup is not configured; missing account credentials.", flush=True)
        return None

    url = (
        "https://api.cloudflare.com/client/v4/accounts/"
        f"{CLOUDFLARE_ACCOUNT_ID}/ai/run/{CLOUDFLARE_TEXT_MODEL}"
    )
    headers = {
        "Authorization": f"Bearer {CLOUDFLARE_API_TOKEN}",
        "Content-Type": "application/json",
    }
    payload = {
        "messages": [
            {
                "role": "system",
                "content": "You are a professional comedy writer and fact-checking tech journalist. Produce original, genuinely funny writing. Never use generic filler or invent facts.",
            },
            {"role": "user", "content": prompt},
        ],
        "max_tokens": 260,
        "temperature": 1.0,
    }

    try:
        print(f"Trying Cloudflare AI backup ({CLOUDFLARE_TEXT_MODEL})...", flush=True)
        response = session.post(url, headers=headers, json=payload, timeout=(10, 45))
        response.raise_for_status()
        data = response.json()
        result = data.get("result") or {}
        summary = (
            result.get("response")
            or (result.get("choices") or [{}])[0].get("message", {}).get("content")
            or ""
        ).strip()

        if summary:
            print("Cloudflare AI summary generated successfully.", flush=True)
            return summary

        print(f"Cloudflare AI returned no usable text: {data}", flush=True)

    except (requests.RequestException, ValueError, TypeError, KeyError) as error:
        print(f"Cloudflare AI backup failed: {error}", flush=True)

    return None


def create_summary(article, recent_posts=None):
    title = clean_text(article["title"])
    description = clean_text(article["description"])
    prompt = build_summary_prompt(title, description, recent_posts)

    payload = {
        "contents": [{"role": "user", "parts": [{"text": prompt}]}],
        "generationConfig": {"temperature": 1.0, "maxOutputTokens": 300},
    }
    headers = {
        "x-goog-api-key": GEMINI_API_KEY,
        "Content-Type": "application/json",
    }

    # A 429 is a quota/rate-limit response: don't waste another 17 seconds
    # retrying the same exhausted quota. Fall back to the independent provider.
    for attempt in range(2):
        try:
            print(f"Sending Gemini request (attempt {attempt + 1}/2)...", flush=True)
            response = session.post(
                GEMINI_API_URL,
                headers=headers,
                json=payload,
                timeout=(10, 30),
            )

            if response.status_code == 429:
                print("Gemini rate limit (429); switching to Cloudflare AI.", flush=True)
                break

            if response.status_code >= 500:
                if attempt == 0:
                    print(f"Gemini server error ({response.status_code}); retrying once in 3s.", flush=True)
                    time.sleep(3)
                    continue
                print(f"Gemini server error ({response.status_code}); switching provider.", flush=True)
                break

            response.raise_for_status()
            result = response.json()
            candidates = result.get("candidates", [])
            if candidates:
                parts = candidates[0].get("content", {}).get("parts", [])
                summary = " ".join(
                    part.get("text", "").strip()
                    for part in parts
                    if part.get("text")
                ).strip()
                if summary:
                    print("Gemini summary generated successfully.", flush=True)
                    return summary

            print("Gemini returned no usable text; switching provider.", flush=True)
            break

        except requests.Timeout:
            print("Gemini request timed out; switching provider.", flush=True)
            break
        except requests.RequestException as error:
            status = getattr(getattr(error, "response", None), "status_code", None)
            print(f"Gemini request failed (HTTP {status}): {error}; switching provider.", flush=True)
            break
        except (ValueError, KeyError, TypeError) as error:
            print(f"Gemini response parsing failed: {error}; switching provider.", flush=True)
            break

    summary = generate_with_cloudflare(prompt)
    if summary:
        return summary

    print("Both AI providers failed; skipping this article.", flush=True)
    return None


# =========================================================
# ARTICLE IMAGES - HIGH-QUALITY ORIGINAL FIRST, AI VISUAL BACKUP
# =========================================================

from urllib.parse import urljoin, urlparse


def rss_image_candidates(entry):
    candidates = []
    for item in entry.get("media_content", []) or []:
        if item.get("url"):
            candidates.append(item["url"])
    for item in entry.get("media_thumbnail", []) or []:
        if item.get("url"):
            candidates.append(item["url"])
    for item in entry.get("links", []) or []:
        if item.get("rel") == "enclosure" and item.get("href"):
            candidates.append(item["href"])
    html_content = " ".join([entry.get("summary", "") or "", entry.get("description", "") or ""])
    candidates.extend(re.findall(r'<img[^>]+(?:src|data-src)=["\']([^"\']+)["\']', html_content, flags=re.IGNORECASE))
    return candidates


def rss_video_candidates(entry):
    """Collect actual video enclosures exposed by the publisher's RSS feed."""
    candidates = []
    for item in entry.get("media_content", []) or []:
        media_type = (item.get("type") or "").lower()
        url = item.get("url")
        if url and (media_type.startswith("video/") or re.search(r"\.(mp4|mov|webm)(?:[?#]|$)", url, re.I)):
            candidates.append(url)
    for item in entry.get("links", []) or []:
        media_type = (item.get("type") or "").lower()
        if item.get("rel") == "enclosure" and media_type.startswith("video/") and item.get("href"):
            candidates.append(item["href"])
    return list(dict.fromkeys(candidates))


def article_page_videos(article_url):
    """Extract direct video URLs and embedded player URLs from the article itself."""
    try:
        response = session.get(article_url, timeout=(8, 20), allow_redirects=True)
        response.raise_for_status()
        page = response.text[:2_500_000]
        patterns = [
            r"""<meta\b[^>]*(?:property|name)=["'](?:og:video|og:video:url|og:video:secure_url|twitter:player:stream)["'][^>]*content=["']([^"']+)""",
            r"""<video\b[^>]*>.*?<source\b[^>]*src=["']([^"']+)""",
            r"""<source\b[^>]*src=["']([^"']+)["'][^>]*type=["']video/""",
            r"""<iframe\b[^>]*src=["']([^"']+)""",
            r"""["'](?:contentUrl|embedUrl|videoUrl|video_url)["']\s*:\s*["']([^"']+)""",
        ]
        candidates = []
        for pattern in patterns:
            candidates.extend(re.findall(pattern, page, flags=re.IGNORECASE | re.DOTALL))

        # Parse JSON-LD VideoObject metadata; publishers commonly hide the
        # actual MP4/player URL there instead of in a visible <video> element.
        for raw in re.findall(
            r"""<script\b[^>]*type=["']application/ld\+json["'][^>]*>(.*?)</script>""",
            page, flags=re.IGNORECASE | re.DOTALL,
        ):
            try:
                payload = json.loads(html.unescape(raw))
            except (ValueError, TypeError):
                continue
            stack = payload if isinstance(payload, list) else [payload]
            while stack:
                node = stack.pop()
                if isinstance(node, dict):
                    node_type = node.get("@type", [])
                    if isinstance(node_type, str):
                        node_type = [node_type]
                    if "VideoObject" in node_type:
                        for key in ("contentUrl", "embedUrl", "url"):
                            value = node.get(key)
                            if isinstance(value, str):
                                candidates.append(value)
                    stack.extend(value for value in node.values() if isinstance(value, (dict, list)))
                elif isinstance(node, list):
                    stack.extend(node)

        resolved = []
        for value in candidates:
            value = html.unescape(value).replace("\\/", "/")
            absolute = urljoin(response.url, value)
            if urlparse(absolute).scheme in ("http", "https"):
                resolved.append(absolute)
        return list(dict.fromkeys(resolved))
    except requests.RequestException as error:
        print(f"Could not inspect article page for video: {error}", flush=True)
        return []


def download_embedded_player_video(video_url):
    """Download a video from a player embedded by the selected publisher article."""
    host = (urlparse(video_url).hostname or "").lower()
    supported_hosts = ("youtube.com", "youtu.be", "vimeo.com", "dailymotion.com", "tiktok.com")
    if not any(host == item or host.endswith("." + item) for item in supported_hosts):
        return None
    try:
        with tempfile.TemporaryDirectory() as temp_dir:
            output_path = os.path.join(temp_dir, "publisher-video.%(ext)s")
            command = [
                "yt-dlp", "--no-warnings", "--no-playlist",
                "--match-filter", "duration > 0 & duration <= 600",
                "--max-filesize", "50M",
                "-f", "bv*[height<=720]+ba/b[height<=720]/b",
                "--merge-output-format", "mp4",
                "-o", output_path, video_url,
            ]
            subprocess.run(
                command, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                timeout=90, check=True,
            )
            files = [os.path.join(temp_dir, name) for name in os.listdir(temp_dir) if os.path.isfile(os.path.join(temp_dir, name))]
            if not files:
                return None
            with open(files[0], "rb") as source:
                data = source.read()
            if len(data) < 100_000 or len(data) > 50 * 1024 * 1024:
                return None
            print(f"Downloaded publisher-embedded player video ({len(data) / (1024 * 1024):.1f} MB).", flush=True)
            return BytesIO(data)
    except (OSError, subprocess.SubprocessError) as error:
        detail = getattr(error, "stderr", b"") or b""
        if isinstance(detail, bytes):
            detail = detail.decode("utf-8", errors="replace")
        print(
            f"Embedded player video download failed: {error}; "
            f"yt-dlp detail: {clean_text(detail)[-1200:]}",
            flush=True,
        )
        return None


def download_article_video(video_url):
    """Download a real publisher video within a conservative upload-size limit."""
    embedded = download_embedded_player_video(video_url)
    if embedded is not None:
        return embedded
    try:
        response = session.get(video_url, timeout=(10, 40), stream=True, allow_redirects=True)
        response.raise_for_status()
        content_type = response.headers.get("content-type", "").lower()
        if not (content_type.startswith("video/") or re.search(r"\.(mp4|m4v|mov|webm|ogv)(?:[?#]|$)", video_url, re.I)):
            print(f"Skipping non-video media: {content_type}", flush=True)
            return None
        chunks = []
        total = 0
        for chunk in response.iter_content(chunk_size=1024 * 1024):
            if not chunk:
                continue
            total += len(chunk)
            if total > 50 * 1024 * 1024:
                print("Skipping source video larger than 50 MB before optimization.", flush=True)
                return None
            chunks.append(chunk)
        if total < 100_000:
            print("Skipping unusually small video file.", flush=True)
            return None
        output = BytesIO(b"".join(chunks))
        output.seek(0)
        print(f"Accepted publisher video ({total // (1024 * 1024)} MB).", flush=True)
        return output
    except requests.RequestException as error:
        print(f"Could not download publisher video: {error}", flush=True)
        return None


def article_page_images(article_url):
    """Return publisher hero images, prioritizing Open Graph metadata."""
    try:
        response = session.get(article_url, timeout=(8, 15), allow_redirects=True)
        response.raise_for_status()
        page = response.text[:1_500_000]
        priorities = {"og:image": 0, "og:image:url": 1, "twitter:image": 2, "twitter:image:src": 3}
        found = []
        for tag in re.findall(r"<meta\b[^>]*>", page, flags=re.IGNORECASE):
            key_match = re.search(r'(?:property|name)=["\']([^"\']+)["\']', tag, flags=re.IGNORECASE)
            content_match = re.search(r'content=["\']([^"\']+)["\']', tag, flags=re.IGNORECASE)
            if key_match and content_match and key_match.group(1).lower() in priorities:
                key = key_match.group(1).lower()
                found.append((priorities[key], urljoin(response.url, html.unescape(content_match.group(1)))))
        found.sort(key=lambda item: item[0])
        return list(dict.fromkeys(url for _, url in found))
    except requests.RequestException as error:
        print(f"Could not inspect article page for images: {error}", flush=True)
        return []


def download_quality_image(image_url):
    """Reject thumbnails, logos, and low-resolution images."""
    try:
        response = session.get(image_url, timeout=(8, 25), stream=True, allow_redirects=True)
        response.raise_for_status()
        content_type = response.headers.get("content-type", "").lower()
        if not content_type.startswith("image/"):
            print(f"Skipping non-image response: {content_type}", flush=True)
            return None
        image_bytes = response.content
        if len(image_bytes) > 12 * 1024 * 1024:
            print("Skipping image larger than 12 MB.", flush=True)
            return None
        with Image.open(BytesIO(image_bytes)) as source:
            source.verify()
        with Image.open(BytesIO(image_bytes)) as source:
            width, height = source.size
            if width < 1280 or height < 720 or width / max(height, 1) < 1.15:
                print(f"Rejecting unsuitable image dimensions: {width}x{height}.", flush=True)
                return None
            image = ImageOps.exif_transpose(source).convert("RGB")
            output = BytesIO()
            image.save(output, format="JPEG", quality=95, optimize=True)
            output.seek(0)
            print(f"Accepted high-resolution publisher image: {width}x{height}.", flush=True)
            return output
    except (requests.RequestException, OSError, ValueError) as error:
        print(f"Could not use image {image_url}: {error}", flush=True)
        return None


def generate_article_visual(article):
    """Generate a photorealistic editorial image with channel branding and a story headline."""
    if not CLOUDFLARE_ACCOUNT_ID or not CLOUDFLARE_API_TOKEN:
        print("Cloudflare image generation is not configured.", flush=True)
        return None

    title = clean_text(article.get("title", "AI news"))
    description = clean_text(article.get("description", ""))[:1800]

    # Create a short, readable overlay headline from the real article title.
    overlay_title = title
    if len(overlay_title) > 68:
        overlay_title = overlay_title[:65].rsplit(" ", 1)[0].rstrip(" ,:;.-") + "…"

    prompt = f"""
Create a PHOTOREALISTIC EDITORIAL PHOTOGRAPH for this specific technology news story.

ARTICLE HEADLINE:
{title}

ARTICLE DETAILS:
{description}

WHAT TO PHOTOGRAPH:
Identify the concrete subject of this story and build one believable real-world
photographic scene around it. Show the relevant product, device, machine, research,
technology, workplace, or real-world application. Avoid generic computer scenes.
Use only details supported by the supplied article. If the exact product appearance
is unknown, create a plausible unbranded representation. Do not invent logos,
identifiable people, quotes, events, or capabilities.

PHOTOGRAPHIC QUALITY:
Professional technology-magazine editorial photography, natural lighting, realistic
materials and anatomy, sharp subject, strong composition, landscape 16:9.

COMPOSITION FOR BRANDING:
Keep the main subject clearly visible. Leave some darker, visually quiet negative
space along the lower edge so a clean title strip can be added later.
Do not place important objects or faces in that lower strip.

DO NOT CREATE:
A poster, infographic, collage, illustration, cartoon, 3D render, abstract art,
generic robot, random laptop, floating icons, glowing brain, or decorative tech art.
Do not include any text, letters, captions, logos, watermarks, or graphic overlays.
The result must look like a real photograph commissioned by a serious technology magazine.
"""
    url = f"https://api.cloudflare.com/client/v4/accounts/{CLOUDFLARE_ACCOUNT_ID}/ai/run/{IMAGE_MODEL}"
    headers = {"Authorization": f"Bearer {CLOUDFLARE_API_TOKEN}", "Content-Type": "application/json"}
    payload = {"prompt": prompt[:2048], "steps": 4}

    try:
        print(f"Generating branded editorial photograph for: {title}", flush=True)
        response = session.post(url, headers=headers, json=payload, timeout=(15, 90))
        response.raise_for_status()
        data = response.json()
        encoded = (data.get("result") or {}).get("image")
        if not encoded:
            print(f"Cloudflare image response contained no image: {str(data)[:500]}", flush=True)
            return None

        image_bytes = base64.b64decode(encoded)
        with Image.open(BytesIO(image_bytes)) as source:
            image = source.convert("RGB")
            width, height = image.size
            draw = ImageDraw.Draw(image, "RGBA")

            # Add a subtle dark editorial title band for reliable, legible typography.
            band_height = max(120, int(height * 0.25))
            band_top = height - band_height
            draw.rectangle((0, band_top, width, height), fill=(7, 12, 22, 205))

            margin_x = max(28, int(width * 0.045))
            margin_y = max(18, int(height * 0.035))
            brand = "FUCKING AI NEWS"
            brand_font_size = max(18, int(width * 0.023))
            title_font_size = max(26, int(width * 0.038))

            try:
                brand_font = ImageFont.truetype("DejaVuSans-Bold.ttf", brand_font_size)
                title_font = ImageFont.truetype("DejaVuSans-Bold.ttf", title_font_size)
            except OSError:
                brand_font = ImageFont.load_default()
                title_font = ImageFont.load_default()

            brand_y = band_top + margin_y
            draw.text((margin_x, brand_y), brand, font=brand_font, fill=(255, 190, 65, 255))

            # Wrap the headline to at most two lines, sized to fit the image.
            words = overlay_title.split()
            lines = []
            current = ""
            max_text_width = width - margin_x * 2
            for word in words:
                candidate = f"{current} {word}".strip()
                bounds = draw.textbbox((0, 0), candidate, font=title_font)
                if bounds[2] - bounds[0] <= max_text_width or not current:
                    current = candidate
                else:
                    lines.append(current)
                    current = word
            if current:
                lines.append(current)
            if len(lines) > 2:
                lines = [lines[0], lines[1].rsplit(" ", 1)[0] + "…"]

            title_y = brand_y + brand_font_size + max(8, int(height * 0.012))
            line_spacing = max(5, int(height * 0.008))
            for line in lines[:2]:
                draw.text((margin_x, title_y), line, font=title_font, fill=(255, 255, 255, 255))
                bounds = draw.textbbox((0, 0), line, font=title_font)
                title_y += (bounds[3] - bounds[1]) + line_spacing

            output = BytesIO()
            image.save(output, format="JPEG", quality=94, optimize=True)
            output.seek(0)
            print("Branded editorial image generated (channel name + story headline).", flush=True)
            return output
    except (requests.RequestException, ValueError, OSError) as error:
        print(f"Photorealistic image generation failed: {error}", flush=True)
        return None


def make_video_from_image(image):
    """Turn one story image into a short MP4 with an original electronic audio bed."""
    try:
        image.seek(0)
        audio = (
            "aevalsrc=0.035*sin(2*PI*110*t)*(0.55+0.45*sin(2*PI*0.5*t))"
            "+0.018*sin(2*PI*220*t)+0.009*sin(2*PI*330*t):s=44100:d=6"
        )
        command = [
            "ffmpeg", "-hide_banner", "-loglevel", "error",
            "-loop", "1", "-i", "pipe:0",
            "-f", "lavfi", "-i", audio,
            "-t", "6",
            "-vf",
            "scale=1280:720:force_original_aspect_ratio=increase,"
            "crop=1280:720,"
            "zoompan=z='min(zoom+0.0008,1.08)':d=144:s=1280x720:fps=24,"
            "format=yuv420p",
            "-map", "0:v:0", "-map", "1:a:0",
            "-af", "volume=0.8,afade=t=in:st=0:d=0.5,afade=t=out:st=5:d=1",
            "-c:v", "libx264", "-preset", "ultrafast",
            "-c:a", "aac", "-b:a", "96k", "-ar", "44100",
            "-shortest", "-movflags", "+faststart", "-f", "mp4", "pipe:1",
        ]
        result = subprocess.run(command, input=image.getvalue(),
                                stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                timeout=45, check=True)
        if not result.stdout:
            return None
        video = BytesIO(result.stdout)
        video.seek(0)
        print("Created a 6-second motion video with an original electronic audio bed.", flush=True)
        return video
    except (OSError, subprocess.SubprocessError) as error:
        print(f"Could not create daily video with audio: {error}", flush=True)
        return None



def optimize_video(video):
    """Create a seekable, Telegram-compatible MP4 with its index at the beginning."""
    try:
        video.seek(0)
        # A regular MP4 written to a real file allows FFmpeg to relocate the
        # moov atom with +faststart. A pipe cannot support that second pass.
        with tempfile.TemporaryDirectory() as temp_dir:
            output_path = os.path.join(temp_dir, "telegram-ready.mp4")
            command = [
                "ffmpeg", "-hide_banner", "-loglevel", "error", "-y",
                "-i", "pipe:0", "-t", "60",
                "-vf",
                "scale=1280:720:force_original_aspect_ratio=decrease,"
                "pad=1280:720:(ow-iw)/2:(oh-ih)/2,format=yuv420p",
                "-c:v", "libx264", "-preset", "veryfast",
                "-crf", "30", "-maxrate", "900k", "-bufsize", "1800k",
                "-c:a", "aac", "-b:a", "64k",
                "-movflags", "+faststart",
                output_path,
            ]
            subprocess.run(
                command, input=video.getvalue(), stdout=subprocess.PIPE,
                stderr=subprocess.PIPE, timeout=90, check=True
            )
            with open(output_path, "rb") as file:
                optimized_bytes = file.read()

        if not optimized_bytes:
            return None
        if len(optimized_bytes) > 20 * 1024 * 1024:
            print("Optimized video exceeds the 20 MB upload cap; skipping it.", flush=True)
            return None
        output = BytesIO(optimized_bytes)
        output.seek(0)
        print(
            f"Optimized seekable MP4: {len(optimized_bytes) / (1024 * 1024):.2f} MB; "
            "faststart enabled, audio retained at low bitrate, maximum duration 60 seconds.",
            flush=True,
        )
        return output
    except subprocess.CalledProcessError as error:
        detail = (error.stderr or b"").decode("utf-8", errors="replace").strip()
        print(f"Video optimization failed: {detail or error}", flush=True)
        return None
    except (OSError, subprocess.SubprocessError) as error:
        print(f"Video optimization failed: {error}", flush=True)
        return None

def commons_search_media(article, media_kind):
    """Find the most relevant high-quality Public Domain/CC0 Commons asset."""
    title = clean_text(article.get("title", ""))
    description = clean_text(article.get("description", ""))
    stop_words = {
        "about", "after", "before", "could", "their", "there", "these",
        "those", "will", "would", "with", "from", "into", "over", "under",
        "says", "said", "that", "this", "what", "when", "where", "which",
        "while", "using", "uses", "new", "latest", "more", "than", "have",
        "has", "how", "why", "the", "and", "for", "are", "was", "were",
        "its", "his", "her", "they", "them", "you", "your", "can", "now",
        "announces", "launches", "company", "today", "will"
    }
    title_terms = [
        word for word in re.findall(r"[a-zA-Z0-9]{3,}", title.lower())
        if word not in stop_words
    ][:8]
    if not title_terms:
        return None

    filetype = "filetype:video" if media_kind == "video" else "filetype:bitmap"
    # Run every query. A broad first query must not prevent more specific results
    # from being considered after irrelevant files are returned.
    searches = [
        f"{filetype} " + " ".join(title_terms[:4]),
        f"{filetype} " + " ".join(title_terms[:2]),
        f"{filetype} " + title_terms[0],
    ]
    headers = {"User-Agent": "FuckingAINewsBot/1.0 (rights-cleared media lookup)"}
    pages_by_title = {}

    for search_term in searches:
        params = {
            "action": "query", "format": "json", "generator": "search",
            "gsrnamespace": 6, "gsrsearch": search_term, "gsrlimit": 50,
            "prop": "imageinfo", "iiprop": "url|mime|size|extmetadata",
        }
        try:
            response = session.get(
                "https://commons.wikimedia.org/w/api.php",
                params=params, headers=headers, timeout=(8, 20),
            )
            response.raise_for_status()
            pages = (response.json().get("query") or {}).get("pages") or {}
            pages_by_title.update(pages)
        except (requests.RequestException, ValueError) as error:
            print(f"Wikimedia Commons {media_kind} search failed: {error}", flush=True)

    # Keep only Public Domain and CC0 assets, so no attribution is required.
    allowed_prefixes = ("cc0", "public domain")
    candidates = []
    for page in pages_by_title.values():
        imageinfo = (page.get("imageinfo") or [{}])[0]
        mime = (imageinfo.get("mime") or "").lower()
        if media_kind == "video" and not mime.startswith("video/"):
            continue
        if media_kind == "image" and not mime.startswith("image/"):
            continue

        metadata = imageinfo.get("extmetadata") or {}
        license_name = clean_text((metadata.get("LicenseShortName") or {}).get("value", ""))
        normalized_license = license_name.lower().strip()
        if not any(normalized_license.startswith(prefix) for prefix in allowed_prefixes):
            continue

        width = int(imageinfo.get("width") or 0)
        height = int(imageinfo.get("height") or 0)
        if media_kind == "image" and (width < 1280 or height < 720):
            continue
        if media_kind == "video" and (width < 640 or height < 360):
            continue

        file_title = page.get("title", "")
        file_terms = set(re.findall(r"[a-zA-Z0-9]{3,}", file_title.lower()))
        overlap = sum(1 for term in title_terms if term in file_terms)
        if overlap == 0:
            continue
        media_url = imageinfo.get("url")
        if not media_url:
            continue

        # Prefer exact subject matches and larger, landscape media.
        # Reject loose keyword collisions that produce unrelated media.
        if overlap < 2:
            continue
        score = overlap * 100 + min(width * height // 1_000_000, 50)
        candidates.append((score, {
            "url": media_url,
            "attribution": None,
            "file_page": "https://commons.wikimedia.org/wiki/" + requests.utils.quote(file_title.replace(" ", "_")),
            "file_title": file_title,
            "width": width,
            "height": height,
            "license": license_name,
        }))

    if not candidates:
        print(f"No relevant high-quality Public Domain/CC0 Commons {media_kind} found.", flush=True)
        return None

    candidates.sort(key=lambda item: item[0], reverse=True)
    selected = candidates[0][1]
    print(
        f"Selected relevant Commons {media_kind}: {selected['file_title']} "
        f"({selected['width']}x{selected['height']}, {selected['license']}).",
        flush=True,
    )
    return selected


def video_asset_key(video_url):
    """Stable identity for a video URL; ignore expiring tracking/signature query strings."""
    parsed = urlparse(video_url)
    return f"{parsed.netloc.lower()}{parsed.path.rstrip('/').lower()}"


def get_article_video(article, video_history=None):
    """
    Use only video files explicitly embedded in this exact publisher article.
    Never keyword-search a stock/media library for loosely related footage.
    """
    video_history = video_history or []
    candidates = list(article.get("video_candidates") or [])
    # Article-page metadata/video tags are direct publisher-page references,
    # unlike broad external media searches.
    candidates.extend(article_page_videos(article.get("link", "")))

    unique_candidates = []
    seen_keys = set()
    for candidate in candidates:
        candidate = urljoin(article.get("link", ""), html.unescape(candidate))
        key = video_asset_key(candidate)
        if not key or key in seen_keys:
            continue
        seen_keys.add(key)
        unique_candidates.append((candidate, key))

    used_assets = set()
    for item in video_history:
        asset = item.get("asset") if isinstance(item, dict) else item
        if asset:
            # Support both new normalized keys and legacy exact URL/file-name entries.
            used_assets.add(str(asset))
            if str(asset).startswith(("http://", "https://")):
                used_assets.add(video_asset_key(str(asset)))

    # Try every publisher-embedded candidate first. Even when the page exposes
    # no video URL at all, continue to the rights-cleared related-video fallback.
    for video_url, asset_key in unique_candidates:
        if asset_key in used_assets or video_url in used_assets:
            print(f"Skipping previously used publisher video: {asset_key}", flush=True)
            continue
        video = download_article_video(video_url)
        if video is None:
            continue
        article["_selected_video_asset"] = asset_key
        print(f"Selected publisher video embedded in this article: {asset_key}", flush=True)
        return video, None

    if not unique_candidates:
        print("No publisher video URL was exposed; searching for a related rights-cleared video.", flush=True)
    else:
        print("No downloadable fresh publisher video; searching for a related rights-cleared video.", flush=True)
    commons_video = commons_search_media(article, "video")
    if commons_video:
        video = download_article_video(commons_video["url"])
        if video is not None:
            asset_key = video_asset_key(commons_video["url"])
            if asset_key not in used_assets:
                article["_selected_video_asset"] = asset_key
                print(
                    f"Selected rights-cleared Commons video: {commons_video['file_title']} "
                    f"({commons_video['license']}).",
                    flush=True,
                )
                return video, None
            print(f"Skipping previously used Commons video: {asset_key}", flush=True)

    print("No fresh, downloadable, rights-cleared video found; using a photo.", flush=True)
    return None, None


def get_article_image(article):
    """Prefer a real, openly licensed Commons photo; use generated art only as fallback."""
    media = commons_search_media(article, "image")
    if media:
        image = download_quality_image(media["url"])
        if image is not None:
            return image, media["attribution"]

    generated = generate_article_visual(article)
    if generated is not None:
        return generated, None
    print("No rights-cleared photo or generated image is available.", flush=True)
    return None, None


# =========================================================

# TELEGRAM PUBLISHING
# =========================================================
def build_hashtags(title, description="", summary=""):
    """Create varied, topic-relevant hashtags from the actual story."""
    title_text = clean_text(title).lower()
    description_text = clean_text(description).lower()
    summary_text = clean_text(summary).lower()
    full_text = f"{title_text} {description_text} {summary_text}"

    # Each tag has focused signals. Title matches carry more weight than
    # passing mentions in the description or summary.
    categories = [
        (("#OpenAI", ("openai", "chatgpt", "gpt-4", "gpt-5", "sora")),),
        (("#Anthropic", ("anthropic", "claude")),),
        (("#GoogleAI", ("google deepmind", "deepmind", "gemini", "google ai")),),
        (("#NVIDIA", ("nvidia", "cuda", "blackwell")),),
        (("#MicrosoftAI", ("microsoft", "copilot", "azure ai")),),
        (("#MetaAI", ("meta ai", "llama model", "llama 3", "llama 4")),),
        (("#Grok", ("xai", "grok")),),
        (("#MistralAI", ("mistral",)),),
        (("#PerplexityAI", ("perplexity",)),),
        (("#AppleIntelligence", ("apple intelligence",)),),
        (("#Robotics", ("humanoid", "robotics", "robot", "industrial robot")),),
        (("#AIChips", ("semiconductor", "gpu", "chip", "processor", "accelerator")),),
        (("#LLMs", ("large language model", "language model", "llm", "foundation model")),),
        (("#AIAgents", ("ai agent", "ai agents", "agentic", "autonomous agent")),),
        (("#AIImage", ("text-to-image", "image generation", "image generator", "midjourney", "stable diffusion")),),
        (("#AIVideo", ("video generation", "ai video", "text-to-video", "runway", "kling")),),
        (("#AIAudio", ("voice cloning", "speech synthesis", "text-to-speech", "audio generation")),),
        (("#AISecurity", ("cybersecurity", "data breach", "vulnerability", "privacy", "security")),),
        (("#AIResearch", ("research", "study", "scientist", "paper", "benchmark", "experiment")),),
        (("#AIStartups", ("startup", "funding", "investment", "venture capital", "raises")),),
        (("#FutureOfWork", ("workforce", "employment", "layoff", "hiring", "jobs", "automation at work")),),
        (("#AIHealthcare", ("healthcare", "medical", "medicine", "diagnosis", "drug discovery")),),
        (("#EdTech", ("education", "classroom", "student", "teacher", "learning")),),
        (("#AIRegulation", ("regulation", "regulatory", "legislation", "lawmakers", "copyright", "lawsuit")),),
        (("#AIForDevelopers", ("developer", "coding", "programming", "code assistant", "software engineering")),),
        (("#AIInfrastructure", ("cloud", "datacenter", "data center", "infrastructure")),),
        (("#EnergyTech", ("energy", "electricity", "power grid", "renewable")),),
        (("#EnterpriseAI", ("enterprise", "business software", "customer service", "sales automation")),),
        (("#AutonomousVehicles", ("autonomous vehicle", "self-driving", "driverless")),),
        (("#Deepfakes", ("deepfake", "synthetic media", "digital identity")),),
        (("#AICreativity", ("creative", "design tool", "music generation", "content creation")),),
        (("#AIData", ("data", "dataset", " 데이터", "analytics", "data centre")),),
        (("#TechPolicy", ("policy", "government", "senate", "congress", "national security")),),
        (("#TechBusiness", ("acquisition", "merger", "revenue", "valuation", "ipo")),),
    ]

    scored = []
    for group in categories:
        tag, keywords = group[0]
        title_hits = sum(1 for keyword in keywords if keyword in title_text)
        body_hits = sum(1 for keyword in keywords if keyword in description_text or keyword in summary_text)
        if title_hits or body_hits:
            scored.append((title_hits * 5 + body_hits, tag))

    # Prefer the story's strongest signals, but include a second topic when
    # it adds context. Stable ordering keeps the same story reproducible.
    scored.sort(key=lambda item: item[0], reverse=True)
    result = []
    for _, tag in scored:
        if tag not in result:
            result.append(tag)
        if len(result) == 3:
            break

    # For stories outside the taxonomy, derive tags from meaningful headline
    # terms instead of attaching the same generic hashtag to every post.
    if not result:
        stop_words = {
            "about", "after", "before", "could", "their", "there", "these",
            "those", "will", "would", "with", "from", "into", "over", "under",
            "says", "said", "that", "this", "what", "when", "where", "which",
            "while", "using", "uses", "new", "latest", "more", "than", "have",
            "has", "how", "why", "the", "and", "for", "are", "was", "were",
            "its", "his", "her", "they", "them", "you", "your", "can", "now",
            "announces", "launches", "company", "today", "into", "after",
        }
        terms = []
        for word in re.findall(r"[a-z0-9]+", title_text):
            if len(word) >= 4 and word not in stop_words and word not in terms:
                terms.append(word)
        for word in terms[:2]:
            result.append("#" + word.capitalize())

    # #AI is a useful broad discovery tag, but it is never the entire set.
    result.append("#AI")
    return " ".join(result[:3])


def publish(article, force_video=False, recent_posts=None, video_history=None):
    title = clean_text(article["title"])
    link = article["link"]

    print(f"Preparing article: {title}", flush=True)
    print(f"Importance score: {article.get('score', 0)}", flush=True)

    print("Creating news summary...", flush=True)
    summary = create_summary(article, recent_posts)
    if not summary:
        print("Skipping post because no acceptable AI-written summary was generated.", flush=True)
        return False

    print("Media priority: relevant PD/CC0 video > relevant 1280x720+ PD/CC0 photo > generated image.", flush=True)
    video, media_attribution = get_article_video(article, video_history)

    image = None
    if video is None:
        print("No rights-cleared publisher video found; checking for a reusable photo.", flush=True)
        image, media_attribution = get_article_image(article)
        if image is None:
            print("No reusable photo or generated image is available; skipping this post.", flush=True)
            return False

        # A still image with a generic zoom effect is not a real news video.
        # Keep it as a photo rather than publishing repetitive filler clips.
        print("No fresh rights-cleared video found; publishing this story as a photo.", flush=True)

    if video is not None:
        optimized_video = optimize_video(video)
        if optimized_video is not None:
            video = optimized_video
        else:
            print("Video unavailable after optimization; falling back to the photo priority chain.", flush=True)
            video = None
            image, media_attribution = get_article_image(article)
            if image is None:
                print("No fallback image is available; skipping this post.", flush=True)
                return False

    safe_title = html.escape(title[:180])
    safe_link = html.escape(link, quote=True)

    attribution_line = ""
    if media_attribution:
        safe_attribution = html.escape(media_attribution[:350], quote=True)
        attribution_line = f"\n\n<code>{safe_attribution}</code>"

    footer = (
        f"\n\n🔥 <b>{CHANNEL_NAME}</b>\n"
        f'<a href="{safe_link}">Read the full story</a>'
        f'{attribution_line}\n'
        f'<a href="https://t.me/share/url?url=https%3A%2F%2Ft.me%2FFuckingAINews&text=Sharp%20AI%20news%20without%20the%20corporate%20bullshit.%20Join%20Fucking%20AI%20News.">↗ Share this channel with a friend</a>'
    )

    prefix = f"<b>🚨 {safe_title}</b>\n\n"

    available = max(
        0,
        1024 - len(prefix) - len(footer) - 5,
    )

    safe_summary = html.escape(summary[:available])

    hashtags = html.escape(build_hashtags(title, article.get("description", ""), summary))
    caption = prefix + safe_summary + "\n\n" + hashtags + footer

    try:
        if video is not None:
            print("Publishing this story as a Telegram video...", flush=True)
            video.seek(0)
            response = session.post(
                f"https://api.telegram.org/bot{BOT_TOKEN}/sendVideo",
                data={"chat_id": CHANNEL, "caption": caption, "parse_mode": "HTML"},
                files={"video": ("publisher-news-video.mp4", video, "video/mp4")},
                timeout=(15, 90),
            )
        else:
            print("Publishing a single-photo Telegram post...", flush=True)
            image.seek(0)
            response = session.post(
                f"https://api.telegram.org/bot{BOT_TOKEN}/sendPhoto",
                data={"chat_id": CHANNEL, "caption": caption, "parse_mode": "HTML"},
                files={"photo": ("story-image.jpg", image, "image/jpeg")},
                timeout=(10, 45),
            )

        if not response.ok:
            print(
                f"Telegram API HTTP {response.status}: {clean_text(response.text)[:1500]}",
                flush=True,
            )
        response.raise_for_status()
        result = response.json()
        if not result.get("ok"):
            raise RuntimeError(f"Telegram error: {result}")

        print(f"{CHANNEL_NAME} post published successfully.", flush=True)
        if recent_posts is not None:
            recent_posts.append(clean_text(summary))
            save_comedy_history(recent_posts)
        return True

    except Exception as error:
        print(f"Telegram publishing failed: {error}", flush=True)
        return False


# =========================================================
# MAIN
# =========================================================
def main():
    print("=" * 50, flush=True)
    print(f"Starting {CHANNEL_NAME} bot", flush=True)
    print(f"Gemini model: {GEMINI_MODEL}", flush=True)
    print("=" * 50, flush=True)

    posted = load_posted()
    comedy_history = load_comedy_history()
    source_history = load_source_history()
    article_history = load_json_list(ARTICLE_HISTORY_FILE)
    video_history = load_json_list(VIDEO_HISTORY_FILE)
    articles = fetch_news()

    published_count = 0
    attempted = set()
    # The scheduled workflow runs at 06, 09, 12, 15, 18 and 21 UTC.
    force_daily_video = datetime.now(timezone.utc).hour == 12
    if force_daily_video:
        print("Today's daily-video slot is active.", flush=True)

    while published_count < MAX_POSTS:
        article = choose_article(articles, posted, attempted, source_history, article_history)
        if article is None:
            break

        print(
            f"Selected article: {article['title']} | Source: {article.get('source', 'unknown')}",
            flush=True,
        )

        success = publish(
            article, force_video=force_daily_video,
            recent_posts=comedy_history, video_history=video_history,
        )
        # Failed stories are skipped only for this run, not permanently.
        attempted.add(article["link"])

        if success:
            posted.add(article["link"])
            save_posted(posted)
            source_history.append(article.get("source", "unknown"))
            save_source_history(source_history)
            article_history.append({
                "title": clean_text(article.get("title", "")),
                "link": article.get("link", ""),
                "source": article.get("source", "unknown"),
                "published": datetime.now(timezone.utc).isoformat(),
            })
            save_json_list(ARTICLE_HISTORY_FILE, article_history, MAX_ARTICLE_HISTORY)
            selected_video = article.get("_selected_video_asset")
            if selected_video:
                video_history.append({
                    "asset": selected_video,
                    "article": clean_text(article.get("title", "")),
                    "used": datetime.now(timezone.utc).isoformat(),
                })
                save_json_list(VIDEO_HISTORY_FILE, video_history, MAX_VIDEO_HISTORY)
            published_count += 1
            print(f"Successfully published: {article['title']}", flush=True)

    print("=" * 50, flush=True)
    print(
        f"Finished. Published {published_count} article(s).",
        flush=True,
    )
    print("=" * 50, flush=True)


if __name__ == "__main__":
    main()

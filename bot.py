
import os
import json
import html
import base64
import re
from io import BytesIO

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

MAX_POSTS = 1
POSTED_FILE = "posted.json"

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

FEEDS = [
    "https://techcrunch.com/category/artificial-intelligence/feed/",
    "https://openai.com/news/rss.xml",
    "https://blog.google/technology/ai/rss/",
    "https://www.theverge.com/rss/ai-artificial-intelligence/index.xml",
    "https://news.mit.edu/rss/topic/artificial-intelligence2",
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

    score = 0

    high_priority = [
        "breakthrough",
        "launches",
        "announces",
        "released",
        "new model",
        "frontier model",
        "major update",
        "artificial general intelligence",
        "agi",
        "gpt-5",
        "gemini",
        "claude",
        "openai",
        "anthropic",
        "nvidia",
        "deepmind",
        "ai chip",
        "robotics",
        "autonomous",
    ]

    medium_priority = [
        "artificial intelligence",
        "machine learning",
        "generative ai",
        "large language model",
        "funding",
        "investment",
        "acquisition",
        "partnership",
        "research",
        "startup",
        "chatbot",
        "agent",
        "automation",
    ]

    low_priority = [
        "opinion",
        "podcast",
        "interview",
        "weekly roundup",
        "newsletter",
    ]

    for keyword in high_priority:
        if keyword in title:
            score += 5
        elif keyword in description:
            score += 2

    for keyword in medium_priority:
        if keyword in title:
            score += 3
        elif keyword in description:
            score += 1

    for keyword in low_priority:
        if keyword in title:
            score -= 3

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
                    "description": description,
                    "published_parsed": entry.get("published_parsed"),
                    "image_candidates": rss_image_candidates(entry),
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


def build_summary_prompt(title, description):
    return f"""
You write for Fucking AI News: sharp, funny, irreverent tech journalism.
Turn the source into a post that sounds like a witty friend, not a corporate press release.

SOURCE FACTS:
HEADLINE: {title}
ARTICLE: {description[:4000]}

STYLE:
- Open with a punchy, genuinely funny hook. Be entertaining, sarcastic and occasionally cheeky.
- Profanity is welcome when natural: fuck, fucking, bullshit, damn, shitshow. Do not force it.
- Explain exactly what happened and why it matters in plain conversational English.
- Roast corporate hype, absurd partnerships, inflated promises and tech-industry nonsense.
- Avoid generic filler, especially "Here's another development", "the hype can wait", and "the actual details are what matter".
- Do not invent facts, quotes, numbers, motives, risks or allegations.
- For serious topics, keep facts respectful; aim jokes at institutional absurdity, never victims.
- Write 45–75 words in 3–5 short sentences.
- No headline, hashtags, greeting, links or call to action. Return ONLY the post.
- Make the first sentence specific to THIS story, not a reusable generic hook.

STYLE EXAMPLE (do not copy its facts):
"OpenAI is teaming up with a nuclear weapons lab. Well, that's a cheerful combination. The two are working on ways to test the biological risks of powerful AI models. Because apparently making AI smarter wasn't stressful enough."

Write the post now.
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
                "content": "You are the witty, fact-focused editor of Fucking AI News. Follow the user's requested format exactly.",
            },
            {"role": "user", "content": prompt},
        ],
        "max_tokens": 220,
        "temperature": 0.9,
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


def create_summary(article):
    title = clean_text(article["title"])
    description = clean_text(article["description"])
    prompt = build_summary_prompt(title, description)

    payload = {
        "contents": [{"role": "user", "parts": [{"text": prompt}]}],
        "generationConfig": {"temperature": 0.9, "maxOutputTokens": 250},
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
# ORIGINAL ARTICLE IMAGES
# =========================================================

from urllib.parse import urljoin


def rss_image_candidates(entry):
    """Collect original image URLs exposed by the RSS entry."""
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

    html_content = " ".join([
        entry.get("summary", "") or "",
        entry.get("description", "") or "",
    ])

    for match in re.findall(
        r'<img[^>]+(?:src|data-src)=["\']([^"\']+)["\']',
        html_content,
        flags=re.IGNORECASE,
    ):
        candidates.append(match)

    return candidates


def article_page_image(article_url):
    """Read the article's Open Graph/Twitter image metadata."""
    try:
        response = session.get(
            article_url,
            timeout=(8, 15),
            allow_redirects=True,
        )
        response.raise_for_status()
        page = response.text[:1_500_000]

        meta_tags = re.findall(r"<meta\b[^>]*>", page, flags=re.IGNORECASE)
        for tag in meta_tags:
            property_match = re.search(
                r'(?:property|name)=["\']([^"\']+)["\']',
                tag,
                flags=re.IGNORECASE,
            )
            content_match = re.search(
                r'content=["\']([^"\']+)["\']',
                tag,
                flags=re.IGNORECASE,
            )

            if not property_match or not content_match:
                continue

            key = property_match.group(1).lower()
            if key in ("og:image", "og:image:url", "twitter:image", "twitter:image:src"):
                return urljoin(response.url, html.unescape(content_match.group(1)))

    except requests.RequestException as error:
        print(f"Could not inspect article page for its image: {error}", flush=True)

    return None


def get_article_image(article):
    """Download the publisher's real article image; never generate a substitute."""
    candidates = list(article.get("image_candidates", []))

    if not candidates:
        print("No image in RSS; checking article metadata...", flush=True)
        page_image = article_page_image(article["link"])
        if page_image:
            candidates.append(page_image)

    # De-duplicate while preserving source priority.
    candidates = list(dict.fromkeys(
        urljoin(article["link"], url) for url in candidates if url
    ))

    for image_url in candidates[:8]:
        try:
            print(f"Trying original article image: {image_url}", flush=True)
            response = session.get(
                image_url,
                timeout=(8, 25),
                stream=True,
                allow_redirects=True,
            )
            response.raise_for_status()

            content_type = response.headers.get("content-type", "").lower()
            if not content_type.startswith("image/"):
                print(f"Skipping non-image response: {content_type}", flush=True)
                continue

            image_bytes = response.content
            if len(image_bytes) > 10 * 1024 * 1024:
                print("Skipping image larger than 10 MB.", flush=True)
                continue

            # Validate the file and normalize its encoding for Telegram.
            with Image.open(BytesIO(image_bytes)) as source:
                source.verify()

            with Image.open(BytesIO(image_bytes)) as source:
                image = source.convert("RGB")
                output = BytesIO()
                image.save(output, format="JPEG", quality=94)
                output.seek(0)

            print("Original publisher image downloaded successfully.", flush=True)
            return output

        except (requests.RequestException, OSError, ValueError) as error:
            print(f"Could not use image {image_url}: {error}", flush=True)

    # One page-metadata attempt even when RSS had candidates that failed.
    page_image = article_page_image(article["link"])
    if page_image and page_image not in candidates:
        try:
            response = session.get(page_image, timeout=(8, 25))
            response.raise_for_status()
            if response.headers.get("content-type", "").lower().startswith("image/"):
                with Image.open(BytesIO(response.content)) as source:
                    image = source.convert("RGB")
                    output = BytesIO()
                    image.save(output, format="JPEG", quality=94)
                    output.seek(0)
                print("Original article image downloaded from page metadata.", flush=True)
                return output
        except (requests.RequestException, OSError, ValueError) as error:
            print(f"Page image download failed: {error}", flush=True)

    print("No usable original image found; this article will be skipped.", flush=True)
    return None


# =========================================================
# TELEGRAM PUBLISHING
# =========================================================

def publish(article):
    title = clean_text(article["title"])
    link = article["link"]

    print(f"Preparing article: {title}", flush=True)
    print(f"Importance score: {article.get('score', 0)}", flush=True)

    print("Creating news summary...", flush=True)
    summary = create_summary(article)
    if not summary:
        print("Skipping post because no acceptable AI-written summary was generated.", flush=True)
        return False

    print("Fetching the original article image...", flush=True)
    image = get_article_image(article)
    if image is None:
        print("Skipping post because no original image is available.", flush=True)
        return False

    safe_title = html.escape(title[:180])
    safe_link = html.escape(link, quote=True)

    footer = (
        f"\n\n🔥 <b>{CHANNEL_NAME}</b>\n"
        f'<a href="{safe_link}">Read the full story</a>\n'
        f'<a href="https://t.me/FuckingAINews">Join the channel</a>'
    )

    prefix = f"<b>🚨 {safe_title}</b>\n\n"

    available = max(
        0,
        1024 - len(prefix) - len(footer) - 5,
    )

    safe_summary = html.escape(summary[:available])

    caption = prefix + safe_summary + footer

    telegram_url = (
        f"https://api.telegram.org/bot{BOT_TOKEN}/sendPhoto"
    )

    image.seek(0)

    files = {
        "photo": ("original-news-photo.jpg", image, "image/jpeg"),
    }

    data = {
        "chat_id": CHANNEL,
        "caption": caption,
        "parse_mode": "HTML",
    }

    try:
        print("Sending post to Telegram...", flush=True)

        response = session.post(
            telegram_url,
            data=data,
            files=files,
            timeout=(10, 30),
        )

        response.raise_for_status()

        result = response.json()

        if not result.get("ok"):
            raise RuntimeError(f"Telegram error: {result}")

        print(
            f"{CHANNEL_NAME} post published successfully.",
            flush=True,
        )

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
    articles = fetch_news()

    published_count = 0

    for article in articles:
        if published_count >= MAX_POSTS:
            break

        if article["link"] in posted:
            continue

        print(
            f"Selected article: {article['title']}",
            flush=True,
        )

        success = publish(article)

        if success:
            posted.add(article["link"])
            save_posted(posted)

            published_count += 1

            print(
                f"Successfully published: {article['title']}",
                flush=True,
            )

    print("=" * 50, flush=True)
    print(
        f"Finished. Published {published_count} article(s).",
        flush=True,
    )
    print("=" * 50, flush=True)


if __name__ == "__main__":
    main()

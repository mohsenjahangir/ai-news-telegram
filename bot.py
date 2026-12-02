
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
# GEMINI NEWS SUMMARY - DIRECT REST API
# =========================================================

def create_summary(article):
    title = clean_text(article["title"])
    description = clean_text(article["description"])

    prompt = f"""
You write for Fucking AI News: a sharp, funny, irreverent tech-news channel.
Write like a brutally honest friend who understands technology, not a corporate press release.

FACTS FROM THE SOURCE:
HEADLINE: {title}
SOURCE TEXT: {description[:4000]}

STYLE:
- Open with a punchy hook that makes people want to read.
- Explain what actually happened and why it matters in plain English.
- Be witty, sarcastic and cheeky. Roast hype or absurd decisions when the facts justify it.
- Natural profanity is welcome: fuck, fucking, bullshit, shitshow, damn. Never force it.
- Avoid corporate filler such as "highlighting the importance" or "in an increasingly...".
- Never invent facts, quotes, statistics, motives or allegations.
- Do not exaggerate what the source establishes.
- Treat serious harm and victims respectfully.
- Write 45–75 words in 3–5 short sentences.
- No hashtags, greeting, title or call to action. Return only the finished post.
"""

    payload = {
        "contents": [
            {
                "role": "user",
                "parts": [
                    {"text": prompt}
                ],
            }
        ],
        "generationConfig": {
            "temperature": 0.85,
            "maxOutputTokens": 250,
        },
    }

    headers = {
        "x-goog-api-key": GEMINI_API_KEY,
        "Content-Type": "application/json",
    }

    try:
        print("Sending direct Gemini REST request...", flush=True)

        response = session.post(
            GEMINI_API_URL,
            headers=headers,
            json=payload,
            timeout=(10, 30),
        )

        response.raise_for_status()

        result = response.json()

        candidates = result.get("candidates", [])

        if candidates:
            parts = (
                candidates[0]
                .get("content", {})
                .get("parts", [])
            )

            summary = " ".join(
                part.get("text", "").strip()
                for part in parts
                if part.get("text")
            ).strip()

            if summary:
                print("Gemini summary generated successfully.", flush=True)
                return summary

        print("Gemini returned no usable text.", flush=True)

    except requests.Timeout:
        print(
            "Gemini timed out after 30 seconds. Using RSS fallback.",
            flush=True,
        )

    except requests.RequestException as error:
        print(f"Gemini API request failed: {error}", flush=True)

    except (ValueError, KeyError, TypeError) as error:
        print(f"Gemini response error: {error}", flush=True)

    print("Using RSS fallback summary.", flush=True)

    return (
        clean_text(description)[:700]
        or "A new development in the world of AI."
    )


# =========================================================
# FALLBACK IMAGE
# =========================================================

def add_image_branding(image, title):
    """Overlay the real story headline and channel identity on every image."""
    image = ImageOps.fit(image.convert("RGB"), (1200, 675),
                         method=Image.Resampling.LANCZOS)
    overlay = Image.new("RGBA", image.size, (0, 0, 0, 0))
    draw = ImageDraw.Draw(overlay)
    draw.rounded_rectangle((32, 365, 1168, 638), radius=26,
                           fill=(7, 8, 18, 218),
                           outline=(255, 65, 85, 230), width=3)
    try:
        headline_font = ImageFont.truetype("DejaVuSans-Bold.ttf", 39)
        brand_font = ImageFont.truetype("DejaVuSans-Bold.ttf", 27)
        handle_font = ImageFont.truetype("DejaVuSans.ttf", 23)
    except OSError:
        headline_font = brand_font = handle_font = ImageFont.load_default()

    # Show the actual article headline, not an invented claim.
    words, lines, current = clean_text(title).split(), [], ""
    for word in words:
        candidate = (current + " " + word).strip()
        if len(candidate) > 38 and current:
            lines.append(current)
            current = word
        else:
            current = candidate
    if current:
        lines.append(current)
    if len(lines) > 3:
        lines = lines[:3]
        lines[2] = lines[2].rstrip(" .") + "..."

    y = 390
    for line in lines:
        draw.text((64, y), line, font=headline_font,
                  fill=(255, 255, 255, 255))
        y += 51
    draw.text((64, 575), "FUCKING AI NEWS", font=brand_font,
              fill=(255, 205, 55, 255))
    draw.text((825, 580), "@FuckingAINews", font=handle_font,
              fill=(235, 235, 245, 255))

    branded = Image.alpha_composite(image.convert("RGBA"), overlay).convert("RGB")
    output = BytesIO()
    branded.save(output, format="JPEG", quality=91)
    output.seek(0)
    return output


def create_fallback_image(title):
    image = Image.new("RGB", (1200, 675), (20, 15, 35))
    draw = ImageDraw.Draw(image)
    draw.ellipse((760, -240, 1420, 420), fill=(100, 30, 130))
    draw.ellipse((-220, 390, 430, 1040), fill=(130, 25, 40))
    # A comic robot keeps fallback posts on-brand.
    draw.rounded_rectangle((430, 85, 770, 390), radius=85, fill=(75, 88, 120))
    draw.rounded_rectangle((480, 175, 720, 270), radius=28, fill=(12, 15, 28))
    draw.ellipse((520, 200, 575, 245), fill=(80, 220, 255))
    draw.ellipse((625, 200, 680, 245), fill=(80, 220, 255))
    draw.arc((535, 255, 675, 350), 10, 170, fill=(255, 205, 55), width=9)
    draw.rounded_rectangle((510, 55, 690, 125), radius=18, fill=(220, 35, 55))
    return add_image_branding(image, title)


# =========================================================

def generate_ai_image(article):
    title = clean_text(article["title"])
    description = clean_text(article["description"])

    print("Creating news image...", flush=True)

    if not CLOUDFLARE_ACCOUNT_ID or not CLOUDFLARE_API_TOKEN:
        print("Cloudflare credentials missing.", flush=True)
        return create_fallback_image(title)

    endpoint = (
        "https://api.cloudflare.com/client/v4/accounts/"
        f"{CLOUDFLARE_ACCOUNT_ID}/ai/run/{IMAGE_MODEL}"
    )

    headers = {
        "Authorization": f"Bearer {CLOUDFLARE_API_TOKEN}",
        "Content-Type": "application/json",
    }

    image_prompt = f"""
Create a hilarious, high-quality editorial cartoon for
Fucking AI News.

NEWS STORY:
{title}

CONTEXT:
{description[:350]}

MAIN CHARACTER:
A funny fictional robot mascot with a mischievous grin,
oversized sunglasses, headphones, and a red baseball cap.
Give the robot an exaggerated comic expression and cheeky
personality. It should look like a sarcastic troublemaker.

VISUAL STYLE:
- Premium 3D cartoon illustration.
- Funny, rebellious, slightly crazy personality.
- Neon red, purple, electric blue and yellow accents.
- Cinematic lighting and detailed environments.
- Strong visual storytelling and expressive characters.
- Use a clever visual metaphor connected to the news.
- Attractive, memorable, funny and highly shareable.
- Occasionally include a funny fictional dog or other
  character if it helps tell the story.

IMPORTANT:
- Keep the image directly related to the actual news.
- Do not invent scandals or false events involving real people.
- Use fictional characters for invented comic situations.
- For tragedies and serious harm, use respectful imagery.
- No text, captions, logos, signatures or watermarks.

Create a polished, eye-catching editorial illustration.
"""

    payload = {
        "prompt": image_prompt[:1950],
        "steps": 4,
    }

    try:
        print("Sending image request to Cloudflare FLUX...", flush=True)

        response = session.post(
            endpoint,
            headers=headers,
            json=payload,
            timeout=(10, 90),
        )

        response.raise_for_status()

        content_type = response.headers.get("content-type", "")

        if "image" in content_type:
            image_bytes = response.content

        else:
            result = response.json()

            image_data = (
                result.get("result", {}).get("image")
                or result.get("result", {}).get("images", [None])[0]
            )

            if not image_data:
                raise ValueError(
                    f"No image returned by Cloudflare: {result}"
                )

            image_bytes = base64.b64decode(image_data)

        image = Image.open(
            BytesIO(image_bytes)
        ).convert("RGB")

        print("Cloudflare image generated successfully.", flush=True)
        return add_image_branding(image, title)

    except Exception as error:
        print(f"Cloudflare image generation failed: {error}", flush=True)
        print("Using fallback image.", flush=True)

        return create_fallback_image(title)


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

    print("Creating news image...", flush=True)
    image = generate_ai_image(article)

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
        "photo": ("ai-news.jpg", image, "image/jpeg"),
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

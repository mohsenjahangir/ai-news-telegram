
import os
import json
import html
import base64
import time
import re
from io import BytesIO

import requests
import feedparser
from PIL import Image, ImageDraw, ImageFont, ImageOps
from google import genai
from google.genai import types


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

# Gemini request timeout: 45 seconds
client = genai.Client(
    api_key=GEMINI_API_KEY,
    http_options=types.HttpOptions(timeout=45000),
)

# Separate HTTP session for external requests
session = requests.Session()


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
    print("Checking RSS feeds...")

    articles = []
    seen_urls = set()

    for feed_url in FEEDS:
        print(f"Checking: {feed_url}")

        try:
            response = session.get(
                feed_url,
                timeout=(5, 15),
                headers={"User-Agent": "FuckingAINewsBot/1.0"},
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

            print(f"Feed processed: {len(feed.entries)} entries")

        except requests.RequestException as error:
            print(f"Skipping unavailable RSS feed: {error}")

        except Exception as error:
            print(f"RSS parsing error: {error}")

    articles.sort(
        key=lambda article: (
            article["score"],
            article["published_parsed"] or (0,)
        ),
        reverse=True,
    )

    print(f"Found {len(articles)} articles.")

    for article in articles[:5]:
        print(
            f"Score: {article['score']} | "
            f"{article['title']}"
        )

    return articles


# =========================================================
# GEMINI NEWS SUMMARY
# =========================================================

def create_summary(article):
    title = clean_text(article["title"])
    description = clean_text(article["description"])

    prompt = f"""
You are an absolutely UNFILTERED, foul-mouthed, sarcastic
technology journalist writing for Fucking AI News.

Turn this news into an entertaining, sharp, hilarious,
and informative Telegram post.

NEWS HEADLINE:
{title}

ORIGINAL NEWS:
{description[:4000]}

WRITING STYLE:

- Be bold, sarcastic, irreverent, and genuinely funny.
- Roast corporate hype, ridiculous claims, dumb product
  decisions, and absurd technology developments.
- Use profanity naturally when it makes the joke better.
- Words like fuck, fucking, bullshit, motherfucker,
  shitshow, damn, and occasionally bitch are allowed.
- Don't force profanity into every sentence.
- Sound like a brutally honest tech journalist.
- Start with an attention-grabbing sentence.
- Explain what happened and why it matters.
- Keep it between 70 and 100 words.
- Use 3 to 5 sentences.
- Do not invent facts, quotes, statistics, or allegations.
- Do not present speculation as confirmed information.
- Never insult people based on personal characteristics.
- Respect victims when reporting tragedies or serious harm.

Return ONLY the finished news summary.
No title, hashtags, or explanations.
"""

    for attempt in range(2):
        try:
            print(
                f"Generating Gemini summary "
                f"(attempt {attempt + 1}/2)..."
            )

            response = client.interactions.create(
                model=GEMINI_MODEL,
                input=prompt,
            )

            summary = (response.output_text or "").strip()

            if summary:
                return summary

            raise ValueError("Gemini returned an empty summary.")

        except Exception as error:
            print(f"Gemini failed: {error}")

            if attempt == 0:
                print("Retrying Gemini in 5 seconds...")
                time.sleep(5)

    print("Using original RSS description instead.")

    return (
        description[:700]
        or "A new development in the world of AI."
    )


# =========================================================
# FALLBACK IMAGE
# =========================================================

def create_fallback_image(title):
    image = Image.new("RGB", (1200, 675), (15, 15, 25))
    draw = ImageDraw.Draw(image)

    draw.rectangle(
        (0, 0, 1200, 675),
        fill=(20, 15, 35),
    )

    draw.ellipse(
        (750, -250, 1400, 400),
        fill=(100, 30, 130),
    )

    draw.ellipse(
        (-200, 400, 450, 1050),
        fill=(130, 25, 40),
    )

    try:
        font = ImageFont.truetype(
            "DejaVuSans-Bold.ttf",
            52,
        )
    except OSError:
        font = ImageFont.load_default()

    draw.text(
        (65, 250),
        "FUCKING AI NEWS",
        font=font,
        fill=(255, 255, 255),
    )

    draw.text(
        (65, 330),
        "NO CORPORATE BULLSHIT.",
        font=font,
        fill=(255, 190, 40),
    )

    output = BytesIO()
    image.save(output, format="JPEG", quality=90)
    output.seek(0)

    return output


# =========================================================
# CLOUDFLARE AI IMAGE GENERATION
# =========================================================

def generate_ai_image(article):
    title = clean_text(article["title"])
    description = clean_text(article["description"])

    print("Creating news image...")

    if not CLOUDFLARE_ACCOUNT_ID or not CLOUDFLARE_API_TOKEN:
        print("Cloudflare credentials missing.")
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
        print("Sending image request to Cloudflare FLUX...")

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

        image = ImageOps.fit(
            image,
            (1200, 675),
            method=Image.Resampling.LANCZOS,
        )

        output = BytesIO()

        image.save(
            output,
            format="JPEG",
            quality=90,
        )

        output.seek(0)

        print("Cloudflare image generated successfully.")

        return output

    except Exception as error:
        print(f"Cloudflare image generation failed: {error}")
        print("Using fallback image.")

        return create_fallback_image(title)


# =========================================================
# TELEGRAM PUBLISHING
# =========================================================

def publish(article):
    title = clean_text(article["title"])
    link = article["link"]

    print(f"Preparing article: {title}")
    print(f"Importance score: {article.get('score', 0)}")

    print("Creating news summary...")
    summary = create_summary(article)

    print("Creating news image...")
    image = generate_ai_image(article)

    safe_title = html.escape(title[:180])
    safe_summary = html.escape(summary)
    safe_link = html.escape(link, quote=True)

    footer = (
        f"\n\n🔥 <b>{CHANNEL_NAME}</b>\n"
        f'🔗 <a href="{safe_link}">Read the full story</a>\n'
        f'📢 <a href="https://t.me/FuckingAINews">'
        f"Join the channel</a>"
    )

    # Keep caption below Telegram's 1024-character limit.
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
        print("Sending post to Telegram...")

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

        print(f"{CHANNEL_NAME} post published successfully.")

        return True

    except Exception as error:
        print(f"Telegram publishing failed: {error}")
        return False


# =========================================================
# MAIN
# =========================================================

def main():
    print("=" * 50)
    print(f"Starting {CHANNEL_NAME} bot")
    print("=" * 50)

    posted = load_posted()
    articles = fetch_news()

    published_count = 0

    for article in articles:
        if published_count >= MAX_POSTS:
            break

        if article["link"] in posted:
            continue

        print(f"Selected article: {article['title']}")

        success = publish(article)

        if success:
            posted.add(article["link"])
            save_posted(posted)

            published_count += 1

            print(f"Successfully published: {article['title']}")

    print("=" * 50)
    print(f"Finished. Published {published_count} article(s).")
    print("=" * 50)


if __name__ == "__main__":
    main()

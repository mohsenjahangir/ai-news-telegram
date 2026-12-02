
import os
import json
import html
import base64
import time
from io import BytesIO

import requests
import feedparser
from PIL import Image, ImageDraw, ImageFont, ImageOps
from google import genai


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

client = genai.Client(api_key=GEMINI_API_KEY)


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
    from html import unescape
    import re

    text = re.sub(r"<[^>]+>", " ", text or "")
    text = unescape(text)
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
        try:
            feed = feedparser.parse(feed_url)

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

        except Exception as error:
            print(f"Feed error: {error}")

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

Your job is to turn the following news into an entertaining,
sharp, hilarious, and informative Telegram post.

NEWS HEADLINE:
{title}

ORIGINAL NEWS:
{description}

WRITING STYLE:

- Be bold, sarcastic, irreverent, and genuinely funny.
- Roast corporate hype, ridiculous claims, dumb product
  decisions, and absurd technology developments.
- Use profanity naturally when it makes the joke better.
- Words like fuck, fucking, bullshit, motherfucker, shitshow,
  damn, and occasionally bitch are allowed.
- Don't force profanity into every sentence.
- Sound like a brutally honest tech journalist, not a
  corporate marketing department.
- Make the writing entertaining and easy to understand.
- Start with an attention-grabbing sentence.
- Explain what actually happened and why it matters.
- Keep it between 70 and 100 words.
- Use 3 to 5 sentences.
- Do not invent facts, quotes, statistics, or allegations.
- Do not present speculation as confirmed information.
- Never insult people based on personal characteristics.
- Be respectful when reporting tragedies, deaths, or
  serious harm. Do not make jokes about victims.

Return ONLY the finished news summary.
No title, no hashtags, no explanations.
"""

    for attempt in range(3):
        try:
            print(
                f"Generating Gemini summary "
                f"(attempt {attempt + 1}/3)..."
            )

            response = client.interactions.create(
                model=GEMINI_MODEL,
                input=prompt,
            )

            summary = response.output_text.strip()

            if summary:
                return summary

        except Exception as error:
            print(f"Gemini summary failed: {error}")

            if attempt < 2:
                wait_time = 10 * (attempt + 1)
                print(f"Retrying in {wait_time} seconds...")
                time.sleep(wait_time)

    print("Gemini unavailable. Using original RSS description.")

    return (
        description[:900]
        or "A new development in the world of AI."
    )


# =========================================================
# FALLBACK IMAGE
# =========================================================

def create_fallback_image(title):
    image = Image.new("RGB", (1200, 675), (20, 20, 40))
    draw = ImageDraw.Draw(image)

    draw.rectangle(
        (0, 0, 1200, 675),
        fill=(24, 20, 48),
    )

    draw.ellipse(
        (800, -200, 1450, 450),
        fill=(100, 40, 130),
    )

    draw.ellipse(
        (-200, 400, 450, 1050),
        fill=(30, 80, 130),
    )

    try:
        font = ImageFont.truetype(
            "DejaVuSans-Bold.ttf",
            52,
        )
    except OSError:
        font = ImageFont.load_default()

    draw.text(
        (70, 260),
        "FUCKING AI NEWS",
        font=font,
        fill=(255, 255, 255),
    )

    draw.text(
        (70, 335),
        "NO CORPORATE BULLSHIT.",
        font=font,
        fill=(255, 190, 80),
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
Create a spectacular, scroll-stopping editorial illustration
for Fucking AI News, a funny and provocative AI news channel.

NEWS STORY:
{title}

STORY CONTEXT:
{description[:500]}

VISUAL STYLE:
- Sexy, glamorous, playful, and mischievous.
- Beautiful adult fictional characters with fashionable outfits.
- Attractive faces, expressive eyes, confident poses.
- Stylish dresses, luxury fashion, futuristic clothing.
- Tasteful sensuality and cheeky visual humor.
- Flirty interactions, jealousy, romantic misunderstandings,
  and absurd relationship comedy when relevant to the story.
- Exaggerated facial expressions and dramatic body language.
- Cinematic lighting, rich colors, premium composition.
- Sophisticated adult humor, never explicit sexual content.
- Make the image visually irresistible and memorable.

CREATIVE DIRECTION:
- Build a clever visual metaphor around the actual news.
- Make the scene funny, dramatic, and immediately understandable.
- Use a polished, high-end editorial cartoon aesthetic.
- Compose it like an eye-catching magazine cover.
- Make the main subject large and visually prominent.
- Use vibrant colors and detailed environments.

IMPORTANT RULES:
- Characters in invented scandals or romantic situations
  must be fictional adults, never real people.
- Never depict a real person committing fictional crimes,
  affairs, or embarrassing acts.
- Do not invent misleading events involving real people.
- Keep the image directly connected to the news story.
- For tragedies, deaths, or serious harm, use a respectful,
  serious editorial illustration instead of comedy.
- No text, captions, logos, signatures, or watermarks.

The result must look professionally art-directed,
beautiful, funny, bold, and highly shareable.
"""

    image_prompt = image_prompt[:1950]

    payload = {
        "prompt": image_prompt,
        "steps": 4,
    }

    try:
        print("Generating story-specific image with Cloudflare FLUX...")

        response = requests.post(
            endpoint,
            headers=headers,
            json=payload,
            timeout=120,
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
        image.save(output, format="JPEG", quality=90)
        output.seek(0)

        print("Unique AI image generated successfully.")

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

    safe_title = html.escape(title)
    safe_summary = html.escape(summary)
    safe_link = html.escape(link, quote=True)

    footer = (
        f"\n\n🔥 <b>{CHANNEL_NAME}</b>\n"
        f'🔗 <a href="{safe_link}">Read the full story</a>\n'
        f'📢 <a href="https://t.me/FuckingAINews">'
        f"Join the channel</a>"
    )

    caption = (
        f"<b>🚨 {safe_title}</b>\n\n"
        f"{safe_summary}"
        f"{footer}"
    )

    if len(caption) > 1024:
        fixed_length = len(
            f"<b>🚨 {safe_title}</b>\n\n{footer}"
        )

        available = max(50, 1024 - fixed_length)

        short_summary = summary[:available].rsplit(" ", 1)[0]

        caption = (
            f"<b>🚨 {safe_title}</b>\n\n"
            f"{html.escape(short_summary)}"
            f"{footer}"
        )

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
        response = requests.post(
            telegram_url,
            data=data,
            files=files,
            timeout=120,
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
    posted = load_posted()
    articles = fetch_news()

    published_count = 0

    for article in articles:
        if published_count >= MAX_POSTS:
            break

        if article["link"] in posted:
            continue

        success = publish(article)

        if success:
            posted.add(article["link"])
            save_posted(posted)

            published_count += 1

            print(
                f"Successfully published: "
                f"{article['title']}"
            )

    print(
        f"Finished. Published {published_count} article(s)."
    )


if __name__ == "__main__":
    main()

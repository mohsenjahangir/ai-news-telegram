
import os
import json
import html
import re
import base64
from io import BytesIO

import requests
import feedparser
from PIL import Image, ImageDraw, ImageFont, ImageOps
from google import genai


# ---------------- CONFIGURATION ----------------

BOT_TOKEN = os.environ["BOT_TOKEN"]
CHANNEL = os.environ["CHANNEL"]
GEMINI_API_KEY = os.environ["GEMINI_API_KEY"]

CLOUDFLARE_ACCOUNT_ID = os.getenv("CLOUDFLARE_ACCOUNT_ID")
CLOUDFLARE_API_TOKEN = os.getenv("CLOUDFLARE_API_TOKEN")

client = genai.Client(api_key=GEMINI_API_KEY)

GEMINI_MODEL = "gemini-3.8-flash"
IMAGE_MODEL = "@cf/black-forest-labs/flux-1-schnell"

MAX_POSTS = 1
POSTED_FILE = "posted.json"

FEEDS = [
    "https://techcrunch.com/category/artificial-intelligence/feed/",
    "https://openai.com/news/rss.xml",
    "https://blog.google/technology/ai/rss/",
    "https://www.theverge.com/rss/ai-artificial-intelligence/index.xml",
    "https://news.mit.edu/rss/topic/artificial-intelligence2",
]


# ---------------- TEXT CLEANING ----------------

def clean_text(text):
    text = re.sub(r"<[^>]+>", "", text or "")
    return html.unescape(text).strip()


# ---------------- POSTED ARTICLES ----------------

def load_posted():
    try:
        with open(POSTED_FILE, encoding="utf-8") as file:
            return set(json.load(file))
    except (FileNotFoundError, json.JSONDecodeError):
        return set()


# ---------------- AI NEWS SUMMARY ----------------

def create_summary(title, description):

    prompt = f"""
You are the brutally honest, sarcastic technology journalist
behind NEXTGEN AI UPDATES.

Your personality:
- Unfiltered, bold, witty, and unapologetically sarcastic.
- Use dark humor, sharp irony, and occasional strong profanity.
- Roast ridiculous corporate hype, overblown promises,
  questionable product decisions, and the absurd side of tech.
- Sound like a clever human with a wicked sense of humor,
  NOT a corporate press release or a boring news anchor.
- Be entertaining, but never force a joke where it doesn't fit.

Writing rules:
- Write 70–90 words.
- Use 3–5 complete sentences.
- Start with an engaging, funny hook whenever appropriate.
- Explain what actually happened and who is involved.
- Include important facts and figures when available.
- Explain why the story matters.
- Add a savage observation or witty punchline when appropriate.
- Occasional profanity is welcome, but don't overuse it.
- Do not insult people based on personal characteristics.
- Never invent facts or exaggerate statistics.
- Clearly distinguish verified facts from commentary.
- Avoid repeating the headline.
- Do not include hashtags.
- Return only the news summary.

Remember:
The news must be accurate.
The commentary can be ruthless.

ARTICLE TITLE:
{title}

ARTICLE DESCRIPTION:
{description}
"""

    try:
        result = client.interactions.create(
            model=GEMINI_MODEL,
            input=prompt
        )

        summary = (result.output_text or "").strip()

        if summary:
            return summary

    except Exception as error:
        print(f"Gemini summary failed: {error}")

    return description[:600] or "Read the full article for more information."


# ---------------- FALLBACK IMAGE ----------------

def get_font(size, bold=False):

    paths = [
        "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"
        if bold else
        "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",

        "C:/Windows/Fonts/arialbd.ttf"
        if bold else
        "C:/Windows/Fonts/arial.ttf",
    ]

    for path in paths:
        try:
            return ImageFont.truetype(path, size)
        except OSError:
            continue

    return ImageFont.load_default()


def generate_fallback_image(title):

    width, height = 1200, 675

    image = Image.new("RGB", (width, height), (10, 18, 42))
    draw = ImageDraw.Draw(image)

    for y in range(height):
        ratio = y / height
        color = (
            int(8 + ratio * 8),
            int(13 + ratio * 8),
            int(35 + ratio * 25)
        )
        draw.line((0, y, width, y), fill=color)

    draw.text(
        (65, 50),
        "NEXTGEN AI UPDATES",
        font=get_font(27, True),
        fill=(100, 190, 255)
    )

    draw.rounded_rectangle(
        (65, 105, 230, 112),
        radius=4,
        fill=(70, 155, 255)
    )

    font = get_font(48, True)

    words = title.split()
    lines = []
    current = ""

    for word in words:
        test = f"{current} {word}".strip()

        if draw.textbbox((0, 0), test, font=font)[2] < 1050:
            current = test
        else:
            if current:
                lines.append(current)
            current = word

    if current:
        lines.append(current)

    y = 200

    for line in lines[:5]:
        draw.text(
            (65, y),
            line,
            font=font,
            fill=(245, 248, 255)
        )
        y += 70

    output = BytesIO()
    image.save(output, format="JPEG", quality=90)
    output.seek(0)

    return output


# ---------------- CLOUDFLARE AI IMAGE GENERATION ----------------

def generate_ai_image(title, summary, description):

    if not CLOUDFLARE_ACCOUNT_ID or not CLOUDFLARE_API_TOKEN:
        raise RuntimeError("Cloudflare credentials are missing.")

    url = (
        "https://api.cloudflare.com/client/v4/accounts/"
        f"{CLOUDFLARE_ACCOUNT_ID}/ai/run/{IMAGE_MODEL}"
    )

    headers = {
        "Authorization": f"Bearer {CLOUDFLARE_API_TOKEN}",
        "Content-Type": "application/json"
    }

    prompt = f"""
Create a highly creative, funny, visually striking editorial
illustration for an AI and technology news channel.

STORY HEADLINE:
{title}

STORY DETAILS:
{description[:1000]}

NEWS SUMMARY:
{summary[:1000]}

VISUAL DIRECTION:
- Create an original scene that directly represents this specific story.
- Use clever visual metaphors and unexpected humorous situations.
- Make the image feel like a professional editorial cartoon
  mixed with premium digital illustration.
- Use expressive characters, exaggerated reactions, and
  imaginative technology-related details where appropriate.
- Make the composition colorful, cinematic, and eye-catching.
- The image must be different in concept and subject from
  generic AI robot or circuit-board artwork.
- Do not include written words, captions, logos, watermarks,
  or fake text in the image.
- Do not depict real people inaccurately.
- If the story involves death, war, disasters, or serious harm,
  use a respectful and non-comedic editorial illustration.

Create one polished image suitable for a technology news
Telegram channel.
"""

    payload = {
        "prompt": prompt,
        "steps": 4
    }

    print("Sending story-specific image prompt to Cloudflare...")

    response = requests.post(
        url,
        headers=headers,
        json=payload,
        timeout=180
    )

    response.raise_for_status()

    content_type = response.headers.get("content-type", "")

    if "image/" in content_type:
        image_bytes = response.content
    else:
        data = response.json()

        if not data.get("success", True):
            raise RuntimeError(f"Cloudflare error: {data}")

        result = data.get("result")

        if isinstance(result, dict):
            encoded_image = result.get("image")
        elif isinstance(result, str):
            encoded_image = result
        else:
            encoded_image = None

        if not encoded_image:
            raise RuntimeError("Cloudflare returned no image.")

        image_bytes = base64.b64decode(encoded_image)

    # Prepare the generated image for Telegram.
    source = Image.open(BytesIO(image_bytes)).convert("RGB")

    # Crop and resize to a landscape format.
    source = ImageOps.fit(
        source,
        (1200, 675),
        method=Image.Resampling.LANCZOS
    )

    output = BytesIO()
    source.save(output, format="JPEG", quality=90)
    output.seek(0)

    print("Unique AI image generated successfully.")

    return output


def create_news_image(title, summary, description):

    try:
        return generate_ai_image(title, summary, description)

    except Exception as error:
        print(f"Cloudflare image generation failed: {error}")
        print("Using fallback image instead.")

        return generate_fallback_image(title)


# ---------------- TELEGRAM CAPTION ----------------

def create_caption(title, summary, link):

    safe_title = html.escape(title)
    safe_summary = html.escape(summary)
    safe_link = html.escape(link, quote=True)

    link_part = ""

    if link:
        link_part = (
            f'\n\n🔗 <a href="{safe_link}">Read the full story</a>'
        )

    branding = "\n\n🚀 <b>NextGen AI Updates</b>"

    while True:
        caption = (
            f"🤖 <b>{safe_title}</b>\n\n"
            f"{safe_summary}"
            f"{branding}"
            f"{link_part}"
        )

        if len(caption) <= 1024:
            return caption

        if len(summary) > 30:
            summary = summary[:-40].rstrip() + "..."
            safe_summary = html.escape(summary)

        elif len(title) > 40:
            title = title[:-20].rstrip() + "..."
            safe_title = html.escape(title)

        else:
            return (
                f"🤖 <b>{safe_title[:200]}</b>\n\n"
                f"🚀 <b>NextGen AI Updates</b>"
            )


# ---------------- TELEGRAM PUBLISHING ----------------

def publish(article):

    title = clean_text(article.get("title", "AI News"))

    description = clean_text(
        article.get("summary", article.get("description", ""))
    )

    link = article.get("link", "")

    print(f"Preparing article: {title}")

    print("Creating sarcastic AI news summary...")

    summary = create_summary(title, description)

    print("Generating a unique story-based image...")

    image = create_news_image(title, summary, description)

    caption = create_caption(title, summary, link)

    response = requests.post(
        f"https://api.telegram.org/bot{BOT_TOKEN}/sendPhoto",
        data={
            "chat_id": CHANNEL,
            "caption": caption,
            "parse_mode": "HTML"
        },
        files={
            "photo": (
                "nextgen-ai-news.jpg",
                image,
                "image/jpeg"
            )
        },
        timeout=120
    )

    response.raise_for_status()

    result = response.json()

    if not result.get("ok"):
        raise RuntimeError(result)

    print("News post published successfully.")


# ---------------- MAIN ----------------

def main():

    posted = load_posted()

    articles = []
    seen = set(posted)

    print("Checking RSS feeds...")

    for feed_url in FEEDS:

        try:
            feed = feedparser.parse(feed_url)

            for article in feed.entries:

                link = article.get("link", "")

                if link and link not in seen:
                    articles.append(article)
                    seen.add(link)

        except Exception as error:
            print(f"Feed error: {error}")

    articles.sort(
        key=lambda article:
            article.get("published_parsed") or (0,),
        reverse=True
    )

    count = 0

    for article in articles:

        if count >= MAX_POSTS:
            break

        try:
            publish(article)

            posted.add(article["link"])
            count += 1

            print(
                "Successfully published:",
                article.get("title", "AI News")
            )

        except Exception as error:
            print(
                "Publishing failed:",
                article.get("title", "AI News"),
                error
            )

    with open(POSTED_FILE, "w", encoding="utf-8") as file:
        json.dump(
            list(posted),
            file,
            ensure_ascii=False,
            indent=2
        )

    print(f"Finished. Published {count} article(s).")


if __name__ == "__main__":
    main()


import os
import json
import html
import re
import random
import hashlib
from io import BytesIO

import requests
import feedparser
from PIL import Image, ImageDraw, ImageFont
from google import genai


# ---------------- CONFIGURATION ----------------

BOT_TOKEN = os.environ["BOT_TOKEN"]
CHANNEL = os.environ["CHANNEL"]
GEMINI_API_KEY = os.environ["GEMINI_API_KEY"]

client = genai.Client(api_key=GEMINI_API_KEY)

MODEL = "gemini-3.8-flash"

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


# ---------------- AI SUMMARY ----------------

def create_summary(title, description):

    source_text = (
        f"Title: {title}\n"
        f"Article description: {description}"
    )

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
- Include important facts, figures, and developments when available.
- Explain why the story matters.
- Add a savage observation or witty punchline when appropriate.
- Occasional profanity is welcome, but don't overuse it.
- Do not insult people based on personal characteristics.
- Never invent facts, exaggerate statistics, or misrepresent the story.
- Clearly distinguish verified facts from your own commentary.
- Avoid repeating the headline.
- Do not include hashtags.
- Return only the news summary.

Remember:
The news must be accurate.
The commentary can be ruthless.

ARTICLE:
{source_text}
"""

    try:
        result = client.interactions.create(
            model=MODEL,
            input=prompt
        )

        summary = (result.output_text or "").strip()

        if summary:
            return summary

    except Exception as error:
        print(f"Gemini summary failed: {error}")

    print("Using original RSS description instead.")

    return description[:600] or "Read the full article for more information."


# ---------------- IMAGE GENERATION ----------------

def get_font(size, bold=False):

    font_paths = [
        "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"
        if bold else
        "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",

        "C:/Windows/Fonts/arialbd.ttf"
        if bold else
        "C:/Windows/Fonts/arial.ttf",
    ]

    for path in font_paths:
        try:
            return ImageFont.truetype(path, size)

        except OSError:
            continue

    return ImageFont.load_default()


def wrap_text(draw, text, font, max_width):

    words = text.split()
    lines = []
    current_line = ""

    for word in words:

        test_line = f"{current_line} {word}".strip()

        width = draw.textbbox(
            (0, 0),
            test_line,
            font=font
        )[2]

        if width <= max_width:
            current_line = test_line

        else:
            if current_line:
                lines.append(current_line)

            current_line = word

    if current_line:
        lines.append(current_line)

    return lines


def generate_news_image(title):

    width = 1200
    height = 675

    image = Image.new("RGB", (width, height))
    draw = ImageDraw.Draw(image)

    # Dark blue gradient background
    for y in range(height):

        ratio = y / height

        r = int(8 + ratio * 8)
        g = int(13 + ratio * 8)
        b = int(35 + ratio * 25)

        draw.line(
            (0, y, width, y),
            fill=(r, g, b)
        )

    # Decorative network
    seed = int(
        hashlib.sha256(
            title.encode("utf-8")
        ).hexdigest()[:8],
        16
    )

    rng = random.Random(seed)

    points = []

    for _ in range(24):

        x = rng.randint(650, 1150)
        y = rng.randint(60, 610)

        points.append((x, y))

    # Connecting lines
    for i, point in enumerate(points):

        for other in points[i + 1:]:

            dx = point[0] - other[0]
            dy = point[1] - other[1]

            if dx * dx + dy * dy < 150 * 150:

                draw.line(
                    [point, other],
                    fill=(35, 75, 135),
                    width=2
                )

    # Network nodes
    for x, y in points:

        draw.ellipse(
            (x - 5, y - 5, x + 5, y + 5),
            fill=(75, 170, 255)
        )

    # Decorative circles
    draw.ellipse(
        (850, 100, 1250, 500),
        outline=(35, 85, 155),
        width=3
    )

    draw.ellipse(
        (920, 170, 1180, 430),
        outline=(45, 105, 180),
        width=2
    )

    # Branding
    brand_font = get_font(25, bold=True)

    draw.text(
        (65, 48),
        "NEXTGEN AI UPDATES",
        font=brand_font,
        fill=(100, 190, 255)
    )

    # Accent line
    draw.rounded_rectangle(
        (65, 100, 230, 107),
        radius=4,
        fill=(70, 155, 255)
    )

    # Headline
    headline_font = get_font(53, bold=True)

    lines = wrap_text(
        draw,
        title,
        headline_font,
        760
    )

    if len(lines) > 4:
        lines = lines[:4]
        lines[-1] = lines[-1].rstrip(".,") + "..."

    y_position = 175

    for line in lines:

        draw.text(
            (65, y_position),
            line,
            font=headline_font,
            fill=(245, 248, 255),
            stroke_width=1,
            stroke_fill=(245, 248, 255)
        )

        y_position += 75

    # Footer
    footer_font = get_font(20)

    draw.text(
        (65, 605),
        "ARTIFICIAL INTELLIGENCE  •  TECHNOLOGY  •  INNOVATION",
        font=footer_font,
        fill=(130, 155, 190)
    )

    output = BytesIO()

    image.save(
        output,
        format="JPEG",
        quality=92
    )

    output.seek(0)

    return output


# ---------------- CAPTION BUILDER ----------------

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
            title = title[:len(title) - 20].rstrip() + "..."
            safe_title = html.escape(title)

        else:
            return (
                f"🤖 <b>{safe_title[:200]}</b>\n\n"
                f"🚀 <b>NextGen AI Updates</b>"
            )


# ---------------- TELEGRAM PUBLISHING ----------------

def publish(article):

    title = clean_text(
        article.get("title", "AI News")
    )

    description = clean_text(
        article.get(
            "summary",
            article.get("description", "")
        )
    )

    link = article.get("link", "")

    print("Creating unfiltered AI news summary...")

    summary = create_summary(
        title,
        description
    )

    print("Generating original news graphic...")

    image = generate_news_image(title)

    caption = create_caption(
        title,
        summary,
        link
    )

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
        timeout=60
    )

    response.raise_for_status()

    result = response.json()

    if not result.get("ok"):
        raise RuntimeError(result)

    print("Unfiltered news post published successfully.")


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

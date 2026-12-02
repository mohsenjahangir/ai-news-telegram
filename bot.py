
import os
import json
import html
import re
import base64
import time
from io import BytesIO

import requests
import feedparser
from PIL import Image, ImageDraw, ImageFont, ImageOps
from google import genai


# ==================================================
# CONFIGURATION
# ==================================================

BOT_TOKEN = os.environ["BOT_TOKEN"]
CHANNEL = os.environ["CHANNEL"]
GEMINI_API_KEY = os.environ["GEMINI_API_KEY"]

CLOUDFLARE_ACCOUNT_ID = os.getenv("CLOUDFLARE_ACCOUNT_ID")
CLOUDFLARE_API_TOKEN = os.getenv("CLOUDFLARE_API_TOKEN")

GEMINI_MODEL = "gemini-3.8-flash"
IMAGE_MODEL = "@cf/black-forest-labs/flux-1-schnell"

MAX_POSTS = 1
POSTED_FILE = "posted.json"

client = genai.Client(api_key=GEMINI_API_KEY)


# ==================================================
# RSS SOURCES
# ==================================================

FEEDS = [
    "https://techcrunch.com/category/artificial-intelligence/feed/",
    "https://openai.com/news/rss.xml",
    "https://blog.google/technology/ai/rss/",
    "https://www.theverge.com/rss/ai-artificial-intelligence/index.xml",
    "https://news.mit.edu/rss/topic/artificial-intelligence2",
]


# ==================================================
# TEXT CLEANING
# ==================================================

def clean_text(text):

    text = re.sub(r"<[^>]+>", "", text or "")

    return html.unescape(text).strip()


# ==================================================
# POSTED ARTICLE HISTORY
# ==================================================

def load_posted():

    try:
        with open(POSTED_FILE, encoding="utf-8") as file:
            return set(json.load(file))

    except (FileNotFoundError, json.JSONDecodeError):
        return set()


# ==================================================
# GEMINI: UNFILTERED NEWS WRITER
# ==================================================

def create_summary(title, description):

    prompt = f"""
You are the absolutely UNFILTERED, foul-mouthed,
sarcastic technology journalist behind NEXTGEN AI UPDATES.

YOUR PERSONALITY:

Imagine a brilliant tech journalist who has zero patience
for corporate bullshit, ridiculous AI hype, and executives
who think putting AI in everything makes it revolutionary.

YOUR LANGUAGE:

- Swearing is encouraged. Don't be afraid of it.
- Use words like fuck, fucking, bullshit, motherfucker,
  shitshow, damn, and occasionally bitch when appropriate.
- Make readers laugh, surprise them, and occasionally
  make them say: "Holy shit!"
- Roast corporate nonsense, ridiculous claims,
  stupid product decisions, and absurd tech developments.
- Be bold, cheeky, irreverent, and brutally honest.
- Never sound like a polite corporate journalist.

WRITING RULES:

- Write 70–100 words.
- Use 3–5 sentences.
- Start with a killer hook.
- Explain what happened and why it matters.
- Include important facts and figures.
- Add a savage observation or punchline.
- Use profanity naturally, not randomly.
- Don't force insults into every sentence.
- Don't invent facts.
- Don't attack people based on personal characteristics.
- Be respectful when reporting tragedies or serious harm.
- No hashtags.
- Don't repeat the headline.
- Return ONLY the summary.

EXAMPLE OF THE STYLE:

"Well, shit just got interesting. [Explain the actual news].
Of course, the company claims this will change everything,
because apparently every bloody update is a revolution now.
Let's see if this thing actually delivers or joins the
ever-growing graveyard of overhyped tech bullshit."

ARTICLE TITLE:
{title}

ARTICLE DESCRIPTION:
{description}
"""

    for attempt in range(3):

        try:

            print(
                f"Gemini summary attempt {attempt + 1}/3..."
            )

            result = client.interactions.create(
                model=GEMINI_MODEL,
                input=prompt
            )

            summary = (result.output_text or "").strip()

            if summary:
                return summary

            raise RuntimeError(
                "Gemini returned an empty summary."
            )

        except Exception as error:

            print(
                f"Gemini attempt {attempt + 1}/3 failed: {error}"
            )

            if attempt < 2:

                delay = 10 * (attempt + 1)

                print(
                    f"Retrying in {delay} seconds..."
                )

                time.sleep(delay)

    print(
        "Gemini failed after 3 attempts. Using fallback."
    )

    return (
        description[:600]
        if description
        else "Read the full article for more information."
    )


# ==================================================
# IMAGE FONT
# ==================================================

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


# ==================================================
# FALLBACK IMAGE
# ==================================================

def generate_fallback_image(title):

    width, height = 1200, 675

    image = Image.new(
        "RGB",
        (width, height),
        (10, 18, 42)
    )

    draw = ImageDraw.Draw(image)

    for y in range(height):

        ratio = y / height

        color = (
            int(8 + ratio * 8),
            int(13 + ratio * 8),
            int(35 + ratio * 25)
        )

        draw.line(
            (0, y, width, y),
            fill=color
        )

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

    image.save(
        output,
        format="JPEG",
        quality=90
    )

    output.seek(0)

    return output


# ==================================================
# CLOUDFLARE FLUX AI IMAGE GENERATION
# ==================================================

def generate_ai_image(title, summary, description):

    if not CLOUDFLARE_ACCOUNT_ID or not CLOUDFLARE_API_TOKEN:

        raise RuntimeError(
            "Cloudflare credentials are missing."
        )

    url = (
        "https://api.cloudflare.com/client/v4/accounts/"
        f"{CLOUDFLARE_ACCOUNT_ID}/ai/run/{IMAGE_MODEL}"
    )

    headers = {
        "Authorization": f"Bearer {CLOUDFLARE_API_TOKEN}",
        "Content-Type": "application/json"
    }

    prompt = f"""
Create a funny, original editorial illustration for an AI
technology news channel.

STORY: {title}

DETAILS: {description[:300]}

SUMMARY: {summary[:300]}

Create a visually striking, colorful, premium digital illustration
that directly represents this specific story.

Use clever visual metaphors, expressive characters,
exaggerated reactions, and unexpected humor where appropriate.

Avoid generic robot and circuit-board imagery.

No words, captions, logos, or watermarks.

Do not mock tragedies, deaths, wars, or serious harm.
Use a respectful editorial style for such stories.
"""

    prompt = prompt[:2000]

    payload = {
        "prompt": prompt,
        "steps": 4
    }

    print(
        "Generating story-specific image with Cloudflare FLUX..."
    )

    response = requests.post(
        url,
        headers=headers,
        json=payload,
        timeout=180
    )

    response.raise_for_status()

    content_type = response.headers.get(
        "content-type",
        ""
    )

    if "image/" in content_type:

        image_bytes = response.content

    else:

        data = response.json()

        if not data.get("success", True):

            raise RuntimeError(
                f"Cloudflare API error: {data}"
            )

        result = data.get("result")

        if isinstance(result, dict):

            encoded_image = result.get("image")

        elif isinstance(result, str):

            encoded_image = result

        else:

            encoded_image = None

        if not encoded_image:

            raise RuntimeError(
                "Cloudflare returned no image."
            )

        image_bytes = base64.b64decode(
            encoded_image
        )

    source = Image.open(
        BytesIO(image_bytes)
    ).convert("RGB")

    source = ImageOps.fit(
        source,
        (1200, 675),
        method=Image.Resampling.LANCZOS
    )

    output = BytesIO()

    source.save(
        output,
        format="JPEG",
        quality=90
    )

    output.seek(0)

    print(
        "Unique AI image generated successfully."
    )

    return output


# ==================================================
# IMAGE CREATION WITH FALLBACK
# ==================================================

def create_news_image(title, summary, description):

    try:

        return generate_ai_image(
            title,
            summary,
            description
        )

    except Exception as error:

        print(
            f"Cloudflare image generation failed: {error}"
        )

        print(
            "Using fallback image instead."
        )

        return generate_fallback_image(title)


# ==================================================
# TELEGRAM CAPTION
# ==================================================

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


# ==================================================
# TELEGRAM PUBLISHING
# ==================================================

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

    print(
        f"Preparing article: {title}"
    )

    print(
        "Creating unfiltered news summary..."
    )

    summary = create_summary(
        title,
        description
    )

    print(
        "Creating news image..."
    )

    image = create_news_image(
        title,
        summary,
        description
    )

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
        timeout=120
    )

    response.raise_for_status()

    result = response.json()

    if not result.get("ok"):

        raise RuntimeError(
            f"Telegram error: {result}"
        )

    print(
        "News post published successfully."
    )


# ==================================================
# MAIN
# ==================================================

def main():

    posted = load_posted()

    articles = []
    seen = set(posted)

    print(
        "Checking RSS feeds..."
    )

    for feed_url in FEEDS:

        try:

            feed = feedparser.parse(feed_url)

            for article in feed.entries:

                link = article.get("link", "")

                if link and link not in seen:

                    articles.append(article)
                    seen.add(link)

        except Exception as error:

            print(
                f"Feed error: {error}"
            )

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

            posted.add(
                article["link"]
            )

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

    with open(
        POSTED_FILE,
        "w",
        encoding="utf-8"
    ) as file:

        json.dump(
            list(posted),
            file,
            ensure_ascii=False,
            indent=2
        )

    print(
        f"Finished. Published {count} article(s)."
    )


if __name__ == "__main__":

    main()

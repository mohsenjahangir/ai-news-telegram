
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
You are the irreverent tech-news writer for Fucking AI News.
Your job is to turn dry corporate announcements into sharp, entertaining news posts.
Sound like a witty, slightly rude friend who knows the tech industry inside out.
Never sound like a company blog or a polite press release.

SOURCE FACTS:
HEADLINE: {title}
ARTICLE: {description[:4000]}

VOICE AND STYLE:
- Lead with a bold, funny hook. A little dark humor or cheeky sarcasm is welcome when appropriate.
- Be genuinely funny and slightly rude, not merely informal.
- Use punchy, conversational English and vivid phrasing.
- Roast corporate hype, absurd partnerships, ridiculous claims and tech-industry nonsense.
- Profanity is allowed when it lands naturally: "fuck", "fucking", "bullshit", "damn", "shitshow". Don't cram it into every post.
- Make the reader think: "Damn, that's a good way to put it."
- Explain what happened and why it matters without losing the facts.
- Avoid bland phrases like "the future is here", "game changer", "highlighting the importance", or "in today's rapidly evolving landscape".
- Do not invent details, quotes, statistics, motives, risks or allegations. Any joke must be clearly a joke, not a new factual claim.
- For serious subjects (biological risks, war, death, abuse, disasters), keep the facts serious and aim the humor at corporate absurdity or institutional language—not victims or potential harm.
- Keep it around 45–75 words, in 3–5 short sentences.
- No hashtags, no title, no greeting, no links and no call to action. Return ONLY the post text.

TONE EXAMPLE (style only; do not copy facts):
"OpenAI is teaming up with a nuclear weapons lab. Well, that's a cheerful combination. The two are working on ways to test the biological risks of powerful AI models. Because apparently making AI smarter wasn't stressful enough."

Now write the post for the source above.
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

def short_image_headline(title):
    """Create a compact overlay from the real article headline."""
    words = clean_text(title).split()
    if len(words) > 6:
        return " ".join(words[:6]).rstrip(" ,:;") + "..."
    return " ".join(words)


def add_image_branding(image, title):
    """Add a small, readable headline and channel name without hiding the photo."""
    image = ImageOps.fit(image.convert("RGB"), (1200, 675),
                         method=Image.Resampling.LANCZOS)
    overlay = Image.new("RGBA", image.size, (0, 0, 0, 0))
    draw = ImageDraw.Draw(overlay)

    # A narrow translucent footer only; most of the photograph stays visible.
    draw.rectangle((0, 574, 1200, 675), fill=(0, 0, 0, 155))
    try:
        headline_font = ImageFont.truetype("DejaVuSans-Bold.ttf", 31)
        brand_font = ImageFont.truetype("DejaVuSans-Bold.ttf", 23)
    except OSError:
        headline_font = brand_font = ImageFont.load_default()

    headline = short_image_headline(title)
    draw.text((42, 590), headline, font=headline_font,
              fill=(255, 255, 255, 255), stroke_width=1,
              stroke_fill=(0, 0, 0, 180))
    draw.text((42, 640), "FUCKING AI NEWS", font=brand_font,
              fill=(255, 205, 55, 255), stroke_width=1,
              stroke_fill=(0, 0, 0, 180))

    branded = Image.alpha_composite(image.convert("RGBA"), overlay).convert("RGB")
    output = BytesIO()
    branded.save(output, format="JPEG", quality=92)
    output.seek(0)
    return output


def create_fallback_image(title):
    # Neutral, bright fallback with no recurring mascot or character.
    image = Image.new("RGB", (1200, 675), (224, 237, 244))
    draw = ImageDraw.Draw(image)
    draw.ellipse((720, -160, 1320, 440), fill=(95, 190, 210))
    draw.ellipse((-180, 350, 420, 950), fill=(245, 190, 90))
    draw.rounded_rectangle((500, 105, 760, 420), radius=42,
                           fill=(245, 248, 250))
    draw.rounded_rectangle((535, 145, 725, 375), radius=22,
                           outline=(55, 85, 110), width=8)
    draw.line((565, 190, 695, 190), fill=(90, 150, 175), width=8)
    draw.line((565, 230, 675, 230), fill=(90, 150, 175), width=8)
    draw.line((565, 270, 650, 270), fill=(90, 150, 175), width=8)
    return add_image_branding(image, title)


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
Create ONE PHOTOREALISTIC, story-specific editorial news photograph.
This is a new image for this particular article. Do NOT reuse a mascot, character, person, scene, or visual concept from previous posts.

ARTICLE HEADLINE:
{title}

ARTICLE CONTEXT:
{description[:850]}

CHOOSE THE CORRECT MAIN SUBJECT:
- Identify the single most important person, company, product, or event in this article.
- If a named public figure is central, make THAT exact person the main subject with a recognizable photorealistic likeness. Examples: Donald Trump for a Trump story; Elon Musk for a story specifically about Musk; Sam Altman for a Sam Altman story; Jensen Huang for a Jensen Huang story. Never substitute a generic person or robot.
- If the story is about a company, use that company's own recognizable identity, products, locations, and visual world. For Tesla, show the relevant Tesla vehicle, factory, robot, charging station, or Elon Musk only when he is actually central. For NVIDIA, show Jensen Huang only when he is central; otherwise focus on GPUs, AI servers, or relevant NVIDIA technology. For OpenAI, show Sam Altman only when he is central; otherwise show the actual product or research subject.
- If the story is about a product, show that actual product prominently.
- For research or events without a central person/product, create a realistic scene that clearly visualizes the exact finding or event.
- Never use the same default character for unrelated stories. No recurring robot mascot. Each article gets its own subject and visual concept.

STORY-SPECIFIC VISUALS:
- Make the subject large, prominent, and immediately recognizable.
- Build the setting, props, and action around the precise news event.
- Use one subtle visual joke only when it naturally fits the facts.
- Avoid generic AI brains, glowing circuit heads, random robots, generic handshakes, and generic computer screens unless the story is genuinely about them.
- Do not invent actions, quotes, scandals, or events involving real people.

PHOTOGRAPHIC STYLE:
- Realistic editorial photojournalism, like a professional news photograph.
- Real people, natural skin texture, realistic materials and proportions.
- Bright daylight or clean newsroom/studio lighting; clear exposure, vivid natural colors, crisp focus.
- Use the real company's visual identity and colors where relevant.
- No cartoon, caricature, anime, illustration, 3D render, plastic CGI, fantasy art, or recurring mascot.
- Avoid dark, muddy, underexposed backgrounds. The image must be clear on a phone.
- Keep the main subject in the upper 80 percent; leave only a narrow, uncluttered bottom strip for the small headline overlay.

No text, captions, logos, signatures, watermarks, or added branding in the generated image. Branding is overlaid separately.
Create a bright, realistic editorial photograph made specifically for THIS article, not a reused template.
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

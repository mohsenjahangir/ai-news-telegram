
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
    # Bright, clean fallback rather than a dark cartoon.
    image = Image.new("RGB", (1200, 675), (225, 235, 242))
    draw = ImageDraw.Draw(image)
    draw.ellipse((690, 45, 1120, 475), fill=(90, 185, 210))
    draw.ellipse((790, 115, 1040, 365), fill=(245, 180, 55))
    draw.rounded_rectangle((110, 150, 500, 450), radius=42,
                           fill=(35, 55, 80))
    draw.rounded_rectangle((165, 205, 445, 330), radius=24,
                           fill=(95, 220, 235))
    draw.ellipse((220, 240, 275, 295), fill=(20, 45, 65))
    draw.ellipse((335, 240, 390, 295), fill=(20, 45, 65))
    draw.arc((235, 275, 380, 390), 5, 175, fill=(255, 255, 255), width=10)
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
Create a PHOTOREALISTIC editorial news photograph for a premium technology news publication.
It must look like a real professional photograph, NOT an illustration.

NEWS HEADLINE:
{title}

NEWS CONTEXT:
{description[:700]}

MAKE THE IMAGE SPECIFIC TO THIS STORY:
- Identify the actual person, company, product, or event at the center of the headline.
- If a named public figure is central (such as Sam Altman, Jensen Huang, Elon Musk, or Mark Zuckerberg), depict that real public figure with a recognizable, photorealistic likeness. They must be the main subject, not a generic robot or substitute.
- If the story is about NVIDIA, use NVIDIA's recognizable real-world identity: Jensen Huang when relevant, his signature black leather jacket, NVIDIA's green-and-black visual palette, GPUs, AI servers or data-center hardware as appropriate to the actual story.
- If the story is about OpenAI, show Sam Altman or relevant OpenAI products/real offices when appropriate. For Google, Microsoft, Anthropic and others, use their actual key people, products and recognizable brand identity when relevant.
- If the story concerns a product, show that actual product or hardware prominently.
- If no real person or product is central, create a realistic scene that directly depicts the reported event.
- Do not add the channel's robot mascot unless the story itself calls for it.

PHOTOGRAPHIC LOOK:
- Authentic photojournalism / high-end editorial photography.
- Real human faces, natural skin texture, realistic materials and believable proportions.
- Bright, clear exposure with balanced lighting; subjects must be easy to see.
- Rich but natural colors, crisp focus, strong composition and visible detail.
- Use the real company's visual identity and colors where relevant.
- No cartoon, caricature, anime, illustration, 3D render, plastic-looking CGI or fantasy scene.
- Avoid gloomy black backgrounds, excessive darkness, heavy shadows and muddy colors.
- Compose the important subject in the upper 80 percent; leave only the bottom strip visually simple for a small text overlay.

ACCURACY:
- Do not invent a real event, quote, scandal or action.
- Do not imply a public figure did something unsupported by the article.
- Make the visual metaphor subtle and clearly satirical only when suitable.
- Treat tragedies and serious harm respectfully.
- No text, captions, logos, signatures or watermarks; branding is added separately.

The final result should look like a striking, bright, realistic editorial photograph illustrating this exact news story.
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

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
You are the lead comedy writer and tech reporter for "Fucking AI News".
Your job is NOT to make a normal news summary and sprinkle the word "fuck" on it.
Write a genuinely entertaining mini news story: sharp observation, clever comparison,
unexpected punchline, and accurate reporting.

SOURCE MATERIAL (the ONLY source of facts):
HEADLINE: {title}
ARTICLE: {description[:4000]}

FIRST, privately identify:
1. What is the actual news?
2. What is the most absurd, ironic, surprising, or ridiculous part of it?
3. What everyday comparison, witty angle, or pointed observation makes that absurdity funny?
Then write the post. Do not show this analysis.

COMEDY RULES — THIS CHANNEL IS NOT A CORPORATE PRESS RELEASE:
- Be specific. The joke must come from THIS story, not generic AI jokes.
- The voice is aggressively irreverent: savage sarcasm, dark wit, cheeky insults aimed at
  products, executives' public decisions, corporate nonsense, hype, and bureaucracy.
- Strong profanity is welcome and expected when it improves the joke. Aim for roughly 1–3
  natural swear words per post when appropriate: fuck, fucking, shit, bullshit, dumbass,
  hell, bastard. Do not turn every sentence into a swear-word dump.
- Make the punchline genuinely sharp. Roast the absurdity of the actual announcement.
  Use unexpected comparisons, biting irony, ridiculous but clearly figurative exaggeration.
- Give every story its own comedic angle. Never recycle the same opening, metaphor, or punchline.
- Ban lazy filler: "because apparently...", "well, that's cheerful", "about damn time",
  "the future is here", "game changer", "another day in AI", and interchangeable jokes.
- Sound like a brutally funny, informed friend explaining the news at 1 a.m. — not a PR intern
  who discovered the word "damn" five minutes ago.
- Do not invent motives, quotes, numbers, consequences, or details absent from the source.
- Explain the real development clearly. Comedy must not distort the facts.
- For serious stories involving safety, health, violence, minors, or vulnerable people, do NOT
  insult victims or make the harm funny. Keep the facts sober; direct any bite at institutional
  failures, corporate spin, bureaucracy, or reckless decisions.
- If there is no honest funny angle, use concise, sharp dry sarcasm rather than fake outrage.

STRUCTURE:
- 3 to 5 short sentences, around 50–85 words.
- Sentence 1: a distinctive hook with a real comedic angle tied to this story.
- Middle: clearly explain what happened and the important specifics.
- Final sentence: land a memorable punchline or sharp observation. Do not add a generic moral.
- Return ONLY the post. No headline, links, hashtags, greeting, or call to action.

QUALITY TEST BEFORE ANSWERING:
Would this sound funny if read aloud to a friend?
Could the opening and punchline fit dozens of unrelated AI stories? If yes, rewrite them.
Is every factual claim supported by the source? If not, remove it.

VOICE EXAMPLE (style only; do not copy wording or facts):
"OpenAI is teaming up with a nuclear weapons lab. That's the sort of partnership announcement
that makes you read the headline twice and put your coffee down. The two are studying whether
powerful AI models could create biological risks. Finally, a research project where 'let's see
what this thing can do' is probably not the phrase anyone wants to hear."

Now write one original, funny, factually grounded post.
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


def create_summary(article):
    title = clean_text(article["title"])
    description = clean_text(article["description"])
    prompt = build_summary_prompt(title, description)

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

from urllib.parse import urljoin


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
            if width < 900 or height < 500 or width / max(height, 1) < 1.15:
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
    """Generate a distinct photorealistic editorial image tailored to this story."""
    if not CLOUDFLARE_ACCOUNT_ID or not CLOUDFLARE_API_TOKEN:
        print("Cloudflare image generation is not configured.", flush=True)
        return None

    title = clean_text(article.get("title", "AI news"))
    description = clean_text(article.get("description", ""))[:1200]
    prompt = f"""
Make ONE unmistakably photorealistic, funny editorial photograph about THIS exact news story.
This must look like a real photograph shot by a top-tier magazine photographer, NOT an
illustration, painting, 3D render, abstract design, colorful wallpaper, or generic AI image.

NEWS HEADLINE: {title}
FACTUAL CONTEXT: {description}

YOUR CREATIVE TASK:
1. Identify the main real-world subject of this specific story: the named company, product,
   device, technology, public event, or concrete consequence.
2. Invent ONE clear, instantly understandable visual joke about that subject. The joke must
   be specific to this headline. Show it as a physical scene that a photographer could
   actually stage: recognizable objects, people where appropriate, a real environment,
   expressive body language, and one absurd prop or visual contradiction.
3. Put the story's recognizable subject prominently in the frame. A viewer should understand
   the connection without reading a caption. Do not settle for vague symbols or generic tech
   imagery. If the story is about a named product, show that kind of product; if it is about
   a company, use a plausible company-specific setting and recognizable context without
   inventing a fake logo.
4. Make the humor bold, mischievous, slightly outrageous and visually obvious — a wicked
   satirical magazine photograph, not a polite corporate stock photo. Use absurd scale,
   awkward situations, deadpan reactions, or ridiculous real-world staging where relevant.

PHOTOGRAPHIC LOOK:
- True-to-life editorial photography, realistic materials, natural skin and object textures,
  believable shadows, sharp focus, excellent photographic composition.
- Bright, clear, well-exposed lighting; rich natural colors, not oversaturated rainbow colors.
- Landscape 16:9 composition. One coherent scene with a strong focal point.
- The result must look like an actual funny photograph, not merely a colorful image.

STRICTLY AVOID:
- Abstract color splashes, gradients, decorative shapes, random neon lights, empty backgrounds.
- Generic robots, glowing brains, circuit-board patterns, hooded hackers, floating icons,
  random computers, or the same visual gag used for unrelated stories.
- Collages, split screens, poster layouts, text, captions, fake logos, watermarks, gibberish.
- Fake photorealistic depictions of real people or public figures doing things they did not do.
  If a real person is central, use a symbolic scene with props rather than inventing their likeness.
- For stories about minors, health, safety, violence, or vulnerable people, keep the image
  respectful; never make victims the joke.

The image should make someone laugh at the specific absurdity of THIS news story.
If the concept could fit an unrelated AI headline, it is the wrong concept. Create a new,
story-specific visual idea every time.
"""
    url = f"https://api.cloudflare.com/client/v4/accounts/{CLOUDFLARE_ACCOUNT_ID}/ai/run/{IMAGE_MODEL}"
    headers = {"Authorization": f"Bearer {CLOUDFLARE_API_TOKEN}", "Content-Type": "application/json"}
    payload = {"prompt": prompt, "width": 1024, "height": 576, "num_steps": 4}

    try:
        print(f"Generating story-specific image with {IMAGE_MODEL}...", flush=True)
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
            output = BytesIO()
            image.save(output, format="JPEG", quality=95, optimize=True)
            output.seek(0)
            print("Story-specific editorial image generated.", flush=True)
            return output
    except (requests.RequestException, ValueError, OSError) as error:
        print(f"Story-specific image generation failed: {error}", flush=True)
        return None


def get_article_image(article):
    """Prefer a custom, photorealistic satirical image; use publisher photo as fallback."""
    print("Generating a custom funny photograph for this exact story first.", flush=True)
    generated = generate_article_visual(article)
    if generated is not None:
        return generated

    print("AI image generation failed; trying the publisher's original hero image.", flush=True)
    candidates = article_page_images(article["link"])
    candidates.extend(article.get("image_candidates", []))
    candidates = list(dict.fromkeys(urljoin(article["link"], url) for url in candidates if url))
    for image_url in candidates[:10]:
        print(f"Checking publisher image: {image_url}", flush=True)
        image = download_quality_image(image_url)
        if image is not None:
            return image

    print("No acceptable image available; skipping this article.", flush=True)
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

    print("Finding a high-quality image relevant to this story...", flush=True)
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

import os
import json
import html
import base64
import re
import subprocess
from datetime import datetime, timezone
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
COMEDY_HISTORY_FILE = "comedy_history.json"
MAX_COMEDY_HISTORY = 15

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


def load_comedy_history():
    try:
        with open(COMEDY_HISTORY_FILE, "r", encoding="utf-8") as file:
            data = json.load(file)
            return data if isinstance(data, list) else []
    except (FileNotFoundError, json.JSONDecodeError):
        return []


def save_comedy_history(history):
    with open(COMEDY_HISTORY_FILE, "w", encoding="utf-8") as file:
        json.dump(history[-MAX_COMEDY_HISTORY:], file, ensure_ascii=False, indent=2)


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
                    "video_candidates": rss_video_candidates(entry),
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


def build_summary_prompt(title, description, recent_posts=None):
    recent_posts = recent_posts or []
    recent_examples = "\\n".join(f"- {post[:220]}" for post in recent_posts[-MAX_COMEDY_HISTORY:]) or "- No previous posts supplied."
    return f"""
You write the news for FUCKING AI NEWS: a brutally funny, sharp-tongued technology channel.
You are a comedy writer who understands the technology, not a bot that adds random swear words.

RECENT CHANNEL POSTS — DO NOT COPY THEIR JOKES, OPENINGS, METAPHORS, OR RHYTHMS:
{recent_examples}

SOURCE FACTS — do not go beyond these:
HEADLINE: {title}
ARTICLE: {description[:4000]}

WRITE A MINI STORY, NOT A PRESS RELEASE:
- Open with a surprising, story-specific joke. Make the reader stop scrolling.
- Explain the actual announcement in plain, accurate English. Name the product, what it does,
  and the important concrete details.
- End with a proper punchline: unexpected, visual, savage, and connected to the story.
- Target 55–80 words in 3–5 short sentences.
- Use 1–3 well-placed strong swear words when they make the writing funnier. Fuck, shit,
  bullshit, bastard, dumbass are allowed. Profanity should land like a punchline, not seasoning.
- Be irreverent, cheeky, audacious and a little outrageous. Roast corporate nonsense,
  ridiculous product claims, bureaucracy, hype, and bad decisions.
- Every post must use a different comedic engine: absurd scene, deadpan observation, mock instruction, sharp comparison, miniature dialogue, unexpected analogy, or pointed roast. Choose naturally; do not follow a fixed rotation.
- Never reuse the same opening shape, sentence rhythm, metaphor family, punchline pattern, or joke target from recent posts.
- Do not default to paperwork, coworkers, coffee, robots, babysitting, or 'AI needs...' jokes unless uniquely relevant to the story.
- Do not force a joke into every sentence. One strong original joke beats four weak ones.
- Read recent posts above and deliberately choose a noticeably different angle.
- Make the humor understandable to an ordinary reader. Avoid tech jargon unless explained.

NEVER:
- Write generic filler such as "because apparently", "about damn time", "the future is here",
  "game changer", "another day in AI", "what could possibly go wrong", or "AI is changing everything".
- Invent facts, quotes, motives, statistics, product features, or consequences.
- Make a joke out of patients, victims, vulnerable people, illness, injury, or real suffering.
  For healthcare stories, roast paperwork, broken systems, corporate bureaucracy, and admin hell.
- Pretend a product is already generally available if the source says preview or limited release.
- Sound like a sanitized corporate social-media manager.

QUALITY CONTROL:
Before returning the post, silently check:
1. Is the hook funny specifically because of THIS story?
2. Is the real announcement clear and factually supported?
3. Is the last line a real punchline, not a bland summary?
4. Could this exact joke fit another unrelated AI story? If yes, rewrite it.
5. Does every swear word earn its place? Remove any that do not.
Return ONLY the finished mini story. No headline, links, hashtags, greeting, or call to action.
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


def create_summary(article, recent_posts=None):
    title = clean_text(article["title"])
    description = clean_text(article["description"])
    prompt = build_summary_prompt(title, description, recent_posts)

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


def rss_video_candidates(entry):
    """Collect actual video enclosures exposed by the publisher's RSS feed."""
    candidates = []
    for item in entry.get("media_content", []) or []:
        media_type = (item.get("type") or "").lower()
        url = item.get("url")
        if url and (media_type.startswith("video/") or re.search(r"\.(mp4|mov|webm)(?:[?#]|$)", url, re.I)):
            candidates.append(url)
    for item in entry.get("links", []) or []:
        media_type = (item.get("type") or "").lower()
        if item.get("rel") == "enclosure" and media_type.startswith("video/") and item.get("href"):
            candidates.append(item["href"])
    return list(dict.fromkeys(candidates))


def article_page_videos(article_url):
    """Find publisher-embedded videos; never invent or search for unrelated clips."""
    try:
        response = session.get(article_url, timeout=(8, 15), allow_redirects=True)
        response.raise_for_status()
        page = response.text[:1_500_000]
        patterns = [
            r"""<meta\b[^>]*(?:property|name)=["'](?:og:video|og:video:url|twitter:player:stream)["'][^>]*content=["']([^"']+)""",
            r"""<video\b[^>]*>.*?<source\b[^>]*src=["']([^"']+)""",
            r"""<source\b[^>]*src=["']([^"']+)["'][^>]*type=["']video/""",
        ]
        candidates = []
        for pattern in patterns:
            candidates.extend(re.findall(pattern, page, flags=re.IGNORECASE | re.DOTALL))
        return list(dict.fromkeys(urljoin(response.url, html.unescape(url)) for url in candidates))
    except requests.RequestException as error:
        print(f"Could not inspect article page for video: {error}", flush=True)
        return []


def download_article_video(video_url):
    """Download a real publisher video within a conservative upload-size limit."""
    try:
        response = session.get(video_url, timeout=(10, 40), stream=True, allow_redirects=True)
        response.raise_for_status()
        content_type = response.headers.get("content-type", "").lower()
        if not (content_type.startswith("video/") or re.search(r"\.mp4(?:[?#]|$)", video_url, re.I)):
            print(f"Skipping non-video media: {content_type}", flush=True)
            return None
        chunks = []
        total = 0
        for chunk in response.iter_content(chunk_size=1024 * 1024):
            if not chunk:
                continue
            total += len(chunk)
            if total > 20 * 1024 * 1024:
                print("Skipping publisher video larger than 20 MB.", flush=True)
                return None
            chunks.append(chunk)
        if total < 100_000:
            print("Skipping unusually small video file.", flush=True)
            return None
        output = BytesIO(b"".join(chunks))
        output.seek(0)
        print(f"Accepted publisher video ({total // (1024 * 1024)} MB).", flush=True)
        return output
    except requests.RequestException as error:
        print(f"Could not download publisher video: {error}", flush=True)
        return None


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
    """Create a story-specific visual; choose photography or illustration from the story type."""
    if not CLOUDFLARE_ACCOUNT_ID or not CLOUDFLARE_API_TOKEN:
        print("Cloudflare image generation is not configured.", flush=True)
        return None

    title = clean_text(article.get("title", "AI news"))
    description = clean_text(article.get("description", ""))[:1600]
    story = f"{title} {description}".lower()

    # Choose the visual language that best explains the actual story.
    illustration_terms = (
        "research", "study", "paper", "scientist", "discovery", "breakthrough",
        "neural network", "algorithm", "benchmark", "mathematical", "training method",
        "climate model", "protein", "biology", "physics", "simulation",
    )
    product_terms = (
        "launch", "announces", "released", "unveils", "new model", "device",
        "phone", "chip", "gpu", "robot", "humanoid", "car", "app", "platform",
        "camera", "wearable", "hardware", "product",
    )

    if any(term in story for term in product_terms):
        visual_style = "PHOTOREALISTIC EDITORIAL PHOTOGRAPHY"
        style_guidance = """
Show the specific product, machine, device, or real-world use case named in the story.
Use believable scale, materials, controls, people, and surroundings. Make the subject
large and unmistakable in the frame. Treat this like an exclusive technology magazine
photograph, not an advertisement.
"""
    elif any(term in story for term in illustration_terms):
        visual_style = "DETAILED CINEMATIC EDITORIAL ILLUSTRATION"
        style_guidance = """
Translate the actual research idea into one visually precise scene or metaphor. Show
the real scientific or technical concept through recognizable objects, environments,
processes, or mechanisms. Use sophisticated editorial illustration, layered depth,
careful material detail, dramatic but controlled lighting, and an intelligent visual
metaphor. It must explain THIS discovery, not merely look like generic science art.
"""
    else:
        visual_style = "PHOTOREALISTIC EDITORIAL SCENE"
        style_guidance = """
Depict the concrete people, setting, technology, or consequence described in the
article. Build one believable scene with a clear focal subject and a story-specific
visual idea. If the story is abstract, use a carefully chosen physical metaphor that
communicates its actual subject rather than generic AI imagery.
"""

    prompt = f"""
Create one highly specific visual for this exact technology news story.

HEADLINE: {title}
SOURCE DETAILS: {description}

VISUAL STYLE: {visual_style}
{style_guidance}

STORY-SPECIFICITY IS THE MAIN REQUIREMENT:
- Identify the actual named technology, product, research subject, or event in the source.
- Make that subject the unmistakable focal point; do not replace it with a random laptop,
  generic robot, glowing brain, circuit board, or anonymous person at a computer.
- Build the composition around one concrete detail that distinguishes THIS story from
  other AI news. Use a relevant physical setting, object, action, or visual metaphor.
- If the story names a real product, depict its known form and function as accurately as
  the available source details allow. Do not invent brand marks or unsupported features.
- If exact appearance is unknown, depict a plausible use scene without pretending it is
  an exact product photograph.
- No fake likenesses of real people and no fabricated documentary scenes involving them.

COMPOSITION:
- Premium technology magazine art direction; visually rich, intelligent, memorable.
- Clear subject hierarchy, strong camera angle, realistic depth, refined lighting.
- Landscape 16:9, one coherent image, no collage or split screen.
- Make the image interesting even without the caption. Avoid empty backgrounds and
  oversized decorative colour fields.

STRICTLY EXCLUDE:
- Any text, headline, letters, labels, logos, watermarks, UI mockups, or title-card layout.
- Simple gradients, colourful abstract backgrounds, floating icons, generic stock art.
- Generic humanoid robots, glowing brains, hooded hackers, meaningless screens.
- Cartoonish 3D mascots, cheap clip-art, bland stock-photo compositions.
- Mockery of patients, victims, minors, or vulnerable people.

The finished image should communicate the actual subject at a glance. A generic image
that could accompany hundreds of unrelated AI articles is a failed result.
"""
    url = f"https://api.cloudflare.com/client/v4/accounts/{CLOUDFLARE_ACCOUNT_ID}/ai/run/{IMAGE_MODEL}"
    headers = {"Authorization": f"Bearer {CLOUDFLARE_API_TOKEN}", "Content-Type": "application/json"}
    payload = {"prompt": prompt, "width": 1024, "height": 576, "num_steps": 4}

    try:
        print(f"Generating {visual_style.lower()} tailored to: {title}", flush=True)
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
            print(f"Story-specific {visual_style.lower()} generated.", flush=True)
            return output
    except (requests.RequestException, ValueError, OSError) as error:
        print(f"Story-specific image generation failed: {error}", flush=True)
        return None



def make_video_from_image(image):
    """Turn one story image into a short MP4 when the publisher has no video."""
    try:
        image.seek(0)
        command = [
            "ffmpeg", "-hide_banner", "-loglevel", "error",
            "-loop", "1", "-i", "pipe:0", "-t", "6",
            "-vf",
            "scale=1280:720:force_original_aspect_ratio=increase,"
            "crop=1280:720,"
            "zoompan=z='min(zoom+0.0008,1.08)':d=144:s=1280x720:fps=24,"
            "format=yuv420p",
            "-an", "-c:v", "libx264", "-preset", "ultrafast",
            "-movflags", "+faststart", "-f", "mp4", "pipe:1",
        ]
        result = subprocess.run(command, input=image.getvalue(),
                                stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                timeout=45, check=True)
        if not result.stdout:
            return None
        video = BytesIO(result.stdout)
        video.seek(0)
        print("Created a 6-second motion video from the story image.", flush=True)
        return video
    except (OSError, subprocess.SubprocessError) as error:
        print(f"Could not create daily video from image: {error}", flush=True)
        return None


def get_article_video(article):
    candidates = article_page_videos(article["link"])
    candidates.extend(article.get("video_candidates", []))
    candidates = list(dict.fromkeys(urljoin(article["link"], url) for url in candidates if url))
    for video_url in candidates[:4]:
        print(f"Checking publisher video: {video_url}", flush=True)
        video = download_article_video(video_url)
        if video is not None:
            return video
    return None


def get_article_image(article):
    """Generate the story-specific visual first; use publisher media only as a fallback."""
    # Publisher Open Graph images are often generic title cards. Generate a tailored
    # visual first so those promotional thumbnails cannot dominate the channel.
    generated = generate_article_visual(article)
    if generated is not None:
        return generated

    print("Image generation unavailable; checking publisher images as fallback.", flush=True)
    candidates = article_page_images(article["link"])
    candidates.extend(article.get("image_candidates", []))
    candidates = list(dict.fromkeys(urljoin(article["link"], url) for url in candidates if url))

    for image_url in candidates[:10]:
        print(f"Checking fallback publisher image: {image_url}", flush=True)
        image = download_quality_image(image_url)
        if image is not None:
            print("Using a publisher image because story-specific generation failed.", flush=True)
            return image

    print("No suitable generated or publisher image available.", flush=True)
    return None


# =========================================================

# TELEGRAM PUBLISHING
# =========================================================
def build_hashtags(title, description=""):
    """Return exactly two topic-relevant hashtags for every post."""
    text = f"{title} {description}".lower()
    topics = [
        (("robot", "humanoid", "robotics"), "#Robotics"),
        (("chip", "gpu", "nvidia", "semiconductor"), "#AIChips"),
        (("openai", "gpt", "chatgpt"), "#OpenAI"),
        (("google", "gemini", "deepmind"), "#GoogleAI"),
        (("anthropic", "claude"), "#Anthropic"),
        (("video", "sora", "runway"), "#AIVideo"),
        (("research", "study", "scientist", "paper"), "#AIResearch"),
        (("startup", "funding", "investment"), "#AIStartups"),
        (("security", "privacy", "cyber"), "#AISecurity"),
        (("jobs", "workforce", "employment"), "#FutureOfWork"),
    ]
    topic_tag = next((tag for words, tag in topics if any(word in text for word in words)), "#TechNews")
    return f"#AI {topic_tag}"


def publish(article, force_video=False, recent_posts=None):
    title = clean_text(article["title"])
    link = article["link"]

    print(f"Preparing article: {title}", flush=True)
    print(f"Importance score: {article.get('score', 0)}", flush=True)

    print("Creating news summary...", flush=True)
    summary = create_summary(article, recent_posts)
    if not summary:
        print("Skipping post because no acceptable AI-written summary was generated.", flush=True)
        return False

    print("Finding a high-quality image relevant to this story...", flush=True)
    # Aim for video on roughly 75% of posts, plus the daily video slot.
    video_slot = force_video or (
        int(__import__("hashlib").sha256(link.encode("utf-8")).hexdigest(), 16) % 4 != 0
    )
    video = None
    if video_slot:
        print("Video slot: checking publisher video sources first.", flush=True)
        video = get_article_video(article)

    image = None
    if video is None:
        image = get_article_image(article)
        if image is None:
            print("Skipping post because neither a suitable source image nor a generated fallback is available.", flush=True)
            return False
        if video_slot:
            video = make_video_from_image(image)
            if video is None:
                print("Video creation failed; publishing the single image instead.", flush=True)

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

    hashtags = html.escape(build_hashtags(title, article.get("description", "")))
    caption = prefix + safe_summary + "\n\n" + hashtags + footer

    try:
        if video is not None:
            print("Publishing this story as a Telegram video...", flush=True)
            video.seek(0)
            response = session.post(
                f"https://api.telegram.org/bot{BOT_TOKEN}/sendVideo",
                data={"chat_id": CHANNEL, "caption": caption, "parse_mode": "HTML"},
                files={"video": ("publisher-news-video.mp4", video, "video/mp4")},
                timeout=(15, 90),
            )
        else:
            print("Publishing a single-photo Telegram post...", flush=True)
            image.seek(0)
            response = session.post(
                f"https://api.telegram.org/bot{BOT_TOKEN}/sendPhoto",
                data={"chat_id": CHANNEL, "caption": caption, "parse_mode": "HTML"},
                files={"photo": ("story-image.jpg", image, "image/jpeg")},
                timeout=(10, 45),
            )

        response.raise_for_status()
        result = response.json()
        if not result.get("ok"):
            raise RuntimeError(f"Telegram error: {result}")

        print(f"{CHANNEL_NAME} post published successfully.", flush=True)
        if recent_posts is not None:
            recent_posts.append(clean_text(summary))
            save_comedy_history(recent_posts)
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
    comedy_history = load_comedy_history()
    articles = fetch_news()

    published_count = 0
    # The scheduled workflow runs at 06, 09, 12, 15, 18 and 21 UTC.
    force_daily_video = datetime.now(timezone.utc).hour == 12
    if force_daily_video:
        print("Today's daily-video slot is active.", flush=True)

    for article in articles:
        if published_count >= MAX_POSTS:
            break

        if article["link"] in posted:
            continue

        print(
            f"Selected article: {article['title']}",
            flush=True,
        )

        success = publish(article, force_video=force_daily_video, recent_posts=comedy_history)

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

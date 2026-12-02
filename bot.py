
import os
import json
import html
import re
import requests
import feedparser
from google import genai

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


def load_posted():
    try:
        with open(POSTED_FILE) as file:
            return set(json.load(file))
    except (FileNotFoundError, json.JSONDecodeError):
        return set()


def clean_text(text):
    text = re.sub(r"<[^>]+>", "", text or "")
    return html.unescape(text).strip()


def create_summary(title, description):
    source_text = f"Title: {title}\nArticle description: {description}"

    prompt = f"""
You are a professional technology journalist writing for an AI news channel.

Write a detailed, engaging news summary based on the article below.

Requirements:
- Write 120–150 words.
- Use 4–5 complete sentences.
- Explain what happened and who is involved.
- Include important details, figures, and developments when available.
- Explain why this news matters to AI users, businesses, or the technology industry.
- Provide useful context without repeating the same information.
- Use clear, natural, professional English.
- Do not invent facts or add unsupported information.
- Do not write a headline or hashtags.
- Return only the summary.

Article:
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
    return description[:600]


def get_image(article):
    for item in article.get("media_content", []):
        if item.get("url"):
            return item["url"]

    for item in article.get("media_thumbnail", []):
        if item.get("url"):
            return item["url"]

    for item in article.get("enclosures", []):
        if item.get("type", "").startswith("image/"):
            return item.get("href") or item.get("url")

    content = article.get("summary", "")
    match = re.search(r'<img[^>]+src=["\']([^"\']+)', content)

    return match.group(1) if match else None


def publish(article):
    raw_title = clean_text(article.get("title", "AI News"))

    raw_description = clean_text(
        article.get("summary", article.get("description", ""))
    )

    summary = create_summary(raw_title, raw_description)

    title = html.escape(raw_title)
    summary = html.escape(summary)

    link = html.escape(article.get("link", ""), quote=True)

    caption = (
        f"🤖 <b>{title}</b>\n\n"
        f"{summary}\n\n"
        f'🔗 <a href="{link}">Read the full story</a>\n\n'
        f"🚀 <b>NextGen AI Updates</b>"
    )

    image = get_image(article)

    if image:
        response = requests.post(
            f"https://api.telegram.org/bot{BOT_TOKEN}/sendPhoto",
            data={
                "chat_id": CHANNEL,
                "photo": image,
                "caption": caption,
                "parse_mode": "HTML"
            },
            timeout=30
        )

        if response.ok and response.json().get("ok"):
            return

        print("Image unavailable. Sending text instead.")

    response = requests.post(
        f"https://api.telegram.org/bot{BOT_TOKEN}/sendMessage",
        data={
            "chat_id": CHANNEL,
            "text": caption,
            "parse_mode": "HTML",
            "disable_web_page_preview": False
        },
        timeout=30
    )

    response.raise_for_status()


def main():
    posted = load_posted()
    articles = []
    seen = set(posted)

    for feed_url in FEEDS:
        feed = feedparser.parse(feed_url)

        for article in feed.entries:
            link = article.get("link", "")

            if link and link not in seen:
                articles.append(article)
                seen.add(link)

    articles.sort(
        key=lambda a: a.get("published_parsed") or (0,),
        reverse=True
    )

    count = 0

    for article in articles:
        if count >= MAX_POSTS:
            break

        publish(article)

        posted.add(article["link"])
        count += 1

        print("Published:", article.get("title", "AI News"))

    with open(POSTED_FILE, "w") as file:
        json.dump(list(posted), file)


if __name__ == "__main__":
    main()

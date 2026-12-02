
import os
import json
import html
import re
import requests
import feedparser

BOT_TOKEN = os.environ["BOT_TOKEN"]
CHANNEL = os.environ["CHANNEL"]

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
    title = html.escape(clean_text(article.get("title", "AI News")))
    summary = html.escape(clean_text(
        article.get("summary", article.get("description", ""))
    )[:500])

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

        print("Image unavailable; sending text instead.")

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

    for feed_url in FEEDS:
        feed = feedparser.parse(feed_url)

        for article in feed.entries:
            link = article.get("link", "")
            if link and link not in posted:
                articles.append(article)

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

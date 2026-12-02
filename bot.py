
import os
import json
import html
import re
import requests
import feedparser

BOT_TOKEN = os.environ["BOT_TOKEN"]
CHANNEL = os.environ["CHANNEL"]

MAX_POSTS = 2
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
        with open(POSTED_FILE, "r") as file:
            return set(json.load(file))
    except (FileNotFoundError, json.JSONDecodeError):
        return set()

def clean_text(text):
    text = re.sub(r"<[^>]+>", "", text or "")
    return html.unescape(text).strip()

def send_message(text):
    url = f"https://api.telegram.org/bot{BOT_TOKEN}/sendMessage"
    response = requests.post(url, data={
        "chat_id": CHANNEL,
        "text": text,
        "parse_mode": "HTML",
        "disable_web_page_preview": False
    })
    response.raise_for_status()

def main():
    posted = load_posted()
    new_articles = []

    for feed_url in FEEDS:
        feed = feedparser.parse(feed_url)

        for entry in feed.entries:
            link = entry.get("link", "")
            if link and link not in posted:
                new_articles.append(entry)

    new_articles.sort(
        key=lambda item: item.get("published_parsed") or (0,),
        reverse=True
    )

    count = 0

    for article in new_articles:
        if count >= MAX_POSTS:
            break

        title = html.escape(clean_text(article.get("title", "AI News")))
        summary = html.escape(clean_text(
            article.get("summary", article.get("description", ""))
        )[:700])
        link = html.escape(article.get("link", ""), quote=True)

        message = (
            f"🤖 <b>{title}</b>\n\n"
            f"{summary}\n\n"
            f"🔗 <a href=\"{link}\">Read the full story</a>\n\n"
            f"🚀 <b>NextGen AI Updates</b>"
        )

        send_message(message)
        posted.add(article["link"])
        count += 1
        print(f"Published: {title}")

    with open(POSTED_FILE, "w") as file:
        json.dump(list(posted), file)

if __name__ == "__main__":
    main()

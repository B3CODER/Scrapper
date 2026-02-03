import requests
from bs4 import BeautifulSoup
from urllib.parse import urljoin, urlparse
from playwright.sync_api import sync_playwright
import json
import os

START_URL = "https://www.bolna.ai/"
ALLOWED_DOMAIN = urlparse(START_URL).netloc

VISITED = set()
DATA = []

def extract_text(html):
    soup = BeautifulSoup(html, "html.parser")

    # Remove scripts and styles
    for tag in soup(["script", "style", "noscript"]):
        tag.extract()

    text = soup.get_text(separator=" ", strip=True)
    return text


def crawl(url, page):
    if url in VISITED:
        return
    VISITED.add(url)

    # Print just the path (e.g., /pricing, /docs)
    path = urlparse(url).path or "/"
    fragment = urlparse(url).fragment
    page_name = path + (f"#{fragment}" if fragment else "")
    print(page_name)

    try:
        page.goto(url, timeout=25000)
        page.wait_for_load_state("domcontentloaded")
        html = page.content()

        # Get last modified header
        response = requests.get(url)
        last_modified = response.headers.get("last-modified", None)

    except Exception as e:
        print(f"Error fetching {url}: {e}")
        return

    # Extract clean text
    text_content = extract_text(html)

    # Save record
    DATA.append({
        "url": url,
        "text": text_content,
        "lastModified": last_modified
    })

    # Extract page links
    links = page.eval_on_selector_all("a", "elements => elements.map(e => e.href)")

    for link in links:
        if not link:
            continue

        absolute = urljoin(url, link)
        domain = urlparse(absolute).netloc

        # Stay inside allowed domain
        if domain == ALLOWED_DOMAIN and absolute.startswith("http"):
            crawl(absolute, page)



def main():
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        page = browser.new_page()

        crawl(START_URL, page)
        browser.close()

    # Save results to JSONL
    os.makedirs("output", exist_ok=True)

    with open("output/crawled_data.jsonl", "w", encoding="utf-8") as f:
        for item in DATA:
            f.write(json.dumps(item, ensure_ascii=False) + "\n")

    print("✅ Crawl complete. Data saved to output/crawled_data.jsonl")


if __name__ == "__main__":
    main()
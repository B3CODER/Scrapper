"""
Web Content Scraper (Playwright)
================================
Scrape single page or entire website using Playwright.

Run: python scrap_single.py
Saves output to: output/<filename>.jsonl
"""

import requests
from bs4 import BeautifulSoup
from urllib.parse import urlparse, urljoin
from playwright.sync_api import sync_playwright
import json
import os

# Output directory
OUTPUT_DIR = "output"


def extract_text(html: str) -> str:
    """Extract clean text from HTML."""
    soup = BeautifulSoup(html, "html.parser")

    # Remove scripts and styles
    for tag in soup(["script", "style", "noscript"]):
        tag.extract()

    # Get only visible text
    text = soup.get_text(separator=" ", strip=True)
    return text


def extract_all_urls(base_url: str) -> list:
    """
    Extract all URLs from a website using BeautifulSoup.
    Only returns URLs from the same domain.
    """
    print(f"\n🔍 Extracting URLs from: {base_url}")
    
    try:
        html = requests.get(base_url, timeout=30).text
        soup = BeautifulSoup(html, "html.parser")
    except Exception as e:
        print(f"❌ Error fetching {base_url}: {e}")
        return [base_url]
    
    # Get base domain
    base_domain = urlparse(base_url).netloc
    
    links = set()
    links.add(base_url)  # Always include the base URL
    
    for a in soup.find_all("a", href=True):
        href = a['href']
        
        # Convert relative URLs to absolute
        absolute_url = urljoin(base_url, href)
        
        # Only include URLs from the same domain
        parsed = urlparse(absolute_url)
        if parsed.netloc == base_domain and parsed.scheme in ['http', 'https']:
            # Remove fragments (#section)
            clean_url = f"{parsed.scheme}://{parsed.netloc}{parsed.path}"
            if parsed.query:
                clean_url += f"?{parsed.query}"
            links.add(clean_url)
    
    url_list = list(links)
    print(f"✅ Found {len(url_list)} unique URLs\n")
    
    for i, url in enumerate(url_list, 1):
        print(f"  {i}. {url}")
    
    return url_list


def fetch_single_page(url: str, page):
    """Fetch a single page using an existing Playwright page."""
    print(f"📄 Fetching: {url}")

    try:
        page.goto(url, timeout=25000)
        page.wait_for_load_state("domcontentloaded")
        html = page.content()

        # Get last-modified header
        try:
            response = requests.get(url, timeout=15)
            last_modified = response.headers.get("last-modified", None)
        except Exception:
            last_modified = None

    except Exception as e:
        print(f"❌ Error fetching {url}: {e}")
        return None

    text_content = extract_text(html)

    return {
        "url": url,
        "text": text_content,
        "lastModified": last_modified,
    }


def scrape_single_page(url: str):
    """Scrape a single page and save to JSONL."""
    print(f"\n📄 Scraping single page: {url}")
    print("Please wait (browser starting)...\n")

    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        page = browser.new_page()

        result = fetch_single_page(url, page)
        browser.close()

    if result is None:
        print("❌ Failed to fetch page")
        return None

    # Save to JSONL
    os.makedirs(OUTPUT_DIR, exist_ok=True)
    output_path = os.path.join(OUTPUT_DIR, "single_page.jsonl")
    
    with open(output_path, "w", encoding="utf-8") as f:
        f.write(json.dumps(result, ensure_ascii=False) + "\n")

    print(f"\n✅ Success!")
    print(f"   URL: {result['url']}")
    print(f"   Content: {len(result['text'])} characters")
    print(f"   Saved: {output_path}")

    return result


def scrape_whole_website(base_url: str):
    """
    Scrape entire website:
    1. Extract all URLs from the base page
    2. Scrape each URL
    3. Save all to JSONL file
    """
    # Step 1: Extract all URLs
    all_urls = extract_all_urls(base_url)

    if not all_urls:
        print("❌ No URLs found!")
        return

    print(f"\n🌐 Scraping {len(all_urls)} pages...")
    print("Please wait (this may take a while)...\n")

    results = []

    # Step 2: Scrape all URLs with a single browser instance
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        page = browser.new_page()

        for i, url in enumerate(all_urls, 1):
            print(f"[{i}/{len(all_urls)}] ", end="")
            result = fetch_single_page(url, page)
            if result:
                results.append(result)
                print(f"   ✅ {len(result['text'])} chars")
            else:
                print(f"   ❌ Failed")

        browser.close()

    # Step 3: Save all to JSONL
    os.makedirs(OUTPUT_DIR, exist_ok=True)
    output_path = os.path.join(OUTPUT_DIR, "whole_website.jsonl")

    with open(output_path, "w", encoding="utf-8") as f:
        for item in results:
            f.write(json.dumps(item, ensure_ascii=False) + "\n")

    print("\n" + "=" * 60)
    print(f"📊 Summary:")
    print(f"   Total URLs found: {len(all_urls)}")
    print(f"   Successfully scraped: {len(results)}")
    print(f"   Saved to: {output_path}")
    print("=" * 60)

    return results


def main():
    print("\n" + "=" * 60)
    print("🕷️  Web Content Scraper (Playwright)")
    print("=" * 60)

    # Step 1: Get URL from user
    url = input("\n📎 Enter URL to scrape: ").strip()

    if not url:
        print("❌ No URL provided!")
        return

    # Add https:// if missing
    if not url.startswith(('http://', 'https://')):
        url = 'https://' + url

    # Step 2: Choose mode
    print("\n📋 Choose scraping mode:")
    print("   1. Single Page - Scrape only this URL")
    print("   2. Whole Website - Extract all links and scrape everything")

    choice = input("\nEnter choice (1 or 2): ").strip()

    if choice == "2":
        scrape_whole_website(url)
    else:
        scrape_single_page(url)

    print("\n✨ Done!")


if __name__ == "__main__":
    main()
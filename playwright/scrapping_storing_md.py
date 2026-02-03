"""
Web Content Scraper (Playwright) - Markdown Output
===================================================
Scrape single page or entire website using Playwright.
Saves content as clean Markdown files using trafilatura.

Run: python whole_website.py
Saves output to: output_md/<filename>.md
"""

import requests
from bs4 import BeautifulSoup
from urllib.parse import urlparse, urljoin
from playwright.sync_api import sync_playwright
from datetime import datetime
import os

# Try trafilatura first (best for clean markdown)
try:
    from trafilatura import extract as trafilatura_extract
    HAS_TRAFILATURA = True
    print("✅ Using trafilatura for Markdown conversion")
except ImportError:
    HAS_TRAFILATURA = False
    # Fallback to html2text
    try:
        import html2text
        HAS_HTML2TEXT = True
        print("✅ Using html2text for Markdown conversion")
    except ImportError:
        HAS_HTML2TEXT = False
        print("⚠️ No markdown converter found. Install: pip install trafilatura")

# Output directory
OUTPUT_DIR = "output_md"


def get_filename_from_url(url: str) -> str:
    """Convert URL to a safe filename."""
    parsed = urlparse(url)
    name = parsed.netloc + parsed.path
    name = name.replace("/", "_").replace(".", "_").strip("_")
    if not name:
        name = "page"
    return name


def html_to_markdown(html: str, url: str) -> str:
    """
    Convert HTML to clean Markdown using trafilatura (preferred) or html2text.
    """
    if HAS_TRAFILATURA:
        # trafilatura extracts main content and converts to markdown
        markdown = trafilatura_extract(
            html,
            url=url,
            output_format="markdown",
            include_links=True,
            include_images=False,
            include_tables=True,
            favor_recall=True,
        )
        return markdown or ""
    
    elif HAS_HTML2TEXT:
        # html2text converts full HTML to markdown
        h = html2text.HTML2Text()
        h.ignore_links = False
        h.ignore_images = True
        h.ignore_emphasis = False
        h.body_width = 0  # No line wrapping
        return h.handle(html)
    
    else:
        # Fallback: just extract text
        soup = BeautifulSoup(html, "html.parser")
        for tag in soup(["script", "style", "noscript"]):
            tag.extract()
        return soup.get_text(separator="\n\n", strip=True)


def save_to_markdown(url: str, content: str, output_dir: str = OUTPUT_DIR) -> str:
    """Save content to a markdown file with metadata header."""
    os.makedirs(output_dir, exist_ok=True)
    
    filename = get_filename_from_url(url) + ".md"
    filepath = os.path.join(output_dir, filename)
    
    # Add metadata header
    timestamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    header = f"""---
source: {url}
crawled_at: {timestamp}
---

"""
    
    with open(filepath, "w", encoding="utf-8") as f:
        f.write(header + content)
    
    return filepath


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
    links.add(base_url)
    
    for a in soup.find_all("a", href=True):
        href = a['href']
        absolute_url = urljoin(base_url, href)
        parsed = urlparse(absolute_url)
        
        if parsed.netloc == base_domain and parsed.scheme in ['http', 'https']:
            clean_url = f"{parsed.scheme}://{parsed.netloc}{parsed.path}"
            if parsed.query:
                clean_url += f"?{parsed.query}"
            links.add(clean_url)
    
    url_list = list(links)
    print(f"✅ Found {len(url_list)} unique URLs\n")
    
    for i, url in enumerate(url_list, 1):
        print(f"  {i}. {url}")
    
    return url_list


def fetch_single_page(url: str, page) -> dict:
    """Fetch a single page and convert to markdown."""
    print(f"📄 Fetching: {url}")

    try:
        page.goto(url, timeout=25000)
        page.wait_for_load_state("domcontentloaded")
        html = page.content()
    except Exception as e:
        print(f"❌ Error fetching {url}: {e}")
        return None

    # Convert HTML to Markdown
    markdown_content = html_to_markdown(html, url)

    return {
        "url": url,
        "markdown": markdown_content,
    }


def scrape_single_page(url: str):
    """Scrape a single page and save as markdown."""
    print(f"\n📄 Scraping single page: {url}")
    print("Please wait (browser starting)...\n")

    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        page = browser.new_page()
        result = fetch_single_page(url, page)
        browser.close()

    if result is None or not result["markdown"]:
        print("❌ Failed to fetch page or no content")
        return None

    # Save to markdown file
    filepath = save_to_markdown(result["url"], result["markdown"])

    print(f"\n✅ Success!")
    print(f"   URL: {result['url']}")
    print(f"   Content: {len(result['markdown'])} characters")
    print(f"   Saved: {filepath}")

    return result


def scrape_whole_website(base_url: str):
    """
    Scrape entire website:
    1. Extract all URLs from the base page
    2. Scrape each URL
    3. Save each as a markdown file
    """
    # Step 1: Extract all URLs
    all_urls = extract_all_urls(base_url)

    if not all_urls:
        print("❌ No URLs found!")
        return

    print(f"\n🌐 Scraping {len(all_urls)} pages...")
    print("Please wait (this may take a while)...\n")

    saved_count = 0

    # Step 2: Scrape all URLs with a single browser instance
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        page = browser.new_page()

        for i, url in enumerate(all_urls, 1):
            print(f"[{i}/{len(all_urls)}] ", end="")
            result = fetch_single_page(url, page)
            
            if result and result["markdown"]:
                filepath = save_to_markdown(result["url"], result["markdown"])
                print(f"   ✅ {len(result['markdown'])} chars → {os.path.basename(filepath)}")
                saved_count += 1
            else:
                print(f"   ❌ Failed or empty")

        browser.close()

    print("\n" + "=" * 60)
    print(f"📊 Summary:")
    print(f"   Total URLs found: {len(all_urls)}")
    print(f"   Successfully saved: {saved_count}")
    print(f"   Output directory: {OUTPUT_DIR}/")
    print("=" * 60)


def main():
    print("\n" + "=" * 60)
    print("🕷️  Web Content Scraper (Playwright + Markdown)")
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
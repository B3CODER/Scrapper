"""
Web Content Scraper (Playwright) - Sitemap-Based Markdown Output
================================================================
Scrape website content using sitemap discovery and parsing.
Finds sitemaps, extracts all URLs from sitemap indexes, and saves content as Markdown.

Run: python scrpping_sitemap.py
Saves output to: output_md/<domain>/<filename>.md
"""

import requests
from bs4 import BeautifulSoup
from urllib.parse import urlparse, urljoin
from playwright.sync_api import sync_playwright
from datetime import datetime
import os
import xml.etree.ElementTree as ET
import re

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
    # Create subdirectory based on domain
    parsed = urlparse(url)
    domain_dir = parsed.netloc.replace(".", "_")
    full_output_dir = os.path.join(output_dir, domain_dir)
    os.makedirs(full_output_dir, exist_ok=True)
    
    filename = get_filename_from_url(url) + ".md"
    filepath = os.path.join(full_output_dir, filename)
    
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


# ========================================
# SITEMAP DISCOVERY AND PARSING
# ========================================

def find_sitemaps(base_url: str) -> list:
    """
    Find all sitemaps for a website by checking:
    1. robots.txt for declared sitemaps
    2. Common sitemap paths
    """
    base_url = base_url.rstrip("/")
    parsed = urlparse(base_url)
    base_domain = f"{parsed.scheme}://{parsed.netloc}"
    
    print(f"\n🔍 Searching for sitemaps on: {base_domain}")
    
    found = set()
    
    # Common sitemap paths to check
    possible_paths = [
        "/sitemap.xml",
        "/sitemap_index.xml",
        "/sitemap/sitemap.xml",
        "/sitemap-index.xml",
        "/sitemapindex.xml",
        "/sitemap",
        "/sitemap1.xml",
        "/sitemap-main.xml",
    ]
    
    # Check robots.txt first (most reliable source)
    robots_url = base_domain + "/robots.txt"
    print(f"   📋 Checking robots.txt...")
    try:
        robots = requests.get(robots_url, timeout=10)
        if robots.status_code == 200:
            for line in robots.text.splitlines():
                if line.lower().startswith("sitemap:"):
                    sm_url = line.split(":", 1)[1].strip()
                    found.add(sm_url)
                    print(f"   ✅ Found in robots.txt: {sm_url}")
    except Exception as e:
        print(f"   ⚠️ Could not fetch robots.txt: {e}")
    
    # Try common sitemap paths
    print(f"   🔎 Checking common sitemap paths...")
    for path in possible_paths:
        url = base_domain + path
        try:
            response = requests.get(url, timeout=5)
            if response.status_code == 200:
                content_type = response.headers.get('content-type', '')
                # Check if it looks like XML or contains sitemap markers
                if 'xml' in content_type or '<sitemap' in response.text or '<urlset' in response.text:
                    found.add(url)
                    print(f"   ✅ Found sitemap at: {url}")
        except:
            pass
    
    result = list(found)
    if not result:
        print(f"   ❌ No sitemaps found!")
    else:
        print(f"\n   📊 Total sitemaps found: {len(result)}")
    
    return result


def parse_sitemap_xml(sitemap_url: str) -> dict:
    """
    Parse a sitemap XML file and return:
    - 'sitemaps': list of nested sitemap URLs (if sitemap index)
    - 'urls': list of page URLs (if regular sitemap)
    
    Uses regex-first approach for maximum compatibility with all sitemap formats.
    """
    print(f"\n📄 Parsing sitemap: {sitemap_url}")
    
    result = {
        'sitemaps': [],
        'urls': []
    }
    
    try:
        response = requests.get(sitemap_url, timeout=30)
        if response.status_code != 200:
            print(f"   ❌ Failed to fetch (status: {response.status_code})")
            return result
        
        content = response.text
        
        # ===== SIMPLE REGEX APPROACH - Works with any sitemap format =====
        
        # Step 1: Check if this is a SITEMAP INDEX (contains nested sitemaps)
        # Look for <sitemap>...<loc>URL</loc>...</sitemap> pattern
        if '<sitemap>' in content or '<sitemap ' in content:
            # Extract sitemap URLs - look for <loc> inside <sitemap> blocks
            sitemap_blocks = re.findall(r'<sitemap[^>]*>(.*?)</sitemap>', content, re.DOTALL | re.IGNORECASE)
            for block in sitemap_blocks:
                loc_match = re.search(r'<loc[^>]*>\s*([^<]+)\s*</loc>', block, re.IGNORECASE)
                if loc_match:
                    url = loc_match.group(1).strip()
                    if url.startswith('http'):
                        result['sitemaps'].append(url)
            
            if result['sitemaps']:
                print(f"   � This is a sitemap index with {len(result['sitemaps'])} nested sitemaps")
                for sm_url in result['sitemaps']:
                    print(f"      → {sm_url}")
        
        # Step 2: Extract PAGE URLs from <url>...<loc>URL</loc>...</url> pattern
        if '<url>' in content or '<url ' in content:
            url_blocks = re.findall(r'<url[^>]*>(.*?)</url>', content, re.DOTALL | re.IGNORECASE)
            for block in url_blocks:
                # Get the FIRST <loc> tag only (ignores image:loc, video:loc, etc.)
                # Match <loc> but NOT <something:loc>
                loc_match = re.search(r'(?<![:\w])<loc[^>]*>\s*([^<]+)\s*</loc>', block, re.IGNORECASE)
                if loc_match:
                    url = loc_match.group(1).strip()
                    if url.startswith('http'):
                        result['urls'].append(url)
            
            if result['urls']:
                print(f"   📄 Found {len(result['urls'])} page URLs")
        
        # Step 3: If no URLs found with block method, try direct extraction
        if not result['urls'] and not result['sitemaps']:
            # Fallback: Just extract all URLs from <loc> tags
            all_locs = re.findall(r'<loc[^>]*>\s*([^<]+)\s*</loc>', content, re.IGNORECASE)
            for url in all_locs:
                url = url.strip()
                if url.startswith('http'):
                    # Guess if it's a sitemap or page URL
                    if 'sitemap' in url.lower() and url.endswith('.xml'):
                        result['sitemaps'].append(url)
                    else:
                        result['urls'].append(url)
            
            if result['sitemaps']:
                print(f"   📁 Found {len(result['sitemaps'])} nested sitemaps")
            if result['urls']:
                print(f"   📄 Found {len(result['urls'])} page URLs")
        
    except Exception as e:
        print(f"   ❌ Error parsing sitemap: {e}")
    
    return result


def get_all_urls_from_sitemaps(base_url: str) -> list:
    """
    Main function to get all URLs from a website's sitemaps.
    1. Find all sitemaps for the domain
    2. Parse each sitemap (handle sitemap indexes recursively)
    3. Return all unique page URLs
    """
    all_urls = set()
    sitemaps_to_process = []
    processed_sitemaps = set()
    
    # Step 1: Find initial sitemaps
    initial_sitemaps = find_sitemaps(base_url)
    sitemaps_to_process.extend(initial_sitemaps)
    
    if not sitemaps_to_process:
        print("\n⚠️ No sitemaps found. Cannot extract URLs from sitemap.")
        return []
    
    # Step 2: Process all sitemaps (including nested ones)
    print("\n" + "=" * 60)
    print("📂 Processing all sitemaps...")
    print("=" * 60)
    
    while sitemaps_to_process:
        sitemap_url = sitemaps_to_process.pop(0)
        
        # Skip if already processed
        if sitemap_url in processed_sitemaps:
            continue
        processed_sitemaps.add(sitemap_url)
        
        # Parse the sitemap
        parsed = parse_sitemap_xml(sitemap_url)
        
        # Add nested sitemaps to the queue
        for nested_sitemap in parsed['sitemaps']:
            if nested_sitemap not in processed_sitemaps:
                sitemaps_to_process.append(nested_sitemap)
        
        # Add URLs to our collection
        for url in parsed['urls']:
            all_urls.add(url)
    
    url_list = list(all_urls)
    
    print("\n" + "=" * 60)
    print(f"📊 Sitemap parsing complete!")
    print(f"   Sitemaps processed: {len(processed_sitemaps)}")
    print(f"   Total unique URLs found: {len(url_list)}")
    print("=" * 60)
    
    return url_list


# ========================================
# PAGE SCRAPING FUNCTIONS
# ========================================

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


def scrape_from_sitemap(base_url: str, max_pages: int = None):
    """
    Scrape entire website using sitemap:
    1. Find and parse all sitemaps
    2. Extract all URLs from sitemaps
    3. Scrape each URL
    4. Save each as a markdown file
    """
    # Step 1: Get all URLs from sitemaps
    all_urls = get_all_urls_from_sitemaps(base_url)

    if not all_urls:
        print("❌ No URLs found in sitemaps!")
        return

    # Limit pages if specified
    if max_pages and len(all_urls) > max_pages:
        print(f"\n⚠️ Limiting to first {max_pages} pages (total found: {len(all_urls)})")
        all_urls = all_urls[:max_pages]

    print(f"\n🌐 Scraping {len(all_urls)} pages from sitemap...")
    print("Please wait (this may take a while)...\n")

    saved_count = 0
    failed_count = 0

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
                failed_count += 1

        browser.close()

    # Get output directory for summary
    parsed = urlparse(base_url)
    domain_dir = parsed.netloc.replace(".", "_")
    full_output_dir = os.path.join(OUTPUT_DIR, domain_dir)

    print("\n" + "=" * 60)
    print(f"📊 Scraping Summary:")
    print(f"   Total URLs from sitemap: {len(all_urls)}")
    print(f"   Successfully saved: {saved_count}")
    print(f"   Failed: {failed_count}")
    print(f"   Output directory: {full_output_dir}/")
    print("=" * 60)


def extract_all_urls_from_page(base_url: str) -> list:
    """
    Extract all URLs from a website using BeautifulSoup.
    Only returns URLs from the same domain.
    (Fallback method when sitemap is not available)
    """
    print(f"\n🔍 Extracting URLs from page: {base_url}")
    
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
    
    return url_list


def scrape_whole_website(base_url: str):
    """
    Scrape entire website (fallback without sitemap):
    1. Extract all URLs from the base page
    2. Scrape each URL
    3. Save each as a markdown file
    """
    # Step 1: Extract all URLs
    all_urls = extract_all_urls_from_page(base_url)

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
    print("🕷️  Web Content Scraper (Sitemap-Based)")
    print("=" * 60)

    # Step 1: Get URL from user
    url = input("\n📎 Enter website URL (e.g., https://deepgram.com): ").strip()

    if not url:
        print("❌ No URL provided!")
        return

    # Add https:// if missing
    if not url.startswith(('http://', 'https://')):
        url = 'https://' + url

    # Step 2: Choose mode
    print("\n📋 Choose scraping mode:")
    print("   1. Single Page - Scrape only this URL")
    print("   2. Sitemap Mode - Find sitemap, extract all URLs, scrape everything")
    print("   3. Link Crawl Mode - Extract links from page and scrape (no sitemap)")

    choice = input("\nEnter choice (1, 2, or 3): ").strip()

    if choice == "2":
        # Ask for page limit
        limit_input = input("\n📊 Max pages to scrape (press Enter for all): ").strip()
        max_pages = int(limit_input) if limit_input.isdigit() else None
        scrape_from_sitemap(url, max_pages)
    elif choice == "3":
        scrape_whole_website(url)
    else:
        scrape_single_page(url)

    print("\n✨ Done!")


if __name__ == "__main__":
    main()
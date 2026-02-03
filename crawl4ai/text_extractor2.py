"""
Web Content Extractor
=====================
Scrape web content in four modes:
1. Single Page - Scrape one specific URL
2. Whole Website - Extract all links from a page and scrape everything
3. Multiple URLs - Scrape a list of specific URLs you provide
4. Sitemap - Discover/parse sitemap and scrape all URLs from it

Run: python text_extractor2.py
Saves output to: output_crawl4ai/<filename>.md
"""

import os
import re
import asyncio
import requests
from datetime import datetime
from urllib.parse import urlparse, urljoin
from bs4 import BeautifulSoup
from standalone_extractor import crawl_url, crawl_urls

# Output directory
OUTPUT_DIR = "output_crawl4ai"


def get_filename_from_url(url: str) -> str:
    """Convert URL to a safe filename."""
    parsed = urlparse(url)
    name = parsed.netloc + parsed.path
    name = name.replace("/", "_").replace(".", "_").strip("_")
    if not name:
        name = "page"
    return name


def save_to_markdown(url: str, content: str, output_dir: str = OUTPUT_DIR) -> str:
    """Save crawled content to a markdown file."""
    os.makedirs(output_dir, exist_ok=True)
    
    filename = get_filename_from_url(url) + ".md"
    filepath = os.path.join(output_dir, filename)
    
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
        
        # Step 1: Check if this is a SITEMAP INDEX (contains nested sitemaps)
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
                print(f"   📁 This is a sitemap index with {len(result['sitemaps'])} nested sitemaps")
        
        # Step 2: Extract PAGE URLs from <url>...<loc>URL</loc>...</url> pattern
        if '<url>' in content or '<url ' in content:
            url_blocks = re.findall(r'<url[^>]*>(.*?)</url>', content, re.DOTALL | re.IGNORECASE)
            for block in url_blocks:
                # Get the FIRST <loc> tag only (ignores image:loc, video:loc, etc.)
                loc_match = re.search(r'(?<![\:\w])<loc[^>]*>\s*([^<]+)\s*</loc>', block, re.IGNORECASE)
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


def get_all_urls_from_sitemaps(base_url: str, direct_sitemap_url: str = None) -> list:
    """
    Main function to get all URLs from a website's sitemaps.
    1. Find all sitemaps for the domain (or use direct sitemap URL)
    2. Parse each sitemap (handle sitemap indexes recursively)
    3. Return all unique page URLs
    """
    all_urls = set()
    sitemaps_to_process = []
    processed_sitemaps = set()
    
    # Step 1: Find initial sitemaps or use provided URL
    if direct_sitemap_url:
        print(f"\n🔗 Using direct sitemap URL: {direct_sitemap_url}")
        sitemaps_to_process.append(direct_sitemap_url)
    else:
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


async def scrape_from_sitemap(base_url: str, direct_sitemap_url: str = None, max_pages: int = None):
    """
    Scrape website using sitemap:
    1. Find and parse all sitemaps
    2. Extract all URLs from sitemaps
    3. Scrape each URL using crawl4ai
    4. Save each as a markdown file
    """
    # Step 1: Get all URLs from sitemaps
    all_urls = get_all_urls_from_sitemaps(base_url, direct_sitemap_url)
    
    if not all_urls:
        print("❌ No URLs found in sitemaps!")
        return
    
    # Limit pages if specified
    if max_pages and len(all_urls) > max_pages:
        print(f"\n⚠️ Limiting to first {max_pages} pages (total found: {len(all_urls)})")
        all_urls = all_urls[:max_pages]
    
    print(f"\n🌐 Scraping {len(all_urls)} pages from sitemap...")
    print("Please wait (this may take a while)...\n")
    
    # Step 2: Scrape all URLs
    results = await crawl_urls(all_urls, max_parallel=3)
    
    # Step 3: Save all to markdown
    print(f"\n💾 Saving to {OUTPUT_DIR}/\n")
    
    saved_count = 0
    for url, content in results.items():
        if content:
            filepath = save_to_markdown(url, content)
            print(f"✅ {url}")
            print(f"   → {filepath} ({len(content)} chars)")
            saved_count += 1
        else:
            print(f"❌ {url} - No content")
    
    print("\n" + "=" * 60)
    print(f"📊 Summary:")
    print(f"   Total URLs from sitemap: {len(all_urls)}")
    print(f"   Successfully scraped: {saved_count}")
    print(f"   Saved to: {OUTPUT_DIR}/")
    print("=" * 60)
    
    return results


async def scrape_single_page(url: str):
    """Scrape a single page and save to markdown."""
    print(f"\n📄 Scraping single page: {url}")
    print("Please wait (browser starting)...\n")
    
    result = await crawl_url(url)
    
    if result.success and result.content:
        filepath = save_to_markdown(result.url, result.content)
        print(f"\n✅ Success!")
        print(f"   URL: {result.url}")
        print(f"   Content: {len(result.content)} characters")
        print(f"   Saved: {filepath}")
        
        print(f"\n--- Content Preview (first 500 chars) ---")
        print(result.content[:500])
        print("...")
    else:
        print(f"❌ Failed to scrape: {result.error}")
    
    return result


async def scrape_whole_website(base_url: str):
    """
    Scrape entire website:
    1. Extract all URLs from the base page
    2. Scrape each URL
    3. Save all to markdown files
    """
    # Step 1: Extract all URLs
    all_urls = extract_all_urls(base_url)
    
    if not all_urls:
        print("❌ No URLs found!")
        return
    
    print(f"\n🌐 Scraping {len(all_urls)} pages...")
    print("Please wait (this may take a while)...\n")
    
    # Step 2: Scrape all URLs
    results = await crawl_urls(all_urls, max_parallel=3)
    
    # Step 3: Save all to markdown
    print(f"\n💾 Saving to {OUTPUT_DIR}/\n")
    
    saved_count = 0
    for url, content in results.items():
        if content:
            filepath = save_to_markdown(url, content)
            print(f"✅ {url}")
            print(f"   → {filepath} ({len(content)} chars)")
            saved_count += 1
        else:
            print(f"❌ {url} - No content")
    
    print("\n" + "=" * 60)
    print(f"📊 Summary:")
    print(f"   Total URLs found: {len(all_urls)}")
    print(f"   Successfully scraped: {saved_count}")
    print(f"   Saved to: {OUTPUT_DIR}/")
    print("=" * 60)
    
    return results


async def scrape_multiple_urls(urls: list):
    """
    Scrape multiple user-provided URLs:
    1. Take a list of URLs
    2. Scrape each URL
    3. Save all to markdown files
    """
    if not urls:
        print("❌ No URLs provided!")
        return
    
    print(f"\n📑 Scraping {len(urls)} provided URLs...")
    print("Please wait (browser starting)...\n")
    
    # Scrape all URLs
    results = await crawl_urls(urls, max_parallel=3)
    
    # Save all to markdown
    print(f"\n💾 Saving to {OUTPUT_DIR}/\n")
    
    saved_count = 0
    for url, content in results.items():
        if content:
            filepath = save_to_markdown(url, content)
            print(f"✅ {url}")
            print(f"   → {filepath} ({len(content)} chars)")
            saved_count += 1
        else:
            print(f"❌ {url} - No content")
    
    print("\n" + "=" * 60)
    print(f"📊 Summary:")
    print(f"   Total URLs provided: {len(urls)}")
    print(f"   Successfully scraped: {saved_count}")
    print(f"   Saved to: {OUTPUT_DIR}/")
    print("=" * 60)
    
    return results


def get_multiple_urls() -> list:
    """Get multiple URLs from user input."""
    print("\n📎 Enter URLs (one per line, empty line to finish):")
    urls = []
    
    while True:
        url = input("   URL: ").strip()
        
        if not url:
            break
        
        # Add https:// if missing
        if not url.startswith(('http://', 'https://')):
            url = 'https://' + url
        
        urls.append(url)
        print(f"      ✓ Added: {url}")
    
    return urls


def main():
    print("\n" + "=" * 60)
    print("🕷️  Web Content Extractor")
    print("=" * 60)
    
    # Choose mode first
    print("\n📋 Choose scraping mode:")
    print("   1. Single Page - Scrape only one URL")
    print("   2. Whole Website - Extract all links and scrape everything")
    print("   3. Multiple URLs - Scrape specific URLs you provide")
    print("   4. Sitemap - Parse sitemap and scrape all URLs from it")
    
    choice = input("\nEnter choice (1, 2, 3, or 4): ").strip()
    
    if choice == "3":
        # Multiple URLs mode
        urls = get_multiple_urls()
        
        if not urls:
            print("❌ No URLs provided!")
            return
        
        print(f"\n📋 Ready to scrape {len(urls)} URLs:")
        for i, url in enumerate(urls, 1):
            print(f"   {i}. {url}")
        
        confirm = input("\n🚀 Start scraping? (y/n): ").strip().lower()
        if confirm in ['y', 'yes', '']:
            asyncio.run(scrape_multiple_urls(urls))
        else:
            print("❌ Cancelled.")
            return
    
    elif choice == "4":
        # Sitemap mode
        print("\n🗺️  Sitemap Scraping Mode")
        print("   You can provide either:")
        print("   - A website URL (we'll discover the sitemap)")
        print("   - A direct sitemap URL (e.g., https://example.com/sitemap.xml)")
        
        url = input("\n📎 Enter website URL or sitemap URL: ").strip()
        
        if not url:
            print("❌ No URL provided!")
            return
        
        # Add https:// if missing
        if not url.startswith(('http://', 'https://')):
            url = 'https://' + url
        
        # Check if it's a direct sitemap URL
        direct_sitemap = None
        if url.endswith('.xml') or 'sitemap' in url.lower():
            use_direct = input("\n🔗 Is this a direct sitemap URL? (y/n): ").strip().lower()
            if use_direct in ['y', 'yes']:
                direct_sitemap = url
                url = url  # Use same URL as base
        
        # Ask for page limit
        limit_input = input("\n📊 Max pages to scrape (press Enter for all): ").strip()
        max_pages = int(limit_input) if limit_input.isdigit() else None
        
        asyncio.run(scrape_from_sitemap(url, direct_sitemap, max_pages))
    
    else:
        # Single page or whole website mode - need one URL
        url = input("\n📎 Enter URL to scrape: ").strip()
        
        if not url:
            print("❌ No URL provided!")
            return
        
        # Add https:// if missing
        if not url.startswith(('http://', 'https://')):
            url = 'https://' + url
        
        if choice == "2":
            asyncio.run(scrape_whole_website(url))
        else:
            asyncio.run(scrape_single_page(url))
    
    print("\n✨ Done!")


if __name__ == "__main__":
    main()

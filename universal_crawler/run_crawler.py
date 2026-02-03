"""
Scrapy Universal Crawler Wrapper
================================
Ask for URL input, then choose single page or whole website scraping.

Run: python run_crawler.py

This is a wrapper that runs the scrapy spider via command line.
"""

import subprocess
import requests
from bs4 import BeautifulSoup
from urllib.parse import urlparse, urljoin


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


def run_scrapy(urls: list):
    """Run scrapy spider with the given URLs."""
    # Join URLs with comma for scrapy command
    urls_str = ",".join(urls)
    
    cmd = [
        "scrapy", "crawl", "universal_page_md",
        "-a", f"url={urls_str}"
    ]
    
    print(f"\n🕷️ Running Scrapy...")
    print(f"Command: {' '.join(cmd)}\n")
    print("=" * 60)
    
    # Run the scrapy command
    result = subprocess.run(cmd, cwd=".")
    
    print("=" * 60)
    
    if result.returncode == 0:
        print("\n✅ Scrapy completed successfully!")
        print("📁 Output saved to: output/")
    else:
        print(f"\n❌ Scrapy failed with return code: {result.returncode}")


def main():
    print("\n" + "=" * 60)
    print("🕷️  Scrapy Universal Crawler")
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
        # Extract all URLs and run scrapy
        all_urls = extract_all_urls(url)
        if all_urls:
            print(f"\n🌐 Scraping {len(all_urls)} pages...")
            run_scrapy(all_urls)
    else:
        # Single URL
        print(f"\n📄 Scraping single page: {url}")
        run_scrapy([url])

    print("\n✨ Done!")


if __name__ == "__main__":
    main()

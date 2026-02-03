"""
Simple test script for the standalone extractor.
Run: python test_extractor.py

Saves output to: output_crawl4ai/<filename>.md
"""

import os
import asyncio
from datetime import datetime
from urllib.parse import urlparse
from standalone_extractor import crawl_url, crawl_urls, WebCrawler, CrawlResult

# Output directory
OUTPUT_DIR = "output_crawl4ai"


def get_filename_from_url(url: str) -> str:
    """Convert URL to a safe filename."""
    parsed = urlparse(url)
    # Use domain + path, replace special chars
    name = parsed.netloc + parsed.path
    name = name.replace("/", "_").replace(".", "_").strip("_")
    if not name:
        name = "page"
    return name


def save_to_markdown(url: str, content: str, output_dir: str = OUTPUT_DIR) -> str:
    """
    Save crawled content to a markdown file.
    
    Args:
        url: The source URL
        content: The markdown content
        output_dir: Directory to save files
        
    Returns:
        Path to the saved file
    """
    # Create output directory
    os.makedirs(output_dir, exist_ok=True)
    
    # Generate filename
    filename = get_filename_from_url(url) + ".md"
    filepath = os.path.join(output_dir, filename)
    
    # Add metadata header
    timestamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    header = f"""---
source: {url}
crawled_at: {timestamp}
---

"""
    
    # Write to file
    with open(filepath, "w", encoding="utf-8") as f:
        f.write(header + content)
    
    return filepath


async def test_single_url():
    """Test crawling a single URL and save to markdown."""
    print("=" * 60)
    print("Testing Single URL Extraction")
    print("=" * 60)
    
    url = "https://webosmotic.com"
    print(f"\nCrawling: {url}")
    print("Please wait (browser starting)...\n")
    
    result = await crawl_url(url)
    
    print(f"URL: {result.url}")
    print(f"Success: {result.success}")
    print(f"Content Length: {len(result.content)} characters")
    
    if result.success and result.content:
        # Save to markdown file
        filepath = save_to_markdown(result.url, result.content)
        print(f"\n✓ Saved to: {filepath}")
        
        print(f"\n--- Content Preview (first 500 chars) ---")
        print(result.content[:500])
        print("...")
    elif result.error:
        print(f"Error: {result.error}")
    
    print("\n" + "=" * 60)
    print("Done!")
    
    return result


async def test_multiple_urls():
    """Test crawling multiple URLs and save each to markdown."""
    print("=" * 60)
    print("Testing Multiple URLs Extraction")
    print("=" * 60)
    
    urls = [
        "https://webosmotic.com/"
        "https://webosmotic.com/about-us/",
        "https://webosmotic.com/services/ui-ux-design-services/"
    ]
    
    print(f"\nCrawling {len(urls)} URLs...")
    print("Please wait (browser starting)...\n")
    
    results = await crawl_urls(urls, max_parallel=2)
    
    print(f"\nSaving to {OUTPUT_DIR}/\n")
    
    for url, content in results.items():
        filepath = save_to_markdown(url, content)
        print(f"✓ {url}")
        print(f"  → {filepath} ({len(content)} chars)")
    
    print("\n" + "=" * 60)
    print(f"Saved {len(results)} files to {OUTPUT_DIR}/")
    print("Done!")
    
    return results


async def crawl_and_save(url: str) -> str:
    """
    Crawl a single URL and save to markdown.
    
    Args:
        url: URL to crawl
        
    Returns:
        Path to saved file (or empty string if failed)
    """
    result = await crawl_url(url)
    
    if result.success and result.content:
        return save_to_markdown(result.url, result.content)
    else:
        print(f"Failed to crawl {url}: {result.error}")
        return ""


if __name__ == "__main__":
    print("\nChoose test to run:")
    print("1. Single URL (default)")
    print("2. Multiple URLs")
    print("3. Custom URL")
    
    choice = input("\nEnter choice (1, 2, or 3): ").strip() or "1"
    
    if choice == "2":
        asyncio.run(test_multiple_urls())
    elif choice == "3":
        custom_url = input("Enter URL to crawl: ").strip()
        if custom_url:
            filepath = asyncio.run(crawl_and_save(custom_url))
            if filepath:
                print(f"\n✓ Saved to: {filepath}")
        else:
            print("No URL provided")
    else:
        asyncio.run(test_single_url())

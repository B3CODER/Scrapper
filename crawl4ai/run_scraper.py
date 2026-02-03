"""
Web Content Extractor - Runner
==============================
Clean, minimal script with just the menu and function calls.
All core functionality is in scraper_core.py.

Run: python run_scraper.py
"""

import os
import asyncio
from scraper_core import (
    scrape_single_page,
    scrape_whole_website,
    scrape_multiple_urls,
    scrape_from_sitemap,
    filter_urls_by_exclusions,
    extract_all_urls,
    get_all_urls_from_sitemaps,
    crawl_urls,
    save_to_markdown,
    get_folder_name_from_url,
    get_filename_from_url,
    OUTPUT_DIR
)


def get_url(prompt: str = "📎 Enter URL: ") -> str:
    """Get and validate URL from user."""
    url = input(f"\n{prompt}").strip()
    if url and not url.startswith(('http://', 'https://')):
        url = 'https://' + url
    return url


def get_multiple_urls() -> list:
    """Get multiple URLs from user."""
    print("\n📎 Enter URLs (one per line, empty line to finish):")
    urls = []
    while True:
        url = input("   URL: ").strip()
        if not url:
            break
        if not url.startswith(('http://', 'https://')):
            url = 'https://' + url
        urls.append(url)
        print(f"      ✓ Added")
    return urls


def get_exclude_patterns() -> list:
    """Get URL exclusion patterns from user."""
    print("\n🚫 Exclude URLs? (y/n): ", end="")
    if input().strip().lower() not in ['y', 'yes']:
        return []
    
    print("\n" + "=" * 50)
    print("📋 URL Exclusion Patterns")
    print("=" * 50)
    print("Supported pattern types:")
    print("  • Exact:    https://mysite.com/pricing")
    print("  • Prefix:   https://mysite.com/catalog/*")
    print("  • Suffix:   */pricing")
    print("  • Contains: **/pricing/**")
    print("  • Complex:  https://mysite.com/**/pricing/**")
    print("=" * 50)
    print("\nEnter patterns (one per line, empty line to finish):\n")
    
    patterns = []
    while True:
        pattern = input("   Pattern: ").strip()
        if not pattern:
            break
        patterns.append(pattern)
        print(f"      ✓ Added: {pattern}")
    
    if patterns:
        print(f"\n📝 {len(patterns)} exclusion pattern(s) configured")
    return patterns


def main():
    print("\n" + "=" * 50)
    print("🕷️  Web Content Extractor")
    print("=" * 50)
    print("\n📋 Choose mode:")
    print("   1. Single Page")
    print("   2. Whole Website")
    print("   3. Multiple URLs")
    print("   4. Sitemap")
    
    choice = input("\nChoice (1-4): ").strip()
    
    # Mode 1: Single Page (no exclusion needed for single page)
    if choice == "1":
        url = get_url()
        if url:
            asyncio.run(scrape_single_page(url))
    
    # Mode 2: Whole Website
    elif choice == "2":
        url = get_url()
        if url:
            # Get exclusion patterns
            exclude_patterns = get_exclude_patterns()
            asyncio.run(scrape_website_with_exclusions(url, exclude_patterns))
    
    # Mode 3: Multiple URLs
    elif choice == "3":
        urls = get_multiple_urls()
        if urls:
            # Get exclusion patterns
            exclude_patterns = get_exclude_patterns()
            
            # Apply exclusion filters
            if exclude_patterns:
                urls, excluded = filter_urls_by_exclusions(urls, exclude_patterns)
                if excluded:
                    print(f"\n🚫 Excluded {len(excluded)} URL(s):")
                    for ex_url in excluded:
                        print(f"   ✗ {ex_url}")
            
            if urls:
                print(f"\n📋 {len(urls)} URLs ready")
                if input("🚀 Start? (y/n): ").strip().lower() in ['y', 'yes', '']:
                    asyncio.run(scrape_multiple_urls(urls))
            else:
                print("❌ All URLs were excluded!")
    
    # Mode 4: Sitemap
    elif choice == "4":
        url = get_url("📎 Enter website or sitemap URL: ")
        if url:
            direct = None
            if url.endswith('.xml') or 'sitemap' in url.lower():
                if input("🔗 Direct sitemap URL? (y/n): ").strip().lower() in ['y', 'yes']:
                    direct = url
            
            limit = input("📊 Max pages (Enter for all): ").strip()
            max_pages = int(limit) if limit.isdigit() else None
            
            # Get exclusion patterns
            exclude_patterns = get_exclude_patterns()
            
            asyncio.run(scrape_sitemap_with_exclusions(url, direct, max_pages, exclude_patterns))
    
    else:
        print("❌ Invalid choice")
        return
    
    print("\n✨ Done!")


async def scrape_website_with_exclusions(base_url: str, exclude_patterns: list = None):
    """Scrape entire website with URL exclusion support."""
    all_urls = extract_all_urls(base_url)
    if not all_urls:
        print("❌ No URLs found!")
        return
    
    # Apply exclusion patterns
    if exclude_patterns:
        all_urls, excluded = filter_urls_by_exclusions(all_urls, exclude_patterns)
        if excluded:
            print(f"\n🚫 Excluded {len(excluded)} URL(s):")
            for ex_url in excluded[:10]:  # Show first 10
                print(f"   ✗ {ex_url}")
            if len(excluded) > 10:
                print(f"   ... and {len(excluded) - 10} more")
    
    if not all_urls:
        print("❌ All URLs were excluded!")
        return
    
    # Create folder structure: temp/[url-based-folder]/
    folder_name = get_folder_name_from_url(base_url)
    output_folder = os.path.join(OUTPUT_DIR, folder_name)
    os.makedirs(output_folder, exist_ok=True)
    
    print(f"\n🌐 Scraping {len(all_urls)} pages...")
    print(f"📁 Output folder: {output_folder}/")
    results = await crawl_urls(all_urls, max_parallel=10)
    
    print(f"\n💾 Saving files...\n")
    saved_count = 0
    for url, content in results.items():
        if content:
            filepath = save_to_markdown(url, content, output_folder)
            print(f"✅ {url} → {filepath}")
            saved_count += 1
        else:
            print(f"❌ {url} - No content")
    
    print("\n" + "=" * 60)
    print(f"📊 Summary: {saved_count}/{len(all_urls)} scraped")
    print(f"📁 Saved to: {output_folder}/")
    print("=" * 60)
    return results


async def scrape_sitemap_with_exclusions(base_url: str, direct_sitemap_url: str = None, max_pages: int = None, exclude_patterns: list = None):
    """Scrape website using sitemap with URL exclusion support."""
    all_urls = get_all_urls_from_sitemaps(base_url, direct_sitemap_url)
    if not all_urls:
        print("❌ No URLs found in sitemaps!")
        return
    
    # Apply exclusion patterns
    if exclude_patterns:
        all_urls, excluded = filter_urls_by_exclusions(all_urls, exclude_patterns)
        if excluded:
            print(f"\n🚫 Excluded {len(excluded)} URL(s):")
            for ex_url in excluded[:10]:  # Show first 10
                print(f"   ✗ {ex_url}")
            if len(excluded) > 10:
                print(f"   ... and {len(excluded) - 10} more")
    
    if not all_urls:
        print("❌ All URLs were excluded!")
        return
    
    if max_pages and len(all_urls) > max_pages:
        print(f"\n⚠️ Limiting to {max_pages} pages (found: {len(all_urls)})")
        all_urls = all_urls[:max_pages]
    
    print(f"\n🌐 Scraping {len(all_urls)} pages from sitemap...")
    results = await crawl_urls(all_urls, max_parallel=10)
    
    print(f"\n💾 Saving to {OUTPUT_DIR}/\n")
    saved_count = 0
    for url, content in results.items():
        if content:
            filepath = save_to_markdown(url, content)
            print(f"✅ {url} → {filepath}")
            saved_count += 1
        else:
            print(f"❌ {url} - No content")
    
    print("\n" + "=" * 60)
    print(f"📊 Summary: {saved_count}/{len(all_urls)} scraped")
    print("=" * 60)
    return results


if __name__ == "__main__":
    main()

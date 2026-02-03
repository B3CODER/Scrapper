"""
Scraper Core Module
===================
All core scraping functions for web content extraction.
Import this module and call its functions from your main script.
"""

import os
import re
import asyncio
import shutil
import tempfile
from pathlib import Path
from typing import List, Optional
import requests
from datetime import datetime
from urllib.parse import urlparse, urljoin
from bs4 import BeautifulSoup
from standalone_extractor import crawl_url, crawl_urls
from markdown_pdf import MarkdownPdf, Section

# Output directory
import os
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
OUTPUT_DIR = os.path.join(BASE_DIR, "temp")


# ========================================
# UTILITY FUNCTIONS
# ========================================

def get_folder_name_from_url(url: str) -> str:
    """Convert base URL to a safe folder name."""
    parsed = urlparse(url)
    # Use domain as folder name, clean it up
    folder_name = parsed.netloc.replace(".", "_").replace(":", "_")
    # Add first path segment if exists for uniqueness
    path_parts = [p for p in parsed.path.split("/") if p]
    if path_parts:
        folder_name += "_" + path_parts[0]
    if not folder_name:
        folder_name = "website"
    return folder_name


def get_filename_from_url(url: str) -> str:
    """Convert URL to a safe filename."""
    parsed = urlparse(url)
    name = parsed.netloc + parsed.path
    name = name.replace("/", "_").replace(".", "_").strip("_")
    if not name:
        name = "page"
    return name


def url_matches_pattern(url: str, pattern: str) -> bool:
    """
    Check if a URL matches an exclusion pattern.
    
    Supported pattern types:
    - Exact match: 'https://mysite.com/pricing' (matches exactly)
    - Prefix match: 'https://mysite.com/p*' (starts with 'p')
    - Suffix match: '*/pricing' (ends with '/pricing')
    - Contains: '**/pricing/**' (URL contains '/pricing/')
    - Path segment wildcard: 'https://mysite.com/**/pricing/**' (wildcard in path)
    - Simple wildcard: 'https://mysite.com/catalog/*' (anything after catalog/)
    """
    url = url.strip()
    pattern = pattern.strip()
    
    if not pattern:
        return False
    
    # Case 1: Contains pattern - **/something/**
    # Matches if the URL contains that segment anywhere
    if pattern.startswith('**') and pattern.endswith('**'):
        segment = pattern.strip('*')
        return segment in url
    
    # Case 2: Ends with wildcard - pattern/*
    # Matches any URL that starts with the pattern prefix
    if pattern.endswith('/*') or pattern.endswith('/**'):
        prefix = pattern.rstrip('/*')
        return url.startswith(prefix)
    
    # Case 3: Starts with wildcard - */something or **/something
    if pattern.startswith('*/') or pattern.startswith('**/'):
        suffix = pattern.lstrip('*')
        return url.endswith(suffix)
    
    # Case 4: Complex wildcard pattern with ** in the middle
    # e.g., https://mysite.com/**/pricing/**
    if '**' in pattern:
        parts = pattern.split('**')
        if len(parts) == 2:
            # Check if URL starts with first part and ends with second part
            start_part = parts[0].rstrip('/')
            end_part = parts[1].lstrip('/')
            
            if start_part and end_part:
                return url.startswith(start_part) and end_part in url
            elif start_part:
                return url.startswith(start_part)
            elif end_part:
                return end_part in url
        elif len(parts) == 3:
            # Pattern like: prefix/**/middle/**/suffix
            start = parts[0].rstrip('/')
            middle = parts[1].strip('/')
            end = parts[2].lstrip('/')
            
            if start and url.startswith(start):
                remaining = url[len(start):]
                if middle and middle in remaining:
                    remaining_after_middle = remaining.split(middle, 1)[1] if middle in remaining else remaining
                    if end:
                        return end in remaining_after_middle
                    return True
            return False
    
    # Case 5: Simple wildcard with single *
    if '*' in pattern:
        # Convert simple glob pattern to regex
        regex_pattern = pattern.replace('.', r'\.').replace('*', '.*')
        regex_pattern = f'^{regex_pattern}$'
        return bool(re.match(regex_pattern, url))
    
    # Case 6: Exact match (no wildcards)
    return url == pattern


def filter_urls_by_exclusions(urls: list, exclude_patterns: list) -> tuple:
    """
    Filter URLs based on exclusion patterns.
    
    Returns:
        tuple: (filtered_urls, excluded_urls)
    """
    if not exclude_patterns:
        return urls, []
    
    filtered = []
    excluded = []
    
    for url in urls:
        is_excluded = False
        for pattern in exclude_patterns:
            if url_matches_pattern(url, pattern):
                is_excluded = True
                break
        
        if is_excluded:
            excluded.append(url)
        else:
            filtered.append(url)
    
    return filtered, excluded


def clean_markdown_content(content: str) -> str:
    """Clean markdown content by removing links and other unwanted elements."""
    # Remove all markdown links [text](url)
    content = re.sub(r'\[([^\]]+)\]\([^)]+\)', r'\1', content)
    
    # Remove standalone URLs
    content = re.sub(r'https?:\/\/(?:www\.)?[-a-zA-Z0-9@:%._\+~#=]{1,256}\.[a-zA-Z0-9()]{1,6}\b(?:[-a-zA-Z0-9()@:%_\+.~#?&\/=]*)', 
                    '', content, flags=re.MULTILINE)
    
    # Remove email addresses
    content = re.sub(r'\S+@\S+', '', content)
    
    # Remove multiple consecutive empty lines
    content = re.sub(r'\n{3,}', '\n\n', content)
    
    return content.strip()


def convert_md_to_pdf(md_files: List[str], output_pdf: str) -> bool:
    """Convert multiple markdown files to a single PDF."""
    try:
        pdf = MarkdownPdf(toc_level=2)
        
        for md_file in md_files:
            # Get title from filename
            title = Path(md_file).stem.replace('_', ' ').title()
            
            # Read and clean content
            with open(md_file, 'r', encoding='utf-8') as f:
                content = f.read()
            
            # Add title and separator
            section_content = f"# {title}\n\n{content}"
            
            # Add section to PDF
            pdf.add_section(Section(section_content, toc=False))
        
        # Save the combined PDF
        pdf.save(output_pdf)
        return True
    except Exception as e:
        print(f"Error converting to PDF: {str(e)}")
        return False


def save_to_markdown(url: str, content: str, output_dir: str = OUTPUT_DIR) -> Optional[str]:
    """Save crawled content to a markdown file in the output directory."""
    try:
        # Create output directory if it doesn't exist
        os.makedirs(output_dir, exist_ok=True)
        
        # Create a subdirectory for this website
        site_dir = os.path.join(output_dir, get_folder_name_from_url(url))
        os.makedirs(site_dir, exist_ok=True)
        
        # Clean the content
        cleaned_content = clean_markdown_content(content)
        
        # Create a safe filename from URL
        filename = get_filename_from_url(url) + ".md"
        filepath = os.path.join(site_dir, filename)
        
        # Save content to file
        with open(filepath, 'w', encoding='utf-8') as f:
            f.write(f"# {url}\n\n")
            f.write(cleaned_content)
        
        print(f"✓ Saved: {filepath}")
        return site_dir, filepath
    except Exception as e:
        print(f"Error saving {url}: {str(e)}")
        return None, None


def scrape_whole_website(base_url: str):
    """
    Scrape entire website by extracting links from base page.
    Saves content to temporary markdown files, then converts to a single PDF.
    """
    try:
        print(f"\n🌐 Starting to scrape entire website: {base_url}")
        
        # Get all URLs from the website
        urls = extract_all_urls(base_url)
        if not urls:
            print("❌ No URLs found to scrape.")
            return
            
        print(f"\nFound {len(urls)} pages to scrape.")
        
        # Create a temporary directory for this website
        site_dir = os.path.join(tempfile.gettempdir(), 'crawl4ai_temp', get_folder_name_from_url(base_url))
        os.makedirs(site_dir, exist_ok=True)
        
        # Scrape each URL
        for i, url in enumerate(urls, 1):
            print(f"\n📄 [{i}/{len(urls)}] Scraping: {url}")
            try:
                # Scrape the page
                result = crawl_url(url)
                if result and 'markdown' in result:
                    # Save to markdown in the temp directory
                    save_to_markdown(url, result['markdown'], site_dir)
                else:
                    print(f"  ⚠️  No content found for {url}")
            except Exception as e:
                print(f"  ❌ Error scraping {url}: {str(e)}")
        
        # Finalize by converting to PDF and cleaning up
        pdf_path = finalize_website_scrape(site_dir)
        if pdf_path:
            print(f"\n✅ Successfully created PDF: {pdf_path}")
        else:
            print("\n❌ Failed to create PDF")
        
    except Exception as e:
        print(f"\n❌ Error scraping website: {str(e)}")
        raise


def finalize_website_scrape(site_dir: str) -> Optional[str]:
    """
    Finalize the website scraping by converting all markdown files to a single PDF
    and cleaning up temporary files.
    
    Args:
        site_dir: Directory containing markdown files for a single website
    
    Returns:
        Path to the generated PDF if successful, None otherwise
    """
    try:
        if not os.path.exists(site_dir):
            print(f"No files found in {site_dir}")
            return None
            
        # Get all markdown files
        md_files = list(Path(site_dir).glob('*.md'))
        if not md_files:
            print(f"No markdown files found in {site_dir}")
            return None
            
        # Create output PDF path - save in the same directory as the script
        output_dir = os.path.dirname(os.path.abspath(__file__))
        output_pdf = os.path.join(output_dir, 'output.pdf')
        
        # Convert to PDF
        if convert_md_to_pdf([str(f) for f in md_files], output_pdf):
            # Clean up markdown files
            for md_file in md_files:
                try:
                    os.remove(md_file)
                except Exception as e:
                    print(f"Warning: Could not delete {md_file}: {str(e)}")
            
            print(f"✓ Created PDF: {output_pdf}")
            return output_pdf
        return None
    except Exception as e:
        print(f"Error finalizing website scrape: {str(e)}")
        return None


# ========================================
# URL EXTRACTION
# ========================================

def extract_all_urls(base_url: str) -> list:
    """Extract all URLs from a website using BeautifulSoup."""
    print(f"\n🔍 Extracting URLs from: {base_url}")
    
    try:
        html = requests.get(base_url, timeout=30).text
        soup = BeautifulSoup(html, "html.parser")
    except Exception as e:
        print(f"❌ Error fetching {base_url}: {e}")
        return [base_url]
    
    base_domain = urlparse(base_url).netloc
    links = set()
    
    for a in soup.find_all("a", href=True):
        href = a['href']
        absolute_url = urljoin(base_url, href)
        parsed = urlparse(absolute_url)
        
        if parsed.netloc == base_domain and parsed.scheme in ['http', 'https']:
            # Normalize URL: remove trailing slash for consistency (except root)
            path = parsed.path.rstrip('/') if parsed.path != '/' else '/'
            clean_url = f"{parsed.scheme}://{parsed.netloc}{path}"
            if parsed.query:
                clean_url += f"?{parsed.query}"
            
            links.add(clean_url)
    
    url_list = sorted(list(links))
    print(f"✅ Found {len(url_list)} unique URLs\n")
    return url_list


def extract_subdirectory_urls(subdirectory_url: str) -> list:
    """
    Extract all URLs from a subdirectory that match the subdirectory pattern.
    
    For example, if subdirectory_url is 'https://example.com/blog',
    this will only extract URLs that start with 'https://example.com/blog/'.
    
    Also handles pagination to get all URLs from the subdirectory.
    """
    print(f"\n🔍 Extracting URLs from subdirectory: {subdirectory_url}")
    
    parsed_base = urlparse(subdirectory_url)
    base_domain = parsed_base.netloc
    base_path = parsed_base.path.rstrip('/')
    
    # Pattern to match: same domain + path starts with subdirectory path
    def matches_subdirectory(url: str) -> bool:
        parsed = urlparse(url)
        if parsed.netloc != base_domain:
            return False
        url_path = parsed.path.rstrip('/')
        
        # Must start with subdirectory path
        if not url_path.startswith(base_path + '/'):
            return False
        
        # Exclude the subdirectory itself
        if url_path == base_path:
            return False
        
        return True
    
    all_links = set()
    pages_to_check = {subdirectory_url}
    checked_pages = set()
    
    print(f"📂 Subdirectory pattern: {parsed_base.scheme}://{base_domain}{base_path}/*")
    
    while pages_to_check:
        current_url = pages_to_check.pop()
        if current_url in checked_pages:
            continue
        
        checked_pages.add(current_url)
        print(f"   📄 Checking page: {current_url}")
        
        try:
            html = requests.get(current_url, timeout=30).text
            soup = BeautifulSoup(html, "html.parser")
        except Exception as e:
            print(f"   ⚠️  Error fetching {current_url}: {e}")
            continue
        
        # Extract all links
        for a in soup.find_all("a", href=True):
            href = a['href']
            absolute_url = urljoin(current_url, href)
            parsed = urlparse(absolute_url)
            
            if parsed.scheme not in ['http', 'https']:
                continue
            
            # Clean URL
            clean_url = f"{parsed.scheme}://{parsed.netloc}{parsed.path}"
            if parsed.query:
                clean_url += f"?{parsed.query}"
            
            # Check if it matches subdirectory pattern
            if matches_subdirectory(clean_url):
                all_links.add(clean_url)
            
            # Check for pagination links (to discover more pages)
            # Look for links like ?page=2, ?paged=2, /page/2/, etc.
            if parsed.netloc == base_domain and parsed.path.rstrip('/') == base_path:
                if any(keyword in clean_url.lower() for keyword in ['page=', 'paged=', '/page/']):
                    if clean_url not in checked_pages:
                        pages_to_check.add(clean_url)
                        print(f"   🔗 Found pagination: {clean_url}")
    
    url_list = sorted(list(all_links))
    print(f"\n✅ Found {len(url_list)} URLs matching subdirectory pattern")
    print(f"📊 Checked {len(checked_pages)} page(s) for links\n")
    return url_list


# ========================================
# SITEMAP DISCOVERY AND PARSING
# ========================================

def find_sitemaps(base_url: str) -> list:
    """Find all sitemaps for a website."""
    base_url = base_url.rstrip("/")
    parsed = urlparse(base_url)
    base_domain = f"{parsed.scheme}://{parsed.netloc}"
    
    print(f"\n🔍 Searching for sitemaps on: {base_domain}")
    found = set()
    
    possible_paths = [
        "/sitemap.xml", "/sitemap_index.xml", "/sitemap/sitemap.xml",
        "/sitemap-index.xml", "/sitemapindex.xml", "/sitemap",
        "/sitemap1.xml", "/sitemap-main.xml",
    ]
    
    # Check robots.txt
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
    
    # Check common paths
    print(f"   🔎 Checking common sitemap paths...")
    for path in possible_paths:
        url = base_domain + path
        try:
            response = requests.get(url, timeout=5)
            if response.status_code == 200:
                content_type = response.headers.get('content-type', '')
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
    """Parse a sitemap XML file."""
    print(f"\n📄 Parsing sitemap: {sitemap_url}")
    result = {'sitemaps': [], 'urls': []}
    
    try:
        response = requests.get(sitemap_url, timeout=30)
        if response.status_code != 200:
            print(f"   ❌ Failed to fetch (status: {response.status_code})")
            return result
        
        content = response.text
        
        # Check for sitemap index
        if '<sitemap>' in content or '<sitemap ' in content:
            sitemap_blocks = re.findall(r'<sitemap[^>]*>(.*?)</sitemap>', content, re.DOTALL | re.IGNORECASE)
            for block in sitemap_blocks:
                loc_match = re.search(r'<loc[^>]*>\s*([^<]+)\s*</loc>', block, re.IGNORECASE)
                if loc_match:
                    url = loc_match.group(1).strip()
                    if url.startswith('http'):
                        result['sitemaps'].append(url)
            if result['sitemaps']:
                print(f"   📁 Sitemap index with {len(result['sitemaps'])} nested sitemaps")
        
        # Extract page URLs
        if '<url>' in content or '<url ' in content:
            url_blocks = re.findall(r'<url[^>]*>(.*?)</url>', content, re.DOTALL | re.IGNORECASE)
            for block in url_blocks:
                loc_match = re.search(r'(?<![\:\w])<loc[^>]*>\s*([^<]+)\s*</loc>', block, re.IGNORECASE)
                if loc_match:
                    url = loc_match.group(1).strip()
                    if url.startswith('http'):
                        result['urls'].append(url)
            if result['urls']:
                print(f"   📄 Found {len(result['urls'])} page URLs")
        
        # Fallback
        if not result['urls'] and not result['sitemaps']:
            all_locs = re.findall(r'<loc[^>]*>\s*([^<]+)\s*</loc>', content, re.IGNORECASE)
            for url in all_locs:
                url = url.strip()
                if url.startswith('http'):
                    if 'sitemap' in url.lower() and url.endswith('.xml'):
                        result['sitemaps'].append(url)
                    else:
                        result['urls'].append(url)
    except Exception as e:
        print(f"   ❌ Error parsing sitemap: {e}")
    
    return result


def get_all_urls_from_sitemaps(base_url: str, direct_sitemap_url: str = None) -> list:
    """Get all URLs from a website's sitemaps."""
    all_urls = set()
    sitemaps_to_process = []
    processed_sitemaps = set()
    
    if direct_sitemap_url:
        print(f"\n🔗 Using direct sitemap URL: {direct_sitemap_url}")
        sitemaps_to_process.append(direct_sitemap_url)
    else:
        initial_sitemaps = find_sitemaps(base_url)
        sitemaps_to_process.extend(initial_sitemaps)
    
    if not sitemaps_to_process:
        print("\n⚠️ No sitemaps found.")
        return []
    
    print("\n" + "=" * 60)
    print("📂 Processing all sitemaps...")
    print("=" * 60)
    
    while sitemaps_to_process:
        sitemap_url = sitemaps_to_process.pop(0)
        if sitemap_url in processed_sitemaps:
            continue
        processed_sitemaps.add(sitemap_url)
        
        parsed = parse_sitemap_xml(sitemap_url)
        for nested in parsed['sitemaps']:
            if nested not in processed_sitemaps:
                sitemaps_to_process.append(nested)
        
        for url in parsed['urls']:
            # Normalize URL: remove trailing slash for consistency (except root)
            parsed_url = urlparse(url)
            path = parsed_url.path.rstrip('/') if parsed_url.path != '/' else '/'
            clean_url = f"{parsed_url.scheme}://{parsed_url.netloc}{path}"
            if parsed_url.query:
                clean_url += f"?{parsed_url.query}"
            all_urls.add(clean_url)
    
    url_list = sorted(list(all_urls))
    print("\n" + "=" * 60)
    print(f"📊 Sitemap parsing complete!")
    print(f"   Sitemaps processed: {len(processed_sitemaps)}")
    print(f"   Total unique URLs: {len(url_list)}")
    print("=" * 60)
    return url_list


# ========================================
# MAIN SCRAPING FUNCTIONS
# ========================================

async def scrape_single_page(url: str):
    """
    Scrape a single page, save to markdown, and convert to PDF.
    """
    print(f"\n📄 Scraping single page: {url}")
    print("Please wait (browser starting)...\n")
    
    result = await crawl_url(url)
    
    if result.success and result.content:
        # Save to markdown and get the site directory and filepath
        site_dir, filepath = save_to_markdown(result.url, result.content)
        
        if site_dir and filepath:
            # Convert to PDF and clean up
            pdf_path = finalize_website_scrape(site_dir)
            
            print(f"\n✅ Success!")
            print(f"   URL: {result.url}")
            print(f"   Content: {len(result.content)} chars")
            
            if pdf_path:
                print(f"   PDF saved: {pdf_path}")
                # Remove the markdown file after successful PDF creation
                try:
                    os.remove(filepath)
                    print(f"   Cleaned up markdown file")
                except Exception as e:
                    print(f"   Warning: Could not remove markdown file: {e}")
            
            print(f"\n--- Preview (first 500 chars) ---")
            print(clean_markdown_content(result.content)[:500] + "...")
            
            # Return the PDF path if available, otherwise return the markdown path
            result.pdf_path = pdf_path if pdf_path else filepath
        else:
            print(f"❌ Failed to save markdown file")
    else:
        print(f"❌ Failed to scrape: {result.error}")
    
    return result


async def scrape_whole_website(base_url: str):
    """Scrape entire website by extracting links from base page."""
    all_urls = extract_all_urls(base_url)
    if not all_urls:
        print("❌ No URLs found!")
        return
    
    print(f"\n🌐 Scraping {len(all_urls)} pages...")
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


async def scrape_multiple_urls(urls: list):
    """Scrape multiple user-provided URLs."""
    if not urls:
        print("❌ No URLs provided!")
        return
    
    print(f"\n📑 Scraping {len(urls)} URLs...")
    results = await crawl_urls(urls, max_parallel=10)
    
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
    print(f"📊 Summary: {saved_count}/{len(urls)} scraped")
    print("=" * 60)
    return results


async def scrape_from_sitemap(base_url: str, direct_sitemap_url: str = None, max_pages: int = None):
    """Scrape website using sitemap."""
    all_urls = get_all_urls_from_sitemaps(base_url, direct_sitemap_url)
    if not all_urls:
        print("❌ No URLs found in sitemaps!")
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
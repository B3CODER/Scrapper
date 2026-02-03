"""
Standalone Web Content Extraction Pipeline
==========================================
A complete, self-contained module for extracting web content from sitemaps.

This module includes:
- Sitemap extraction and comparison
- Web crawling with parallel processing
- Content cleaning
- Full pipeline orchestration

Requirements:
    pip install crawl4ai requests loguru

Usage:
    from standalone_extractor import ContentExtractor
    
    extractor = ContentExtractor(sitemap_url="https://example.com/sitemap.xml")
    result = await extractor.run()
"""

import os
import sys
import json
import glob
import time
import asyncio
import urllib3
import requests
import xml.etree.ElementTree as ET
from pathlib import Path
from loguru import logger
from datetime import datetime
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Tuple, Any, Set

from requests.exceptions import RequestException, HTTPError, Timeout, ConnectionError

from crawl4ai import (
    AsyncWebCrawler,
    BrowserConfig,
    CrawlerRunConfig,
    CacheMode,
    CrawlerMonitor,
    MemoryAdaptiveDispatcher,
)

# Suppress insecure request warnings
urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)


# =============================================================================
# EXCEPTIONS
# =============================================================================

class ExtractionError(Exception):
    """Base exception for extraction errors."""
    pass


class SitemapError(ExtractionError):
    """Error related to sitemap operations."""
    pass


class CrawlError(ExtractionError):
    """Error related to crawling operations."""
    pass


class OutputError(ExtractionError):
    """Error related to output operations."""
    pass


# =============================================================================
# DATA CLASSES
# =============================================================================

@dataclass
class CrawlResult:
    """Result of a single URL crawl."""
    url: str
    success: bool
    content: str
    error: Optional[str] = None


@dataclass
class PipelineResult:
    """Result of the full extraction pipeline."""
    success: bool
    message: str
    urls_extracted: int = 0
    urls_crawled: int = 0
    changed_urls: List[str] = field(default_factory=list)
    output_path: str = ""
    execution_time: float = 0.0
    error: Optional[str] = None


@dataclass
class ContentCleanerConfig:
    """Configuration for content cleaning."""
    skip_urls: List[str] = field(default_factory=list)
    keep_promo_urls: List[str] = field(default_factory=list)
    blog_url_prefix: str = ""
    promo_text: str = ""


# =============================================================================
# SITEMAP EXTRACTOR
# =============================================================================

class SitemapExtractor:
    """
    Extract and compare sitemaps from websites.
    
    Example:
        extractor = SitemapExtractor()
        urls = extractor.extract("https://example.com/sitemap.xml")
        
        # Compare two sitemaps
        changed = extractor.compare_files("old.json", "new.json")
    """
    
    def __init__(
        self,
        timeout: int = 30,
        retries: int = 3,
        backoff_factor: float = 0.5,
    ):
        self.timeout = timeout
        self.retries = retries
        self.backoff_factor = backoff_factor
        self.session = requests.Session()
    
    def fetch(self, url: str) -> str:
        """Fetch sitemap content from URL with retry logic."""
        logger.info(f"Fetching sitemap from: {url}")
        
        for attempt in range(self.retries):
            try:
                resp = self.session.get(url, timeout=self.timeout, verify=True)
                resp.raise_for_status()
                return resp.text
            except (HTTPError, Timeout, ConnectionError, RequestException) as e:
                if attempt == self.retries - 1:
                    raise SitemapError(f"Failed to fetch sitemap after {self.retries} attempts: {e}")
                
                backoff_time = self.backoff_factor * (2 ** attempt)
                logger.warning(f"Retry {attempt + 1}/{self.retries} in {backoff_time:.1f}s...")
                time.sleep(backoff_time)
        
        raise SitemapError(f"Failed to fetch sitemap: {url}")
    
    def parse_index(self, content: str) -> List[str]:
        """Parse sitemap index to get child sitemap URLs."""
        urls = []
        try:
            root = ET.fromstring(content)
            ns = {"ns": "http://www.sitemaps.org/schemas/sitemap/0.9"}
            
            for sm in root.findall("ns:sitemap", ns):
                loc = sm.find("ns:loc", ns)
                if loc is not None and loc.text:
                    urls.append(loc.text.strip())
        except ET.ParseError as e:
            raise SitemapError(f"Failed to parse sitemap index: {e}")
        
        logger.info(f"Found {len(urls)} child sitemaps")
        return urls
    
    def parse_sitemap(self, content: str) -> List[Dict[str, str]]:
        """Parse sitemap to extract URLs and last modified dates."""
        urls = []
        try:
            root = ET.fromstring(content)
            ns = {"ns": "http://www.sitemaps.org/schemas/sitemap/0.9"}
            
            for url_elem in root.findall("ns:url", ns):
                loc = url_elem.find("ns:loc", ns)
                lastmod = url_elem.find("ns:lastmod", ns)
                
                if loc is not None and loc.text:
                    url = loc.text.strip()
                    if url.lower().startswith(("http://", "https://")):
                        urls.append({
                            "url": url,
                            "lastmodified": lastmod.text.strip() if lastmod is not None and lastmod.text else ""
                        })
        except ET.ParseError as e:
            raise SitemapError(f"Failed to parse sitemap: {e}")
        
        logger.info(f"Found {len(urls)} URLs in sitemap")
        return urls
    
    def extract(
        self,
        sitemap_url: str,
        additional_urls: List[str] = None
    ) -> List[Dict[str, str]]:
        """
        Extract all URLs from a sitemap (handles sitemap index automatically).
        
        Args:
            sitemap_url: URL of the sitemap or sitemap index
            additional_urls: Extra URLs to include
            
        Returns:
            List of dicts with 'url' and 'lastmodified' keys
        """
        additional_urls = additional_urls or []
        content = self.fetch(sitemap_url)
        
        # Check if it's a sitemap index
        if "<sitemapindex" in content:
            logger.info("Detected sitemap index")
            all_urls = []
            seen = set()
            
            for child_url in self.parse_index(content):
                try:
                    child_content = self.fetch(child_url)
                    for entry in self.parse_sitemap(child_content):
                        if entry["url"] not in seen:
                            seen.add(entry["url"])
                            all_urls.append(entry)
                except SitemapError as e:
                    logger.warning(f"Failed to process child sitemap {child_url}: {e}")
        else:
            all_urls = self.parse_sitemap(content)
            seen = {entry["url"] for entry in all_urls}
        
        # Add additional URLs
        for url in additional_urls:
            url = url.strip()
            if url and url not in seen and url.lower().startswith(("http://", "https://")):
                all_urls.append({"url": url, "lastmodified": ""})
                seen.add(url)
        
        logger.info(f"Total URLs extracted: {len(all_urls)}")
        return all_urls
    
    def save(
        self,
        data: List[Dict[str, str]],
        output_dir: str,
        filename: str = None
    ) -> str:
        """Save sitemap data to JSON file."""
        os.makedirs(output_dir, exist_ok=True)
        
        if not filename:
            filename = f"{datetime.utcnow().date().isoformat()}.json"
        
        filepath = os.path.join(output_dir, filename)
        
        with open(filepath, "w", encoding="utf-8") as f:
            json.dump(data, f, indent=2, ensure_ascii=False)
        
        logger.info(f"Saved sitemap data to {filepath}")
        return filepath
    
    def load(self, filepath: str) -> List[Dict[str, str]]:
        """Load sitemap data from JSON file."""
        with open(filepath, "r", encoding="utf-8") as f:
            data = json.load(f)
        
        if not isinstance(data, list):
            raise SitemapError(f"Expected list in {filepath}")
        
        return data
    
    def compare_files(self, old_path: str, new_path: str) -> List[str]:
        """Compare two sitemap files and return changed URLs."""
        old_data = self.load(old_path)
        new_data = self.load(new_path)
        
        old_map = {item["url"]: item.get("lastmodified", "") for item in old_data}
        new_map = {item["url"]: item.get("lastmodified", "") for item in new_data}
        
        changed = []
        for url, lastmod in new_map.items():
            if url not in old_map or old_map[url] != lastmod:
                changed.append(url)
        
        logger.info(f"Found {len(changed)} changed URLs")
        return changed
    
    def get_latest_files(self, directory: str) -> Tuple[str, str]:
        """Get the two most recent sitemap files from a directory."""
        pattern = os.path.join(directory, "*.json")
        files = glob.glob(pattern)
        
        dated_files = []
        for filepath in files:
            name = os.path.basename(filepath).rsplit(".", 1)[0]
            try:
                dt = datetime.strptime(name, "%Y-%m-%d").date()
                dated_files.append((dt, filepath))
            except ValueError:
                continue
        
        dated_files.sort(key=lambda x: x[0])
        
        if len(dated_files) < 2:
            raise SitemapError(f"Need at least 2 dated files in {directory}")
        
        return dated_files[-2][1], dated_files[-1][1]


# =============================================================================
# CONTENT CLEANER
# =============================================================================

class ContentCleaner:
    """
    Clean extracted web content.
    
    Example:
        cleaner = ContentCleaner(
            skip_urls=["https://example.com/skip-me/"],
            promo_text="Subscribe to our newsletter!"
        )
        cleaned = cleaner.clean("https://example.com/page", raw_content)
    """
    
    def __init__(
        self,
        skip_urls: List[str] = None,
        keep_promo_urls: List[str] = None,
        blog_url_prefix: str = None,
        promo_text: str = None,
    ):
        self.skip_urls = set(url.rstrip('/') for url in (skip_urls or []))
        self.keep_promo_urls = set(url.rstrip('/') for url in (keep_promo_urls or []))
        self.blog_url_prefix = blog_url_prefix
        self.promo_text = promo_text
    
    def should_skip(self, url: str) -> bool:
        """Check if URL should be skipped."""
        return url.rstrip('/') in self.skip_urls
    
    def should_keep_promo(self, url: str) -> bool:
        """Check if promotional text should be kept for this URL."""
        return url.rstrip('/') in self.keep_promo_urls
    
    def is_blog_post(self, url: str) -> bool:
        """Check if URL is a blog post."""
        if not self.blog_url_prefix:
            return False
        return url.startswith(self.blog_url_prefix) and url != self.blog_url_prefix
    
    def clean_blog_content(self, content: str) -> str:
        """Clean blog content by removing navigation elements."""
        lines = content.split('\n')
        title_idx = -1
        
        # Find title line (markdown bullet that isn't a link)
        for i, line in enumerate(lines):
            if line.strip().startswith('* ') and not line.strip().startswith('* ['):
                title_idx = i
                break
        
        # Find Table of Contents
        toc_idx = next((i for i, line in enumerate(lines) if 'Table of Contents' in line), -1)
        
        if title_idx >= 0 and toc_idx > title_idx:
            start_idx = next((i for i in range(toc_idx + 1, len(lines)) if lines[i].strip()), -1)
            if start_idx > 0:
                return '\n'.join(lines[title_idx:toc_idx + 1]) + '\n' + '\n'.join(lines[start_idx:])
        
        return content
    
    def remove_promo(self, content: str) -> str:
        """Remove promotional text from content."""
        if self.promo_text and self.promo_text in content:
            content = content.split(self.promo_text)[0].rstrip()
        return content
    
    def clean(self, url: str, content: str) -> str:
        """
        Apply all cleaning rules to content.
        
        Args:
            url: The URL of the content
            content: Raw content string
            
        Returns:
            Cleaned content or empty string if URL should be skipped
        """
        if self.should_skip(url):
            return ""
        
        if self.is_blog_post(url):
            content = self.clean_blog_content(content)
        
        if not self.should_keep_promo(url):
            content = self.remove_promo(content)
        
        return content


# =============================================================================
# WEB CRAWLER
# =============================================================================

class WebCrawler:
    """
    Crawl web pages and extract content using crawl4ai.
    
    Example:
        crawler = WebCrawler(headless=True, max_parallel=5)
        
        # Single URL
        result = await crawler.crawl("https://example.com")
        
        # Multiple URLs
        results = await crawler.crawl_many(["https://example.com", "https://example.org"])
    """
    
    def __init__(
        self,
        headless: bool = True,
        max_parallel: int = 5,
        memory_threshold: float = 70.0,
        page_timeout: int = 120000,
        verbose: bool = False,
        cleaner: ContentCleaner = None,
    ):
        self.headless = headless
        self.max_parallel = max_parallel
        self.memory_threshold = memory_threshold
        self.page_timeout = page_timeout
        self.verbose = verbose
        self.cleaner = cleaner or ContentCleaner()
        
        self.browser_config = BrowserConfig(
            headless=headless,
            verbose=verbose,
            extra_args=["--no-sandbox", "--disable-setuid-sandbox"],
        )
        
        self.run_config = CrawlerRunConfig(
            cache_mode=CacheMode.BYPASS,
            excluded_tags=["header", "footer", "nav", "form", "script", "style", "iframe"],
            check_robots_txt=True,
            wait_until="networkidle",
            page_timeout=page_timeout,
            only_text=True,
            stream=False,
        )
    
    async def crawl(self, url: str) -> CrawlResult:
        """Crawl a single URL."""
        try:
            async with AsyncWebCrawler(config=self.browser_config) as crawler:
                result = await crawler.arun(url=url, config=self.run_config)
                
                if result.success:
                    content = self.cleaner.clean(url, result.markdown or "")
                    return CrawlResult(url=url, success=True, content=content)
                else:
                    return CrawlResult(url=url, success=False, content="", error=result.error_message)
        except Exception as e:
            return CrawlResult(url=url, success=False, content="", error=str(e))
    
    async def crawl_many(
        self,
        urls: List[str],
        max_retries: int = 3,
        retry_delay: float = 2.0,
    ) -> Dict[str, str]:
        """
        Crawl multiple URLs in parallel.
        
        Args:
            urls: List of URLs to crawl
            max_retries: Maximum retries for failed URLs
            retry_delay: Delay between retries
            
        Returns:
            Dictionary mapping URLs to their content
        """
        if not urls:
            return {}
        
        logger.info(f"Crawling {len(urls)} URLs with max_parallel={self.max_parallel}")
        
        results = {}
        failed_urls = []
        
        dispatcher = MemoryAdaptiveDispatcher(
            memory_threshold_percent=self.memory_threshold,
            check_interval=1.0,
            max_session_permit=self.max_parallel,
            monitor=CrawlerMonitor(enable_ui=False),
        )
        
        try:
            async with AsyncWebCrawler(config=self.browser_config) as crawler:
                # Initial crawl
                results_list = await crawler.arun_many(
                    urls=urls,
                    config=self.run_config,
                    dispatcher=dispatcher,
                )
                
                for res in results_list:
                    if res.success:
                        content = self.cleaner.clean(res.url, res.markdown or "")
                        if content:
                            results[res.url] = content
                        else:
                            logger.debug(f"Skipped (empty after cleaning): {res.url}")
                    else:
                        failed_urls.append(res.url)
                        logger.warning(f"Failed: {res.url} - {res.error_message}")
                
                # Retry failed URLs
                for retry in range(max_retries):
                    if not failed_urls:
                        break
                    
                    await asyncio.sleep(retry_delay * (retry + 1))
                    logger.info(f"Retrying {len(failed_urls)} URLs (attempt {retry + 1}/{max_retries})")
                    
                    retry_results = await crawler.arun_many(
                        urls=failed_urls,
                        config=self.run_config,
                        dispatcher=dispatcher,
                    )
                    
                    still_failed = []
                    for res in retry_results:
                        if res.success:
                            content = self.cleaner.clean(res.url, res.markdown or "")
                            if content:
                                results[res.url] = content
                        else:
                            still_failed.append(res.url)
                    
                    failed_urls = still_failed
        
        except Exception as e:
            logger.error(f"Crawling error: {e}")
        
        success_rate = len(results) / len(urls) * 100 if urls else 0
        logger.info(f"Crawled {len(results)}/{len(urls)} URLs ({success_rate:.1f}% success)")
        
        return results


# =============================================================================
# CONTENT EXTRACTOR (FULL PIPELINE)
# =============================================================================

class ContentExtractor:
    """
    Full pipeline for extracting web content from sitemaps.
    
    Example:
        extractor = ContentExtractor(
            sitemap_url="https://example.com/sitemap.xml",
            output_dir="./output"
        )
        result = await extractor.run()
        
        if result.success:
            print(f"Extracted {result.urls_crawled} pages")
    """
    
    def __init__(
        self,
        sitemap_url: str,
        sitemap_dir: str = "sitemaps",
        output_dir: str = "page_contents",
        headless: bool = True,
        max_parallel: int = 5,
        memory_threshold: float = 70.0,
        page_timeout: int = 120000,
        max_retries: int = 3,
        additional_urls: List[str] = None,
        cleaner_config: ContentCleanerConfig = None,
    ):
        self.sitemap_url = sitemap_url
        self.sitemap_dir = sitemap_dir
        self.output_dir = output_dir
        self.headless = headless
        self.max_parallel = max_parallel
        self.memory_threshold = memory_threshold
        self.page_timeout = page_timeout
        self.max_retries = max_retries
        self.additional_urls = additional_urls or []
        
        # Initialize components
        self.sitemap_extractor = SitemapExtractor()
        
        # Configure cleaner
        if cleaner_config:
            self.cleaner = ContentCleaner(
                skip_urls=cleaner_config.skip_urls,
                keep_promo_urls=cleaner_config.keep_promo_urls,
                blog_url_prefix=cleaner_config.blog_url_prefix,
                promo_text=cleaner_config.promo_text,
            )
        else:
            self.cleaner = ContentCleaner()
        
        self.crawler = WebCrawler(
            headless=headless,
            max_parallel=max_parallel,
            memory_threshold=memory_threshold,
            page_timeout=page_timeout,
            cleaner=self.cleaner,
        )
    
    def _get_changed_urls(self) -> Tuple[List[str], bool]:
        """Determine which URLs need to be crawled."""
        pattern = os.path.join(self.sitemap_dir, "*.json")
        files = glob.glob(pattern)
        
        if not files:
            raise SitemapError(f"No sitemap files found in {self.sitemap_dir}")
        
        if len(files) == 1:
            # First run - crawl all URLs
            logger.info("First run: will crawl all URLs")
            with open(files[0], 'r', encoding='utf-8') as f:
                data = json.load(f)
            urls = [item["url"] for item in data if isinstance(item, dict) and item.get("url")]
            return urls, True
        
        # Compare latest two sitemaps
        old_path, new_path = self.sitemap_extractor.get_latest_files(self.sitemap_dir)
        changed_urls = self.sitemap_extractor.compare_files(old_path, new_path)
        
        return changed_urls, False
    
    def _save_results(self, results: Dict[str, str], date_str: str = None) -> str:
        """Save crawl results to JSON file."""
        os.makedirs(self.output_dir, exist_ok=True)
        
        if not date_str:
            date_str = datetime.now().strftime("%Y-%m-%d")
        
        output_path = os.path.join(self.output_dir, f"{date_str}.json")
        
        with open(output_path, "w", encoding="utf-8") as f:
            json.dump(results, f, ensure_ascii=False, indent=2)
        
        logger.info(f"Saved {len(results)} pages to {output_path}")
        return output_path
    
    async def run(self) -> PipelineResult:
        """
        Run the full extraction pipeline.
        
        Returns:
            PipelineResult with extraction details
        """
        start_time = time.time()
        result = PipelineResult(success=False, message="")
        
        try:
            # Step 1: Extract sitemap
            logger.info(f"Step 1: Extracting sitemap from {self.sitemap_url}")
            sitemap_data = self.sitemap_extractor.extract(
                self.sitemap_url,
                additional_urls=self.additional_urls
            )
            result.urls_extracted = len(sitemap_data)
            
            # Save sitemap
            date_str = datetime.now().strftime("%Y-%m-%d")
            self.sitemap_extractor.save(sitemap_data, self.sitemap_dir, f"{date_str}.json")
            
            # Step 2: Determine URLs to crawl
            logger.info("Step 2: Determining URLs to crawl")
            urls_to_crawl, is_first_run = self._get_changed_urls()
            result.changed_urls = urls_to_crawl
            
            # Step 3: Crawl URLs
            if urls_to_crawl:
                logger.info(f"Step 3: Crawling {len(urls_to_crawl)} URLs")
                crawl_results = await self.crawler.crawl_many(
                    urls_to_crawl,
                    max_retries=self.max_retries,
                )
                result.urls_crawled = len(crawl_results)
                
                # Step 4: Save results
                output_path = self._save_results(crawl_results, date_str)
                result.output_path = output_path
                
                if is_first_run:
                    result.message = f"First run: extracted {len(crawl_results)} pages"
                else:
                    result.message = f"Incremental: extracted {len(crawl_results)} changed pages"
            else:
                logger.info("No changes detected")
                output_path = self._save_results({}, date_str)
                result.output_path = output_path
                result.message = "No changes detected since last run"
            
            result.success = True
            
        except SitemapError as e:
            result.message = f"Sitemap error: {e}"
            result.error = str(e)
            logger.error(result.message)
            
        except CrawlError as e:
            result.message = f"Crawl error: {e}"
            result.error = str(e)
            logger.error(result.message)
            
        except Exception as e:
            result.message = f"Unexpected error: {e}"
            result.error = str(e)
            logger.error(result.message, exc_info=True)
        
        finally:
            result.execution_time = round(time.time() - start_time, 2)
            logger.info(f"Pipeline completed in {result.execution_time}s")
        
        return result
    
    async def crawl_urls_only(self, urls: List[str]) -> Dict[str, str]:
        """
        Crawl specific URLs without sitemap extraction.
        
        Args:
            urls: List of URLs to crawl
            
        Returns:
            Dictionary mapping URLs to their content
        """
        return await self.crawler.crawl_many(urls, max_retries=self.max_retries)


# =============================================================================
# CONVENIENCE FUNCTIONS
# =============================================================================

async def extract_sitemap(
    sitemap_url: str,
    output_dir: str = "sitemaps",
    additional_urls: List[str] = None,
) -> List[Dict[str, str]]:
    """
    Quick function to extract sitemap URLs.
    
    Args:
        sitemap_url: URL of the sitemap
        output_dir: Directory to save results
        additional_urls: Extra URLs to include
        
    Returns:
        List of URL entries
    """
    extractor = SitemapExtractor()
    data = extractor.extract(sitemap_url, additional_urls)
    extractor.save(data, output_dir)
    return data


async def crawl_url(
    url: str,
    headless: bool = True,
    page_timeout: int = 120000,
) -> CrawlResult:
    """
    Quick function to crawl a single URL.
    
    Args:
        url: URL to crawl
        headless: Run browser headless
        page_timeout: Page load timeout in ms
        
    Returns:
        CrawlResult with url, success, content, and error fields
    
    Example:
        result = await crawl_url("https://example.com")
        if result.success:
            print(result.content)
        else:
            print(f"Error: {result.error}")
    """
    crawler = WebCrawler(headless=headless, page_timeout=page_timeout)
    return await crawler.crawl(url)


async def crawl_urls(
    urls: List[str],
    headless: bool = True,
    max_parallel: int = 5,
) -> Dict[str, str]:
    """
    Quick function to crawl multiple URLs.
    
    Args:
        urls: List of URLs to crawl
        headless: Run browser headless
        max_parallel: Max parallel sessions
        
    Returns:
        Dictionary mapping URLs to content
    """
    crawler = WebCrawler(headless=headless, max_parallel=max_parallel)
    return await crawler.crawl_many(urls)


async def run_full_pipeline(
    sitemap_url: str,
    sitemap_dir: str = "sitemaps",
    output_dir: str = "page_contents",
    headless: bool = True,
    max_parallel: int = 5,
) -> PipelineResult:
    """
    Quick function to run the full extraction pipeline.
    
    Args:
        sitemap_url: URL of the sitemap
        sitemap_dir: Directory for sitemap files
        output_dir: Directory for output files
        headless: Run browser headless
        max_parallel: Max parallel sessions
        
    Returns:
        PipelineResult with extraction details
    """
    extractor = ContentExtractor(
        sitemap_url=sitemap_url,
        sitemap_dir=sitemap_dir,
        output_dir=output_dir,
        headless=headless,
        max_parallel=max_parallel,
    )
    return await extractor.run()


# =============================================================================
# EXAMPLE USAGE
# =============================================================================

async def main():
    """Example usage of the ContentExtractor."""
    
    print("=" * 70)
    print("Standalone Content Extraction Pipeline")
    print("=" * 70)
    
    # Example 1: Crawl a SINGLE URL (simplest usage)
    print("\n1. Crawling a SINGLE URL (using convenience function)...")
    result = await crawl_url("https://example.com")
    print(f"   URL: {result.url}")
    print(f"   Success: {result.success}")
    print(f"   Content length: {len(result.content)} chars")
    if result.error:
        print(f"   Error: {result.error}")
    
    # Example 2: Crawl multiple URLs
    print("\n2. Crawling multiple URLs...")
    results = await crawl_urls([
        "https://example.com",
        "https://example.org",
    ], max_parallel=2)
    for url, content in results.items():
        print(f"   {url}: {len(content)} chars")
    
    # Example 3: Using WebCrawler class directly
    print("\n3. Using WebCrawler class directly...")
    crawler = WebCrawler(headless=True, max_parallel=2)
    result = await crawler.crawl("https://example.org")
    print(f"   Success: {result.success}")
    print(f"   Content preview: {result.content[:100]}..." if result.content else "   No content")
    
    # Example 4: Extract sitemap only
    print("\n4. Extracting sitemap...")
    extractor = SitemapExtractor()
    try:
        urls = extractor.extract("https://example.com/sitemap.xml")
        print(f"   Found {len(urls)} URLs")
    except SitemapError as e:
        print(f"   Sitemap error (expected for example.com): {e}")
    
    # Example 5: Full pipeline (commented out - requires valid sitemap)
    # print("\n5. Running full pipeline...")
    # pipeline_result = await run_full_pipeline(
    #     sitemap_url="https://yoursite.com/sitemap.xml",
    #     output_dir="./extracted_content"
    # )
    # print(f"   Success: {pipeline_result.success}")
    # print(f"   Message: {pipeline_result.message}")
    # print(f"   Pages crawled: {pipeline_result.urls_crawled}")
    
    print("\n" + "=" * 70)
    print("Done!")


if __name__ == "__main__":
    asyncio.run(main())

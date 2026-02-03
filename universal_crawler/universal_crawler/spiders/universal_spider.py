import re
from urllib.parse import urlparse
from typing import List, Dict, Optional

import scrapy

# ----------------------------------------------------------------------
# Optional trafilatura import (we don't crash if it's missing)
# ----------------------------------------------------------------------
try:
    from trafilatura import extract as trafilatura_extract
    HAS_TRAFILATURA = True
except ImportError:
    trafilatura_extract = None  # type: ignore
    HAS_TRAFILATURA = False


CODEY_PATTERN = re.compile(
    r"[{}();=]|wp-admin|ajax_url|function\s|\bvar\b|\bconst\b|\blet\b"
)


def is_probably_code(line: str) -> bool:
    """
    Heuristic filter for lines that look like JS/CSS/config rather than normal text.
    Tune as needed.
    """
    if CODEY_PATTERN.search(line):
        return True

    # Drop lines that are mostly punctuation / symbols
    no_letters_digits = re.sub(r"[A-Za-z0-9]", "", line)
    if len(line) > 0 and len(no_letters_digits) / len(line) > 0.6:
        return True

    return False


class UniversalPageMdSpider(scrapy.Spider):
    """
    Generic, RAG-oriented spider that writes one Markdown file per page
    (via the MarkdownWriterPipeline).

    Usage examples (from project root, where scrapy.cfg lives):

        # Single URL
        scrapy crawl universal_page_md \
          -a url=https://webosmotic.com

        # Multiple URLs (comma-separated)
        scrapy crawl universal_page_md \
          -a url=https://webosmotic.com,https://docs.scrapy.org/en/latest/

        # URLs from file (one per line)
        scrapy crawl universal_page_md \
          -a urls_file=urls.txt
    """

    name = "universal_page_md"

    custom_settings = {
        "ROBOTSTXT_OBEY": True,
        "CONCURRENT_REQUESTS": 8,
        "DOWNLOAD_TIMEOUT": 30,
        "AUTOTHROTTLE_ENABLED": True,
        "AUTOTHROTTLE_START_DELAY": 1.0,
        "AUTOTHROTTLE_MAX_DELAY": 10.0,
        "AUTOTHROTTLE_TARGET_CONCURRENCY": 4.0,
        "FEED_EXPORT_ENCODING": "utf-8",
    }

    def __init__(self, url: Optional[str] = None,
                 urls_file: Optional[str] = None,
                 allowed_domains: Optional[str] = None,
                 *args, **kwargs):
        super().__init__(*args, **kwargs)

        start_urls: List[str] = []

        # URLs from file
        if urls_file:
            with open(urls_file, "r", encoding="utf-8") as f:
                for line in f:
                    u = line.strip()
                    if u:
                        start_urls.append(u)

        # URLs from `url` argument (comma-separated)
        if url:
            for u in url.split(","):
                u = u.strip()
                if u:
                    start_urls.append(u)

        if not start_urls:
            raise ValueError(
                "You must provide at least one URL via "
                "-a url=https://example.com or -a urls_file=urls.txt"
            )

        self.start_urls = start_urls

        # Derive allowed_domains if not explicitly provided
        if allowed_domains:
            self.allowed_domains = [
                d.strip() for d in allowed_domains.split(",") if d.strip()
            ]
        else:
            domains = set()
            for u in start_urls:
                parsed = urlparse(u)
                if parsed.hostname:
                    domains.add(parsed.hostname)
            self.allowed_domains = list(domains)

    # ------------------------------------------------------------------
    # Scrapy entrypoint
    # ------------------------------------------------------------------
    def parse(self, response: scrapy.http.Response):
        """
        Main callback for each page:
          - Try trafilatura to get Markdown (content_md)
          - Compute cleaned fallback text (content_txt)
          - Extract headings and links
          - Yield item (pipeline writes .md file)
        """
        title = response.css("title::text").get()
        url = response.url
        status = response.status

        # 1) Boilerplate-free Markdown via trafilatura
        content_md = None
        if HAS_TRAFILATURA:
            try:
                content_md = trafilatura_extract(
                    response.text,
                    url=url,
                    output_format="markdown",
                    include_links=True,
                    include_images=False,
                    favor_recall=True,
                )
            except Exception as e:
                self.logger.warning(f"trafilatura failed on {url}: {e}")
                content_md = None

        # 2) Manual cleaned text (fallback / debugging)
        root = self._select_root_element(response)
        content_txt = self._extract_clean_text(root)
        headings = self._extract_headings(root)
        links = self._extract_links(response)

        yield {
            "url": url,
            "status": status,
            "title": title,
            "content_md": content_md,
            "content_txt": content_txt,
            "headings": headings,
            "links": links,
        }

    # ------------------------------------------------------------------
    # Helpers
    # ------------------------------------------------------------------
    def _select_root_element(self, response: scrapy.http.Response):
     """
     Use <body> as root so header/footer/nav are included.
     Fallback to whole response if no <body>.
     """
     body = response.xpath("//body")
     if body:
          return body[0]
     return response

    def _extract_clean_text(self, root) -> str:
     text_nodes = root.xpath(
          ".//text()[normalize-space() "
          "and not(ancestor::script or ancestor::style "
          "         or ancestor::noscript or ancestor::svg or ancestor::link)]"
     )

     lines: List[str] = []
     for node in text_nodes:
          text = node.get().strip()
          if not text:
               continue
          if is_probably_code(text):
               continue
          lines.append(text)

     return "\n".join(lines)

    def _extract_headings(self, root) -> List[Dict[str, str]]:
        heading_nodes = root.xpath(".//h1 | .//h2 | .//h3 | .//h4 | .//h5 | .//h6")

        headings: List[Dict[str, str]] = []
        for h in heading_nodes:
            tag = getattr(h.root, "tag", "h")
            text = h.xpath("normalize-space(string())").get()
            if text:
                headings.append({"tag": tag, "text": text})
        return headings

    def _extract_links(self, response: scrapy.http.Response) -> List[str]:
        links: List[str] = []
        for href in response.xpath("//a[@href]/@href").getall():
            href = href.strip()
            if not href:
                continue
            links.append(response.urljoin(href))
        return links

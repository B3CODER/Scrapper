import re
from pathlib import Path
from urllib.parse import urlparse


class MarkdownWriterPipeline:
    """
    Pipeline that writes one .md file per crawled page into ./output/
    (or MARKDOWN_OUTPUT_DIR from settings).

    File naming strategy:
        {netloc}__{sanitized_path_or_root}.md
    """

    def __init__(self, output_dir: str = "output"):
        self.output_dir = Path(output_dir)

    @classmethod
    def from_crawler(cls, crawler):
        # Allow overriding output folder via settings.py
        output_dir = crawler.settings.get("MARKDOWN_OUTPUT_DIR", "output")
        return cls(output_dir=output_dir)

    def open_spider(self, spider):
        self.output_dir.mkdir(parents=True, exist_ok=True)

    def process_item(self, item, spider):
        url = item.get("url") or ""
        title = item.get("title") or ""
        status = item.get("status")

        content_md = item.get("content_md") or ""
        content_txt = item.get("content_txt") or ""

        # Combine both:
        # - content_md: main body from trafilatura (no boilerplate)
        # - content_txt: our full cleaned text (includes header/footer)
        if content_md and content_txt:
            body_md = content_md + "\n\n---\n\n" + content_txt
        elif content_md:
            body_md = content_md
        else:
            body_md = content_txt

        filename = self._make_filename_from_url(url)
        filepath = self.output_dir / filename

        frontmatter_lines = [
            "---",
            f"url: {url}",
            f"title: {title}",
            f"status: {status}",
            "---",
            "",
        ]

        content_lines = []
        if title:
            content_lines.append(f"# {title}")
            content_lines.append("")

        content_lines.append(body_md)

        full_md = "\n".join(frontmatter_lines + content_lines)

        with open(filepath, "w", encoding="utf-8") as f:
            f.write(full_md)

        spider.logger.info(f"Wrote Markdown file: {filepath}")

        return item

    # ------------------------------------------------------------------
    # Helpers
    # ------------------------------------------------------------------
    def _make_filename_from_url(self, url: str) -> str:
        parsed = urlparse(url)
        netloc = parsed.netloc or "site"
        path = parsed.path or "/"

        if path == "/":
            path_part = "root"
        else:
            path_part = path.strip("/")

        # Replace non-alphanumeric chars with underscore
        safe_path = re.sub(r"[^A-Za-z0-9]+", "_", path_part)
        safe_netloc = re.sub(r"[^A-Za-z0-9]+", "_", netloc)

        # Limit length a bit
        safe_path = safe_path[:80] or "root"

        return f"{safe_netloc}__{safe_path}.md"

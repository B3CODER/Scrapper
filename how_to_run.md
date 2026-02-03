To run the crawl4ai paste the links in the code in @crawl4ai/test_extractor.py and then run the test_extractor.py file
## Installation

### 1. Install Python Dependencies

```bash
pip install crawl4ai requests loguru
```

### 2. Install Browser (First Time Only)

After installing crawl4ai, run this once to set up the browser:

```bash
crawl4ai-setup
```

### Then run the 

```bash
python test_extractor.py
```


For scrapy do the following

INSTALLATION
============

# Create virtual env
python -m venv venv

# Activate (Windows PowerShell)
.\venv\Scripts\Activate.ps1

# Install dependencies
python -m pip install --upgrade pip
pip install scrapy trafilatura "lxml[html_clean]" lxml_html_clean


RUNNING THE SCRAPER
===================

# Go to project root (folder containing scrapy.cfg)
cd universal_crawler

# Run spider for a single URL
scrapy crawl universal_page_md -a url=https://webosmotic.com

# Run spider for multiple URLs (comma separated)
scrapy crawl universal_page_md -a url=https://site1.com,https://site2.com

# Run spider from a file of URLs (one per line)
scrapy crawl universal_page_md -a urls_file=urls.txt

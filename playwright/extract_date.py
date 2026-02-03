import re
import httpx

DATE_REGEX = re.compile(
    r"(" 
    r"\d{4}[-/]\d{1,2}[-/]\d{1,2}"
    r"|\d{1,2}[-/]\d{1,2}[-/]\d{4}"
    r"|\d{1,2}\s\w+\s\d{4}"
    r"|\w+\s\d{1,2},\s\d{4}"
    r"|\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:Z|[+-]\d{2}:?\d{2})?"
    r"|\d{1,2}:\d{2}\s?(?:AM|PM|am|pm)?"
    r"|\d{1,2}[-/]\w{3,9}[-/]\d{2,4}"
    r")",
    re.IGNORECASE
)

KEYWORD_PATTERN = re.compile(r"(upd\w*|mod\w*|\w*_update)", re.IGNORECASE)

def extract_update_modify_occurrences(url: str, window: int = 100):
    with httpx.Client(headers={"User-Agent": "Mozilla/5.0"}, timeout=15) as client:
        html = client.get(url).text

    results = []
    for m in KEYWORD_PATTERN.finditer(html):
        start = max(m.start() - window, 0)
        end = m.end() + window
        snippet = html[start:end]
        if DATE_REGEX.search(snippet):
            results.append(snippet.strip())

    return list(dict.fromkeys(results))


if __name__ == "__main__":
    url = "https://www.retellai.com/"
    results = extract_update_modify_occurrences(url)

    print(f"\nFound {len(results)} update/modify occurrences with dates:\n")
    for r in results:
        print("----")
        print(r)

"""Turns a web page into text for the agent."""

import re
from urllib.parse import urljoin

from bs4 import BeautifulSoup

CHUNK_CHARS = 2000

BLOCK_TAGS = [
    *("address", "article", "aside", "blockquote", "dd", "div", "dl", "dt"),
    *("footer", "form", "h1", "h2", "h3", "h4", "h5", "h6", "header", "li"),
    *("main", "nav", "ol", "p", "pre", "section", "table", "tr", "ul"),
]
TEXT_TYPES = {"application/json", "application/xml", "application/javascript"}


class PageError(Exception):
    pass


def _html_to_text(html: bytes, url: str) -> str:
    soup = BeautifulSoup(html, "html.parser")
    for tag in soup(["script", "style", "svg", "noscript", "template"]):
        tag.decompose()
    for link in soup("a", href=True):
        if label := link.get_text(" ", strip=True):
            try:
                link.string = f"[{label}]({urljoin(url, str(link['href']))})"
            except ValueError:
                pass  # Invalid URL
    for tag in soup("br"):
        tag.replace_with("\n")
    for tag in soup(["td", "th"]):
        tag.append(" ")
    # Not a get_text() separator, which would split up highlighted code
    for tag in soup(BLOCK_TAGS):
        tag.insert(0, "\n")
        tag.append("\n")
    return soup.get_text()


def to_text(content_type: str, url: str, body: bytes) -> str:
    if content_type in ("text/html", "application/xhtml+xml"):
        text = _html_to_text(body, url)
    elif (
        content_type.startswith("text/")
        or content_type in TEXT_TYPES
        or content_type.endswith(("+json", "+xml"))
    ):
        text = body.decode(errors="replace")
    else:
        raise PageError(f"unsupported content type: {content_type or 'none'}")
    text = re.sub(r"\n\s*\n", "\n\n", text).strip()
    if not text:
        raise PageError("the page has no text, it may need JavaScript")
    return text


def select_text(text: str, question: str, max_chars: int) -> str:
    """Shortens the text to the parts that share the most words with the question, or
    to the start if there's no question."""
    if len(text) <= max_chars:
        return text
    chunks = [text[i : i + CHUNK_CHARS] for i in range(0, len(text), CHUNK_CHARS)]
    words = {w for w in re.findall(r"\w+", question.lower()) if len(w) > 2}

    def score(index: int) -> int:
        chunk = chunks[index].lower()
        return sum(word in chunk for word in words)

    # sorted() is stable, so ties keep the page's order
    best = sorted(range(len(chunks)), key=score, reverse=True)
    kept = sorted(best[: max(max_chars // CHUNK_CHARS, 1)])
    return "\n[…]\n".join(chunks[i] for i in kept)[:max_chars]

"""Full-text retrieval.

Order of preference:
1. Europe PMC JATS XML (structured sections, reliable) when a PMCID exists.
2. Open-access PDF (Unpaywall / OpenAlex / Europe PMC / arXiv link), parsed in memory with pypdf.

PDF safety: only http(s), no private/loopback hosts, size cap, %PDF magic-byte check,
parsing runs in a worker thread so the MCP event loop is not blocked.
"""

from __future__ import annotations

import asyncio
import io
import ipaddress
import re
import socket
import xml.etree.ElementTree as ET
from typing import Any
from urllib.parse import urlparse

from .config import settings
from .http import _get_client
from .models import clean_text

_CANON = [
    ("abstract", ("abstract", "summary")),
    ("introduction", ("introduction", "background")),
    ("methods", ("method", "materials", "experimental", "methodology", "study design")),
    ("results_and_discussion", ("results and discussion",)),
    ("results", ("result", "findings")),
    ("discussion", ("discussion",)),
    ("conclusion", ("conclusion", "concluding")),
    ("limitations", ("limitation",)),
]


def canonical_section(title: str) -> str:
    t = re.sub(r"^[\dIVX]+[.)]?\s*", "", title.strip().lower())
    for name, needles in _CANON:
        if any(t.startswith(n) or n in t[:40] for n in needles):
            return name
    return re.sub(r"[^a-z0-9]+", "_", t).strip("_")[:40] or "section"


# ---------------------------------------------------------------- JATS XML

def parse_jats(xml_text: str, max_chars_per_section: int) -> dict[str, str]:
    root = ET.fromstring(xml_text)
    sections: dict[str, str] = {}
    abstract = root.find(".//front//abstract")
    if abstract is not None:
        sections["abstract"] = clean_text(" ".join(abstract.itertext()))[:max_chars_per_section]
    body = root.find(".//body")
    if body is None:
        return sections
    top_secs = body.findall("sec")
    if not top_secs:
        sections["body"] = clean_text(" ".join(body.itertext()))[:max_chars_per_section]
    for sec in top_secs:
        title = clean_text(" ".join(sec.find("title").itertext())) if sec.find("title") is not None else ""
        name = canonical_section(title) if title else "section"
        paras = [clean_text(" ".join(p.itertext())) for p in sec.iter("p")]
        text = " ".join(p for p in paras if p)
        if not text:
            continue
        key, n = name, 2
        while key in sections:
            key, n = f"{name}_{n}", n + 1
        sections[key] = text[:max_chars_per_section]
    return sections


# ---------------------------------------------------------------- PDF

def _assert_public_http_url(url: str) -> None:
    parsed = urlparse(url)
    if parsed.scheme not in ("http", "https") or not parsed.hostname:
        raise ValueError("Only http(s) URLs are allowed")
    try:
        infos = socket.getaddrinfo(parsed.hostname, None)
    except socket.gaierror as exc:
        raise ValueError(f"Cannot resolve host {parsed.hostname}") from exc
    for info in infos:
        ip = ipaddress.ip_address(info[4][0])
        if ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_reserved:
            raise ValueError("URL points to a private or local address; refused")


async def download_pdf(url: str) -> bytes:
    await asyncio.to_thread(_assert_public_http_url, url)
    client = _get_client()
    buf = bytearray()
    async with client.stream("GET", url, headers={"Accept": "application/pdf,*/*"}, timeout=60) as resp:
        resp.raise_for_status()
        async for chunk in resp.aiter_bytes():
            buf.extend(chunk)
            if len(buf) > settings.max_pdf_bytes:
                raise ValueError(f"PDF larger than {settings.max_pdf_bytes // (1024 * 1024)} MB limit")
    if not bytes(buf[:1024]).lstrip().startswith(b"%PDF"):
        raise ValueError("Downloaded content is not a PDF (often a paywall or HTML landing page)")
    return bytes(buf)


_HEADING_RE = re.compile(
    r"^\s*(?:\d{1,2}(?:\.\d{1,2})*\.?\s+|[IVX]{1,4}\.\s+)?"
    r"(abstract|summary|introduction|background|materials?\s+and\s+methods?|methods?|methodology|"
    r"experimental(?:\s+section)?|results\s+and\s+discussion|results?|findings|discussion|"
    r"conclusions?|concluding\s+remarks|limitations?)\s*[:.]?\s*$",
    re.IGNORECASE | re.MULTILINE,
)


def split_pdf_sections(text: str, max_chars_per_section: int) -> dict[str, str]:
    """Split on lines that consist only of a standard heading (avoids matching words inside sentences)."""
    matches = list(_HEADING_RE.finditer(text))
    if not matches:
        return {"full_text": clean_text(text)[: max_chars_per_section * 2]}
    sections: dict[str, str] = {}
    pre = clean_text(text[: matches[0].start()])
    if pre:
        sections["front_matter"] = pre[:1500]
    for i, m in enumerate(matches):
        end = matches[i + 1].start() if i + 1 < len(matches) else len(text)
        name = canonical_section(m.group(1))
        content = clean_text(text[m.end():end])
        if content and name not in sections:
            sections[name] = content[:max_chars_per_section]
    return sections


def _extract_pdf_text(pdf_bytes: bytes, max_pages: int) -> tuple[int, int, str]:
    import pypdf

    reader = pypdf.PdfReader(io.BytesIO(pdf_bytes))
    total = len(reader.pages)
    n = min(total, max(1, max_pages))
    pages = []
    for i in range(n):
        txt = reader.pages[i].extract_text() or ""
        if txt.strip():
            pages.append(txt)
    return total, n, "\n".join(pages)


async def parse_pdf_url(url: str, max_pages: int, max_chars_per_section: int) -> dict[str, Any]:
    pdf_bytes = await download_pdf(url)
    total, read, text = await asyncio.to_thread(_extract_pdf_text, pdf_bytes, max_pages)
    del pdf_bytes
    if not text.strip():
        raise ValueError("No extractable text (the PDF may be scanned images)")
    return {
        "format": "pdf",
        "total_pages": total,
        "pages_read": read,
        "sections": split_pdf_sections(text, max_chars_per_section),
    }

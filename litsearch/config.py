"""Configuration loaded from environment variables (optionally from a .env file)."""

from __future__ import annotations

import logging
import os
import sys
from dataclasses import dataclass
from pathlib import Path

try:  # python-dotenv is optional
    from dotenv import load_dotenv

    load_dotenv(Path(__file__).resolve().parent.parent / ".env")
except ImportError:  # pragma: no cover
    pass

# IMPORTANT: MCP over stdio uses stdout for protocol messages.
# All logging must go to stderr. Never use print() in this package.
logging.basicConfig(
    stream=sys.stderr,
    level=os.getenv("LIT_LOG_LEVEL", "WARNING").upper(),
    format="%(asctime)s %(levelname)s %(name)s: %(message)s",
)
log = logging.getLogger("litsearch")


def _env(name: str) -> str | None:
    value = os.getenv(name, "").strip()
    return value or None


@dataclass(frozen=True)
class Settings:
    contact_email: str | None
    ncbi_api_key: str | None
    semantic_scholar_api_key: str | None
    elsevier_api_key: str | None
    elsevier_insttoken: str | None
    openalex_api_key: str | None
    cache_ttl_seconds: int
    http_timeout: float
    max_pdf_bytes: int

    @property
    def user_agent(self) -> str:
        contact = f" (mailto:{self.contact_email})" if self.contact_email else ""
        return f"scientific-literature-mcp/2.0{contact}"


def load_settings() -> Settings:
    s = Settings(
        contact_email=_env("CONTACT_EMAIL"),
        ncbi_api_key=_env("NCBI_API_KEY"),
        semantic_scholar_api_key=_env("SEMANTIC_SCHOLAR_API_KEY"),
        elsevier_api_key=_env("ELSEVIER_API_KEY"),
        elsevier_insttoken=_env("ELSEVIER_INSTTOKEN"),
        openalex_api_key=_env("OPENALEX_API_KEY"),
        cache_ttl_seconds=int(_env("LIT_CACHE_TTL") or 3600),
        http_timeout=float(_env("LIT_HTTP_TIMEOUT") or 25),
        max_pdf_bytes=int(_env("LIT_MAX_PDF_MB") or 25) * 1024 * 1024,
    )
    if not s.contact_email:
        log.warning("CONTACT_EMAIL is not set. NCBI, OpenAlex, Crossref and Unpaywall ask for a real contact email.")
    return s


settings = load_settings()

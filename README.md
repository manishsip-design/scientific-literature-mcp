# Scientific Literature MCP (`scientific-literature`)

A local **Model Context Protocol (MCP)** server that gives AI agents direct access to peer-reviewed scientific literature across **PubMed, Europe PMC, OpenAlex, arXiv, Semantic Scholar, Crossref, Unpaywall**, and optional **ScienceDirect (Elsevier)**—with in-memory full-text extraction and zero hallucinated citations.

Works with **Antigravity, Claude Desktop, Claude Code, OpenAI Codex CLI, Cursor, Windsurf, Gemini CLI, VS Code**, or any MCP-compatible AI tool.

---

## Tools Included (6)

1. **`search_literature`** — Concurrent search across PubMed, Europe PMC, OpenAlex, arXiv, Semantic Scholar (and ScienceDirect if configured) with DOI/PMID deduplication, retraction flags, and study-type filters.
2. **`topic_overview`** — Organizes a topic into Reviews/Meta-Analyses, Most-Cited Landmarks, Recent Papers, and Preprints.
3. **`evaluate_claim`** — Runs neutral, supporting-framed, challenging-framed, and review-filtered searches to surface evidence *for and against* a claim with verbatim abstract quotes (no hardcoded "verdict" scoring—the calling model evaluates the evidence).
4. **`get_paper`** — Looks up a single paper by DOI, PMID, PMCID, arXiv ID, or URL and enriches it with open-access PDF links.
5. **`get_fulltext`** — Extracts structured sections (Abstract, Methods, Results, Discussion) from Europe PMC XML or open-access PDFs in memory (0 disk writes, 25 MB cap).
6. **`citation_trail`** — Traces papers that cite or are cited by a key paper (via Semantic Scholar citation contexts with OpenAlex fallback).

---

## Quick Setup (Use Your Own Email & API Keys)

> **Privacy & Public APIs:** No personal credentials are included in this repository. Each user configures their own `.env` file locally. All core databases work with **free public API access** even if optional API keys are left blank.

### 1. Clone the repository
```bash
git clone https://github.com/manishsip-design/scientific-literature-mcp.git
cd scientific-literature-mcp
```

### 2. Create a virtual environment & install dependencies
Requires **Python 3.10+**.

**Windows (PowerShell):**
```powershell
python -m venv .venv
.venv\Scripts\python.exe -m pip install -r requirements.txt
```

**macOS / Linux:**
```bash
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
```

### 3. Configure your `.env`
Copy `.env.example` to `.env`:
```bash
cp .env.example .env
```
Open `.env` and add **your own** details:
- **`CONTACT_EMAIL`** *(recommended/required for Unpaywall)* — Your email address for NCBI, OpenAlex, Crossref, and Unpaywall polite pools.
- **Optional API keys** *(leave blank to use free public access)*:
  - `NCBI_API_KEY` — Raises PubMed limit from 3 to 10 req/s.
  - `SEMANTIC_SCHOLAR_API_KEY` — Reduces `HTTP 429` rate limits on Semantic Scholar.
  - `OPENALEX_API_KEY` — Optional OpenAlex key.
  - `ELSEVIER_API_KEY` (+ optional `ELSEVIER_INSTTOKEN`) — Enables ScienceDirect search.

### 4. Verify installation (optional)
```bash
# Offline unit tests (no internet needed)
.venv/bin/python -m pytest tests/test_offline.py -q
```

---

## Connect to Your AI Tool

Use **absolute paths** to your `.venv` Python executable and `server.py`.

### Antigravity / Claude Desktop / Cursor / Windsurf / Gemini CLI
Add this to your client's MCP JSON config (`mcp_config.json`, `claude_desktop_config.json`, `~/.gemini/settings.json`, etc.):

**macOS / Linux:**
```json
{
  "mcpServers": {
    "scientific-literature": {
      "command": "/ABSOLUTE/PATH/TO/scientific-literature-mcp/.venv/bin/python",
      "args": ["/ABSOLUTE/PATH/TO/scientific-literature-mcp/server.py"]
    }
  }
}
```

**Windows:**
```json
{
  "mcpServers": {
    "scientific-literature": {
      "command": "C:\\ABSOLUTE\\PATH\\TO\\scientific-literature-mcp\\.venv\\Scripts\\python.exe",
      "args": ["C:\\ABSOLUTE\\PATH\\TO\\scientific-literature-mcp\\server.py"]
    }
  }
}
```

### Claude Code
```bash
claude mcp add scientific-literature -- /ABSOLUTE/PATH/TO/scientific-literature-mcp/.venv/bin/python /ABSOLUTE/PATH/TO/scientific-literature-mcp/server.py
```

### OpenAI Codex CLI
Add to `~/.codex/config.toml`:
```toml
[mcp_servers.scientific-literature]
command = "/ABSOLUTE/PATH/TO/scientific-literature-mcp/.venv/bin/python"
args = ["/ABSOLUTE/PATH/TO/scientific-literature-mcp/server.py"]
```

---

## Recommended: Add Research Rules to Your Agent
Copy the contents of [`RESEARCH_RULES.md`](./RESEARCH_RULES.md) into your AI tool's custom instructions / rules file (e.g., `CLAUDE.md`, `AGENTS.md`, or Antigravity workspace rules) so the model:
- Only cites papers returned by the tools
- Quotes key numbers/findings verbatim
- Flags preprints, retractions, and abstract-only conclusions
- Reports which sources were unavailable if a database rate-limits

"""litsearch: retrieval layer for the scientific-literature MCP server.

Design rule: this package RETRIEVES and STRUCTURES evidence. It never decides
whether a paper supports or opposes a claim. That judgement is left to the
calling LLM, which must cite the returned abstract text.
"""

__version__ = "2.0.0"

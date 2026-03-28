"""
SerpAPI Client
Provides structured Google SERP data (organic results, PAA, related searches)
without bot detection issues.
API docs: https://serpapi.com/search-api
"""

import urllib.request
import urllib.parse
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from config.settings import SERPAPI_KEY, MAX_SERP_RESULTS
from src.logger import get_logger

logger = get_logger("serpapi")

SERPAPI_ENDPOINT = "https://serpapi.com/search.json"


def search_google(keyword: str, num: int = 10) -> dict:
    """
    Call SerpAPI Google Search and return structured results.

    Returns:
        {
            "results": [{"title", "url", "snippet"}, ...],
            "paa": ["question 1", "question 2", ...],
            "related_searches": ["query 1", "query 2", ...]
        }
    """
    params = {
        "q": keyword,
        "api_key": SERPAPI_KEY,
        "engine": "google",
        "num": str(num),
        "hl": "en",
        "gl": "in",           # India geo-targeting (Thrillophilia's market)
        "safe": "active",
        "output": "json",
    }

    url = SERPAPI_ENDPOINT + "?" + urllib.parse.urlencode(params)

    try:
        req = urllib.request.Request(
            url,
            headers={"User-Agent": "SEOAgent/1.0"},
        )
        with urllib.request.urlopen(req, timeout=20) as response:
            data = json.loads(response.read().decode("utf-8"))

        # ── Organic Results ───────────────────────────────────────────────
        results = []
        for item in data.get("organic_results", [])[:MAX_SERP_RESULTS]:
            results.append({
                "title": item.get("title", ""),
                "url": item.get("link", ""),
                "snippet": item.get("snippet", ""),
            })

        # ── People Also Ask ───────────────────────────────────────────────
        paa = [
            q.get("question", "")
            for q in data.get("related_questions", [])
            if q.get("question")
        ]

        # ── Related Searches ──────────────────────────────────────────────
        related = [
            r.get("query", "")
            for r in data.get("related_searches", [])
            if r.get("query")
        ]

        logger.info(
            f"[SerpAPI] '{keyword}': {len(results)} results, "
            f"{len(paa)} PAA, {len(related)} related"
        )

        return {
            "results": results,
            "paa": paa[:10],
            "related_searches": related[:10],
        }

    except urllib.error.HTTPError as e:
        body = e.read().decode("utf-8", errors="ignore")
        logger.error(f"[SerpAPI] HTTP {e.code} for '{keyword}': {body[:300]}")
        return {"results": [], "paa": [], "related_searches": []}
    except Exception as e:
        logger.error(f"[SerpAPI] Error for '{keyword}': {e}")
        return {"results": [], "paa": [], "related_searches": []}


def is_configured() -> bool:
    """Return True if a real SerpAPI key is set."""
    return bool(SERPAPI_KEY and SERPAPI_KEY != "YOUR_SERPAPI_KEY_HERE")

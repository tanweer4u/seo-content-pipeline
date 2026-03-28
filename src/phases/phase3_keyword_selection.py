"""
PHASE 3: Keyword Selection
- Reads Google Sheet history to avoid duplicate topics
- Scores each candidate on 4 dimensions
- Selects the weekly winner
- Updates the tracker sheet
"""

import json
import os
from datetime import datetime
from typing import Any

import sys
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
from config.settings import GOOGLE_SHEETS_ID
from src.google_auth import get_sheets_service
from src.logger import get_logger

logger = get_logger("phase3")

SHEET_NAME = "SEO Tracker"
SHEET_RANGE = f"{SHEET_NAME}!A:G"

# Column indices (0-based): date|keyword|intent|final_title|doc_link|status|brief_summary
COL_DATE = 0
COL_KEYWORD = 1
COL_INTENT = 2
COL_FINAL_TITLE = 3
COL_DOC_LINK = 4
COL_STATUS = 5
COL_BRIEF_SUMMARY = 6


# ─── SHEETS HELPER ─────────────────────────────────────────────────────────────

def read_sheet_history() -> list[dict]:
    """Read all rows from the tracker sheet."""
    service = get_sheets_service()
    try:
        result = (
            service.spreadsheets()
            .values()
            .get(spreadsheetId=GOOGLE_SHEETS_ID, range=SHEET_RANGE)
            .execute()
        )
        rows = result.get("values", [])
        if not rows:
            return []

        # First row is header
        headers = rows[0]
        history = []
        for row in rows[1:]:
            padded = row + [""] * (len(headers) - len(row))
            history.append(dict(zip(headers, padded)))
        return history
    except Exception as e:
        logger.error(f"Failed to read sheet: {e}")
        return []


def get_used_keywords(history: list[dict]) -> set[str]:
    """Extract all previously used keywords."""
    return {row.get("keyword", "").lower().strip() for row in history if row.get("keyword")}


def find_this_week_row(history: list[dict], run_date: str) -> dict | None:
    """Check if this week already has a chosen keyword."""
    for row in history:
        if row.get("date", "").startswith(run_date[:7]):  # Match year-month
            if row.get("keyword") and row.get("keyword") != "pending":
                return row
    return None


def append_or_update_sheet(run_date: str, keyword: str, intent: str, status: str) -> bool:
    """Append a new row or update existing pending row for this date."""
    service = get_sheets_service()

    # Check for existing pending row for this date
    try:
        result = (
            service.spreadsheets()
            .values()
            .get(spreadsheetId=GOOGLE_SHEETS_ID, range=SHEET_RANGE)
            .execute()
        )
        rows = result.get("values", [])

        # Find row index with matching date that has no keyword yet (pending slot)
        row_idx = None
        for i, row in enumerate(rows[1:], start=2):  # 1-indexed, skip header
            if len(row) > 0 and row[0].startswith(run_date[:10]):
                row_kw = row[1].strip().lower() if len(row) > 1 else ""
                if not row_kw or row_kw == "pending":
                    row_idx = i
                    break

        new_row = [run_date, keyword, intent, "", "", status, ""]

        if row_idx:
            # Update existing row
            service.spreadsheets().values().update(
                spreadsheetId=GOOGLE_SHEETS_ID,
                range=f"{SHEET_NAME}!A{row_idx}:G{row_idx}",
                valueInputOption="RAW",
                body={"values": [new_row]},
            ).execute()
            logger.info(f"Updated row {row_idx} in sheet")
        else:
            # Append new row
            service.spreadsheets().values().append(
                spreadsheetId=GOOGLE_SHEETS_ID,
                range=f"{SHEET_NAME}!A:G",
                valueInputOption="RAW",
                insertDataOption="INSERT_ROWS",
                body={"values": [new_row]},
            ).execute()
            logger.info("Appended new row to sheet")

        return True
    except Exception as e:
        logger.error(f"Failed to update sheet: {e}")
        return False


# ─── KEYWORD SCORER ────────────────────────────────────────────────────────────

def score_keyword(candidate: dict, used_keywords: set[str]) -> dict:
    """
    Score a keyword candidate on 4 dimensions (0-10 each).
    Returns the candidate with scores added.
    """
    keyword = candidate.get("keyword", "").lower()

    # Skip if already used
    if keyword in used_keywords:
        return {**candidate, "scores": None, "skipped": True, "skip_reason": "already covered"}

    signals = candidate.get("source_signals", {})
    google = signals.get("google", {})
    youtube = signals.get("youtube", {})
    reddit = signals.get("reddit", {})

    # ── 1. Search Volume Signal (0-10) ──────────────────────────────────────
    paa_count = google.get("paa_count", 0)
    reddit_upvotes = reddit.get("avg_upvotes", 0)
    yt_views = youtube.get("total_views_estimate", 0)

    # Normalize each signal to 0-10
    paa_score = min(paa_count / 8 * 10, 10)                       # 8 PAA = max
    reddit_score = min(reddit_upvotes / 500 * 10, 10)             # 500 avg upvotes = max
    yt_score = min(yt_views / 1_000_000 * 10, 10)                 # 1M views = max

    volume_signal = round((paa_score * 0.3 + reddit_score * 0.4 + yt_score * 0.3), 2)

    # ── 2. Competition (0-10, higher = less competitive = better) ───────────
    results_count = google.get("results_count", 10)
    # Heuristic: fewer top results means niche topic; PAA presence means Google is uncertain
    competition_base = 10 - min(results_count, 10)                 # Fewer results = better
    paa_bonus = 2 if paa_count > 3 else 0                          # PAA shows Google is unsure
    competition = min(competition_base + paa_bonus, 10)

    # Also check if top results are weak (blogs vs. Wikipedia/gov sites)
    top_urls = [r.get("url", "") for r in google.get("top_results", [])]
    weak_competitors = sum(
        1 for u in top_urls
        if not any(strong in u for strong in ["wikipedia.org", "gov", "forbes", "hubspot", "semrush"])
    )
    competition = min(competition + (weak_competitors / 10) * 2, 10)
    competition = round(competition, 2)

    # ── 3. Relevance (0-10) ─────────────────────────────────────────────────
    # Measured via pain_points count (audience match) and hooks count (content angle match)
    pain_count = len(reddit.get("pain_points", []))
    hook_count = len(youtube.get("hooks", []))
    reddit_posts = reddit.get("post_count", 0)

    relevance = min(
        (pain_count / 5 * 4) + (hook_count / 5 * 3) + (reddit_posts / 15 * 3),
        10
    )
    relevance = round(relevance, 2)

    # ── 4. Freshness (0-10) ─────────────────────────────────────────────────
    # Check for recent YouTube videos and Reddit activity
    videos = youtube.get("videos", [])
    recent_videos = sum(
        1 for v in videos
        if any(kw in v.get("published", "").lower() for kw in ["hour", "day", "week", "month"])
    )
    freshness = min(recent_videos / 5 * 10, 10)
    freshness = round(freshness, 2)

    # ── Final Score ──────────────────────────────────────────────────────────
    final_score = round(
        (volume_signal * 0.3) +
        (competition * 0.2) +
        (relevance * 0.3) +
        (freshness * 0.2),
        2
    )

    return {
        **candidate,
        "skipped": False,
        "scores": {
            "volume_signal": volume_signal,
            "competition": competition,
            "relevance": relevance,
            "freshness": freshness,
            "final_score": final_score,
        }
    }


def classify_intent(keyword: str, paa: list[str], related: list[str]) -> str:
    """Classify search intent: informational | commercial | transactional | navigational."""
    kw_lower = keyword.lower()
    info_signals = ["how", "what", "why", "guide", "tips", "learn", "understand", "explain"]
    commercial_signals = ["best", "top", "vs", "review", "compare", "alternatives"]
    transactional_signals = ["buy", "price", "pricing", "discount", "free trial", "sign up", "download"]
    nav_signals = ["login", "website", "official", "app"]

    if any(s in kw_lower for s in transactional_signals):
        return "transactional"
    if any(s in kw_lower for s in commercial_signals):
        return "commercial"
    if any(s in kw_lower for s in nav_signals):
        return "navigational"
    return "informational"


# ─── MAIN PHASE 3 RUNNER ───────────────────────────────────────────────────────

def run_phase3(keyword_candidates: list[dict], run_date: str) -> dict:
    """
    Score candidates, pick winner, update sheet.
    Returns the winning keyword info.
    """
    logger.info("=== PHASE 3: Keyword Scoring & Selection ===")

    # Step 1: Read sheet history
    logger.info("Reading sheet history...")
    history = read_sheet_history()
    used_keywords = get_used_keywords(history)
    logger.info(f"Found {len(used_keywords)} previously used keywords")

    # Step 2: Check if this week already has a selection
    existing = find_this_week_row(history, run_date)
    if existing:
        logger.info(f"This week already has keyword: {existing.get('keyword')}. Skipping selection.")
        return {
            "chosen_keyword": existing.get("keyword"),
            "intent": existing.get("intent", "informational"),
            "reasoning": "Already selected this week",
            "scores": {},
            "already_selected": True,
        }

    # Step 3: Score all candidates
    logger.info(f"Scoring {len(keyword_candidates)} candidates...")
    scored = [score_keyword(c, used_keywords) for c in keyword_candidates]

    # Filter scored (non-skipped)
    valid = [c for c in scored if not c.get("skipped") and c.get("scores")]
    if not valid:
        logger.error("No valid candidates after scoring. All keywords may already be used.")
        return {}

    # Step 4: Sort by final score
    valid.sort(key=lambda x: x["scores"]["final_score"], reverse=True)

    winner = valid[0]
    runners_up = valid[1:5]

    # Step 5: Classify intent
    google_data = winner.get("source_signals", {}).get("google", {})
    intent = classify_intent(
        winner["keyword"],
        google_data.get("paa", []),
        google_data.get("related_searches", []),
    )

    result = {
        "chosen_keyword": winner["keyword"],
        "intent": intent,
        "reasoning": (
            f"Highest combined score ({winner['scores']['final_score']}/10). "
            f"Volume signal: {winner['scores']['volume_signal']}, "
            f"Competition: {winner['scores']['competition']}, "
            f"Relevance: {winner['scores']['relevance']}, "
            f"Freshness: {winner['scores']['freshness']}."
        ),
        "scores": winner["scores"],
        "runner_up_keywords": [r["keyword"] for r in runners_up],
        "all_scored": [
            {"keyword": c["keyword"], "final_score": c["scores"]["final_score"]}
            for c in valid
        ],
        "winner_data": winner,  # Pass full data to Phase 4
    }

    # Step 6: Update sheet
    logger.info(f"Winner: '{winner['keyword']}' (score: {winner['scores']['final_score']})")
    append_or_update_sheet(run_date, winner["keyword"], intent, "research_complete")

    # Save result
    out_path = os.path.join(
        os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))),
        "output", "phase3_result.json"
    )
    with open(out_path, "w", encoding="utf-8") as f:
        json.dump(result, f, indent=2, ensure_ascii=False)

    logger.info(f"Phase 3 complete. Results saved to {out_path}")
    return result

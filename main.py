"""
SEO Content Agent - Main Orchestrator
Runs all 6 phases of the weekly SEO pipeline.

Usage:
    python main.py
    python main.py --skip-phase1          # Use cached Phase 1 result
    python main.py --skip-research        # Use cached Phases 1-3 results
    python main.py --from-phase 4         # Resume from a specific phase
    python main.py --dry-run              # Run without writing to Google Sheets/Docs
"""

import argparse
import asyncio
import json
import os
import sys
from datetime import datetime

# ── Ensure project root is on path ───────────────────────────────────────────
ROOT = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, ROOT)

from config.settings import WEBSITE_URL, BLOG_URL, GOOGLE_SHEETS_ID, GOOGLE_DOCS_FOLDER_ID
from src.logger import get_logger
from src.phases.phase1_research import run_phase1
from src.phases.phase2_keyword_research import run_phase2
from src.phases.phase3_keyword_selection import run_phase3
from src.phases.phase4_serp_analysis import run_phase4
from src.phases.phase5_article_generation import run_phase5
from src.phases.phase6_publish import run_phase6

logger = get_logger("main")

OUTPUT_DIR = os.path.join(ROOT, "output")


# ─── CACHE HELPERS ─────────────────────────────────────────────────────────────

def load_cached(filename: str) -> dict | list | None:
    path = os.path.join(OUTPUT_DIR, filename)
    if os.path.exists(path):
        with open(path, "r", encoding="utf-8") as f:
            return json.load(f)
    return None


def print_banner():
    print("\n" + "=" * 60)
    print("  SEO Content Agent — Weekly Pipeline")
    print("  Powered by Claude + Google APIs + Playwright")
    print("=" * 60 + "\n")


def print_summary(result: dict):
    print("\n" + "=" * 60)
    print("  WEEKLY SEO ARTICLE READY")
    print("=" * 60)
    print(f"\n  Keyword   : {result.get('keyword', 'N/A')}")
    print(f"  Intent    : {result.get('intent', 'N/A')}")

    scores = result.get("scores", {})
    if scores:
        print(f"  Score     : {scores.get('final_score', 'N/A')}/10")

    print(f"\n  Article Title: {result.get('article_title', 'N/A')}")
    print(f"  Word Count   : {result.get('word_count', 'N/A')}")

    meta_titles = result.get("meta_titles", [])
    if meta_titles:
        print(f"\n  Meta Title Options:")
        for i, mt in enumerate(meta_titles, 1):
            print(f"    {i}. {mt}")

    meta_descs = result.get("meta_descriptions", [])
    if meta_descs:
        print(f"\n  Meta Description Options:")
        for i, md in enumerate(meta_descs, 1):
            print(f"    {i}. {md}")

    runners = result.get("runner_up_keywords", [])
    if runners:
        print(f"\n  Runner-up Keywords (for next articles):")
        for i, kw in enumerate(runners, 1):
            print(f"    {i}. {kw}")

    doc_url = result.get("doc_url", "")
    if doc_url:
        print(f"\n  Google Doc  : {doc_url}")
        print(f"  Sheet Status: {'Updated' if result.get('sheet_updated') else 'Not updated'}")

    warnings = result.get("validation_warnings", [])
    if warnings:
        print(f"\n  Validation Warnings:")
        for w in warnings:
            print(f"    ⚠ {w}")

    print("\n" + "=" * 60 + "\n")


# ─── VALIDATION ────────────────────────────────────────────────────────────────

def validate_config(dry_run: bool) -> bool:
    errors = []

    if WEBSITE_URL in ("https://example.com", ""):
        errors.append("WEBSITE_URL not set in config/settings.py")
    if BLOG_URL in ("https://example.com/blog", ""):
        errors.append("BLOG_URL not set in config/settings.py")

    if not dry_run:
        if GOOGLE_SHEETS_ID in ("YOUR_SHEET_ID_HERE", ""):
            errors.append("GOOGLE_SHEETS_ID not set in config/settings.py")
        if not os.path.exists(os.path.join(ROOT, "credentials.json")):
            errors.append("credentials.json not found in project root")

    env_key = os.environ.get("ANTHROPIC_API_KEY", "")
    if not env_key:
        errors.append("ANTHROPIC_API_KEY environment variable not set")

    if errors:
        print("\nConfiguration errors:")
        for e in errors:
            print(f"  ✗ {e}")
        print("\nPlease fix these before running the agent.\n")
        return False

    return True


# ─── MAIN PIPELINE ─────────────────────────────────────────────────────────────

async def run_pipeline(args) -> dict:
    run_date = datetime.now().strftime("%Y-%m-%d")
    os.makedirs(OUTPUT_DIR, exist_ok=True)

    logger.info(f"Starting weekly SEO pipeline for date: {run_date}")
    logger.info(f"Website: {WEBSITE_URL} | Blog: {BLOG_URL}")

    # ── PHASE 1: Company Research ────────────────────────────────────────────
    if args.from_phase <= 1 and not args.skip_phase1 and not args.skip_research:
        logger.info("--- Running Phase 1 ---")
        phase1_result = await run_phase1()
    else:
        logger.info("--- Loading cached Phase 1 ---")
        phase1_result = load_cached("phase1_result.json")
        if not phase1_result:
            logger.error("No cached Phase 1 result. Run without --skip flags first.")
            sys.exit(1)

    brand_profile = phase1_result["brand_profile"]
    seed_queries = phase1_result["seed_queries"]
    print(f"\n[Phase 1] Brand profile built. {len(seed_queries)} seed queries generated.")
    print(f"  Seed queries: {seed_queries[:5]}{'...' if len(seed_queries) > 5 else ''}")

    # ── PHASE 2: Keyword Research ────────────────────────────────────────────
    if args.from_phase <= 2 and not args.skip_research:
        logger.info("--- Running Phase 2 ---")
        keyword_candidates = await run_phase2(seed_queries)
    else:
        logger.info("--- Loading cached Phase 2 ---")
        keyword_candidates = load_cached("phase2_result.json")
        if not keyword_candidates:
            logger.error("No cached Phase 2 result.")
            sys.exit(1)

    print(f"\n[Phase 2] Researched {len(keyword_candidates)} keyword candidates.")

    # ── PHASE 3: Keyword Selection ───────────────────────────────────────────
    if args.from_phase <= 3 and not args.skip_research:
        logger.info("--- Running Phase 3 ---")
        if args.dry_run:
            # Score without updating sheet
            from src.phases.phase3_keyword_selection import score_keyword, get_used_keywords, classify_intent
            scored = [score_keyword(c, set()) for c in keyword_candidates]
            valid = [c for c in scored if not c.get("skipped") and c.get("scores")]
            valid.sort(key=lambda x: x["scores"]["final_score"], reverse=True)
            winner = valid[0]
            phase3_result = {
                "chosen_keyword": winner["keyword"],
                "intent": classify_intent(winner["keyword"], [], []),
                "reasoning": "Dry run selection",
                "scores": winner["scores"],
                "runner_up_keywords": [r["keyword"] for r in valid[1:5]],
                "winner_data": winner,
            }
        else:
            phase3_result = run_phase3(keyword_candidates, run_date)
    else:
        logger.info("--- Loading cached Phase 3 ---")
        phase3_result = load_cached("phase3_result.json")
        if not phase3_result:
            logger.error("No cached Phase 3 result.")
            sys.exit(1)

    if phase3_result.get("already_selected"):
        print(f"\n[Phase 3] This week already has keyword: '{phase3_result['chosen_keyword']}'. Continuing...")
    else:
        print(f"\n[Phase 3] Selected keyword: '{phase3_result['chosen_keyword']}'")
        print(f"  Score: {phase3_result.get('scores', {}).get('final_score', 'N/A')}/10")
        print(f"  Intent: {phase3_result.get('intent', 'N/A')}")

    # ── PHASE 4: SERP Analysis & Brief ──────────────────────────────────────
    if args.from_phase <= 4:
        logger.info("--- Running Phase 4 ---")
        brief = await run_phase4(phase3_result, brand_profile)
    else:
        logger.info("--- Loading cached Phase 4 ---")
        brief = load_cached("phase4_brief.json")
        if not brief:
            logger.error("No cached Phase 4 result.")
            sys.exit(1)

    print(f"\n[Phase 4] Content brief generated.")
    print(f"  Mandatory subtopics : {len(brief.get('mandatory_subtopics', []))}")
    print(f"  Differentiators     : {len(brief.get('differentiator_subtopics', []))}")
    print(f"  Gap opportunities   : {len(brief.get('gap_subtopics', []))}")
    print(f"  Outline sections    : {len(brief.get('outline', []))}")

    # Attach runner-up keywords to brief for phase 5/6
    brief["runner_up_keywords"] = phase3_result.get("runner_up_keywords", [])
    brief["scores"] = phase3_result.get("scores", {})

    # ── PHASE 5: Article Generation ──────────────────────────────────────────
    if args.from_phase <= 5:
        logger.info("--- Running Phase 5 ---")
        article_data = run_phase5(brief, brand_profile)
        article_data["scores"] = phase3_result.get("scores", {})
    else:
        logger.info("--- Loading cached Phase 5 ---")
        article_data = load_cached("phase5_article.json")
        if not article_data:
            logger.error("No cached Phase 5 result.")
            sys.exit(1)

    print(f"\n[Phase 5] Article generated: '{article_data.get('article_title')}'")
    print(f"  Word count: {article_data.get('word_count', 'N/A')}")

    # ── PHASE 6: Publish to Google Doc & Update Sheet ────────────────────────
    if not args.dry_run:
        logger.info("--- Running Phase 6 ---")
        final_result = run_phase6(article_data, run_date)
    else:
        logger.info("--- DRY RUN: Skipping Phase 6 (no Google Docs/Sheets writes) ---")
        final_result = {
            "keyword": article_data.get("keyword"),
            "article_title": article_data.get("article_title"),
            "intent": article_data.get("intent"),
            "scores": article_data.get("scores", {}),
            "word_count": article_data.get("word_count"),
            "meta_titles": article_data.get("meta_titles", []),
            "meta_descriptions": article_data.get("meta_descriptions", []),
            "runner_up_keywords": article_data.get("runner_up_keywords", []),
            "validation_warnings": article_data.get("validation_warnings", []),
            "doc_url": "(dry run - not created)",
            "sheet_updated": False,
        }
        print("\n[Phase 6] DRY RUN - Skipped Google Doc creation and Sheet update.")

    return final_result


# ─── ENTRY POINT ───────────────────────────────────────────────────────────────

def main():
    print_banner()

    parser = argparse.ArgumentParser(description="SEO Content Agent - Weekly Pipeline")
    parser.add_argument("--skip-phase1", action="store_true",
                        help="Skip Phase 1 and use cached result")
    parser.add_argument("--skip-research", action="store_true",
                        help="Skip Phases 1-3 and use cached results")
    parser.add_argument("--from-phase", type=int, default=1,
                        choices=[1, 2, 3, 4, 5, 6],
                        help="Resume pipeline from a specific phase")
    parser.add_argument("--dry-run", action="store_true",
                        help="Run without writing to Google Sheets or Docs")
    args = parser.parse_args()

    # Validate configuration
    if not validate_config(args.dry_run):
        sys.exit(1)

    # Run pipeline
    try:
        result = asyncio.run(run_pipeline(args))
        print_summary(result)
        logger.info("Pipeline complete.")
    except KeyboardInterrupt:
        print("\nPipeline interrupted by user.")
        sys.exit(0)
    except Exception as e:
        logger.error(f"Pipeline failed: {e}", exc_info=True)
        print(f"\nPipeline failed: {e}")
        print("Check logs/ directory for details.")
        sys.exit(1)


if __name__ == "__main__":
    main()

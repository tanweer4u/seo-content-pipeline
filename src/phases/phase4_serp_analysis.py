"""
PHASE 4: Deep SERP Analysis & Content Brief Generation
- Scrapes all top-10 ranking pages
- Analyzes heading structure across all results
- Maps mandatory / differentiator / gap subtopics
- Integrates Reddit pain points & YouTube hooks
- Generates detailed SERP brief JSON
"""

import asyncio
import json
import os
import re
from collections import Counter
from typing import Any

from bs4 import BeautifulSoup
from playwright.async_api import async_playwright

import sys
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
from config.settings import BLOG_URL, MAX_SERP_RESULTS
from src.logger import get_logger

logger = get_logger("phase4")

SKIP_DOMAINS = {"youtube.com", "reddit.com", "twitter.com", "facebook.com",
                "instagram.com", "amazon.com", "pinterest.com"}


# ─── PAGE SCRAPER ──────────────────────────────────────────────────────────────

async def scrape_serp_page(page, url: str) -> dict:
    """Scrape a single SERP result page and extract structure."""
    try:
        await page.goto(url, wait_until="domcontentloaded", timeout=25000)
        await page.wait_for_timeout(2000)
        html = await page.content()
        return parse_page_structure(html, url)
    except Exception as e:
        logger.warning(f"Failed to scrape {url}: {e}")
        return {"url": url, "error": str(e), "headings": []}


def parse_page_structure(html: str, url: str) -> dict:
    """Parse a page's heading structure and key content."""
    soup = BeautifulSoup(html, "html.parser")

    # Remove nav/footer noise
    for tag in soup(["script", "style", "nav", "footer", "header", "aside", "form"]):
        tag.decompose()

    h1 = [h.get_text(strip=True) for h in soup.find_all("h1")]
    h2 = [h.get_text(strip=True) for h in soup.find_all("h2")]
    h3 = [h.get_text(strip=True) for h in soup.find_all("h3")]
    word_count = len(soup.get_text().split())

    # Extract FAQ-like Q&A patterns
    faq_items = []
    for el in soup.find_all(["details", "summary"]):
        faq_items.append(el.get_text(strip=True)[:200])

    # Check for lists, tables, numbered steps
    has_ordered_list = bool(soup.find("ol"))
    has_table = bool(soup.find("table"))
    has_steps = any(
        re.search(r"step \d|^\d+\.", t, re.IGNORECASE)
        for t in h2 + h3
    )

    return {
        "url": url,
        "h1": h1[:3],
        "h2": h2[:20],
        "h3": h3[:30],
        "word_count": word_count,
        "faq_items": faq_items[:5],
        "has_ordered_list": has_ordered_list,
        "has_table": has_table,
        "has_steps": has_steps,
    }


# ─── SUBTOPIC ANALYZER ─────────────────────────────────────────────────────────

def normalize_heading(text: str) -> str:
    """Normalize heading for comparison (lowercase, remove punctuation)."""
    text = re.sub(r"[^\w\s]", "", text.lower())
    text = re.sub(r"\s+", " ", text).strip()
    # Remove common filler words for better matching
    fillers = {"the", "a", "an", "to", "for", "of", "and", "or", "in", "on", "with", "how", "what", "why"}
    words = [w for w in text.split() if w not in fillers]
    return " ".join(words)


def cluster_headings(all_headings: list[str]) -> dict[str, int]:
    """
    Cluster similar headings and count frequency across pages.
    Returns {normalized_topic: count}
    """
    normalized = [normalize_heading(h) for h in all_headings if h]
    counter = Counter(normalized)
    # Remove very short or empty keys
    return {k: v for k, v in counter.items() if len(k) > 5}


def classify_subtopics(clusters: dict[str, int], total_pages: int) -> dict:
    """Classify subtopics as mandatory, differentiator, or gap."""
    mandatory = []
    differentiator = []
    gap_opportunities = []

    threshold_mandatory = max(3, int(total_pages * 0.6))  # 60%+ of pages
    threshold_diff = max(2, int(total_pages * 0.3))       # 30-60% of pages

    for topic, count in sorted(clusters.items(), key=lambda x: -x[1]):
        if count >= threshold_mandatory:
            mandatory.append({"topic": topic, "frequency": count, "pages": total_pages})
        elif count >= threshold_diff:
            differentiator.append({"topic": topic, "frequency": count, "pages": total_pages})
        elif count == 1:
            gap_opportunities.append({"topic": topic, "frequency": count, "pages": total_pages})

    return {
        "mandatory": mandatory[:10],
        "differentiator": differentiator[:10],
        "gap": gap_opportunities[:8],
    }


# ─── BRIEF BUILDER ─────────────────────────────────────────────────────────────

def build_outline(
    subtopics: dict,
    reddit_pain_points: list[str],
    youtube_hooks: list[str],
    keyword: str,
    brand_blog_posts: list[str],
) -> list[dict]:
    """Build an H2/H3 content outline from analysis."""
    outline = []

    # ── Intro ────────────────────────────────────────────────────────────────
    hook = youtube_hooks[0] if youtube_hooks else f"Why {keyword} matters"
    outline.append({
        "heading": f"H2: Introduction — {hook[:60]}",
        "type": "H2",
        "instructions": (
            f"Open with the #1 audience pain point from Reddit. "
            f"Frame using this YouTube hook angle: '{hook}'. "
            f"State what the reader will learn in 2-3 sentences. Keep it under 200 words."
        ),
        "subtopic_type": "mandatory",
        "word_count_target": 180,
    })

    # ── Mandatory H2 sections ────────────────────────────────────────────────
    for i, item in enumerate(subtopics.get("mandatory", [])[:4]):
        topic = item["topic"]
        freq = item["frequency"]
        outline.append({
            "heading": f"H2: {topic.title()}",
            "type": "H2",
            "instructions": (
                f"Covers a mandatory subtopic found in {freq}/{item['pages']} top results. "
                f"Add a differentiator by including a real example, case study, or data point. "
                f"Address any related Reddit pain point if applicable."
            ),
            "subtopic_type": "mandatory",
            "word_count_target": 350,
        })

        # Add one H3 per mandatory H2
        h3_topics = subtopics.get("differentiator", [])
        if i < len(h3_topics):
            outline.append({
                "heading": f"H3: {h3_topics[i]['topic'].title()}",
                "type": "H3",
                "parent": f"H2: {topic.title()}",
                "instructions": (
                    f"Drill deeper into a related differentiator angle. "
                    f"Connect to audience pain point if possible."
                ),
                "subtopic_type": "differentiator",
                "word_count_target": 200,
            })

    # ── Gap/unique section ───────────────────────────────────────────────────
    gaps = subtopics.get("gap", [])[:2]
    for gap in gaps:
        outline.append({
            "heading": f"H2: {gap['topic'].title()} (Unique Insight)",
            "type": "H2",
            "instructions": (
                f"This angle is NOT covered by competitors — your competitive edge. "
                f"Provide original insights, first-hand examples, or data. "
                f"Use E-E-A-T principles: show real experience."
            ),
            "subtopic_type": "gap",
            "word_count_target": 300,
        })

    # ── FAQ section ──────────────────────────────────────────────────────────
    outline.append({
        "heading": "H2: Frequently Asked Questions",
        "type": "H2",
        "instructions": (
            "5-8 FAQ questions based on PAA data and Reddit questions. "
            "Format: **Q: question?** Answer in 2-4 sentences. "
            "Each answer should directly address the question with actionable info."
        ),
        "subtopic_type": "mandatory",
        "word_count_target": 400,
    })

    # ── Conclusion ───────────────────────────────────────────────────────────
    outline.append({
        "heading": "H2: Conclusion",
        "type": "H2",
        "instructions": (
            "Summarize 3 key takeaways. Include a soft CTA (e.g., 'Try X' or 'Learn more about Y'). "
            "Keep to 100-150 words."
        ),
        "subtopic_type": "mandatory",
        "word_count_target": 130,
    })

    return outline


def build_internal_links(blog_posts: list[str], keyword: str) -> list[dict]:
    """Suggest internal links from existing blog posts."""
    links = []
    keyword_words = set(keyword.lower().split())

    for post_url in blog_posts:
        slug = post_url.rstrip("/").split("/")[-1].replace("-", " ")
        slug_words = set(slug.lower().split())
        overlap = len(keyword_words & slug_words)
        if overlap >= 1:
            anchor = slug.title()
            links.append({"anchor": anchor, "target_url": post_url})

    return links[:5]


def generate_title_options(keyword: str, hook: str = "") -> tuple[str, str]:
    """Generate two optimized title options."""
    keyword_title = keyword.title()

    # Option 1: Keyword-first format
    title1 = f"{keyword_title}: Complete Guide"
    if len(title1) > 60:
        title1 = keyword_title[:57] + "..."

    # Option 2: Hook/benefit-first format
    year = "2026"
    title2 = f"How to Master {keyword_title} in {year}"
    if len(title2) > 60:
        title2 = f"{keyword_title} Tips & Best Practices"

    return title1, title2


# ─── SERPAPI FALLBACK FOR COMPETITOR URLS ─────────────────────────────────────

def _fetch_competitor_urls_via_serpapi(keyword: str) -> list[str]:
    """Fetch top competitor URLs from SerpAPI when Phase 2 Google data is empty."""
    from src.serpapi_client import search_google, is_configured
    if not is_configured():
        logger.warning("[SerpAPI/Phase4] SerpAPI not configured — no competitor URLs")
        return []
    try:
        data = search_google(keyword, num=MAX_SERP_RESULTS)
        urls = [
            r["url"] for r in data.get("results", [])
            if r.get("url") and not any(d in r["url"] for d in SKIP_DOMAINS)
        ]
        logger.info(f"[SerpAPI/Phase4] Found {len(urls)} competitor URLs for '{keyword}'")
        return urls
    except Exception as e:
        logger.warning(f"[SerpAPI/Phase4] Error fetching URLs: {e}")
        return []


# ─── MAIN PHASE 4 RUNNER ───────────────────────────────────────────────────────

async def run_phase4(phase3_result: dict, brand_profile: dict) -> dict:
    """
    Run deep SERP analysis and generate content brief.
    Returns the full brief JSON.
    """
    logger.info("=== PHASE 4: SERP Analysis & Brief Generation ===")

    chosen_keyword = phase3_result.get("chosen_keyword", "")
    winner_data = phase3_result.get("winner_data", {})

    # Collect data from previous phases
    google_data = winner_data.get("source_signals", {}).get("google", {})
    reddit_data = winner_data.get("source_signals", {}).get("reddit", {})
    youtube_data = winner_data.get("source_signals", {}).get("youtube", {})

    top_results = google_data.get("top_results", [])
    paa_questions = google_data.get("paa", [])
    reddit_posts = reddit_data.get("posts", [])
    youtube_hooks = youtube_data.get("hooks", [])
    reddit_pain_points = reddit_data.get("pain_points", [])

    # If Phase 2 returned no PAA, fetch fresh PAA from SerpAPI now
    if not paa_questions:
        from src.serpapi_client import search_google, is_configured
        if is_configured():
            logger.info(f"No PAA from Phase 2 — fetching PAA via SerpAPI for: '{chosen_keyword}'")
            serp_fresh = search_google(chosen_keyword)
            paa_questions = serp_fresh.get("paa", [])
            logger.info(f"SerpAPI PAA: {len(paa_questions)} questions")

    # Filter out social media / scraping-blocked domains
    scrappable_urls = [
        r["url"] for r in top_results
        if not any(domain in r["url"] for domain in SKIP_DOMAINS)
    ][:MAX_SERP_RESULTS]

    # ── If Phase 2 returned no Google URLs, fetch them now via SerpAPI ─────
    if not scrappable_urls:
        logger.info(f"No SERP URLs from Phase 2 — fetching competitor URLs via SerpAPI for: '{chosen_keyword}'")
        scrappable_urls = _fetch_competitor_urls_via_serpapi(chosen_keyword)
        if scrappable_urls:
            logger.info(f"SerpAPI returned {len(scrappable_urls)} competitor URLs for Phase 4")

    logger.info(f"Scraping {len(scrappable_urls)} SERP pages for keyword: '{chosen_keyword}'")

    # Scrape all SERP pages
    page_structures = []
    async with async_playwright() as pw:
        browser = await pw.chromium.launch(
            headless=True,
            args=["--disable-blink-features=AutomationControlled", "--no-sandbox",
                  "--disable-dev-shm-usage", "--window-size=1280,800"],
        )
        context = await browser.new_context(
            user_agent="Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                       "(KHTML, like Gecko) Chrome/122.0.0.0 Safari/537.36",
            viewport={"width": 1280, "height": 800},
            locale="en-US",
        )

        # Process in batches of 3
        for i in range(0, len(scrappable_urls), 3):
            batch = scrappable_urls[i:i+3]
            pages = [await context.new_page() for _ in batch]
            tasks = [scrape_serp_page(p, url) for p, url in zip(pages, batch)]
            results = await asyncio.gather(*tasks, return_exceptions=True)

            for res in results:
                if isinstance(res, dict):
                    page_structures.append(res)

            for p in pages:
                await p.close()

        await browser.close()

    logger.info(f"Scraped {len(page_structures)} SERP pages successfully")

    # Analyze heading structures
    all_h2 = []
    all_h3 = []
    for page in page_structures:
        all_h2.extend(page.get("h2", []))
        all_h3.extend(page.get("h3", []))

    h2_clusters = cluster_headings(all_h2)
    subtopics = classify_subtopics(h2_clusters, len(page_structures))

    # Internal linking
    blog_posts = brand_profile.get("existing_topics", [])
    internal_links = build_internal_links(
        [t for t in blog_posts if t.startswith("http")],
        chosen_keyword
    )

    # Build outline
    outline = build_outline(
        subtopics,
        reddit_pain_points,
        youtube_hooks,
        chosen_keyword,
        blog_posts,
    )

    # Title options
    hook_title = youtube_hooks[0] if youtube_hooks else ""
    title1, title2 = generate_title_options(chosen_keyword, hook_title)

    # Map Reddit pain points to placement
    reddit_mapped = []
    for i, pain in enumerate(reddit_pain_points[:5]):
        placement = "intro" if i == 0 else ("faq" if i >= 3 else "body")
        reddit_mapped.append({
            "pain_point": pain[:200],
            "audience_language": pain[:100],
            "placement": placement,
            "how_to_address": f"Provide a practical solution or workaround for: {pain[:80]}",
        })

    # Extract FAQ questions from PAA + Reddit
    faq_sources = paa_questions[:5] + [
        p.get("title", "") for p in reddit_posts[:3]
        if "?" in p.get("title", "")
    ]

    brief = {
        "keyword": chosen_keyword,
        "intent": phase3_result.get("intent", "informational"),
        "title": title1,
        "meta_title_1": title1,
        "meta_title_2": title2,
        "outline": outline,
        "mandatory_subtopics": [s["topic"] for s in subtopics.get("mandatory", [])],
        "differentiator_subtopics": [s["topic"] for s in subtopics.get("differentiator", [])],
        "gap_subtopics": [s["topic"] for s in subtopics.get("gap", [])],
        "reddit_pain_points": reddit_mapped,
        "youtube_hooks": youtube_hooks[:5],
        "paa_questions": paa_questions[:8],
        "internal_links": internal_links,
        "faq_sources": faq_sources[:8],
        "serp_analysis": {
            "pages_scraped": len(page_structures),
            "total_h2_clusters": len(h2_clusters),
            "top_h2_topics": list(h2_clusters.items())[:10],
        },
        "content_balance": {
            "educational_percent": 60,
            "brand_perspective_percent": 25,
            "ecosystem_mention_percent": 15,
        },
        "faq_targeting": f"Aim for {min(len(faq_sources), 8)} FAQ questions",
        "runner_up_keywords": phase3_result.get("runner_up_keywords", []),
    }

    # Save
    out_path = os.path.join(
        os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))),
        "output", "phase4_brief.json"
    )
    with open(out_path, "w", encoding="utf-8") as f:
        json.dump(brief, f, indent=2, ensure_ascii=False)

    logger.info(f"Phase 4 complete. Brief saved to {out_path}")
    return brief

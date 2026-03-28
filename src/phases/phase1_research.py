"""
PHASE 1: Company Research & Seed Query Generation
- Crawls website homepage, product pages, blog
- Builds brand profile JSON
- Generates 10-15 seed queries
"""

import asyncio
import json
import re
from typing import Any
from urllib.parse import urljoin, urlparse

from bs4 import BeautifulSoup
from playwright.async_api import async_playwright

import sys, os
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
from config.settings import WEBSITE_URL, BLOG_URL, BRAND_PREFERENCES
from src.logger import get_logger

logger = get_logger("phase1")


# ─── PAGE FETCHER ──────────────────────────────────────────────────────────────

async def fetch_page(page, url: str) -> str:
    """Fetch a URL and return HTML content."""
    try:
        await page.goto(url, wait_until="domcontentloaded", timeout=30000)
        await page.wait_for_timeout(2000)
        return await page.content()
    except Exception as e:
        logger.warning(f"Failed to fetch {url}: {e}")
        return ""


def extract_text_content(html: str) -> dict:
    """Parse HTML and extract structured text content."""
    soup = BeautifulSoup(html, "html.parser")

    # Remove noise
    for tag in soup(["script", "style", "nav", "footer", "header", "aside"]):
        tag.decompose()

    headings = [h.get_text(strip=True) for h in soup.find_all(["h1", "h2", "h3"])]
    paragraphs = [p.get_text(strip=True) for p in soup.find_all("p") if len(p.get_text(strip=True)) > 40]
    meta_desc = ""
    meta_tag = soup.find("meta", {"name": "description"})
    if meta_tag:
        meta_desc = meta_tag.get("content", "")

    title = soup.title.string.strip() if soup.title else ""

    return {
        "title": title,
        "meta_description": meta_desc,
        "headings": headings[:30],
        "paragraphs": paragraphs[:20],
    }


def discover_blog_links(html: str, base_url: str) -> list[str]:
    """Extract blog post links from a blog listing page."""
    soup = BeautifulSoup(html, "html.parser")
    base_domain = urlparse(base_url).netloc
    links = set()

    for a in soup.find_all("a", href=True):
        href = urljoin(base_url, a["href"])
        parsed = urlparse(href)
        if parsed.netloc == base_domain and parsed.path not in ("/", ""):
            # Heuristic: blog URLs contain a slug (no query params, path depth >= 2)
            parts = [p for p in parsed.path.split("/") if p]
            if len(parts) >= 1 and not href.endswith((".css", ".js", ".png", ".jpg")):
                links.add(href)

    return list(links)[:30]


# ─── BRAND PROFILE BUILDER ─────────────────────────────────────────────────────

def build_brand_profile(pages_data: list[dict], brand_prefs: dict) -> dict:
    """Synthesize crawled page data + user config into a brand profile."""
    all_headings = []
    all_paragraphs = []
    existing_topics = []

    for page in pages_data:
        all_headings.extend(page.get("headings", []))
        all_paragraphs.extend(page.get("paragraphs", []))
        if page.get("title"):
            existing_topics.append(page["title"])

    # Extract positioning language from first ~10 paragraphs
    positioning_text = " ".join(all_paragraphs[:10])
    positioning = positioning_text[:500] if positioning_text else "Not extracted"

    return {
        "positioning": positioning,
        "audience": brand_prefs.get("audience", []),
        "products": brand_prefs.get("products", []),
        "tone_of_voice": brand_prefs.get("tone", "professional"),
        "niche": brand_prefs.get("niche", ""),
        "usp": brand_prefs.get("usp", ""),
        "goals": brand_prefs.get("goals", []),
        "existing_topics": list(set(existing_topics))[:30],
        "top_headings": list(set(all_headings))[:40],
    }


# ─── SEED QUERY GENERATOR ──────────────────────────────────────────────────────

def generate_seed_queries(brand_profile: dict) -> list[str]:
    """
    Generate 10-15 seed queries using travel-specific formulas.
    Extracts destinations, activities, and audience signals from crawled headings.
    """
    audiences = brand_profile.get("audience", ["travelers"])
    niche = brand_profile.get("niche", "travel")
    top_headings = brand_profile.get("top_headings", [])

    # ── Extract destinations and activities from crawled headings ────────────
    destination_keywords = []
    activity_keywords = []

    destination_hints = [
        "kerala", "goa", "manali", "ladakh", "rajasthan", "kashmir", "himachal",
        "andaman", "meghalaya", "coorg", "sikkim", "darjeeling", "ooty",
        "iceland", "norway", "singapore", "malaysia", "bali", "thailand",
        "europe", "dubai", "maldives", "sri lanka", "nepal", "bhutan",
        "golden triangle", "north india", "south india",
    ]
    activity_hints = [
        "trekking", "hiking", "camping", "rafting", "safari", "scuba diving",
        "snorkeling", "bungee jumping", "paragliding", "road trip", "backpacking",
        "adventure", "wildlife", "honeymoon", "solo trip", "family trip",
        "weekend getaway", "hill station", "beach", "waterfall",
    ]

    for h in top_headings:
        h_lower = h.lower()
        for d in destination_hints:
            if d in h_lower:
                destination_keywords.append(d)
                break
        for a in activity_hints:
            if a in h_lower:
                activity_keywords.append(a)
                break

    # Deduplicate and take top picks
    destinations = list(dict.fromkeys(destination_keywords))[:6]
    activities = list(dict.fromkeys(activity_keywords))[:4]

    # Fallback destinations/activities if crawl didn't yield enough
    if len(destinations) < 3:
        destinations += ["Kerala", "Goa", "Manali", "Rajasthan", "Ladakh"]
        destinations = list(dict.fromkeys(destinations))[:6]
    if len(activities) < 2:
        activities += ["trekking", "adventure", "camping"]
        activities = list(dict.fromkeys(activities))[:4]

    queries = []

    # Formula 1: best time to visit [destination]
    for dest in destinations[:3]:
        queries.append(f"best time to visit {dest}")

    # Formula 2: [destination] travel guide / itinerary
    for dest in destinations[:3]:
        queries.append(f"{dest} travel itinerary")

    # Formula 3: things to do in [destination]
    for dest in destinations[:2]:
        queries.append(f"things to do in {dest}")

    # Formula 4: [activity] places in India / for beginners
    for act in activities[:2]:
        queries.append(f"best {act} destinations in India")

    # Formula 5: [audience] travel tips / budget
    for audience in audiences[:2]:
        queries.append(f"{audience} India travel tips")

    # Formula 6: popular informational travel queries
    queries += [
        "budget travel India tips",
        "solo travel safety tips India",
        "how to plan a trip to India",
        "best offbeat destinations India",
    ]

    # ── Headings that look like real article titles ───────────────────────────
    heading_queries = []
    good_patterns = ["best", "top", "how to", "guide", "tips", "places", "things to do",
                     "itinerary", "travel", "visit", "trek", "tour"]
    for h in top_headings:
        h_clean = h.lower().strip("?:.-")
        if any(p in h_clean for p in good_patterns) and 20 < len(h_clean) < 80:
            heading_queries.append(h_clean)

    queries += heading_queries[:3]

    # Deduplicate and limit
    seen = set()
    unique = []
    for q in queries:
        q_clean = re.sub(r"\s+", " ", q).strip()
        if q_clean and q_clean not in seen and len(q_clean) > 8:
            seen.add(q_clean)
            unique.append(q_clean)

    return unique[:15]


# ─── MAIN PHASE 1 RUNNER ───────────────────────────────────────────────────────

async def run_phase1() -> dict:
    """
    Main entry point for Phase 1.
    Returns: { brand_profile, seed_queries }
    """
    logger.info("=== PHASE 1: Company Research & Seed Query Generation ===")

    pages_data = []
    urls_to_crawl = [WEBSITE_URL]

    async with async_playwright() as pw:
        browser = await pw.chromium.launch(headless=True)
        context = await browser.new_context(
            user_agent="Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36"
        )
        page = await context.new_page()

        # Step 1: Crawl homepage
        logger.info(f"Crawling homepage: {WEBSITE_URL}")
        html = await fetch_page(page, WEBSITE_URL)
        if html:
            data = extract_text_content(html)
            data["url"] = WEBSITE_URL
            pages_data.append(data)

            # Discover internal links for product/feature pages
            all_links = discover_blog_links(html, WEBSITE_URL)
            priority_pages = [l for l in all_links if any(
                kw in l.lower() for kw in ["product", "feature", "pricing", "about", "solution", "service"]
            )][:5]
            urls_to_crawl.extend(priority_pages)

        # Step 2: Crawl blog listing
        logger.info(f"Crawling blog: {BLOG_URL}")
        blog_html = await fetch_page(page, BLOG_URL)
        if blog_html:
            blog_data = extract_text_content(blog_html)
            blog_data["url"] = BLOG_URL
            pages_data.append(blog_data)

            blog_links = discover_blog_links(blog_html, BLOG_URL)
            logger.info(f"Found {len(blog_links)} blog links")
            urls_to_crawl.extend(blog_links[:10])  # Top 10 blog posts

        # Step 3: Crawl key pages
        for url in urls_to_crawl[1:]:  # skip homepage already done
            logger.info(f"Crawling: {url}")
            html = await fetch_page(page, url)
            if html:
                d = extract_text_content(html)
                d["url"] = url
                pages_data.append(d)

        await browser.close()

    # Step 4: Build brand profile
    logger.info("Building brand profile...")
    brand_profile = build_brand_profile(pages_data, BRAND_PREFERENCES)

    # Step 5: Generate seed queries
    logger.info("Generating seed queries...")
    seed_queries = generate_seed_queries(brand_profile)

    logger.info(f"Generated {len(seed_queries)} seed queries: {seed_queries}")

    result = {
        "brand_profile": brand_profile,
        "seed_queries": seed_queries,
        "pages_crawled": len(pages_data),
    }

    # Save to output
    os.makedirs(os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(
        os.path.abspath(__file__)))), "output"), exist_ok=True)
    out_path = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(
        os.path.abspath(__file__)))), "output", "phase1_result.json")
    with open(out_path, "w", encoding="utf-8") as f:
        json.dump(result, f, indent=2, ensure_ascii=False)

    logger.info(f"Phase 1 complete. Results saved to {out_path}")
    return result

"""
PHASE 2: Multi-Source Keyword Research
- Scrapes Google Search (top results, PAA, related searches)
- Scrapes YouTube (video titles, views, hooks)
- Scrapes Reddit (posts, upvotes, comments, pain points)
- Runs all 3 sources in parallel per seed query
"""

import asyncio
import json
import re
import time
from typing import Any

from bs4 import BeautifulSoup
from playwright.async_api import async_playwright, Page

import sys, os
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
from config.settings import MAX_SERP_RESULTS, MAX_YOUTUBE_RESULTS, MAX_REDDIT_POSTS
from src.logger import get_logger
from src.serpapi_client import search_google as serpapi_search, is_configured as serpapi_configured

logger = get_logger("phase2")

HEADERS = {
    "user_agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                  "(KHTML, like Gecko) Chrome/122.0.0.0 Safari/537.36"
}


# ─── GOOGLE SEARCH SCRAPER ─────────────────────────────────────────────────────

async def _dismiss_consent(page: Page):
    """Dismiss cookie/consent banners that block search results."""
    try:
        # Google consent (EU/India variants)
        for selector in [
            "button[id='L2AGLb']",          # "Accept all" button
            "button[aria-label*='Accept']",
            "button[aria-label*='accept']",
            "form[action*='consent'] button",
            "#W0wltc",
        ]:
            btn = page.locator(selector).first
            if await btn.is_visible(timeout=1500):
                await btn.click()
                await page.wait_for_timeout(1000)
                break
    except Exception:
        pass


async def scrape_google(page: Page, keyword: str) -> dict:
    """Scrape Google Search for top results, PAA, and related searches.
    Falls back to Bing if Google returns 0 results (bot detection).
    """
    url = f"https://www.google.com/search?q={keyword.replace(' ', '+')}&num=10&hl=en"
    logger.info(f"[Google] Searching: {keyword}")

    results = []
    paa = []
    related_searches = []

    try:
        # Mask automation signals before navigating
        await page.add_init_script("""
            Object.defineProperty(navigator, 'webdriver', {get: () => undefined});
            Object.defineProperty(navigator, 'plugins', {get: () => [1,2,3]});
            window.chrome = { runtime: {} };
        """)
        await page.goto(url, wait_until="domcontentloaded", timeout=30000)
        await page.wait_for_timeout(3000)
        await _dismiss_consent(page)
        await page.wait_for_timeout(1500)

        # ── Extract via JavaScript (robust against obfuscated class names) ──
        js_results = await page.evaluate("""
        () => {
            const results = [];
            // All h3 elements that are inside an anchor — these are organic result titles
            const h3s = document.querySelectorAll('h3');
            for (const h3 of h3s) {
                const anchor = h3.closest('a');
                if (!anchor) continue;
                const href = anchor.href || '';
                if (!href.startsWith('http') || href.includes('google.com')) continue;
                // Find snippet: look for the next sibling div with meaningful text
                let snippet = '';
                const parent = anchor.closest('div');
                if (parent) {
                    const divs = parent.querySelectorAll('div');
                    for (const d of divs) {
                        const t = d.innerText || '';
                        if (t.length > 60 && t !== h3.innerText) {
                            snippet = t.slice(0, 300);
                            break;
                        }
                    }
                }
                results.push({ title: h3.innerText, url: href, snippet: snippet });
                if (results.length >= 12) break;
            }
            return results;
        }
        """)

        if js_results:
            # Deduplicate by URL
            seen_urls = set()
            for r in js_results:
                if r.get("url") and r["url"] not in seen_urls:
                    results.append(r)
                    seen_urls.add(r["url"])

        # ── PAA via JavaScript ───────────────────────────────────────────────
        paa_js = await page.evaluate("""
        () => {
            const questions = [];
            // PAA containers typically have role='heading' or contain '?'
            const allText = document.querySelectorAll('[data-q], [jsname], [data-ved]');
            for (const el of allText) {
                const t = (el.getAttribute('data-q') || '').trim();
                if (t && t.includes('?') && t.length < 200) {
                    questions.push(t);
                }
            }
            // Fallback: find spans/divs containing question marks inside expandable elements
            if (questions.length === 0) {
                const spans = document.querySelectorAll('span, div');
                for (const s of spans) {
                    const t = (s.innerText || '').trim();
                    if (t.endsWith('?') && t.length > 15 && t.length < 150 &&
                        !t.includes('\\n') && s.children.length === 0) {
                        questions.push(t);
                        if (questions.length >= 8) break;
                    }
                }
            }
            return [...new Set(questions)].slice(0, 8);
        }
        """)
        paa = [q for q in (paa_js or []) if q]

        # ── Related searches via JavaScript ─────────────────────────────────
        related_js = await page.evaluate("""
        () => {
            const related = [];
            // Related searches are usually in a card at the bottom with links
            const cards = document.querySelectorAll('a');
            for (const a of cards) {
                const t = (a.innerText || '').trim();
                const href = a.href || '';
                if (href.includes('/search?') && t.length > 5 && t.length < 80
                    && !t.includes('\\n') && !href.includes('tbm=')) {
                    related.push(t);
                    if (related.length >= 10) break;
                }
            }
            return [...new Set(related)];
        }
        """)
        related_searches = [r for r in (related_js or []) if r]

        # ── Fallback 1: BeautifulSoup on current page ─────────────────────
        if not results:
            html = await page.content()
            soup = BeautifulSoup(html, "html.parser")
            for a_tag in soup.find_all("a", href=True):
                href = a_tag.get("href", "")
                if not href.startswith("http") or "google.com" in href:
                    continue
                h3 = a_tag.find("h3")
                if h3 and h3.get_text(strip=True):
                    results.append({"title": h3.get_text(strip=True), "url": href, "snippet": ""})
                if len(results) >= MAX_SERP_RESULTS:
                    break

        # ── Fallback 2: Bing if Google completely blocked ─────────────────
        if not results:
            logger.info(f"[Google→Bing fallback] Google blocked for '{keyword}', trying Bing")
            bing_data = await scrape_bing(page, keyword)
            results = bing_data.get("results", [])
            paa = bing_data.get("paa", paa)
            related_searches = bing_data.get("related_searches", related_searches)

    except Exception as e:
        logger.warning(f"[Google] Error for '{keyword}': {e}")

    logger.info(f"[Google] '{keyword}': {len(results)} results, {len(paa)} PAA, {len(related_searches)} related")
    return {
        "keyword": keyword,
        "results": results[:MAX_SERP_RESULTS],
        "paa": paa[:10],
        "related_searches": related_searches[:10],
    }


# ─── BING SEARCH SCRAPER (fallback) ───────────────────────────────────────────

async def scrape_bing(page: Page, keyword: str) -> dict:
    """Bing search fallback — much lower bot detection than Google."""
    url = f"https://www.bing.com/search?q={keyword.replace(' ', '+')}&count=10"
    results = []
    paa = []
    related = []

    try:
        await page.add_init_script(
            "Object.defineProperty(navigator, 'webdriver', {get: () => undefined});"
        )
        await page.goto(url, wait_until="domcontentloaded", timeout=25000)
        await page.wait_for_timeout(2000)

        html = await page.content()
        soup = BeautifulSoup(html, "html.parser")

        # Organic results: Bing wraps results in <li class="b_algo">
        for li in soup.select("li.b_algo")[:MAX_SERP_RESULTS]:
            h2 = li.find("h2")
            a = h2.find("a") if h2 else None
            snippet_el = li.select_one(".b_caption p, p")
            if a and h2:
                href = a.get("href", "")
                title = h2.get_text(strip=True)
                snippet = snippet_el.get_text(strip=True) if snippet_el else ""
                if href.startswith("http") and "bing.com" not in href:
                    results.append({"title": title, "url": href, "snippet": snippet})

        # People Also Ask equivalent on Bing
        for q_el in soup.select(".b_rs a, .b_rrsr a"):
            text = q_el.get_text(strip=True)
            if text and len(text) > 10:
                paa.append(text)

        # Related searches
        for rel_el in soup.select(".b_rs li a, .b_rrsr li"):
            text = rel_el.get_text(strip=True)
            if text:
                related.append(text)

        logger.info(f"[Bing] '{keyword}': {len(results)} results, {len(paa)} PAA")
    except Exception as e:
        logger.warning(f"[Bing] Error for '{keyword}': {e}")

    return {"results": results[:MAX_SERP_RESULTS], "paa": paa[:8], "related_searches": related[:8]}


# ─── YOUTUBE SCRAPER ───────────────────────────────────────────────────────────

async def scrape_youtube(page: Page, keyword: str) -> dict:
    """Scrape YouTube search results for video signals and hooks."""
    url = f"https://www.youtube.com/results?search_query={keyword.replace(' ', '+')}"
    logger.info(f"[YouTube] Searching: {keyword}")

    videos = []

    try:
        await page.goto(url, wait_until="domcontentloaded", timeout=30000)
        await page.wait_for_timeout(3000)

        # Scroll to load more results
        for _ in range(2):
            await page.keyboard.press("End")
            await page.wait_for_timeout(1500)

        html = await page.content()
        soup = BeautifulSoup(html, "html.parser")

        # Extract JSON data embedded in page
        scripts = soup.find_all("script")
        yt_data = None
        for script in scripts:
            if script.string and "ytInitialData" in str(script.string):
                match = re.search(r"var ytInitialData\s*=\s*(\{.+?\});\s*</script>", str(script.string), re.DOTALL)
                if match:
                    try:
                        yt_data = json.loads(match.group(1))
                        break
                    except json.JSONDecodeError:
                        pass

        if yt_data:
            videos = _parse_youtube_json(yt_data)
        else:
            # Fallback: DOM scraping
            for renderer in soup.select("ytd-video-renderer, ytd-compact-video-renderer"):
                title_el = renderer.select_one("#video-title")
                meta_el = renderer.select_one("#metadata-line")
                channel_el = renderer.select_one("ytd-channel-name")

                if title_el:
                    title = title_el.get_text(strip=True)
                    meta = meta_el.get_text(strip=True) if meta_el else ""
                    channel = channel_el.get_text(strip=True) if channel_el else ""
                    views_match = re.search(r"([\d,.]+[KMB]?\s*views?)", meta, re.IGNORECASE)
                    videos.append({
                        "title": title,
                        "views_raw": views_match.group(1) if views_match else "",
                        "channel": channel,
                        "hooks": _extract_hooks(title),
                    })

    except Exception as e:
        logger.warning(f"[YouTube] Error for '{keyword}': {e}")

    logger.info(f"[YouTube] '{keyword}': {len(videos)} videos")
    return {
        "keyword": keyword,
        "videos": videos[:MAX_YOUTUBE_RESULTS],
    }


def _parse_youtube_json(data: dict) -> list[dict]:
    """Parse ytInitialData JSON to extract video metadata."""
    videos = []
    try:
        sections = (
            data.get("contents", {})
            .get("twoColumnSearchResultsRenderer", {})
            .get("primaryContents", {})
            .get("sectionListRenderer", {})
            .get("contents", [])
        )
        for section in sections:
            items = (
                section.get("itemSectionRenderer", {})
                .get("contents", [])
            )
            for item in items:
                vr = item.get("videoRenderer", {})
                if not vr:
                    continue
                title = "".join(
                    r.get("text", "") for r in
                    vr.get("title", {}).get("runs", [])
                )
                view_count = vr.get("viewCountText", {}).get("simpleText", "")
                channel = "".join(
                    r.get("text", "") for r in
                    vr.get("ownerText", {}).get("runs", [])
                )
                published = vr.get("publishedTimeText", {}).get("simpleText", "")

                if title:
                    videos.append({
                        "title": title,
                        "views_raw": view_count,
                        "channel": channel,
                        "published": published,
                        "hooks": _extract_hooks(title),
                    })
    except Exception:
        pass
    return videos


def _extract_hooks(title: str) -> list[str]:
    """Extract hook patterns from a video title."""
    hooks = []
    patterns = [
        r"how (to|i|we)\s.+",
        r"why .+",
        r"\d+\s+(ways?|tips?|tricks?|steps?|secrets?|mistakes?|reasons?).+",
        r"the (best|ultimate|complete|only).+",
        r"(stop|avoid|never|don't).+",
    ]
    for pat in patterns:
        if re.search(pat, title.lower()):
            hooks.append(title)
            break
    return hooks


# ─── REDDIT SCRAPER ────────────────────────────────────────────────────────────

async def scrape_reddit(page: Page, keyword: str) -> dict:
    """Scrape Reddit for posts, upvotes, and audience pain points."""
    url = f"https://www.reddit.com/search/?q={keyword.replace(' ', '+')}&type=post&sort=relevance"
    logger.info(f"[Reddit] Searching: {keyword}")

    posts = []

    try:
        await page.goto(url, wait_until="domcontentloaded", timeout=30000)
        await page.wait_for_timeout(3000)

        # Scroll for more posts
        for _ in range(3):
            await page.keyboard.press("End")
            await page.wait_for_timeout(1500)

        html = await page.content()
        soup = BeautifulSoup(html, "html.parser")

        # Try new Reddit layout
        post_elements = soup.select(
            "shreddit-post, article[data-testid='post-container'], div[data-testid='post-container']"
        )

        if not post_elements:
            # Old Reddit fallback
            post_elements = soup.select(".thing.link")

        for post_el in post_elements[:MAX_REDDIT_POSTS]:
            post_data = _parse_reddit_post(post_el)
            if post_data.get("title"):
                posts.append(post_data)

        # If still empty, try JSON API
        if not posts:
            posts = await _scrape_reddit_json(page, keyword)

    except Exception as e:
        logger.warning(f"[Reddit] Error for '{keyword}': {e}")

    logger.info(f"[Reddit] '{keyword}': {len(posts)} posts")
    return {
        "keyword": keyword,
        "posts": posts[:MAX_REDDIT_POSTS],
    }


def _parse_reddit_post(el) -> dict:
    """Extract data from a Reddit post element."""
    # shreddit-post attributes
    title = el.get("post-title", "") or el.get("aria-label", "")
    upvotes = el.get("score", "0")
    subreddit = el.get("subreddit-prefixed-name", "")
    comment_count = el.get("comment-count", "0")

    # Fallback to text content
    if not title:
        title_el = el.select_one("h1, h2, h3, [data-click-id='text'] a, .title a")
        title = title_el.get_text(strip=True) if title_el else ""

    if not upvotes or upvotes == "0":
        score_el = el.select_one("[data-testid='vote-score'], .score")
        upvotes = score_el.get_text(strip=True) if score_el else "0"

    return {
        "title": title,
        "subreddit": subreddit,
        "upvotes": str(upvotes),
        "comments_count": str(comment_count),
        "top_comments": [],  # Comments fetched in deep analysis if needed
        "pain_points": _extract_pain_points(title),
    }


async def _scrape_reddit_json(page: Page, keyword: str) -> list[dict]:
    """Fallback: use Reddit's JSON API endpoint."""
    posts = []
    try:
        url = f"https://www.reddit.com/search.json?q={keyword.replace(' ', '+')}&sort=relevance&limit=20"
        await page.goto(url, wait_until="domcontentloaded", timeout=20000)
        content = await page.content()
        # Extract JSON from pre tag
        soup = BeautifulSoup(content, "html.parser")
        pre = soup.find("pre")
        if pre:
            data = json.loads(pre.get_text())
            for child in data.get("data", {}).get("children", []):
                d = child.get("data", {})
                posts.append({
                    "title": d.get("title", ""),
                    "subreddit": d.get("subreddit_name_prefixed", ""),
                    "upvotes": str(d.get("score", 0)),
                    "comments_count": str(d.get("num_comments", 0)),
                    "top_comments": [],
                    "pain_points": _extract_pain_points(d.get("title", "")),
                })
    except Exception as e:
        logger.warning(f"[Reddit JSON fallback] Error: {e}")
    return posts


def _extract_pain_points(text: str) -> list[str]:
    """Identify pain-point language in post titles."""
    pain_patterns = [
        "struggle", "problem", "issue", "help", "how do i", "how to",
        "best way", "can't", "cannot", "failing", "not working", "frustrated",
        "confused", "lost", "overwhelmed", "hate", "avoid", "mistakes",
    ]
    found = []
    text_lower = text.lower()
    for pat in pain_patterns:
        if pat in text_lower:
            found.append(text)
            break
    return found


# ─── PARALLEL RESEARCH RUNNER ──────────────────────────────────────────────────

async def research_single_query(browser, keyword: str) -> dict:
    """Run Google (via SerpAPI) + YouTube + Reddit research for one keyword."""
    context = await browser.new_context(
        user_agent=HEADERS["user_agent"],
        viewport={"width": 1280, "height": 800},
        locale="en-US",
        timezone_id="Asia/Kolkata",
        extra_http_headers={
            "Accept-Language": "en-US,en;q=0.9",
            "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
        },
    )

    y_page = await context.new_page()
    r_page = await context.new_page()

    # ── Google via SerpAPI (no bot detection, structured JSON) ──────────
    if serpapi_configured():
        loop = asyncio.get_event_loop()
        google_data = await loop.run_in_executor(None, serpapi_search, keyword)
        logger.info(
            f"[SerpAPI] '{keyword}': {len(google_data.get('results', []))} results, "
            f"{len(google_data.get('paa', []))} PAA"
        )
    else:
        # Fallback to headless scraping if SerpAPI not configured
        g_page = await context.new_page()
        google_data = await scrape_google(g_page, keyword)
        await g_page.close()

    # ── YouTube + Reddit run in parallel via browser ─────────────────────
    youtube_task = scrape_youtube(y_page, keyword)
    reddit_task = scrape_reddit(r_page, keyword)
    youtube_data, reddit_data = await asyncio.gather(youtube_task, reddit_task)

    await context.close()

    # Calculate aggregate signals
    total_yt_views = _sum_views(youtube_data.get("videos", []))
    avg_reddit_upvotes = _avg_upvotes(reddit_data.get("posts", []))
    all_pain_points = []
    for post in reddit_data.get("posts", []):
        all_pain_points.extend(post.get("pain_points", []))

    yt_hooks = []
    for vid in youtube_data.get("videos", []):
        yt_hooks.extend(vid.get("hooks", []))

    return {
        "keyword": keyword,
        "source_signals": {
            "google": {
                "results_count": len(google_data.get("results", [])),
                "paa_count": len(google_data.get("paa", [])),
                "related_searches": google_data.get("related_searches", []),
                "top_results": google_data.get("results", []),
                "paa": google_data.get("paa", []),
            },
            "youtube": {
                "video_count": len(youtube_data.get("videos", [])),
                "total_views_estimate": total_yt_views,
                "hooks": yt_hooks[:10],
                "videos": youtube_data.get("videos", []),
            },
            "reddit": {
                "post_count": len(reddit_data.get("posts", [])),
                "avg_upvotes": avg_reddit_upvotes,
                "pain_points": list(set(all_pain_points))[:15],
                "posts": reddit_data.get("posts", []),
            },
        },
        "audience_language_examples": all_pain_points[:10],
    }


def _sum_views(videos: list[dict]) -> int:
    total = 0
    for v in videos:
        raw = v.get("views_raw", "")
        num_match = re.search(r"([\d,]+)", raw.replace(",", ""))
        if num_match:
            try:
                n = int(num_match.group(1))
                if "M" in raw or "m" in raw:
                    n *= 1_000_000
                elif "K" in raw or "k" in raw:
                    n *= 1_000
                total += n
            except ValueError:
                pass
    return total


def _avg_upvotes(posts: list[dict]) -> float:
    upvotes = []
    for p in posts:
        raw = p.get("upvotes", "0")
        raw = re.sub(r"[^\d]", "", str(raw))
        if raw.isdigit():
            upvotes.append(int(raw))
    return round(sum(upvotes) / len(upvotes), 1) if upvotes else 0.0


# ─── MAIN PHASE 2 RUNNER ───────────────────────────────────────────────────────

async def run_phase2(seed_queries: list[str]) -> list[dict]:
    """
    Research all seed queries in parallel batches.
    Returns list of keyword_candidate dicts.
    """
    logger.info(f"=== PHASE 2: Keyword Research for {len(seed_queries)} seed queries ===")

    keyword_candidates = []
    batch_size = 3  # Run 3 queries in parallel to avoid rate limits

    async with async_playwright() as pw:
        browser = await pw.chromium.launch(
            headless=True,
            args=[
                "--disable-blink-features=AutomationControlled",
                "--disable-dev-shm-usage",
                "--no-sandbox",
                "--disable-setuid-sandbox",
                "--window-size=1280,800",
                "--lang=en-US,en",
            ],
        )

        for i in range(0, len(seed_queries), batch_size):
            batch = seed_queries[i:i + batch_size]
            logger.info(f"Processing batch {i//batch_size + 1}: {batch}")

            tasks = [research_single_query(browser, kw) for kw in batch]
            results = await asyncio.gather(*tasks, return_exceptions=True)

            for res in results:
                if isinstance(res, Exception):
                    logger.error(f"Error in batch: {res}")
                else:
                    keyword_candidates.append(res)

            # Polite delay between batches
            if i + batch_size < len(seed_queries):
                await asyncio.sleep(3)

        await browser.close()

    # Save results
    out_path = os.path.join(
        os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))),
        "output", "phase2_result.json"
    )
    with open(out_path, "w", encoding="utf-8") as f:
        json.dump(keyword_candidates, f, indent=2, ensure_ascii=False)

    logger.info(f"Phase 2 complete. {len(keyword_candidates)} candidates saved to {out_path}")
    return keyword_candidates

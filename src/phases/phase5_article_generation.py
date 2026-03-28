"""
PHASE 5: Article Generation via Claude API
- Uses the content brief from Phase 4
- Writes a full 2000-2500 word SEO article
- Generates metadata (titles, descriptions, image prompt)
- Outputs structured JSON with article body in Markdown
"""

import json
import os
import re

import anthropic

import sys
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
from config.settings import (
    CLAUDE_MODEL, BRAND_PREFERENCES, MIN_WORD_COUNT, TARGET_WORD_COUNT, WEBSITE_URL
)
from src.logger import get_logger

logger = get_logger("phase5")

client = anthropic.Anthropic()  # Uses ANTHROPIC_API_KEY env var


# ─── PROMPT BUILDER ────────────────────────────────────────────────────────────

def build_article_prompt(brief: dict, brand_profile: dict) -> str:
    """Construct the full article generation prompt from the brief."""

    outline_text = ""
    for section in brief.get("outline", []):
        indent = "  " if section["type"] == "H3" else ""
        outline_text += (
            f"{indent}### {section['heading']}\n"
            f"{indent}Instructions: {section['instructions']}\n"
            f"{indent}Target words: {section['word_count_target']}\n\n"
        )

    reddit_pain_text = ""
    for rp in brief.get("reddit_pain_points", [])[:4]:
        reddit_pain_text += (
            f"- Pain point: {rp['pain_point'][:150]}\n"
            f"  Place in: {rp['placement']} | Address by: {rp['how_to_address']}\n"
        )

    hooks_text = "\n".join(f"- {h}" for h in brief.get("youtube_hooks", [])[:3])

    internal_links_text = ""
    for link in brief.get("internal_links", []):
        internal_links_text += f"- [{link['anchor']}]({link['target_url']})\n"

    faq_sources = "\n".join(f"- {q}" for q in brief.get("faq_sources", [])[:8])

    brand = BRAND_PREFERENCES
    tone = brand.get("tone", "professional yet approachable")
    audience = ", ".join(brand.get("audience", ["professionals"]))
    products = ", ".join(brand.get("products", []))
    usp = brand.get("usp", "")
    niche = brand.get("niche", "")

    prompt = f"""You are an expert SEO content writer specializing in {niche}.
Write a complete, publication-ready blog article optimized for the keyword: "{brief['keyword']}"

## BRAND CONTEXT
- Tone of voice: {tone}
- Primary audience: {audience}
- Products/services: {products}
- USP: {usp}
- Website: {WEBSITE_URL}

## CONTENT BRIEF

**Primary Keyword:** {brief['keyword']}
**Search Intent:** {brief.get('intent', 'informational')}
**Suggested Title:** {brief.get('title', '')}
**Target Word Count:** {TARGET_WORD_COUNT} words (minimum {MIN_WORD_COUNT})

### MANDATORY Subtopics (MUST cover all):
{chr(10).join(f"- {t}" for t in brief.get('mandatory_subtopics', []))}

### DIFFERENTIATOR Subtopics (cover at least 2):
{chr(10).join(f"- {t}" for t in brief.get('differentiator_subtopics', []))}

### GAP Opportunities (cover at least 1 for competitive edge):
{chr(10).join(f"- {t}" for t in brief.get('gap_subtopics', []))}

### CONTENT OUTLINE (follow this structure):
{outline_text}

### REDDIT PAIN POINTS (use real audience language):
{reddit_pain_text}

### YOUTUBE HOOKS TO ADAPT (for intro framing):
{hooks_text}

### INTERNAL LINKS (insert naturally using anchor text):
{internal_links_text if internal_links_text else "No internal links available."}

### FAQ QUESTIONS TO ANSWER (based on PAA + Reddit):
{faq_sources}

## WRITING RULES
1. Write in {tone} voice for {audience}
2. Content balance: 60% educational, 25% brand perspective, 15% ecosystem mentions
3. Keep paragraphs to 2-3 sentences maximum
4. Use bullet points for lists of 3+ items
5. Bold key terms on first use
6. Short sentences. Active voice. No passive voice where avoidable.
7. NO clickbait. NO fluff. Every sentence must add value.
8. Use E-E-A-T principles:
   - Experience: include real examples or scenarios
   - Expertise: demonstrate deep topic knowledge
   - Authoritativeness: reference data/statistics where relevant (can be approximate)
   - Trustworthiness: be honest about trade-offs and limitations
9. DO NOT copy or paraphrase Reddit posts directly — use them for insight only
10. DO NOT invent specific statistics — use phrases like "studies show" or "industry data suggests"
11. Include a Table of Contents after the intro if article is 2000+ words
12. End with a clear but soft CTA connecting back to the brand's products
13. ABSOLUTELY NO Markdown anchor IDs like {#some-heading} anywhere. Google Docs handles its own heading anchors — never add {#...} to headings or anywhere else.
14. ABSOLUTELY NO EM DASHES (—) anywhere in the output. This is a hard rule with zero exceptions.
    This applies to: title, intro, body, headings, bullet points, FAQs, meta titles, meta descriptions, image prompt — everywhere.
    Instead use:
    - A comma or semicolon for a pause within a sentence
    - A colon to introduce a list or explanation
    - Parentheses for an aside or clarification
    - Two separate sentences when connecting independent thoughts
    - "which", "and", or "but" to restructure if needed

## OUTPUT FORMAT
Use this EXACT two-section format. Do NOT wrap in JSON — use these tags as delimiters:

<ARTICLE>
# Article Title Here

Full article body in Markdown. Use ## for H2, ### for H3.
Include all sections, FAQ, and Conclusion here.
Write everything between these tags exactly as it should appear.
</ARTICLE>

<METADATA>
ARTICLE_TITLE: The final article title (same as H1 above)
META_TITLE_1: Option 1 under 60 chars
META_TITLE_2: Option 2 under 60 chars
META_DESC_1: Option 1 exactly 150-160 chars with value proposition and soft CTA
META_DESC_2: Option 2 exactly 150-160 chars alternative angle
IMAGE_PROMPT: Detailed prompt for DALL-E/Midjourney (1 line)
FAQ_1_Q: First FAQ question
FAQ_1_A: First FAQ answer
FAQ_2_Q: Second FAQ question
FAQ_2_A: Second FAQ answer
FAQ_3_Q: Third FAQ question
FAQ_3_A: Third FAQ answer
FAQ_4_Q: Fourth FAQ question
FAQ_4_A: Fourth FAQ answer
FAQ_5_Q: Fifth FAQ question
FAQ_5_A: Fifth FAQ answer
FAQ_6_Q: Sixth FAQ question
FAQ_6_A: Sixth FAQ answer
</METADATA>

The article body must include:
- # H1 title at top
- ## H2 sections, ### H3 subsections
- FAQ section embedded in the article body with **Q:** and **A:** formatting
- Conclusion section
- All mandatory subtopics covered

Begin writing now."""

    return prompt


# ─── ARTICLE GENERATOR ─────────────────────────────────────────────────────────

def generate_article(brief: dict, brand_profile: dict) -> dict:
    """
    Call Claude API to generate the full article.
    Returns structured article JSON.
    """
    logger.info(f"=== PHASE 5: Generating article for keyword: '{brief.get('keyword')}' ===")

    prompt = build_article_prompt(brief, brand_profile)

    logger.info(f"Calling Claude ({CLAUDE_MODEL}) for article generation...")

    try:
        response = client.messages.create(
            model=CLAUDE_MODEL,
            max_tokens=8192,
            messages=[
                {
                    "role": "user",
                    "content": prompt,
                }
            ],
        )

        raw_text = response.content[0].text.strip()
        article_data = _parse_tagged_response(raw_text)

        logger.info(f"Article generated: '{article_data.get('article_title')}' "
                    f"({article_data.get('word_count', 'unknown')} words)")
        return article_data

    except anthropic.APIError as e:
        logger.error(f"Claude API error: {e}")
        raise


def _parse_tagged_response(raw_text: str) -> dict:
    """
    Parse the <ARTICLE>...</ARTICLE> and <METADATA>...</METADATA> tagged response.
    This avoids all JSON escaping issues with long markdown content.
    """
    # Extract article body
    article_match = re.search(r"<ARTICLE>([\s\S]+?)</ARTICLE>", raw_text)
    article_body = article_match.group(1).strip() if article_match else raw_text

    # Extract metadata block
    meta_match = re.search(r"<METADATA>([\s\S]+?)</METADATA>", raw_text)
    meta_block = meta_match.group(1).strip() if meta_match else ""

    def get_meta(key: str) -> str:
        m = re.search(rf"^{key}:\s*(.+)$", meta_block, re.MULTILINE)
        return m.group(1).strip() if m else ""

    # Extract FAQ pairs
    faq = []
    for i in range(1, 10):
        q = get_meta(f"FAQ_{i}_Q")
        a = get_meta(f"FAQ_{i}_A")
        if q and a:
            faq.append({"question": q, "answer": a})

    # Extract H1 title from article body as fallback
    h1_match = re.search(r"^#\s+(.+)$", article_body, re.MULTILINE)
    article_title = (
        get_meta("ARTICLE_TITLE")
        or (h1_match.group(1).strip() if h1_match else "Untitled Article")
    )

    word_count = len(article_body.split())

    return {
        "article_title": article_title,
        "article_body_markdown": article_body,
        "faq": faq,
        "word_count": word_count,
        "meta_titles": [
            get_meta("META_TITLE_1"),
            get_meta("META_TITLE_2"),
        ],
        "meta_descriptions": [
            get_meta("META_DESC_1"),
            get_meta("META_DESC_2"),
        ],
        "image_prompt": get_meta("IMAGE_PROMPT"),
    }


def validate_article(article_data: dict, brief: dict) -> list[str]:
    """
    Validate article meets requirements. Returns list of warnings.
    """
    warnings = []
    body = article_data.get("article_body_markdown", "")
    word_count = len(body.split())

    if word_count < MIN_WORD_COUNT:
        warnings.append(f"Word count too low: {word_count} (minimum {MIN_WORD_COUNT})")

    mandatory = brief.get("mandatory_subtopics", [])
    for topic in mandatory:
        # Check if key words from topic appear in the article
        key_words = [w for w in topic.split() if len(w) > 4]
        if key_words and not any(kw.lower() in body.lower() for kw in key_words):
            warnings.append(f"Mandatory subtopic may be missing: '{topic}'")

    if "## " not in body:
        warnings.append("No H2 headings found in article body")

    if len(article_data.get("faq", [])) < 3:
        warnings.append(f"Only {len(article_data.get('faq', []))} FAQ items (recommend 5+)")

    if "—" in body:
        count = body.count("—")
        warnings.append(f"Em dash found in article body ({count} occurrences) — must be removed")

    meta_titles = article_data.get("meta_titles", [])
    for i, mt in enumerate(meta_titles):
        if len(mt) > 60:
            warnings.append(f"Meta title {i+1} is too long: {len(mt)} chars (max 60)")

    meta_descs = article_data.get("meta_descriptions", [])
    for i, md in enumerate(meta_descs):
        if len(md) < 140 or len(md) > 165:
            warnings.append(f"Meta description {i+1} length: {len(md)} chars (recommend 150-160)")

    return warnings


# ─── MAIN PHASE 5 RUNNER ───────────────────────────────────────────────────────

def run_phase5(brief: dict, brand_profile: dict) -> dict:
    """
    Generate article, validate it, save to output.
    Returns article data dict.
    """
    article_data = generate_article(brief, brand_profile)

    # Validate
    warnings = validate_article(article_data, brief)
    if warnings:
        logger.warning(f"Article validation warnings:")
        for w in warnings:
            logger.warning(f"  - {w}")

    article_data["validation_warnings"] = warnings
    article_data["keyword"] = brief.get("keyword", "")
    article_data["intent"] = brief.get("intent", "informational")
    article_data["runner_up_keywords"] = brief.get("runner_up_keywords", [])
    article_data["internal_links"] = brief.get("internal_links", [])

    # Save
    out_path = os.path.join(
        os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))),
        "output", "phase5_article.json"
    )
    with open(out_path, "w", encoding="utf-8") as f:
        json.dump(article_data, f, indent=2, ensure_ascii=False)

    logger.info(f"Phase 5 complete. Article saved to {out_path}")
    return article_data

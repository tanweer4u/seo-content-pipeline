"""
PHASE 6: Create Google Doc & Update Tracker Sheet
- Creates a formatted Google Doc with full article content
- Inserts metadata section at the end
- Updates the Google Sheet tracker with doc link and status
- Returns summary to user
"""

import json
import os
import re
from datetime import datetime

import sys
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
from config.settings import GOOGLE_SHEETS_ID, GOOGLE_DOCS_FOLDER_ID
from src.google_auth import get_docs_service, get_sheets_service, get_drive_service
from src.image_inserter import insert_hero_image
from src.logger import get_logger

logger = get_logger("phase6")

SHEET_NAME = "SEO Tracker"


# ─── GOOGLE DOCS BUILDER ───────────────────────────────────────────────────────

def create_google_doc(article_data: dict, keyword: str, run_date: str) -> str:
    """
    Create a Google Doc with formatted article content.
    Returns the doc URL.
    """
    docs_service = get_docs_service()
    drive_service = get_drive_service()

    doc_title = f"{keyword.title()} - {run_date} - Draft"

    # Create the document
    doc_body = {"title": doc_title}
    doc = docs_service.documents().create(body=doc_body).execute()
    doc_id = doc["documentId"]

    # Move to specified folder (requires Drive API — skip gracefully if not enabled)
    if GOOGLE_DOCS_FOLDER_ID and GOOGLE_DOCS_FOLDER_ID != "YOUR_FOLDER_ID_HERE":
        try:
            drive_service.files().update(
                fileId=doc_id,
                addParents=GOOGLE_DOCS_FOLDER_ID,
                removeParents="root",
                fields="id, parents",
            ).execute()
            logger.info(f"Moved doc to folder: {GOOGLE_DOCS_FOLDER_ID}")
        except Exception as drive_err:
            logger.warning(
                f"Could not move doc to Drive folder (Drive API may not be enabled): {drive_err}. "
                f"Doc saved to root Drive instead."
            )

    logger.info(f"Created Google Doc: {doc_id}")

    # Build content requests
    requests = _build_doc_requests(article_data, keyword, run_date)

    # Apply formatting in batches (Docs API limit)
    batch_size = 50
    for i in range(0, len(requests), batch_size):
        batch = requests[i:i + batch_size]
        docs_service.documents().batchUpdate(
            documentId=doc_id,
            body={"requests": batch},
        ).execute()

    doc_url = f"https://docs.google.com/document/d/{doc_id}/edit"
    logger.info(f"Google Doc ready: {doc_url}")
    return doc_url


def _parse_inline(text: str) -> list[dict]:
    """
    Parse a line of text into [{text, bold}] segments.
    Strips italic (*x*), links ([x](y)), code (`x`), anchor IDs ({#x}).
    Converts **x** into bold=True segments.
    """
    text = re.sub(r'\s*\{#[^}]+\}', '', text)           # strip anchor IDs
    text = re.sub(r'\[([^\]]+)\]\([^)]+\)', r'\1', text) # [text](url) → text
    text = re.sub(r'`([^`]+)`', r'\1', text)             # `code` → code
    text = re.sub(r'(?<!\*)\*(?!\*)(.+?)(?<!\*)\*(?!\*)', r'\1', text)  # *italic* → text

    parts: list[dict] = []
    last = 0
    for m in re.finditer(r'\*\*(.+?)\*\*', text):
        if m.start() > last:
            parts.append({"text": text[last:m.start()], "bold": False})
        parts.append({"text": m.group(1), "bold": True})
        last = m.end()
    if last < len(text):
        parts.append({"text": text[last:], "bold": False})
    return parts or [{"text": text, "bold": False}]


def _parse_markdown_to_segments(markdown: str) -> list[dict]:
    """Convert Markdown body to structured segments for Docs API insertion."""
    segments = []
    for line in markdown.split("\n"):
        s = line.strip()
        if not s or s == '---' or s == '***' or s == '___':
            continue  # skip blank lines and horizontal rules

        if s.startswith("# "):
            raw = re.sub(r'\s*\{#[^}]+\}', '', s[2:]).strip()
            segments.append({"type": "h1", "inline": _parse_inline(raw)})
        elif s.startswith("## "):
            raw = re.sub(r'\s*\{#[^}]+\}', '', s[3:]).strip()
            segments.append({"type": "h2", "inline": _parse_inline(raw)})
        elif s.startswith("### "):
            raw = re.sub(r'\s*\{#[^}]+\}', '', s[4:]).strip()
            segments.append({"type": "h3", "inline": _parse_inline(raw)})
        elif s.startswith(("- ", "* ", "• ")):
            raw = s[2:].strip()
            segments.append({"type": "bullet", "inline": _parse_inline(raw)})
        elif re.match(r"^\d+\.\s", s):
            m = re.match(r"^\d+\.\s(.+)", s)
            raw = m.group(1) if m else s
            # ToC entries ([text](#anchor)) → skip entirely
            if re.match(r'^\[.+\]\(#', raw):
                continue
            segments.append({"type": "numbered", "inline": _parse_inline(raw)})
        else:
            segments.append({"type": "para", "inline": _parse_inline(s)})

    return segments


def _build_doc_requests(article_data: dict, keyword: str, run_date: str) -> list[dict]:
    """Build the list of Docs API batchUpdate requests to insert formatted content."""
    requests = []
    current_index = 1

    def ins(text: str, idx: int) -> dict:
        return {"insertText": {"location": {"index": idx}, "text": text}}

    def set_para_style(start: int, end: int, named_style: str,
                       space_above: int = 0, space_below: int = 0) -> dict:
        ps: dict = {"namedStyleType": named_style}
        fields = "namedStyleType"
        if space_above:
            ps["spaceAbove"] = {"magnitude": space_above, "unit": "PT"}
            fields += ",spaceAbove"
        if space_below:
            ps["spaceBelow"] = {"magnitude": space_below, "unit": "PT"}
            fields += ",spaceBelow"
        return {
            "updateParagraphStyle": {
                "range": {"startIndex": start, "endIndex": end},
                "paragraphStyle": ps,
                "fields": fields,
            }
        }

    def set_bold(start: int, end: int) -> dict:
        return {
            "updateTextStyle": {
                "range": {"startIndex": start, "endIndex": end},
                "textStyle": {"bold": True},
                "fields": "bold",
            }
        }

    def apply_inline_bold(inline: list[dict], base: int) -> None:
        idx = base
        for part in inline:
            end = idx + len(part["text"])
            if part.get("bold") and part["text"].strip():
                requests.append(set_bold(idx, end))
            idx = end

    markdown = article_data.get("article_body_markdown", "")
    segments = _parse_markdown_to_segments(markdown)

    bullet_ranges: list[dict] = []  # collect for createParagraphBullets at end

    for seg in segments:
        inline = seg["inline"]
        full_text = "".join(p["text"] for p in inline) + "\n"
        seg_type = seg["type"]

        requests.append(ins(full_text, current_index))
        start = current_index
        end = current_index + len(full_text)

        if seg_type == "h1":
            requests.append(set_para_style(start, end, "HEADING_1", space_below=8))
        elif seg_type == "h2":
            requests.append(set_para_style(start, end, "HEADING_2", space_above=16, space_below=4))
        elif seg_type == "h3":
            requests.append(set_para_style(start, end, "HEADING_3", space_above=10, space_below=4))
        elif seg_type in ("bullet", "numbered"):
            requests.append(set_para_style(start, end, "NORMAL_TEXT", space_below=4))
            apply_inline_bold(inline, start)
            bullet_ranges.append({"startIndex": start, "endIndex": end - 1})
        else:  # para
            requests.append(set_para_style(start, end, "NORMAL_TEXT", space_below=8))
            apply_inline_bold(inline, start)

        current_index = end

    # Apply real Google Docs bullet formatting to all bullet paragraphs.
    # Group consecutive bullets so they form a single list visually.
    if bullet_ranges:
        groups: list[dict] = []
        g = dict(bullet_ranges[0])
        for br in bullet_ranges[1:]:
            if br["startIndex"] <= g["endIndex"] + 10:
                g["endIndex"] = br["endIndex"]
            else:
                groups.append(g)
                g = dict(br)
        groups.append(g)
        for grp in groups:
            requests.append({
                "createParagraphBullets": {
                    "range": grp,
                    "bulletPreset": "BULLET_DISC_CIRCLE_SQUARE",
                }
            })

    # ── METADATA SECTION ──────────────────────────────────────────────────────
    meta_sep = "\n━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━\nMETADATA\n━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━\n"
    requests.append(ins(meta_sep, current_index))
    current_index += len(meta_sep)

    meta_titles = article_data.get("meta_titles", [])
    if meta_titles:
        t = "META TITLES:\n" + "".join(f"  Option {i+1}: {mt}\n" for i, mt in enumerate(meta_titles))
        requests.append(ins(t, current_index))
        current_index += len(t)

    meta_descs = article_data.get("meta_descriptions", [])
    if meta_descs:
        t = "\nMETA DESCRIPTIONS:\n" + "".join(f"  Option {i+1}: {md}\n" for i, md in enumerate(meta_descs))
        requests.append(ins(t, current_index))
        current_index += len(t)

    img_prompt = article_data.get("image_prompt", "")
    if img_prompt:
        t = f"\nIMAGE PROMPT:\n{img_prompt}\n"
        requests.append(ins(t, current_index))
        current_index += len(t)

    int_links = article_data.get("internal_links", [])
    if int_links:
        t = "\nINTERNAL LINKS TO ADD:\n" + "".join(
            f"  - Anchor: '{l['anchor']}' -> {l['target_url']}\n" for l in int_links
        )
        requests.append(ins(t, current_index))
        current_index += len(t)

    runners = article_data.get("runner_up_keywords", [])
    if runners:
        t = "\nRUNNER-UP KEYWORDS:\n" + "".join(f"  {i+1}. {kw}\n" for i, kw in enumerate(runners))
        requests.append(ins(t, current_index))
        current_index += len(t)

    warnings = article_data.get("validation_warnings", [])
    if warnings:
        t = "\nVALIDATION NOTES:\n" + "".join(f"  ! {w}\n" for w in warnings)
        requests.append(ins(t, current_index))

    return requests


# ─── GOOGLE SHEETS UPDATER ─────────────────────────────────────────────────────

def update_tracker_sheet(
    run_date: str,
    keyword: str,
    doc_url: str,
    article_title: str,
    brief_summary: str,
) -> bool:
    """Update the weekly tracker sheet with final article data."""
    service = get_sheets_service()
    sheet_range = f"{SHEET_NAME}!A:G"

    try:
        result = (
            service.spreadsheets()
            .values()
            .get(spreadsheetId=GOOGLE_SHEETS_ID, range=sheet_range)
            .execute()
        )
        rows = result.get("values", [])

        # Find the row for this keyword (exact keyword match only)
        target_row = None
        for i, row in enumerate(rows[1:], start=2):  # Skip header, 1-indexed
            row_kw = row[1].strip().lower() if len(row) > 1 else ""
            if row_kw == keyword.lower():
                target_row = i
                break

        new_values = [run_date, keyword, rows[target_row - 1][2] if target_row else "informational",
                      article_title, doc_url, "draft_ready", brief_summary]

        if target_row:
            service.spreadsheets().values().update(
                spreadsheetId=GOOGLE_SHEETS_ID,
                range=f"{SHEET_NAME}!A{target_row}:G{target_row}",
                valueInputOption="RAW",
                body={"values": [new_values]},
            ).execute()
            logger.info(f"Updated row {target_row} in tracker sheet")
        else:
            service.spreadsheets().values().append(
                spreadsheetId=GOOGLE_SHEETS_ID,
                range=f"{SHEET_NAME}!A:G",
                valueInputOption="RAW",
                insertDataOption="INSERT_ROWS",
                body={"values": [new_values]},
            ).execute()
            logger.info("Appended new row to tracker sheet")

        return True

    except Exception as e:
        logger.error(f"Failed to update tracker sheet: {e}")
        return False


def generate_brief_summary(article_data: dict) -> str:
    """Generate a 1-2 sentence summary of what the article covers."""
    title = article_data.get("article_title", "")
    keyword = article_data.get("keyword", "")
    intent = article_data.get("intent", "informational")
    word_count = article_data.get("word_count", 0)
    faq_count = len(article_data.get("faq", []))

    return (
        f"A {word_count}-word {intent} article on '{keyword}' covering key subtopics, "
        f"{faq_count} FAQs, and SEO metadata. Title: {title}"
    )


# ─── MAIN PHASE 6 RUNNER ───────────────────────────────────────────────────────

def run_phase6(article_data: dict, run_date: str) -> dict:
    """
    Create Google Doc, update Sheet, return summary.
    Returns dict with doc_url and summary info.
    """
    logger.info("=== PHASE 6: Creating Google Doc & Updating Tracker ===")

    keyword = article_data.get("keyword", "unknown")
    article_title = article_data.get("article_title", "Draft Article")

    # Step 1: Create Google Doc
    logger.info("Creating Google Doc...")
    doc_url = create_google_doc(article_data, keyword, run_date)

    # Step 2: Insert hero image
    article_title = article_data.get("article_title", keyword)
    logger.info("Inserting hero image...")
    insert_hero_image(
        doc_id=doc_url.split("/d/")[1].split("/")[0],
        keyword=keyword,
        alt_text=article_title,
    )

    # Step 3: Generate brief summary
    brief_summary = generate_brief_summary(article_data)

    # Step 4: Update Tracker Sheet
    logger.info("Updating Google Sheet tracker...")
    sheet_updated = update_tracker_sheet(
        run_date=run_date,
        keyword=keyword,
        doc_url=doc_url,
        article_title=article_title,
        brief_summary=brief_summary,
    )

    result = {
        "doc_url": doc_url,
        "keyword": keyword,
        "article_title": article_title,
        "intent": article_data.get("intent", "informational"),
        "scores": article_data.get("scores", {}),
        "word_count": article_data.get("word_count", 0),
        "meta_titles": article_data.get("meta_titles", []),
        "meta_descriptions": article_data.get("meta_descriptions", []),
        "runner_up_keywords": article_data.get("runner_up_keywords", []),
        "sheet_updated": sheet_updated,
        "brief_summary": brief_summary,
        "validation_warnings": article_data.get("validation_warnings", []),
    }

    # Save
    out_path = os.path.join(
        os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))),
        "output", "phase6_result.json"
    )
    with open(out_path, "w", encoding="utf-8") as f:
        json.dump(result, f, indent=2, ensure_ascii=False)

    logger.info(f"Phase 6 complete. Doc: {doc_url}")
    return result

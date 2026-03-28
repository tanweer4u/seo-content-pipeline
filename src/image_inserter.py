"""
Image Inserter — fetches a relevant photo from Unsplash and inserts it
into a Google Doc right after the H1 title.

Usage:
    from src.image_inserter import insert_hero_image
    insert_hero_image(doc_id, keyword, alt_text)
"""

import sys
import os
import urllib.request
import urllib.parse
import json

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from config.settings import UNSPLASH_ACCESS_KEY
from src.google_auth import get_docs_service
from src.logger import get_logger

logger = get_logger("image_inserter")

# Image dimensions in the doc (points). 468pt = full text-width on a letter page.
IMG_WIDTH_PT = 468
IMG_HEIGHT_PT = 263  # ~16:9 ratio


def fetch_unsplash_image(query: str) -> dict | None:
    """
    Search Unsplash for the best landscape photo matching query.
    Returns dict with keys: url, alt_text, photographer, photo_page
    """
    params = urllib.parse.urlencode({
        "query": query,
        "per_page": 5,
        "orientation": "landscape",
        "content_filter": "high",
    })
    url = f"https://api.unsplash.com/search/photos?{params}"
    req = urllib.request.Request(url, headers={
        "Authorization": f"Client-ID {UNSPLASH_ACCESS_KEY}",
        "Accept-Version": "v1",
    })
    try:
        with urllib.request.urlopen(req, timeout=15) as resp:
            data = json.loads(resp.read())
        results = data.get("results", [])
        if not results:
            logger.warning(f"No Unsplash results for query: {query}")
            return None

        photo = results[0]
        # Optimized URL: 1200px wide, JPEG q75 — typically 80-150 KB
        # Google Docs API does not support WebP, so use jpg
        raw_url = photo["urls"]["raw"]
        optimized_url = f"{raw_url}&w=1200&q=75&fm=jpg&fit=crop&crop=entropy"

        return {
            "url": optimized_url,
            "alt_text": photo.get("alt_description") or query,
            "photographer": photo["user"]["name"],
            "photo_page": photo["links"]["html"],
        }
    except Exception as e:
        logger.error(f"Unsplash fetch failed: {e}")
        return None


def _find_after_title_index(doc: dict) -> int:
    """
    Return the document index immediately after the first paragraph (the H1 title).
    Falls back to index 1 (very start of body) if no paragraph found.
    """
    body = doc.get("body", {})
    content = body.get("content", [])

    for element in content:
        para = element.get("paragraph")
        if not para:
            continue
        style = para.get("paragraphStyle", {}).get("namedStyleType", "")
        # The H1 or the first normal paragraph — insert after it
        if style in ("HEADING_1", "NORMAL_TEXT", "TITLE"):
            end_idx = element.get("endIndex", 1)
            # endIndex includes the trailing newline; insert before it
            return max(end_idx - 1, 1)

    return 1  # fallback: very beginning


def insert_hero_image(doc_id: str, keyword: str, alt_text: str | None = None) -> bool:
    """
    Fetch a relevant image from Unsplash and insert it into the Google Doc
    right after the first paragraph (H1 title).
    Returns True on success.
    """
    logger.info(f"Fetching Unsplash image for: '{keyword}'")
    photo = fetch_unsplash_image(keyword)
    if not photo:
        # Fallback: try a simpler query
        simplified = keyword.split()[:3]
        photo = fetch_unsplash_image(" ".join(simplified))
    if not photo:
        logger.error("Could not fetch image from Unsplash. Skipping.")
        return False

    logger.info(f"Got image by {photo['photographer']}: {photo['photo_page']}")

    docs = get_docs_service()

    # Read doc to find insertion point
    doc = docs.documents().get(documentId=doc_id).execute()
    insert_idx = _find_after_title_index(doc)
    logger.info(f"Inserting image at doc index {insert_idx}")

    requests = [
        # 1. Insert the image
        {
            "insertInlineImage": {
                "uri": photo["url"],
                "location": {"index": insert_idx},
                "objectSize": {
                    "width":  {"magnitude": IMG_WIDTH_PT,  "unit": "PT"},
                    "height": {"magnitude": IMG_HEIGHT_PT, "unit": "PT"},
                },
            }
        },
    ]

    result = docs.documents().batchUpdate(
        documentId=doc_id,
        body={"requests": requests},
    ).execute()

    # Set alt text on the newly created inline object
    replies = result.get("replies", [])
    if replies and replies[0].get("insertInlineImage"):
        obj_id = replies[0]["insertInlineImage"].get("inlineObjectId")
        if obj_id:
            effective_alt = alt_text or photo["alt_text"] or keyword
            docs.documents().batchUpdate(
                documentId=doc_id,
                body={"requests": [{
                    "updateInlineImageAltText": {
                        "inlineObjectId": obj_id,
                        "title": keyword,
                        "description": effective_alt,
                    }
                }]},
            ).execute()
            logger.info(f"Alt text set: '{effective_alt}'")

    logger.info(f"Hero image inserted successfully into doc {doc_id}")
    return True

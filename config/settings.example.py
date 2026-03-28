"""
SEO Content Agent - Configuration Settings
Copy this file to config/settings.py and fill in your values.

Free APIs used (no cost):
  - Google Docs / Sheets / Drive  →  OAuth2, free
  - SerpAPI                       →  free tier at serpapi.com
  - Unsplash                      →  free tier at unsplash.com/developers
  - YouTube / Reddit scraping     →  Playwright, no API key needed

Only paid component:
  - Anthropic API key             →  set as ANTHROPIC_API_KEY env var
"""

# ─── SITE CONFIGURATION ────────────────────────────────────────────────────────
WEBSITE_URL = "https://www.yourwebsite.com"
BLOG_URL = "https://www.yourwebsite.com/blog"

# ─── GOOGLE API IDs ────────────────────────────────────────────────────────────
# Create a Google Sheet and paste its ID here (from the URL)
GOOGLE_SHEETS_ID = "YOUR_GOOGLE_SHEETS_ID"
# Create a Google Drive folder and paste its ID here (from the URL)
GOOGLE_DOCS_FOLDER_ID = "YOUR_GOOGLE_DRIVE_FOLDER_ID"

# ─── BRAND PREFERENCES ─────────────────────────────────────────────────────────
BRAND_PREFERENCES = {
    "tone": "inspiring, adventurous, and practical",
    "audience": ["budget travelers", "solo travelers", "travel bloggers", "digital nomads"],
    "products": ["travel guides", "destination itineraries", "travel gear recommendations"],
    "goals": ["grow organic traffic", "build email list", "affiliate revenue"],
    "niche": "travel",
    "usp": "practical travel advice with real on-the-ground experience"
}

# ─── ARTICLE SETTINGS ──────────────────────────────────────────────────────────
MIN_WORD_COUNT = 1800
TARGET_WORD_COUNT = 2300
MAX_SERP_RESULTS = 10
MAX_YOUTUBE_RESULTS = 15
MAX_REDDIT_POSTS = 20

# ─── SERPAPI (free tier) ───────────────────────────────────────────────────────
# Get a free key at https://serpapi.com — no credit card required
SERPAPI_KEY = "YOUR_SERPAPI_KEY"

# ─── UNSPLASH (free tier) ──────────────────────────────────────────────────────
# Get a free Access Key at https://unsplash.com/developers
UNSPLASH_ACCESS_KEY = "YOUR_UNSPLASH_ACCESS_KEY"

# ─── CLAUDE MODEL ──────────────────────────────────────────────────────────────
# Requires ANTHROPIC_API_KEY environment variable — the only paid component
CLAUDE_MODEL = "claude-sonnet-4-6"

# ─── GOOGLE OAUTH SCOPES ───────────────────────────────────────────────────────
GOOGLE_SCOPES = [
    "https://www.googleapis.com/auth/spreadsheets",
    "https://www.googleapis.com/auth/documents",
    "https://www.googleapis.com/auth/drive",
]

# ─── FILE PATHS ────────────────────────────────────────────────────────────────
import os
BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CREDENTIALS_PATH = os.path.join(BASE_DIR, "credentials.json")
TOKEN_PATH = os.path.join(BASE_DIR, "config", "token.json")
OUTPUT_DIR = os.path.join(BASE_DIR, "output")
LOG_DIR = os.path.join(BASE_DIR, "logs")

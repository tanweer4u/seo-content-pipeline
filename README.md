# Automated Weekly SEO Content Pipeline

A fully automated, end-to-end SEO content pipeline that researches keywords, writes a publication-ready blog article using Claude AI, and publishes it to Google Docs — every week, on a schedule, with zero manual work.

Built as a personal project to demonstrate agentic workflow design, multi-API orchestration, and practical AI integration.

---

## What It Does

Every Monday at 9 AM, the pipeline runs automatically and:

1. **Researches the brand** — crawls the target website to build a brand profile and generate seed keyword ideas
2. **Discovers keyword opportunities** — scrapes Google SERPs, YouTube, and Reddit for 15 candidate keywords without any paid SEO tools
3. **Selects the best keyword** — scores each candidate on search volume signals, competition, relevance, and freshness; avoids previously covered topics
4. **Analyses the competition** — scrapes the top-ranking pages for the chosen keyword and builds a content brief
5. **Writes the article** — sends the brief to Claude and generates a 2,000–2,500 word SEO-optimised blog post with headings, FAQs, meta titles, and meta descriptions
6. **Publishes** — creates a formatted Google Doc with a hero image, proper heading hierarchy, inline bold, and real bullet lists; logs the result to a Google Sheets tracker

---

## Cost: Almost Free

| Component | Cost |
|-----------|------|
| Claude API (article writing) | **Paid — requires Anthropic API key or Claude subscription** |
| Google Docs, Sheets, Drive | Free (Google OAuth) |
| Unsplash (hero images) | Free (free-tier API, no attribution required) |
| SerpAPI (SERP data) | Free (free-tier API key) |
| YouTube & Reddit scraping | Free (Playwright, no API key needed) |
| Website crawling | Free (Playwright + BeautifulSoup) |
| Scheduling | Free (Claude Code scheduled tasks) |

**The only paid component is your Anthropic API key / Claude subscription.** Every other integration uses a free-tier API or open-source scraping.

---

## Output Example

Each run produces:
- A 2,000–2,500 word blog article in Google Docs, fully formatted
- A hero image sourced and inserted automatically from Unsplash
- SEO metadata (2 meta title options, 2 meta description options)
- A row added to the Google Sheets tracker with the doc link, keyword, intent, and status

**Live tracker sheet and sample articles available on request.**

---

## Architecture

```
main.py  (orchestrator)
│
├── Phase 1 — Brand Research
│   └── Playwright crawls the target website → brand profile + seed queries
│
├── Phase 2 — Keyword Research
│   └── SerpAPI + Playwright scrapes Google, YouTube, Reddit → 15 candidates
│
├── Phase 3 — Keyword Selection
│   └── Scoring algorithm (volume, competition, relevance, freshness)
│   └── Reads Google Sheet history to avoid duplicates → writes winner
│
├── Phase 4 — SERP Analysis
│   └── Playwright scrapes top-ranking pages → content brief (gaps, outline, FAQs)
│
├── Phase 5 — Article Generation
│   └── Claude API (claude-sonnet-4-6) → 2,000–2,500 word article + metadata
│
└── Phase 6 — Publishing
    ├── Unsplash API → hero image fetched and inserted into Google Doc
    ├── Google Docs API → formatted document (headings, bullets, inline bold)
    └── Google Sheets API → tracker row updated with doc link + status
```

### Key Design Decisions

- **Phase caching** — each phase saves its output to `output/` as JSON, so a failed run can resume from any phase with `--from-phase N` without re-running expensive steps
- **Deduplication** — Phase 3 reads the full sheet history before selecting a keyword, so the same topic is never covered twice
- **No paid SEO tools** — keyword research uses free SerpAPI responses, YouTube video metadata, and Reddit post signals as volume/competition proxies
- **Structured prompting** — the Claude prompt includes SERP-derived outlines, Reddit pain points, YouTube hooks, and competitor gaps to ensure each article targets real user intent

---

## Tech Stack

- **Python 3.12**
- **Anthropic SDK** — Claude claude-sonnet-4-6 for article generation
- **Playwright** — headless Chromium for website crawling and SERP scraping
- **BeautifulSoup4** — HTML parsing
- **Google APIs** — Sheets v4, Docs v1, Drive v3 via OAuth2
- **Unsplash API** — free-tier hero image sourcing
- **SerpAPI** — free-tier Google SERP data

---

## Project Structure

```
.
├── main.py                        # Pipeline orchestrator + CLI flags
├── setup_sheet.py                 # One-time Google Sheet setup
├── requirements.txt
├── config/
│   └── settings.py                # All configuration (URLs, API keys, brand prefs)
├── src/
│   ├── google_auth.py             # OAuth2 authentication
│   ├── image_inserter.py          # Unsplash fetch + Google Docs image insertion
│   ├── logger.py                  # Logging utility
│   └── phases/
│       ├── phase1_research.py     # Brand crawl + seed query generation
│       ├── phase2_keyword_research.py   # Multi-source keyword scraping
│       ├── phase3_keyword_selection.py  # Scoring + sheet deduplication
│       ├── phase4_serp_analysis.py      # Competitor scraping + brief generation
│       ├── phase5_article_generation.py # Claude API article writer
│       └── phase6_publish.py            # Google Docs + Sheets publishing
├── output/                        # Per-phase JSON cache (gitignored)
└── logs/                          # Daily log files (gitignored)
```

---

## Setup

### Prerequisites
- Python 3.12+
- A Google Cloud project with Sheets, Docs, and Drive APIs enabled
- An Anthropic API key (the only paid component)
- A free SerpAPI account
- A free Unsplash developer account

### Installation

```bash
git clone https://github.com/YOUR_USERNAME/seo-content-pipeline
cd seo-content-pipeline
pip install -r requirements.txt
playwright install chromium
```

### Configuration

1. Copy `config/settings.py` and fill in your values:
   - `WEBSITE_URL` — the site to generate content for
   - `GOOGLE_SHEETS_ID` — your tracker sheet ID
   - `GOOGLE_DOCS_FOLDER_ID` — Drive folder for published docs
   - `SERPAPI_KEY` — free from [serpapi.com](https://serpapi.com)
   - `UNSPLASH_ACCESS_KEY` — free from [unsplash.com/developers](https://unsplash.com/developers)

2. Place your Google OAuth `credentials.json` in the project root (download from Google Cloud Console)

3. Set your Anthropic API key:
   ```bash
   export ANTHROPIC_API_KEY=your_key_here
   ```

4. Run one-time sheet setup:
   ```bash
   python setup_sheet.py
   ```

### Running

```bash
# Full pipeline (new article from scratch)
python main.py

# Skip brand research (use cached profile — faster)
python main.py --skip-phase1

# Resume from a specific phase after a failure
python main.py --from-phase 4

# Dry run (no Google API writes)
python main.py --dry-run
```

---

## Skills Demonstrated

- **Agentic workflow design** — multi-phase pipeline with state management, caching, and resumability
- **AI integration** — structured prompt engineering with context injection (SERP data, Reddit pain points, competitor gaps)
- **Multi-API orchestration** — 6 external services coordinated in a single automated workflow
- **Browser automation** — Playwright for dynamic page scraping without requiring paid APIs
- **Google Workspace automation** — programmatic creation and formatting of Docs and Sheets via REST APIs
- **Scheduling & production readiness** — weekly scheduled execution, per-phase JSON caching, structured logging, error handling

---

## License

MIT

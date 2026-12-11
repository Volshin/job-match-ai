# Job Match AI — Vacancy Registry for Claude Desktop

A local MCP server that gives Claude Desktop structured tools to manage
a job search registry. Log vacancies, update statuses, filter by any
combination of classifiers, and analyze your pipeline — all through
conversation with Claude.

**Dashboard demo (generated data):** https://volshin.github.io/job-match-ai/

Designed for a deliberate, low-volume search: ~100 carefully selected
vacancies per quarter rather than mass applications.


---

## How it works

Claude Desktop (or Claude Code) connects to the server via stdio. You talk
to Claude; Claude calls the tools; the registry stays on your machine.
A personal dashboard is rebuilt automatically on every registry change.

```
Agent (Claude Desktop / Claude Code)
     │  MCP over stdio
     ▼
mcp-stdio/server.py
     │
     ├──▶ data/criteria.md      ← selection criteria (backed up on every edit)
     └──▶ data/vacancies.csv    ← structured registry, 12 columns
               │
               │  rebuilt on every write (or build_dashboard)
               ▼
     data/dashboard.html        ← personal version, stays local
     docs/index.html            ← public demo version → GitHub Pages
```

Both dashboard files are single HTML pages with the data embedded at build
time (charts are drawn by d3, loaded from a CDN). The personal one is
refreshed after every write to the registry, so opening the file always shows
the current state. The public one is static: it does not depend on the registry.

## Tools

| Tool | Description |
|---|---|
| `add_vacancy` | Append a new vacancy (inserted at top, newest-first) |
| `list_vacancies` | List with optional filters: Status, Employer type, company, position, `date_from`, `limit`; `brief=true` shortens the note and adds `refs` (job IDs and digest numbers found in it); DUPLICATE rows are hidden unless `include_duplicates=true` |
| `search_digest_postings` | Read-only. Postings of the vacancy digests (`data/digest_*.json`) by company, title words, digest date or bucket |
| `get_vacancy_text` | Read-only. Full text of one digest posting by ID, by digest + number (`Дайджест 27.11 №7`) or by company/position; for repeats and discards returns the reason |
| `update_vacancy` | Update any fields; find by Company + Position substring |
| `read_criteria` | Return full contents of criteria.md |
| `update_criteria` | Replace one unique fragment of criteria.md; backs up the file first, logs the change, returns a diff |
| `analyze_pipeline` | Funnel stats, status/type/match distributions, activity timeline |
| `build_dashboard` | Build the HTML dashboard: `public=false` → `data/dashboard.html` (full), `public=true` → `docs/index.html` (demo data) |

## Digest texts

The alert digests (`data/digest_<date>.md`, built with `tools/digest_build.py`) come with
`data/digest_<date>.json`: every triaged posting with its bucket, the reason (with a quote)
and, for the ones that passed, the cleaned full text. `search_digest_postings` and
`get_vacancy_text` read only these JSON files, so a chat that has the MCP server (for example a
CV chat doing a fit-gap analysis) needs no access to the `data/` folder:

1. `list_vacancies(company="SAP", status="к отклику", brief=true)` — the registry rows with `refs`;
2. `get_vacancy_text(id=...)` or `get_vacancy_text(digest="27.11", number=7)` — the posting text;
3. `search_digest_postings(company="SAP")` — postings that are in the digests but not in the registry.

Digests older than the JSON format were converted once with `tools/digest_to_json.py`.
Texts exist only for postings that went through the digests (since late October 2026).

## Dashboard

Blocks: funnel, statuses, vacancies per week, language in rejections,
response rate by role level, and a filterable table of open vacancies.

Roles of the AI level (track D) are shown in bold with a bar on the left, and
the "Highlight only AI" checkbox dims everything else.

The public version is built from generated demo data, not from the registry:
the real search never leaves the machine. The page says so in its subtitle.

### Editing status and comment

While Claude Desktop is running, the MCP server also serves the personal
dashboard at `http://127.0.0.1:8765/`. On that page (not on the
`data/dashboard.html` file opened from disk) the status is a dropdown and the
comment is click-to-edit. Saving goes through the same validation as
`update_vacancy`, so the dictionaries still apply; only status and comment can
be changed, and an empty comment is refused. Charts refresh after a reload.

The editor listens on the loopback address only and checks the Host and Origin
headers, requires a JSON body and a one-time token that is embedded in the page
the server itself delivers. If the port is busy (a second MCP process), that
process simply does not serve the editor.

```bash
# the personal dashboard refreshes itself; to rebuild it by hand,
# ask Claude for build_dashboard, or from a terminal:
cd mcp-stdio
uv run python server.py build-dashboard             # personal → data/dashboard.html
uv run python server.py build-dashboard --public    # public   → docs/index.html
```

The public page only needs rebuilding when the page design changes: build it
with `--public`, commit `docs/index.html` and push. GitHub Pages is set to
deploy `main` / `/docs`.

## Registry schema

12 columns, UTF-8 with BOM, comma-delimited. Six are free-form; six are
closed-list classifiers validated on write.

| Column | Type | Values |
|---|---|---|
| Дата | free | DD.MM.YYYY |
| Компания | free | — |
| Позиция | free | — |
| Локация | free | — |
| Источник | classifier | see `mcp-stdio/dictionaries.json` |
| Тип работодателя | classifier | see `mcp-stdio/dictionaries.json` (A inhouse, B inhouse via agency, C SI / consulting / vendor) |
| Язык (требование) | classifier | see `mcp-stdio/dictionaries.json` |
| Уровень роли | classifier | see `mcp-stdio/dictionaries.json` |
| Статус | classifier | see `mcp-stdio/dictionaries.json` |
| Оценка матча | classifier | see `mcp-stdio/dictionaries.json` |
| Вывод / причина | free | — |
| Версия CV | free | — |

The allowed values of every classifier live in `mcp-stdio/dictionaries.json`:
the server validates writes against it, the dashboard reads the role levels
from it, and `tests/test_dictionaries.py` fails if `criteria.md` or the
registry drift away from it.

New entries go to the top. Atomic writes (temp file + rename).

## Setup

**Requirements:** Python 3.10+, [uv](https://github.com/astral-sh/uv)

```bash
cd mcp-stdio
uv sync          # installs fastmcp and dependencies into .venv
uv run python server.py   # verify it starts
```

**Claude Desktop config** — `~/Library/Application Support/Claude/claude_desktop_config.json`:

```json
{
  "mcpServers": {
    "job-match-ai": {
      "command": "/opt/homebrew/bin/uv",
      "args": [
        "run",
        "--project", "/Users/olegbolsunov/Projects/MatchJobAIExt9/mcp-stdio",
        "python", "/Users/olegbolsunov/Projects/MatchJobAIExt9/mcp-stdio/server.py"
      ]
    }
  }
}
```

Full Quit + relaunch Claude Desktop after saving the config.

## Data files

Versioned files are kept with a date suffix (`vacancies1209.csv`).
`data/vacancies.csv` and `data/criteria.md` are symlinks pointing to
the current versions. To switch to a new file:

```bash
ln -sf vacancies1301.csv ~/Projects/MatchJobAIExt9/data/vacancies.csv
```

The `data/` directory is in `.gitignore` — registry contents stay local.

## Project layout

```
MatchJobAIExt9/
├── mcp-stdio/          # v2 — active
│   ├── server.py       # MCP tools
│   ├── dashboard.py    # dashboard builder
│   ├── webedit.py      # local dashboard editor (127.0.0.1:8765)
│   ├── dictionaries.json  # allowed values of the classifier columns
│   ├── tests/
│   ├── pyproject.toml
│   └── uv.lock
├── docs/               # GitHub Pages: public dashboard (index.html)
├── data/               # working data, not tracked by git
│   ├── vacancies.csv   → vacancies1209.csv (symlink)
│   ├── criteria.md     → criteria-v2_1.md  (symlink)
│   └── dashboard.html  # personal dashboard
└── legacy/             # v1 (Chrome extension + Raspberry Pi server) — archived, not maintained
```

## Why v1 was retired

The original Chrome extension was built around high-frequency screening —
scoring dozens of vacancies per day in the browser. The actual search
volume turned out to be ~100 vacancies per quarter, which made the
infrastructure (extension + Raspberry Pi + Tailscale + API key wiring)
disproportionate to the task.

The "AI match scoring" niche is also well covered by free tools
(Simplify, Teal, JobScan). v2 focuses on what those tools don't do:
structured tracking and pipeline analysis for a deliberate search,
directly inside Claude Desktop.

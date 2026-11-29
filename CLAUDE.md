# CLAUDE.md

Active code is `mcp-stdio/` (MCP stdio server for the vacancy registry). `legacy/` is the archived v1, do not touch it. Project overview, schema and architecture are in `README.md`.

## Commands

```bash
cd mcp-stdio
uv run --with pytest pytest -q tests                    # tests
uv run python server.py build-dashboard                 # personal dashboard → data/dashboard.html
uv run python server.py build-dashboard --public        # public demo → docs/index.html (static, generated data)
```

## Rules

- The registry (`data/vacancies.csv`) and `data/criteria.md` are changed only through the MCP tools (`add_vacancy`, `update_vacancy`, `update_criteria`), never by editing files. `data/` is not tracked by git.
- Allowed values of the classifier columns live only in `mcp-stdio/dictionaries.json`. Do not copy them into code or docs.
- Before building a digest (alert emails → `data/digest_*.md`), read `data/DIGEST_RULES.md` and read the criteria through the MCP tool `read_criteria` (not from the file). Compare against the registry read-only (`list_vacancies`, filtered by status; for bulk ID matching a read-only look at the CSV is fine, never write). Use `tools/digest_tools.py` for parsing and fetching texts and `tools/digest_build.py` for writing the digest files (it takes a triage JSON with one decision per ID; do not write a new build script per digest).
- At the start of a session read `data/TZ_CLAUDE_CODE.md`: it is the task list from the chat «Автоматизатор». Done item: delete it from the file. To tell the Automator something, write it into that file, only what is necessary and as short as possible. An empty file means everything is done.
- No commit or push unless asked. Commit messages without Claude attribution trailers.

## Digest workflow (lessons from 17-27.11.2026)

- `digest_build.py` also writes `data/digest_<date>.json` (all postings, bucket, evidence, cleaned text); the MCP tools `search_digest_postings` / `get_vacancy_text` read only those JSON files. Old digests were converted once by `tools/digest_to_json.py` (it never overwrites). The Desktop server must be restarted after code changes.

- Pipeline, in this order, all commands from the project root: `parse` / `parse_xing` / `parse_links` / `parse_aa` → `fetch` / `fetch_xing` / `fetch_web` / `fetch_aa` → `signals` → decisions → `digest_build.py`. Keep work files in `data/work_<date>/`, not in the session scratchpad.
- Find every source in the mail first (`grep -o 'https://[a-z.]*/' mail.txt | sort | uniq -c`), before fetching anything, so no source is discovered halfway.
- Every `TITLE MISMATCH` from `fetch` is a real parser error: fix the row from the page (title, company, location) before triage. Do not trust the mail title.
- Decide the obvious cases in bulk from the `signals` lines (explicit language quote, closed country, ZZP/freelance, closed page). Read full texts only for the rows without a clear signal. Do not print the same text several times.
- Decisions go into a JSON-like triage (one entry per ID: bucket, flag/note or evidence with an exact quote). Every quote must be checked against the text by the script; a quote that is not found stops the build.
- A repeat found only in an old digest is valid only if that digest recorded a reason; if it was dropped by title, re-check the current text.
- arbeitsagentur.de is not reachable from the sandbox, but works from the user's terminal (slow, retry). Ask the user to run `fetch_aa` with `!`; do not conclude "blocked" from a timeout on the root URL.
- Do not build new tools in the middle of a digest without saying so in one line; prefer extending `tools/digest_tools.py`.
- Keep the user informed with one short status line per stage and do not stop before the digest files are written. Final report: funnel, top of section A, what is missing, what the user should do.

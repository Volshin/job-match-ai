#!/usr/bin/env python3
"""Builds data/digest_<date>.md and data/digest_<date>_texts.md from the triage decisions.

  digest_build.py JOBS.json TEXTS.json TRIAGE.json [OUT_DIR=data]

JOBS.json / TEXTS.json come from digest_tools.py parse / fetch. TRIAGE.json is the only thing written by hand:

  {"date": "2026-11-20",                      # file name
   "title": "LinkedIn alerts forwarded 20.11.2026",
   "intro": "Source, checks done ...",        # markdown paragraph(s) after the title
   "target_employers": ["SAP", "NTT DATA"],   # company-name prefixes, get their own section
   "items": {"<id>": {"bucket": "A", "flag": "...", "note": "..."}, ...},
   "tail": "markdown appended at the end"}    # optional

Buckets (see data/DIGEST_RULES.md): A  passes rules 1-4 (flag + note) | A2 closed ("No longer accepting")
  | country  needs a country decision | repeat  (evidence = where it is) | country_closed (evidence)
  | lang  (evidence = quote) | freelance (evidence = quote).
Also writes digest_<date>.json (all postings, bucket, evidence, cleaned text of the ones that passed) for the MCP tools.
Every job in JOBS.json must have a decision, otherwise the script stops: nothing silently disappears.
Full texts are saved for A, A2, country and notext (card data only) (rule: everything that passes 1-4).
"""
import json, re, sys
import os
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

LINK = 'https://www.linkedin.com/jobs/view/{}/'
SECTIONS = [
    ('A', 'A. Passing the mechanical rules', ['flag', 'note']),
    ('A2', 'A2. Closed or removed at check time ("No longer accepting applications", HTTP 410, "not available")', ['note']),
    ('country', 'Needs a country decision', ['note']),
    ('notext', 'Text not loaded (source unreachable), only the card data from the mail: language and role not checked', ['note']),
]
DISCARD = [
    ('repeat', 'Repeats (rule 1)', 'Where it already is'),
    ('country_closed', 'Discarded by country, closed in criteria.md (rule 2)', 'Quote / evidence'),
    ('lang', 'Discarded by the language gate (rule 3)', 'Quote / evidence'),
    ('freelance', 'Discarded: freelance / B2B (rule 4)', 'Quote / evidence'),
]


def link(j):
    return j.get('url') or LINK.format(j['id'])


def cell(s):
    return re.sub(r'\s+', ' ', str(s)).replace('|', '/').strip()


def clean(t):
    t = re.sub(r'[ \t]+', ' ', t)
    return re.sub(r'\n\s*(\n\s*)+', '\n\n', re.sub(r' *\n *', '\n', t)).strip()


def main(jobs_p, texts_p, triage_p, out='data'):
    jobs = json.load(open(jobs_p)); texts = json.load(open(texts_p)); tr = json.load(open(triage_p))
    items = tr['items']
    missing = [j['id'] for j in jobs if j['id'] not in items]
    unknown = [i for i in items if i not in {j['id'] for j in jobs}]
    if missing or unknown:
        sys.exit(f'no decision for {missing}; decision for unknown IDs {unknown}')
    by = {}
    for j in jobs:
        by.setdefault(items[j['id']]['bucket'], []).append(j)
    n = lambda b: len(by.get(b, []))
    d = tr['date']

    L = [f'# {tr["title"]}', '', tr.get('intro', ''), '', '## Funnel', '', '```', f'{len(jobs):>3}  IDs']
    for b, name, _ in DISCARD:
        if n(b):
            L.append(f' - {n(b):<2} {name.split(" (")[0].lower()}')
    L += [' ===', f'  {n("A")+n("A2")+n("country")+n("notext")}   passed rules 1-4: {n("A")} in section A, {n("A2")} closed, {n("country")} need a country decision, {n("notext")} not checked (no text)', '```', '']

    def row(j, cols):
        it = items[j['id']]
        return [cell(j['company']), cell(j['title']), cell(j['location'])] + [cell(it.get(c, '')) for c in cols] + [link(j)]

    k = 0
    order = {}
    for b, name, cols in SECTIONS:
        if not n(b):
            continue
        L += [f'## {name}: {n(b)}', '', '| # | Company | Position | Location | ' + ' | '.join(c.capitalize() for c in cols) + ' | Link |',
              '|---|' + '---|' * (len(cols) + 4)]
        for j in by[b]:
            k += 1; order[j['id']] = k
            L.append(f'| {k} | ' + ' | '.join(row(j, cols)) + ' |')
        L.append('')
        if b == 'A':   # target employers right after section A
            tgt = [j for j in jobs if any(j['company'].startswith(p) for p in tr.get('target_employers', []))]
            L += [f'## Target employers ({", ".join(tr.get("target_employers", []))}): {len(tgt)}', '']
            if tgt:
                L += ['| Company | Position | Location | Where it went | Reason | Link |', '|---|---|---|---|---|---|']
                for j in tgt:
                    it = items[j['id']]
                    L.append(f'| {cell(j["company"])} | {cell(j["title"])} | {cell(j["location"])} | {it["bucket"]} | '
                             f'{cell(it.get("evidence") or it.get("note") or it.get("flag", ""))} | {link(j)} |')
            L.append('')
    for b, name, col in DISCARD:
        if not n(b):
            continue
        L += [f'## {name}: {n(b)}', '', f'| Company | Position | Location | {col} | Link |', '|---|---|---|---|---|']
        for j in by[b]:
            L.append('| ' + ' | '.join(row(j, ['evidence'])) + ' |')
        L.append('')
    if tr.get('tail'):
        L += [tr['tail'], '']
    L.append('Nothing was written to the registry.')
    open(f'{out}/digest_{d}.md', 'w', encoding='utf-8').write('\n'.join(L) + '\n')

    T = [f'# Full posting texts, {d} (LinkedIn guest page)', '',
         f'Numbering matches `digest_{d}.md`, section A first, then A2, then the country-decision items. Page titles were compared with the mail titles.', '']
    ordered = [j for b in ('A', 'A2', 'country', 'notext') for j in by.get(b, [])]
    for i, j in enumerate(ordered, 1):
        T += ['---', '', f'## {i}. {j["title"]} | {j["company"]} | {j["location"]}', f'ID {j["id"]} | {link(j)}', '',
              clean(texts[j['id']]['text']), '']
    open(f'{out}/digest_{d}_texts.md', 'w', encoding='utf-8').write('\n'.join(T) + '\n')

    # JSON sidecar read by the MCP server (search_digest_postings / get_vacancy_text): no markdown parsing at query time
    from digest_tools import clean_text
    number = {j['id']: i for i, j in enumerate(ordered, 1)}
    postings = []
    for j in jobs:
        it = items[j['id']]
        p = dict(id=j['id'], title=j['title'], company=j['company'], location=j['location'], url=link(j), bucket=it['bucket'],
                 flag=it.get('flag', ''), note=it.get('note', ''), evidence=it.get('evidence', ''))
        if j['id'] in number:
            p['number'] = number[j['id']]
            p['text'] = clean_text(texts[j['id']]['text'])
        postings.append(p)
    json.dump(dict(date=d, file=f'digest_{d}', postings=postings), open(f'{out}/digest_{d}.json', 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
    print(f'ok: {len(jobs)} jobs | ' + ' | '.join(f'{b}={n(b)}' for b in by) + f' | texts saved for {len(ordered)}')


if __name__ == '__main__':
    main(*sys.argv[1:])

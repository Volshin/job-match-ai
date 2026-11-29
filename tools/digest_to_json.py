#!/usr/bin/env python3
"""One-off converter: data/digest_*_texts.md (+ the index digest_*.md) -> data/digest_*.json, the format read by the MCP tools.

  digest_to_json.py [DATA_DIR=data] [--force]

New digests get their JSON from digest_build.py; this script only fills the gaps for the older ones (24.10 ... 17.11) and
never overwrites an existing JSON unless --force is given.
Two families of texts files:
  modern: '## N. Title | Company | Location' + 'ID <id> | <url>'
  old:    '## N. Company: Title' + '- Link: <url>' / '- Location: ...' (10-24_28, 10-29, 10-30)
Postings without a text (repeats, discards) are taken from the tables of the index file as stubs with the raw table row.
"""
import json, os, re, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from digest_tools import clean_text

HEAD = re.compile(r'^## ((?:[A-Z]?\d+))\. (.+)$')
JOB_ID = re.compile(r'jobs/view/(\d+)')
SECTION_BUCKET = [('repeat', 'repeat'), ('language', 'lang'), ('freelance', 'freelance'), ('b2b', 'freelance'),
                  ('closed in criteria', 'country_closed'), ('closed country', 'country_closed')]


def parse_texts(path):
    lines = open(path, encoding='utf-8').read().splitlines()
    starts = [i for i, l in enumerate(lines) if HEAD.match(l)]
    postings = []
    for k, i in enumerate(starts):
        end = starts[k + 1] if k + 1 < len(starts) else len(lines)
        block = lines[i:end]
        while block and block[-1].strip() in ('', '---'):
            block.pop()
        number, rest = HEAD.match(block[0]).groups()
        body_lines = block[1:]
        idm = next((re.match(r'^ID (\S+) \| (\S+)', l) for l in body_lines[:4] if l.startswith('ID ')), None)
        parts = [p.strip() for p in rest.split(' | ')]
        if idm and len(parts) >= 2:                                    # modern family
            pid, url = idm.group(1), idm.group(2)
            title, company, location = parts[0], parts[1], (parts[2] if len(parts) > 2 else '')
            body = '\n'.join(body_lines[body_lines.index(idm.string) + 1:])
        else:                                                          # old family
            company, _, title = rest.partition(': ')
            link = next((l for l in body_lines if l.startswith('- Link:')), '')
            url = link.replace('- Link:', '').strip()
            m = JOB_ID.search(url)
            pid = m.group(1) if m else f'{os.path.basename(path)}#{number}'
            loc = next((l for l in body_lines if l.startswith('- Location:')), '')
            location = loc.replace('- Location:', '').strip()
            body = '\n'.join(body_lines)
        postings.append(dict(id=pid, title=title, company=company, location=location, url=url, bucket='A',
                             number=number, flag='', note='', evidence='', text=clean_text(body)))
    return postings


def parse_index_rows(path):
    """{id: dict(bucket, section, company, title, location, evidence, index_row)} for every table row of the index that has a LinkedIn link or ID."""
    out, section, header = {}, '', None
    lines = open(path, encoding='utf-8').read().splitlines()
    for i, l in enumerate(lines):
        if l.startswith('#'):
            section = l.lstrip('# ').strip(); header = None
            continue
        if not l.startswith('|'):
            continue
        cells = [c.strip() for c in l.strip().strip('|').split('|')]
        nxt = lines[i + 1] if i + 1 < len(lines) else ''
        if nxt.startswith('|') and set(nxt.replace('|', '').strip()) <= set('-: '):
            header = [c.lower() for c in cells]
            continue
        if set(l.replace('|', '').strip()) <= set('-: '):
            continue
        ids = JOB_ID.findall(l)
        if not ids:
            continue
        col = lambda *names: next((cells[j] for j, h in enumerate(header or []) if j < len(cells) and any(n in h for n in names)), '')
        bucket = next((b for key, b in SECTION_BUCKET if key in section.lower()), '')
        ev = ' '.join(x for x in [col('quote', 'evidence'), col('where', 'already'), col('reason'), col('note')] if x)
        for pid in ids:
            out[pid] = dict(bucket=bucket, section=section, company=col('company'), title=col('position', 'title'),
                            location=col('location'), evidence=ev, index_row=l.strip())
    return out


def convert(data_dir, force=False):
    made = []
    for f in sorted(os.listdir(data_dir)):
        if not (f.startswith('digest_') and f.endswith('_texts.md')):
            continue
        stem = f[:-len('_texts.md')]
        target = os.path.join(data_dir, stem + '.json')
        if os.path.exists(target) and not force:
            continue
        postings = parse_texts(os.path.join(data_dir, f))
        index = os.path.join(data_dir, stem + '.md')
        rows = parse_index_rows(index) if os.path.exists(index) else {}
        have = {p['id'] for p in postings}
        for p in postings:                                             # section and index row of the postings that do have a text
            r = rows.get(p['id'])
            if r:
                p['section'], p['index_row'] = r['section'], r['index_row']
        for pid, r in rows.items():
            if pid not in have:
                postings.append(dict(id=pid, title=r['title'], company=r['company'], location=r['location'],
                                     url=f'https://www.linkedin.com/jobs/view/{pid}/', bucket=r['bucket'], flag='', note='',
                                     evidence=r['evidence'], section=r['section'], index_row=r['index_row']))
        date = re.search(r'digest_(\d{4}-\d\d-\d\d)', stem).group(1) if re.search(r'digest_(\d{4}-\d\d-\d\d)', stem) else stem
        if '_recheck' in stem:
            date += '_recheck'
        json.dump(dict(date=date, file=stem, postings=postings), open(target, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
        made.append((stem, sum('text' in p for p in postings), len(postings)))
    return made


if __name__ == '__main__':
    args = [a for a in sys.argv[1:] if not a.startswith('--')]
    for stem, with_text, total in convert(args[0] if args else 'data', '--force' in sys.argv):
        print(f'{stem}.json: {with_text} with text, {total} postings')

#!/usr/bin/env python3
"""Helpers for the alert-digest triage (LinkedIn / Indeed / Xing mails forwarded to Gmail).

  digest_tools.py parse MAIL.txt OUT.json      unique LinkedIn job IDs with title/company/location
  digest_tools.py fetch OUT.json TEXTS.json    full texts via the LinkedIn guest endpoint (resumable)
  digest_tools.py parse_xing MAIL.txt OUT.json  jobs of a Xing alert mail (tracking links xing.com/m/...)
  digest_tools.py fetch_xing OUT.json TEXTS.json  full texts of Xing jobs (JSON-LD JobPosting of the public page)
  digest_tools.py parse_links MAIL.txt OUT.json DOMAIN   'Title <https://DOMAIN/...>' lines of an employer alert (e.g. bertrandt.jobs.hr.cloud.sap)
  digest_tools.py fetch_web OUT.json TEXTS.json   plain-HTML page text of every row's url
  digest_tools.py parse_aa MAIL.txt OUT.json TEXTS.json   Arbeitsagentur Jobbörse alert (numbered cards). The site may be unreachable: then the text is only the card data from the mail
  digest_tools.py fetch_aa JOBS.json TEXTS.json   full texts of Arbeitsagentur jobs via the public Jobsuche API (needs a network that can reach rest.arbeitsagentur.de)
  digest_tools.py signals JOBS.json TEXTS.json [DIGEST_DATE_TO_SKIP]  repeats (registry CSV read-only + data/digest_*.md), closed, language / employment-form lines

MAIL.txt = plaintextBody of the Gmail message (jq -r '.plaintextBody' tool-result.json).
parse prints raw-ID count vs parsed count: they must be equal.
"""
import json, re, sys, time, urllib.request, urllib.error, html

ID = re.compile(r'jobs/view/(\d+)')
URL = re.compile(r'<https?://[^>]*>')


def lines(path):
    return [re.sub(r'^(>\s?)+', '', l).strip() for l in open(path, encoding='utf-8')]


def near(L, i, step):
    out, j = [], i + step
    while 0 <= j < len(L) and len(out) < 3:
        raw = L[j]
        if raw.startswith('<http') and ID.search(raw):
            break
        t = URL.sub('', raw).strip()
        if t and t != 'Actively recruiting' and not raw.startswith('<http'):
            out.append(t)
        j += step
    return out


def parse(mail, out):
    L = lines(mail)
    msgs = [(i, l[8:].strip()) for i, l in enumerate(L) if l.startswith('Subject:')]
    seen, rows = set(), []
    for i, l in enumerate(L):
        m = ID.search(l)
        if not m or m.group(1) in seen:
            continue
        jid = m.group(1); seen.add(jid)
        a, b = near(L, i, 1), near(L, i, -1)
        if len(a) > 1 and ' · ' in a[1]:      # format A: URL, title, "Company · Location"
            title, cl = a[0], a[1]
        elif b and ' · ' in b[0]:             # format B: title, "Company · Location", URL
            title, cl = (b[1] if len(b) > 1 else ''), b[0]
        else:
            title, cl = (a[0] if a else ''), (a[1] if len(a) > 1 else '')
        comp, _, loc = cl.partition(' · ')
        if title.startswith('View all jobs') or 'intended for' in comp:   # footer link, not a vacancy
            seen.discard(jid)
            continue
        msg = [s for k, s in msgs if k < i]
        rows.append(dict(id=jid, title=title, company=comp, location=loc, mail=msg[-1] if msg else ''))
    raw = set(ID.findall(open(mail, encoding='utf-8').read()))
    skipped = len(raw) - len(rows)
    print(f'raw IDs {len(raw)} | parsed {len(rows)} | footer/skipped {skipped} | {"OK" if skipped <= 1 else "MISMATCH"}')
    json.dump(rows, open(out, 'w'), ensure_ascii=False, indent=1)


def fetch(jobs_json, out):
    rows = json.load(open(jobs_json))
    try:
        done = json.load(open(out))
    except FileNotFoundError:
        done = {}
    for r in rows:
        if done.get(r['id'], {}).get('ok'):      # failed ones are retried on the next run
            continue
        req = urllib.request.Request(
            f'https://www.linkedin.com/jobs-guest/jobs/api/jobPosting/{r["id"]}',
            headers={'User-Agent': 'Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/605.1.15 Version/17.0 Safari/605.1.15'})
        try:
            for wait in (0, 30, 90):             # HTTP 429: back off and retry
                time.sleep(wait)
                try:
                    page = urllib.request.urlopen(req, timeout=30).read().decode('utf-8', 'replace')
                    break
                except urllib.error.HTTPError as e:
                    if e.code != 429 or wait == 90:
                        raise
            t = re.search(r'topcard__title[^>]*>([^<]+)<', page)
            body = re.sub(r'<br\s*/?>|</li>|</p>', '\n', page)
            body = html.unescape(re.sub(r'<[^>]+>', ' ', body))
            done[r['id']] = dict(page_title=(html.unescape(t.group(1)).strip() if t else ''), text=re.sub(r'[ \t]+', ' ', body).strip(), ok=True)
        except Exception as e:
            done[r['id']] = dict(page_title='', text='', ok=False, error=str(e))
        json.dump(done, open(out, 'w'), ensure_ascii=False)
        time.sleep(2.5)
    print(f'fetched {sum(v["ok"] for v in done.values())} ok, {sum(not v["ok"] for v in done.values())} failed of {len(rows)}')
    norm = lambda s: re.sub(r'[^a-z0-9]', '', s.lower())[:18]
    for r in rows:
        p = done.get(r['id'], {}).get('page_title', '')
        if p and norm(p) != norm(r['title']):
            print(f'TITLE MISMATCH {r["id"]}: mail "{r["title"]}" / {r["company"]} vs page "{p}"  -> fix the row in {jobs_json}')




XING = re.compile(r'^(.+?) <(https://www\.xing\.com/m/([\w-]+))>$')
UA = 'Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/605.1.15 Version/17.0 Safari/605.1.15'


def parse_xing(mail, out):
    L = [l for l in lines(mail)]
    rows, seen = [], set()
    for i, l in enumerate(L):
        m = XING.match(l)
        if not m or m.group(3) in seen:
            continue
        seen.add(m.group(3))
        nxt = [x for x in L[i + 1:i + 6] if x and not x.startswith('<http')][:3]
        if len(nxt) < 3 or not re.search(r'Career level|Full-time|Part-time', nxt[2]):   # not a job card
            continue
        rows.append(dict(id='x' + m.group(3), title=m.group(1).strip(), company=nxt[0] if nxt else '',
                         location=nxt[1] if len(nxt) > 1 else '', meta=nxt[2] if len(nxt) > 2 else '',
                         url=m.group(2)))
    print(f'xing jobs {len(rows)}')
    json.dump(rows, open(out, 'w'), ensure_ascii=False, indent=1)


def fetch_xing(jobs_json, out):
    rows = json.load(open(jobs_json))
    try:
        done = json.load(open(out))
    except FileNotFoundError:
        done = {}
    for r in rows:
        if done.get(r['id'], {}).get('ok'):
            continue
        try:
            resp = urllib.request.urlopen(urllib.request.Request(r['url'], headers={'User-Agent': UA}), timeout=30)
            page = resp.read().decode('utf-8', 'replace')
            r['final_url'] = resp.geturl().split('?')[0]
            ld = next(json.loads(m) for m in re.findall(r'<script[^>]*ld\+json[^>]*>(.*?)</script>', page, re.S)
                      if '"JobPosting"' in m)
            desc = html.unescape(re.sub(r'<br\s*/?>|</li>|</p>|</h\d>', '\n', ld.get('description', '')))
            desc = re.sub(r'<[^>]+>', ' ', desc)
            sal = ld.get('baseSalary', {}).get('value', {}) if isinstance(ld.get('baseSalary'), dict) else {}
            head = f"{ld.get('title','')} | {r['company']} | {r['location']} | employmentType: {ld.get('employmentType','')} | " \
                   f"salary: {sal.get('minValue','?')}-{sal.get('maxValue','?')} | validThrough: {ld.get('validThrough','')}"
            done[r['id']] = dict(page_title=ld.get('title', ''), text=head + '\n\n' + re.sub(r'[ \t]+', ' ', desc).strip(), ok=True)
        except Exception as e:
            done[r['id']] = dict(page_title='', text='', ok=False, error=str(e))
        json.dump(done, open(out, 'w'), ensure_ascii=False)
        time.sleep(2.5)
    json.dump(rows, open(jobs_json, 'w'), ensure_ascii=False, indent=1)
    print(f'xing fetched {sum(v["ok"] for v in done.values())} ok, {sum(not v["ok"] for v in done.values())} failed of {len(rows)}')



def parse_links(mail, out, domain, company=''):
    pat = re.compile(r'^(.+?) <(https://' + re.escape(domain) + r'/[^>]*)>$')
    rows, seen = [], set()
    for l in lines(mail):
        m = pat.match(l)
        if m and m.group(2) not in seen and 'unsubscribe' not in m.group(2):
            seen.add(m.group(2))
            rows.append(dict(id=f'w{len(rows) + 1}-' + re.sub(r'\W+', '', m.group(2).split('/job/')[-1].split('/')[1] if '/job/' in m.group(2) else str(len(rows)))[:8],
                             title=m.group(1).strip(), company=company or domain, location='', url=m.group(2)))
    print(f'{domain} jobs {len(rows)}')
    json.dump(rows, open(out, 'w'), ensure_ascii=False, indent=1)


def fetch_web(jobs_json, out):
    rows = json.load(open(jobs_json))
    try:
        done = json.load(open(out))
    except FileNotFoundError:
        done = {}
    for r in rows:
        if done.get(r['id'], {}).get('ok'):
            continue
        try:
            page = urllib.request.urlopen(urllib.request.Request(r['url'], headers={'User-Agent': UA}), timeout=30).read().decode('utf-8', 'replace')
            body = re.sub(r'<script.*?</script>|<style.*?</style>', '', page, flags=re.S)
            body = html.unescape(re.sub(r'<[^>]+>', ' ', re.sub(r'<br\s*/?>|</li>|</p>|</h\d>', '\n', body)))
            body = re.sub(r'[ \t]+', ' ', body).strip()
            i = body.find('Stellen suchen')              # skip the cookie banner and the site menu
            t = re.search(r'<title>([^<]+)</title>', page)
            done[r['id']] = dict(page_title=(t.group(1).split(' Stellendetails')[0].strip() if t else ''), text=body[i if i > 0 else 0:], ok=True)
        except Exception as e:
            done[r['id']] = dict(page_title='', text='', ok=False, error=str(e))
        json.dump(done, open(out, 'w'), ensure_ascii=False)
        time.sleep(2.5)
    print(f'web fetched {sum(v["ok"] for v in done.values())} ok, {sum(not v["ok"] for v in done.values())} failed of {len(rows)}')



def signals(jobs_json, texts_json, skip=''):
    """Mechanical pre-pass for the triage: nothing is decided here, the lines are evidence for the hand-written triage."""
    import csv, glob
    jobs = json.load(open(jobs_json)); T = json.load(open(texts_json))
    rows = list(csv.DictReader(open('data/vacancies.csv', encoding='utf-8-sig')))
    reg = ' '.join(' '.join(r.values()) for r in rows)
    dig = {f: open(f, encoding='utf-8').read() for f in glob.glob('data/digest_*.md') if not skip or skip not in f}
    norm = lambda x: re.sub(r'[^a-z0-9]+', ' ', x.lower()).strip()
    lang = re.compile(r'[^.\n]{0,90}(German|Deutsch|Dutch|Nederlands|Danish|Dansk|fluent|fließend|verhandlungssicher|C1|B2|muttersprach|native|souver)[^.\n]{0,90}', re.I)
    form = re.compile(r'[^.\n]{0,60}(freelanc|freiberuf|contractor|B2B|self-employed|day rate|Tagessatz|befristet|fixed-term|temporary|ZZP|interim|Zeitarbeit|Arbeitnehmerüberlassung)[^.\n]{0,60}', re.I)
    for j in jobs:
        t = re.sub(r'[ \t]+', ' ', T[j['id']]['text']); w = []
        if not j['id'].startswith(('x', 'w')) and j['id'] in reg:
            w.append('registry-ID')
        for r in rows:
            if norm(j['company'])[:10] and norm(r['Компания'])[:10] == norm(j['company'])[:10] and norm(r['Позиция'])[:22] == norm(j['title'])[:22]:
                w.append(f"registry:{r['Дата']} {r['Статус']}")
        for f, d in dig.items():
            nd = norm(d)
            if (not j['id'].startswith(('x', 'w')) and j['id'] in d) or (j['id'].startswith(('x', 'w')) and norm(j['company'])[:10] in nd and norm(j['title'])[:25] in nd):
                w.append(f.split('/')[-1][7:-3])
        print(f"\n## {j['id']} {j['company'][:26]} | {j['title'][:55]} | {j['location'][:26]}" + (' | CLOSED' if 'No longer accepting' in t else ''))
        if w:
            print('  REPEAT?', sorted(set(w)))
            continue
        for m in list(lang.finditer(t))[:3]:
            print('  L:', m.group(0).strip()[:170])
        for m in list(form.finditer(t))[:2]:
            print('  F:', m.group(0).strip()[:130])



def parse_aa(mail, out, texts_out):
    L = lines(mail)
    pat = re.compile(r'^\d+\. (.+?) <https://www\.arbeitsagentur\.de/jobsuche/jobdetail/([^>]+)>$')
    rows, texts, seen = [], {}, set()
    for i, l in enumerate(L):
        m = pat.match(l)
        if not m or m.group(2) in seen:
            continue
        seen.add(m.group(2))
        card = []
        for x in L[i + 1:i + 12]:
            if x.startswith('Stelle ansehen') or pat.match(x):
                break
            if x.strip():
                card.append(x.strip())
        company = card[0] if card else ''
        loc = next((c.lstrip('📍 ').strip() for c in card if c.startswith('📍')), '')
        rid = 'a' + m.group(2)
        rows.append(dict(id=rid, title=m.group(1).strip(), company=company, location=loc,
                         url='https://www.arbeitsagentur.de/jobsuche/jobdetail/' + m.group(2), mail=''))
        texts[rid] = dict(page_title=m.group(1).strip(), ok=True, text_not_loaded=True,
                          text='TEXT NOT LOADED (arbeitsagentur.de is unreachable from this machine). Card data from the alert mail:\n' + '\n'.join(card))
    print(f'arbeitsagentur cards {len(rows)}')
    json.dump(rows, open(out, 'w'), ensure_ascii=False, indent=1)
    json.dump(texts, open(texts_out, 'w'), ensure_ascii=False)



def fetch_aa(jobs_json, out):
    import base64
    rows = [r for r in json.load(open(jobs_json)) if r['id'].startswith('a')]
    try:
        done = json.load(open(out))
    except FileNotFoundError:
        done = {}
    for r in rows:
        if done.get(r['id'], {}).get('ok'):
            continue
        ref = r['id'][1:]
        url = 'https://rest.arbeitsagentur.de/jobboerse/jobsuche-service/pc/v4/jobdetails/' + base64.b64encode(ref.encode()).decode()
        try:
            for pause in (0, 20, 60):            # the API is slow or rate-limited: retry with growing pauses
                time.sleep(pause)
                try:
                    d = json.loads(urllib.request.urlopen(urllib.request.Request(url, headers={'X-API-Key': 'jobboerse-jobsuche', 'User-Agent': UA}), timeout=60).read())
                    break
                except Exception:
                    if pause == 60:
                        raise
            body = html.unescape(re.sub(r'<br\s*/?>|</li>|</p>', '\n', str(d.get('stellenangebotsBeschreibung', ''))))
            body = re.sub(r'[ \t]+', ' ', re.sub(r'<[^>]+>', ' ', body)).strip()
            meta = '\n'.join(f'{k}: {v}' for k, v in d.items() if k != 'stellenangebotsBeschreibung' and isinstance(v, (str, int, float, bool)) and v != '')
            done[r['id']] = dict(page_title=d.get('titel') or d.get('stellenangebotsTitel') or '', text=meta + '\n\n' + body, ok=bool(body))
        except Exception as e:
            done[r['id']] = dict(page_title='', text='', ok=False, error=str(e))
        json.dump(done, open(out, 'w'), ensure_ascii=False)
        time.sleep(4)
    print(f'arbeitsagentur fetched {sum(v["ok"] for v in done.values())} ok, {sum(not v["ok"] for v in done.values())} failed of {len(rows)}')
    for k, v in done.items():
        if not v['ok']:
            print('  FAILED', k, v.get('error', 'empty description'))



_NOISE_EXACT = {
    'Email or phone', 'Password', 'Show', 'Forgot password?', 'Sign in', 'Sign in with Email', 'or', 'Save', 'Report this job',
    'Apply', 'Join or sign in to find your next job', 'Use AI to assess how you fit',
    'Get AI-powered advice on this job and more exclusive features.', 'Am I a good fit for this job?', 'Tailor my resume',
    'Sign in to access AI-powered advices', 'Sign in to evaluate your skills', 'Sign in to tailor your resume',
    'Show more', 'Show less', 'null', 'Actively recruiting', 'Easy Apply',
}
_NOISE_PREFIX = ('New to LinkedIn? Join now', 'By clicking Continue to join or sign in', 'Join to apply for the', 'Join to save',
                 'Join or sign in to save', 'See who ', 'Referrals increase your chances', 'Direct message the job poster',
                 'Report this job')
_AA_DROP_KEY = re.compile(r'(url|allianz|hash|kundennummer|logo|istbetreut|referenznummer)', re.I)


def clean_text(text):
    """Strip page chrome (LinkedIn login blocks, buttons), empty Arbeitsagentur flags and blank lines.
    The posting itself (title, company, location, description, seniority / employment type) is kept verbatim."""
    out = []
    for line in text.splitlines():
        line = re.sub(r'[ \t]+', ' ', line).strip()
        if not line or line in _NOISE_EXACT or line.startswith(_NOISE_PREFIX):
            continue
        m = re.match(r'^(\w+): (.*)$', line)
        if m and (m.group(2) in ('False', 'True', '', 'KEINE_ANGABE', 'KEINE_ANGABEN', 'None') or _AA_DROP_KEY.search(m.group(1))):
            continue
        out.append(line)
    return '\n'.join(out)


if __name__ == '__main__':
    {'parse': parse, 'fetch': fetch, 'parse_xing': parse_xing, 'fetch_xing': fetch_xing,
     'parse_links': parse_links, 'fetch_web': fetch_web, 'signals': signals, 'parse_aa': parse_aa, 'fetch_aa': fetch_aa}[sys.argv[1]](*sys.argv[2:])

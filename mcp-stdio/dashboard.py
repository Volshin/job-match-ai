"""
Dashboard builder for the vacancy registry.

Pure functions: rows (list of dicts, as read from vacancies.csv) in,
one self-contained HTML file out. Calculation logic follows pet9_dashboard_build.py.
"""

from datetime import date, datetime, timedelta
from collections import Counter
import html
import json

import dictionaries

D3_URL = "https://cdn.jsdelivr.net/npm/d3@7.9.0/dist/d3.min.js"
D3_SRI = "sha384-CjloA8y00+1SDAUkjs099PVfnY2KmDC2BZnws9kh8D/lX1s46w6EPhpXdqMfjK6i"

APPLIED   = ("откликнулся", "в переписке", "интервью", "отказ", "затухла", "оффер")
REPLIED   = ("в переписке", "интервью", "отказ", "оффер")
# not-final statuses, in the order the table shows them (top to bottom)
OPEN      = ("оффер", "интервью", "в переписке", "откликнулся", "к отклику", "новая", "отложена (язык)")
LEVELS    = dictionaries.VALUES["role_level"]
AI_LEVEL  = "AI"        # highlighted in the table; tests/test_editor.py checks it is still in dictionaries.json
LEVEL_LABELS = {"прочее": "Прочее"}

STATUS_LABELS = {
    "отклонена": "Отсеяна до отклика", "отказ": "Отказ", "к отклику": "К отклику",
    "новая": "Новая", "затухла": "Затухла", "в переписке": "В переписке",
    "отложена (язык)": "Отложена по языку", "откликнулся": "Откликнулся",
    "интервью": "Интервью", "оффер": "Оффер",
}
LANG_LABELS = {
    "DE обязателен": "Немецкий обязателен", "EN": "Английский",
    "не указан": "Язык не указан", "EN+DE желателен": "Английский, немецкий желателен",
}

# Substrings (lower-case) that identify a country in the free-form Локация column.
_COUNTRY_HINTS = {
    "NL": ("nl", "netherlands", "holland", "amsterdam", "rotterdam", "utrecht", "leiden",
           "amstelveen", "arnhem", "middelburg", "velsen", "kerkrade", "hertogenbosch",
           "maarssen", "nieuwerkerk", "etten-leur"),
    "DE": ("germany", "германия", "мангейм", "mannheim", "munich", "münchen", "hamburg",
           "frankfurt", "düsseldorf", "herzogenaurach", "darmstadt", "leon-rot", "walldorf",
           "garching", "bochum", "hannover", "köln", "cologne", "ulm", "memmingen", "berlin",
           "stuttgart", "würzburg", "erlangen", "friedrichshafen", "maulburg", "marktoberdorf",
           "nürnberg", "metzingen", "ettlingen", "burgwedel", "wetzlar"),
}


def _parse_date(s: str) -> date | None:
    """DD.MM.YYYY at the start of the string; approximate dates (~...) give None."""
    s = (s or "").strip()
    if not s or not s[0].isdigit():
        return None
    try:
        return datetime.strptime(s[:10], "%d.%m.%Y").date()
    except ValueError:
        return None


def _monday(d: date) -> date:
    return d - timedelta(days=d.weekday())


def country_of(location: str) -> str:
    """Best-effort country code from a free-form location; '' when unknown."""
    low = (location or "").lower()
    for code, hints in _COUNTRY_HINTS.items():
        for h in hints:
            # short codes must match as a whole word, not inside e.g. "Kerkrade"
            if len(h) <= 2:
                if h in low.replace(",", " ").replace("/", " ").replace("(", " ").replace(")", " ").split():
                    return code
            elif h in low:
                return code
    return ""


def _level_key(level: str) -> str:
    """Registry level as a LEVELS key, ignoring case; anything unknown counts as 'прочее'."""
    by_lower = {k.lower(): k for k in LEVELS}
    return by_lower.get((level or "").strip().lower(), "прочее")


_DEMO_COMPANIES = ("Nordlicht Systems", "Polderdata", "Kestrel Logistics", "Hanse Retail Group",
                   "Veluwe Foods", "Brightmoor Pharma", "Alder Energy", "Rheinwerk Automotive",
                   "Tulpen Bank", "Isarblick Insurance", "Delta Port Services", "Elbe Chemicals")
_DEMO_LOCATIONS = ("Amsterdam, NL", "Rotterdam, NL", "Utrecht, NL (Hybrid)", "Munich, DE",
                   "Hamburg, DE", "Frankfurt, DE (Hybrid)", "Berlin, DE", "Walldorf, DE", "Remote")
# closed statuses go to the older vacancies, open ones to the most recent
_DEMO_CLOSED = {"отклонена": 52, "отказ": 22, "затухла": 18, "интервью": 7, "в переписке": 5, "оффер": 2}
_DEMO_OPEN   = {"откликнулся": 16, "новая": 9, "к отклику": 6, "отложена (язык)": 3}


def demo_rows(today: date | None = None, weeks: int = 14) -> list[dict]:
    """Synthetic registry for the public page: the real search stays private.
    Deterministic for a given date, so a rebuild without changes gives the same file."""
    import random
    rnd = random.Random(9)
    today = today or date.today()
    n = sum(_DEMO_CLOSED.values()) + sum(_DEMO_OPEN.values())
    # activity grows over time: later days are picked more often
    days = [today - timedelta(days=i) for i in range(weeks * 7)]
    dates = sorted(rnd.choices(days, weights=[weeks * 7 - i + 20 for i in range(len(days))], k=n))

    def pool(counts):
        p = [s for s, c in counts.items() for _ in range(c)]
        rnd.shuffle(p)
        return p

    statuses = pool(_DEMO_CLOSED) + pool(_DEMO_OPEN)
    rows = []
    for d, st in zip(dates, statuses):
        lang = rnd.choices(("EN", "EN+DE желателен", "DE обязателен", "не указан"),
                           weights=(5, 2, 4 if st == "отклонена" else 1, 2))[0]
        rows.append({
            "Дата": d.strftime("%d.%m.%Y"),
            "Компания": rnd.choice(_DEMO_COMPANIES),
            "Позиция": "",
            "Локация": rnd.choice(_DEMO_LOCATIONS),
            "Тип работодателя": rnd.choices("ABC", weights=(3, 4, 3))[0],
            "Язык (требование)": lang,
            "Уровень роли": rnd.choices(LEVELS, weights=(10, 4, 5, 3, 3, 4, 5, 3))[0],
            "Статус": st,
            "Оценка матча": rnd.choice(("сильный", "хороший", "хороший", "средний", "слабый")),
        })
    return rows


def build_data(rows: list[dict], public: bool) -> dict:
    """Aggregate rows into the JSON the page renders. public=True strips identifying fields."""
    # duplicates are marked in Позиция and must not count
    rows = [r for r in rows if not (r.get("Позиция") or "").startswith("DUPLICATE")]
    n = len(rows)
    st = Counter(r.get("Статус", "") for r in rows)

    applied = sum(st[k] for k in APPLIED)
    replied = sum(st[k] for k in REPLIED)
    funnel = [
        {"label": "Вакансий разобрано",  "count": n},
        {"label": "Прошли отсев",        "count": n - st["отклонена"]},
        {"label": "Откликов отправлено", "count": applied},
        {"label": "Получили ответ",      "count": replied},
        # an offer has been through interviews, so it counts in every stage above
        {"label": "Диалог или интервью", "count": st["в переписке"] + st["интервью"] + st["оффер"]},
        {"label": "Интервью",            "count": st["интервью"] + st["оффер"]},
        {"label": "Оффер",               "count": st["оффер"]},
    ]

    status = [{"label": STATUS_LABELS.get(k, k), "count": v} for k, v in st.most_common()]

    dates = [d for d in (_parse_date(r.get("Дата", "")) for r in rows) if d]
    weekly = []
    if dates:
        per_week = Counter(_monday(d) for d in dates)
        w, last = _monday(min(dates)), _monday(max(dates))
        while w <= last:
            weekly.append({"label": w.strftime("%d.%m"), "week": w.isoformat(), "count": per_week.get(w, 0)})
            w += timedelta(days=7)

    rejected_lang = Counter(r.get("Язык (требование)", "") for r in rows if r.get("Статус") == "отклонена")
    lang = [{"label": LANG_LABELS.get(k, k), "count": v} for k, v in rejected_lang.most_common()]

    lv = {k: [0, 0, 0] for k in LEVELS}
    for r in rows:
        k = _level_key(r.get("Уровень роли", ""))
        lv[k][0] += 1
        if r.get("Статус") in REPLIED:
            lv[k][1] += 1
        if r.get("Статус") == "затухла":
            lv[k][2] += 1
    roles = [{"label": LEVEL_LABELS.get(k, k), "total": a, "responded": b, "silent": c} for k, (a, b, c) in lv.items()]

    open_rows = []
    for r in rows:
        d = _parse_date(r.get("Дата", ""))
        tier = r.get("Тип работодателя", "")
        country = country_of(r.get("Локация", ""))
        item = {
            "date": d.isoformat() if d else "",
            "week": _monday(d).isoformat() if d else "",
            "tier": tier,
            "lang": r.get("Язык (требование)", ""),
            "level": r.get("Уровень роли", ""),
            "status": r.get("Статус", ""),
            "closed": r.get("Статус", "") not in OPEN,
            "match": r.get("Оценка матча", ""),
            "ai": r.get("Уровень роли", "") == AI_LEVEL,
        }
        if public:
            item["company"] = f"Tier {tier}" + (f", {country}" if country else "")
            item["position"] = item["level"] or "—"
            item["location"] = country or "—"
        else:
            item["company"] = html.unescape(r.get("Компания", ""))
            item["position"] = html.unescape(r.get("Позиция", ""))
            item["location"] = r.get("Локация", "")
            item["note"] = r.get("Вывод / причина", "")
            item["cv"] = r.get("Версия CV", "")
            item["key"] = [r.get("Дата", ""), r.get("Компания", ""), r.get("Позиция", "")]   # exact row id for the local editor
        open_rows.append(item)
    # strictly newest first (no date sorts last); the status is a filter, not a grouping
    open_rows.sort(key=lambda o: o["date"], reverse=True)

    return {
        "meta": {"public": public, "total": n, "generated": date.today().strftime("%d.%m.%Y")},
        "funnel": funnel, "status": status, "weekly": weekly,
        "lang": lang, "roles": roles, "vacancies": open_rows,
    }


def render_html(data: dict) -> str:
    # "</" inside inline JSON would close the <script> tag early
    payload = json.dumps(data, ensure_ascii=False).replace("</", "<\\/")
    return (_TEMPLATE
            .replace("__D3_URL__", D3_URL)
            .replace("__D3_SRI__", D3_SRI)
            .replace("__ST_ORDER__", json.dumps(list(OPEN) + ["отказ", "затухла", "отклонена"], ensure_ascii=False))
            .replace("__DATA__", payload))


_TEMPLATE = """<!doctype html>
<html lang="ru">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Воронка поиска работы</title>
<style>
:root { --bg:#fafaf8; --fg:#1f2328; --muted:#6b7280; --card:#fff; --line:#e5e7eb; --bar:#3b6ea5; --bar2:#9db8d6; --warn:#c2603a; }
@media (prefers-color-scheme: dark) {
  :root { --bg:#16181d; --fg:#e6e8eb; --muted:#9aa3ad; --card:#1e2128; --line:#2f343d; --bar:#6aa0d8; --bar2:#3d5775; --warn:#e08a63; }
}
* { box-sizing:border-box; }
body { margin:0; background:var(--bg); color:var(--fg); font:15px/1.5 system-ui,-apple-system,"Segoe UI",sans-serif; }
main { max-width:none; margin:0 auto; padding:24px 16px 48px; }
.grid { display:grid; grid-template-columns:1fr; gap:16px; margin-bottom:16px; }
.grid section { margin-bottom:0; }
@media (min-width:1000px) { .grid { grid-template-columns:1fr 1fr; } }
h1 { font-size:24px; margin:0 0 4px; }
.sub { color:var(--muted); margin:0 0 24px; }
section { background:var(--card); border:1px solid var(--line); border-radius:10px; padding:16px; margin-bottom:16px; }
h2 { font-size:16px; margin:0 0 4px; }
.hint { color:var(--muted); font-size:13px; margin:0 0 12px; }
svg { width:100%; height:auto; display:block; font-size:13px; }
svg text { fill:var(--fg); }
svg .muted, .axis text { fill:var(--muted); }
.axis path, .axis line { stroke:var(--line); }
.bar { fill:var(--bar); }
.bar2 { fill:var(--bar2); }
.warn { fill:var(--warn); }
.filters { display:flex; gap:12px; flex-wrap:wrap; margin-bottom:12px; }
.filters label { font-size:13px; color:var(--muted); }
select { margin-left:6px; padding:4px 6px; background:var(--card); color:var(--fg); border:1px solid var(--line); border-radius:6px; }
.wrap { }
table { border-collapse:collapse; width:100%; table-layout:fixed; font-size:12.5px; line-height:1.35; }
th, td { text-align:left; padding:4px 6px; border-bottom:1px solid var(--line); vertical-align:top; }
th { cursor:pointer; user-select:none; color:var(--muted); font-weight:600; white-space:nowrap; position:sticky; top:0; background:var(--card); box-shadow:0 1px 0 var(--line); }
td.c-date, td.c-tier, td.c-lang, td.c-match, td.c-status { white-space:nowrap; }
th.c-date { width:48px; } th.c-company { width:230px; } th.c-position { width:290px; } th.c-location { width:170px; }
th.c-tier { width:44px; } th.c-lang { width:110px; } th.c-level { width:105px; } th.c-status { width:115px; } th.c-match { width:72px; } th.c-cv { width:140px; }
td { overflow-wrap:anywhere; }
tr.closed td { opacity:.55; }
tr.ai td:first-child { box-shadow:inset 4px 0 0 var(--bar); }
tr.ai td.c-position, tr.ai td.c-company { font-weight:700; }
tr.dim td { opacity:.3; }
.filters label.chk { color:var(--fg); cursor:pointer; }
td select { margin:0; max-width:100%; font-size:12px; }
.note.edit { cursor:text; }
textarea.ed { width:100%; box-sizing:border-box; min-height:64px; font:inherit; background:var(--card); color:var(--fg); border:1px solid var(--line); border-radius:6px; padding:4px; }
.edbtn { margin:4px 6px 0 0; padding:2px 8px; font-size:12px; }
#toast { position:fixed; right:16px; bottom:16px; background:var(--card); color:var(--fg); border:1px solid var(--line); border-radius:8px; padding:8px 12px; font-size:13px; display:none; }
.note { display:-webkit-box; -webkit-line-clamp:2; -webkit-box-orient:vertical; overflow:hidden; cursor:pointer; }
.note.c3 { -webkit-line-clamp:3; }
.note.full { display:block; }
.empty { color:var(--muted); padding:12px 0; }
</style>
</head>
<body>
<main>
  <h1>Воронка поиска работы</h1>
  <p class="sub" id="sub"></p>
  <div class="grid">
  <section><h2>Воронка</h2><p class="hint">Доля считается от всех разобранных вакансий.</p><div id="funnel"></div></section>
  <section><h2>Статусы</h2><div id="status"></div></section>
  <section><h2>Вакансии по неделям</h2><p class="hint">Неделя начинается с понедельника.</p><div id="weekly"></div></section>
  <section><h2>Ответы по уровню роли</h2><p class="hint">Тёмная часть полосы: получили ответ (переписка, интервью, отказ, оффер). В подписи: сколько затухли.</p><div id="roles"></div></section>
  <section><h2>Язык в отсеве</h2><p class="hint">Требование к языку у вакансий, отсеянных до отклика.</p><div id="lang"></div></section>
  </div>
  <section>
    <h2>Все вакансии</h2>
    <p class="hint">Все вакансии реестра, новые сверху. Закрытые (отказ, затухла, отклонена) бледнее. Фильтр «Незакрытые» оставляет интервью, переписку, отклик, «к отклику», «новая», «отложена». Вывод свёрнут до 2 строк: клик раскрывает текст, полный текст в подсказке.</p>
    <div class="filters">
      <label>Статус <select id="f-status"></select></label>
      <label>Неделя <select id="f-week"></select></label>
      <label class="chk"><input type="checkbox" id="f-ai"> Подсветить только AI</label>
    </div>
    <div class="wrap" id="table"></div>
    <div id="toast"></div>
  </section>
</main>
<script src="__D3_URL__" integrity="__D3_SRI__" crossorigin="anonymous"></script>
<script type="application/json" id="data">__DATA__</script>
<script>
const D = JSON.parse(document.getElementById('data').textContent);
const ALL = 'Все';

document.getElementById('sub').textContent =
  D.meta.public
    ? `Демонстрационные данные: ${D.meta.total} сгенерированных вакансий, не реальный поиск. Обновлено ${D.meta.generated}.`
    : `Вакансий в учёте: ${D.meta.total}. Обновлено ${D.meta.generated}.`;

function hbars(sel, items, fmt) {
  const el = d3.select(sel);
  if (!items.length) { el.append('p').attr('class', 'empty').text('Нет данных'); return; }
  const W = 680, row = 30, L = 250, R = 90, H = items.length * row + 4;
  const svg = el.append('svg').attr('viewBox', `0 0 ${W} ${H}`);
  const x = d3.scaleLinear([0, d3.max(items, d => d.count) || 1], [0, W - L - R]);
  const g = svg.selectAll('g').data(items).join('g').attr('transform', (d, i) => `translate(0,${i * row})`);
  g.append('text').attr('x', L - 8).attr('y', row / 2).attr('text-anchor', 'end').attr('dominant-baseline', 'middle').text(d => d.label);
  g.append('rect').attr('class', 'bar').attr('x', L).attr('y', 4).attr('height', row - 10).attr('rx', 3).attr('width', d => Math.max(x(d.count), 1));
  g.append('text').attr('x', d => L + Math.max(x(d.count), 1) + 6).attr('y', row / 2).attr('dominant-baseline', 'middle').text(fmt || (d => d.count));
}

function weekly(sel, items) {
  const el = d3.select(sel);
  if (!items.length) { el.append('p').attr('class', 'empty').text('Нет данных'); return; }
  const W = 640, H = 220, m = {t: 10, r: 10, b: 30, l: 32};
  const svg = el.append('svg').attr('viewBox', `0 0 ${W} ${H}`);
  const x = d3.scaleBand(items.map(d => d.label), [m.l, W - m.r]).padding(0.2);
  const y = d3.scaleLinear([0, d3.max(items, d => d.count) || 1], [H - m.b, m.t]).nice();
  const step = Math.ceil(items.length / 12);
  svg.append('g').attr('class', 'axis').attr('transform', `translate(0,${H - m.b})`)
    .call(d3.axisBottom(x).tickValues(x.domain().filter((_, i) => i % step === 0)).tickSizeOuter(0));
  svg.append('g').attr('class', 'axis').attr('transform', `translate(${m.l},0)`).call(d3.axisLeft(y).ticks(5));
  svg.selectAll('rect').data(items).join('rect').attr('class', 'bar')
    .attr('x', d => x(d.label)).attr('width', x.bandwidth())
    .attr('y', d => y(d.count)).attr('height', d => y(0) - y(d.count)).attr('rx', 2)
    .append('title').text(d => `Неделя с ${d.label}: ${d.count}`);
}

function roles(sel, items) {
  const el = d3.select(sel);
  const W = 640, row = 36, L = 210, R = 190, H = items.length * row + 4;
  const svg = el.append('svg').attr('viewBox', `0 0 ${W} ${H}`);
  const x = d3.scaleLinear([0, d3.max(items, d => d.total) || 1], [0, W - L - R]);
  const g = svg.selectAll('g').data(items).join('g').attr('transform', (d, i) => `translate(0,${i * row})`);
  g.append('text').attr('x', L - 8).attr('y', row / 2).attr('text-anchor', 'end').attr('dominant-baseline', 'middle').text(d => d.label);
  g.append('rect').attr('class', 'bar2').attr('x', L).attr('y', 6).attr('height', row - 14).attr('rx', 3).attr('width', d => Math.max(x(d.total), 1));
  g.append('rect').attr('class', 'bar').attr('x', L).attr('y', 6).attr('height', row - 14).attr('rx', 3).attr('width', d => x(d.responded));
  g.append('text').attr('x', d => L + Math.max(x(d.total), 1) + 6).attr('y', row / 2).attr('dominant-baseline', 'middle')
    .text(d => `${d.responded} из ${d.total}` + (d.total ? ` (${Math.round(100 * d.responded / d.total)}%)` : '') + (d.silent ? `, затухли: ${d.silent}` : ''));
}

hbars('#funnel', D.funnel, d => `${d.count} (${D.meta.total ? Math.round(100 * d.count / D.meta.total) : 0}%)`);
hbars('#status', D.status);
weekly('#weekly', D.weekly);
hbars('#lang', D.lang);
roles('#roles', D.roles);

// open vacancies table
const COLS = D.meta.public
  ? [['date', 'Дата'], ['company', 'Работодатель'], ['position', 'Роль'], ['location', 'Страна'], ['lang', 'Язык'], ['status', 'Статус'], ['match', 'Матч']]
  : [['date', 'Дата'], ['company', 'Компания'], ['position', 'Позиция'], ['location', 'Локация'], ['tier', 'Тип'], ['lang', 'Язык'], ['level', 'Уровень'], ['status', 'Статус'], ['match', 'Матч'], ['note', 'Вывод'], ['cv', 'CV']];

function fill(id, values) {
  const s = document.getElementById(id);
  [ALL, ...values].forEach(v => { const o = document.createElement('option'); o.value = v; o.textContent = v; s.appendChild(o); });
  s.addEventListener('change', renderTable);
}
const OPEN_ST = 'Незакрытые', ST_ORDER = __ST_ORDER__;
fill('f-status', [OPEN_ST, ...[...new Set(D.vacancies.map(o => o.status))].sort((a, b) => (ST_ORDER.indexOf(a) + 1 || 99) - (ST_ORDER.indexOf(b) + 1 || 99))]);
document.getElementById('f-ai').addEventListener('change', renderTable);
fill('f-week', [...new Set(D.vacancies.map(o => o.week).filter(Boolean))].sort().reverse());

let sortKey = 'date', sortDir = -1;
const MATCH_RANK = {'сильный': 0, 'хороший': 1, 'средний': 2, 'слабый': 3};
function sortVal(o, k) {
  if (k === 'match') return o.match in MATCH_RANK ? MATCH_RANK[o.match] : 99;
  if (k === 'status') return ST_ORDER.indexOf(o.status) + 1 || 99;
  return o[k] || '';
}
function sortRows(rows) {
  const idx = new Map(D.vacancies.map((o, i) => [o, i]));
  return rows.slice().sort((a, b) => {
    const x = sortVal(a, sortKey), y = sortVal(b, sortKey);
    if (x === '' && y !== '') return 1;
    if (y === '' && x !== '') return -1;
    const c = typeof x === 'number' ? x - y : String(x).localeCompare(String(y), 'ru', {numeric: true, sensitivity: 'base'});
    return (sortDir * c) || (idx.get(a) - idx.get(b));
  });
}
function setSort(k) {
  if (sortKey === k) sortDir = -sortDir;
  else { sortKey = k; sortDir = (k === 'date') ? -1 : 1; }
  renderTable();
}

// ---- local editor (only when the page is served by the MCP server on 127.0.0.1)
const EDIT = D.meta.edit || null;
function toast(t) { const e = document.getElementById('toast'); e.textContent = t; e.style.display = 'block'; clearTimeout(toast.t); toast.t = setTimeout(() => e.style.display = 'none', 4000); }
async function save(o, patch) {
  try {
    const r = await fetch('/api/update', {method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify({token: EDIT.token, key: o.key, ...patch})});
    const j = await r.json();
    if (!j.ok) throw new Error(j.msg);
    if (patch.status) { o.status = patch.status; o.closed = !EDIT.open.includes(patch.status); }
    if (patch.conclusion) o.note = patch.conclusion;
    toast('Сохранено в реестре. Графики обновятся после перезагрузки страницы.');
  } catch (e) { toast('Не сохранено: ' + e.message); }
  renderTable();
}
function statusSelect(o) {
  const s = document.createElement('select');
  [...new Set([o.status, ...EDIT.statuses])].forEach(v => { const op = document.createElement('option'); op.value = v; op.textContent = v; if (v === o.status) op.selected = true; s.appendChild(op); });
  s.addEventListener('change', () => save(o, {status: s.value}));
  return s;
}
function noteEditor(o) {
  const d = document.createElement('div'); d.className = 'note c3 edit'; d.textContent = o.note || '(пусто, нажми, чтобы написать)'; d.title = 'Нажми, чтобы изменить';
  d.addEventListener('click', () => {
    const box = document.createElement('div'), ta = document.createElement('textarea'); ta.className = 'ed'; ta.value = o.note || '';
    const ok = document.createElement('button'); ok.className = 'edbtn'; ok.textContent = 'Сохранить';
    const no = document.createElement('button'); no.className = 'edbtn'; no.textContent = 'Отмена';
    ok.addEventListener('click', () => { const v = ta.value.trim(); if (!v) { toast('Пустой комментарий не сохраняется'); return; } save(o, {conclusion: v}); });
    no.addEventListener('click', renderTable);
    box.append(ta, ok, no); d.replaceWith(box); ta.focus();
  }, {once: true});
  return d;
}

function renderTable() {
  const fs = document.getElementById('f-status').value, fw = document.getElementById('f-week').value;
  const rows = sortRows(D.vacancies.filter(o => (fs === ALL || (fs === OPEN_ST ? !o.closed : o.status === fs)) && (fw === ALL || o.week === fw)));
  const onlyAi = document.getElementById('f-ai').checked;
  const box = document.getElementById('table');
  box.textContent = '';
  if (!rows.length) { const p = document.createElement('p'); p.className = 'empty'; p.textContent = 'Ничего не найдено'; box.appendChild(p); return; }
  const t = document.createElement('table');
  const hr = t.createTHead().insertRow();
  COLS.forEach(([k, name]) => { const th = document.createElement('th'); th.className = 'c-' + k; th.textContent = name + (k === sortKey ? (sortDir > 0 ? ' ▲' : ' ▼') : ''); th.title = 'Сортировать'; th.addEventListener('click', () => setSort(k)); hr.appendChild(th); });
  const tb = t.createTBody();
  rows.forEach(o => {
    const tr = tb.insertRow(); tr.className = [o.closed ? 'closed' : '', o.ai ? 'ai' : '', onlyAi && !o.ai ? 'dim' : ''].join(' ').trim();
    COLS.forEach(([k]) => {
      const td = tr.insertCell(); td.className = 'c-' + k;
      const v = o[k] || '';
      if (EDIT && k === 'status' && o.key) {
        td.appendChild(statusSelect(o));
      } else if (EDIT && k === 'note' && o.key) {
        td.appendChild(noteEditor(o));
      } else if (['note', 'company', 'position', 'location', 'cv'].includes(k)) {
        const d = document.createElement('div'); d.className = k === 'note' ? 'note' : 'note c3'; d.textContent = v; d.title = v;
        d.addEventListener('click', () => d.classList.toggle('full'));
        td.appendChild(d);
      } else if (k === 'date') {
        td.textContent = v ? v.slice(8, 10) + '.' + v.slice(5, 7) : '';
      } else { td.textContent = v; }
    });
  });
  box.appendChild(t);
}
renderTable();
</script>
</body>
</html>
"""

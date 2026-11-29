"""Read-only access to the digest JSON files (data/digest_*.json) written by tools/digest_build.py
(or converted from the older markdown digests by tools/digest_to_json.py).

Used by the MCP tools search_digest_postings and get_vacancy_text in server.py. Nothing here writes files.
"""

import json
import re
from pathlib import Path

JOB_ID = re.compile(r"jobs/view/(\d+)")
DIGEST_REF = re.compile(r"[Дд]айджест\w*\s*(?:AI\s*)?(\d{1,2}\.\d{1,2})(?:\s*№\s*([\d,\s\-–]+))?")
NUMBER_RANGE = re.compile(r"(\d+)\s*[-–]\s*(\d+)")


def _dd_mm(date: str) -> str:
    """'2026-11-27' or '2026-11-17_recheck' -> '27.11' (the way the registry notes write digest dates)."""
    m = re.match(r"(\d{4})-(\d\d)-(\d\d)", date or "")
    return f"{m.group(3)}.{m.group(2)}" if m else (date or "")


def load_postings(data_dir: Path) -> list[dict]:
    """All postings of all digest JSON files, newest digest first.
    Every posting gets `digest` ('27.11'), `digest_file` and `also_in` (other digests with the same ID)."""
    files = sorted(Path(data_dir).glob("digest_*.json"), reverse=True)
    postings: list[dict] = []
    for f in files:
        try:
            data = json.loads(f.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        for p in data.get("postings", []):
            p = dict(p)
            p["digest"] = _dd_mm(data.get("date", ""))
            p["digest_file"] = data.get("file", f.stem)
            postings.append(p)
    by_id: dict[str, list[dict]] = {}
    for p in postings:
        by_id.setdefault(p["id"], []).append(p)
    for group in by_id.values():
        for p in group:
            p["also_in"] = [q["digest_file"] for q in group if q is not p]
    return postings


def _contains(value: str, needle: str) -> bool:
    return not needle or needle.lower() in (value or "").lower()


def brief(p: dict) -> dict:
    """Posting without the long text: for lists."""
    return {
        "id": p["id"], "title": p.get("title", ""), "company": p.get("company", ""), "location": p.get("location", ""),
        "digest": p["digest"], "number": p.get("number"), "bucket": p.get("bucket", ""), "url": p.get("url", ""),
        "has_text": "text" in p,
    }


def search(data_dir: Path, company: str = "", query: str = "", digest: str = "", bucket: str = "", limit: int = 30) -> list[dict]:
    """Postings of the digests filtered by company / words in the title / digest date ('27.11') / bucket ('A', 'lang', ...).
    The same ID in several digests is listed once (the newest digest)."""
    seen, out = set(), []
    for p in load_postings(data_dir):
        if p["id"] in seen:
            continue
        if not (_contains(p.get("company", ""), company) and _contains(p.get("title", ""), query)):
            continue
        if digest and p["digest"] != digest:
            continue
        if bucket and p.get("bucket", "").lower() != bucket.lower():
            continue
        seen.add(p["id"])
        out.append(brief(p))
        if limit and len(out) >= limit:
            break
    return out


def get_text(data_dir: Path, id: str = "", digest: str = "", number: int = 0, company: str = "", position: str = "",
             max_chars: int = 0) -> dict:
    """One posting with its text. Lookup order: id, digest + number, company + position.
    Several matches by company/position -> {"candidates": [...]} without text.
    A posting that has no text (repeat, discarded) -> {"error": "text not saved", ...} with the reason from the digest."""
    postings = load_postings(data_dir)
    if id:
        found = [p for p in postings if p["id"] == id.strip()]
    elif digest and number:
        found = [p for p in postings if p["digest"] == digest and str(p.get("number")) == str(number) and "text" in p]
    elif company or position:
        found, seen = [], set()
        for p in postings:
            if p["id"] in seen or not (_contains(p.get("company", ""), company) and _contains(p.get("title", ""), position)):
                continue
            seen.add(p["id"])
            found.append(p)
    else:
        return {"error": "give id, or digest + number, or company/position"}
    if not found:
        return {"error": "not found in any digest"}
    with_text = [p for p in found if "text" in p]
    if not id and not (digest and number) and len(found) > 1:
        return {"candidates": [brief(p) for p in found[:20]]}
    p = (with_text or found)[0]            # newest digest first; prefer one that has a text
    if "text" not in p:
        return {**{k: p.get(k, "") for k in ("id", "title", "company", "location", "url", "bucket")}, "digest": p["digest"],
                "error": "text not saved (repeat or discarded: see evidence)",
                "evidence": p.get("evidence", ""), "index_row": p.get("index_row", "")}
    text = p["text"]
    truncated = bool(max_chars and len(text) > max_chars)
    return {
        "id": p["id"], "title": p.get("title", ""), "company": p.get("company", ""), "location": p.get("location", ""),
        "url": p.get("url", ""), "digest": p["digest"], "number": p.get("number"), "bucket": p.get("bucket", ""),
        "flag": p.get("flag", ""), "note": p.get("note", ""), "also_in": p.get("also_in", []),
        "text": text[:max_chars] if truncated else text, "truncated": truncated,
    }


def refs_from_note(note: str) -> dict:
    """Job IDs and digest references found in a registry note ('Вывод / причина'):
    {'job_ids': ['4495500166'], 'digests': [{'date': '27.11', 'numbers': [7]}]}."""
    ids = list(dict.fromkeys(JOB_ID.findall(note or "")))
    digests = []
    for m in DIGEST_REF.finditer(note or ""):
        numbers: list[int] = []
        for part in (m.group(2) or "").replace(" ", "").split(","):
            r = NUMBER_RANGE.fullmatch(part)
            if r:
                numbers += list(range(int(r.group(1)), int(r.group(2)) + 1))
            elif part.isdigit():
                numbers.append(int(part))
        digests.append({"date": m.group(1).zfill(5), "numbers": numbers})
    return {"job_ids": ids, "digests": digests}

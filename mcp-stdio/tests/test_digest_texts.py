"""list_vacancies filters + the read-only digest tools (search_digest_postings, get_vacancy_text)."""
import csv
import json
import sys
from pathlib import Path

import pytest

import digests
import server

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "tools"))
import digest_to_json  # noqa: E402
from digest_tools import clean_text  # noqa: E402

ROWS = [
    ("27.11.2026", "Freudenberg Group", "IT Project/Program Manager – SAP", "к отклику",
     "Дайджест 27.11 №2. https://www.linkedin.com/jobs/view/4495500166/ Weinheim, 15 км от Мангейма. " + "Длинная заметка. " * 30),
    ("20.11.2026", "SAP SE", "Chief Solution Strategist", "к отклику", "Дайджест 20.11 №3-4; повторно в дайджесте 17.11 №1,5"),
    ("12.11.2026", "SAP SE", "DUPLICATE Chief Solution Strategist", "отклонена", "дубль"),
    ("~июль 2026", "Sixt", "Head of SAP", "отклонена", "без даты"),
]


def _posting(pid, title, company, bucket, number=None, text=None, **kw):
    p = dict(id=pid, title=title, company=company, location="Weinheim", url=f"https://www.linkedin.com/jobs/view/{pid}/",
             bucket=bucket, flag="", note="", evidence="")
    if text is not None:
        p.update(number=number, text=text)
    p.update(kw)
    return p


@pytest.fixture
def env(tmp_path, monkeypatch):
    monkeypatch.setattr(server, "DATA_DIR", tmp_path)
    monkeypatch.setattr(server, "VACANCIES_FILE", tmp_path / "vacancies.csv")
    with open(tmp_path / "vacancies.csv", "w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=server.COLUMNS)
        w.writeheader()
        for date, company, position, status, note in ROWS:
            w.writerow({c: "" for c in server.COLUMNS} | {"Дата": date, "Компания": company, "Позиция": position,
                                                          "Статус": status, "Вывод / причина": note})
    (tmp_path / "digest_2026-11-20.json").write_text(json.dumps(dict(date="2026-11-20", file="digest_2026-11-20", postings=[
        _posting("4495500166", "IT Project/Program Manager – SAP (old copy)", "Freudenberg Group", "A", 1, "old text"),
        _posting("4400000001", "Chief Solution Strategist", "SAP", "A", 3, "SAP text"),
        _posting("4400000002", "Business Analyst", "SAP", "lang", evidence='"Fluent German required"'),
    ])), encoding="utf-8")
    (tmp_path / "digest_2026-11-27.json").write_text(json.dumps(dict(date="2026-11-27", file="digest_2026-11-27", postings=[
        _posting("4495500166", "IT Project/Program Manager – SAP", "Freudenberg Group", "A", 2, "Lead end-to-end delivery of SAP projects"),
        _posting("a15719-44596281-1125-S", "Portfolio Manager", "Allianz", "A", 9, "non-numeric id text"),
        _posting("4493652042", "Projektmanager S/4HANA", "PERI", "repeat", evidence="digest 24.11.", index_row="| PERI | ..."),
    ])), encoding="utf-8")
    return tmp_path


# ── list_vacancies ────────────────────────────────────────────────────────────
def test_default_hides_duplicates_and_keeps_everything_else(env):
    rows = server.list_vacancies()
    assert len(rows) == 3 and not any(r["Позиция"].startswith("DUPLICATE") for r in rows)
    assert len(server.list_vacancies(include_duplicates=True)) == 4


def test_filters_company_position_status_limit(env):
    assert [r["Компания"] for r in server.list_vacancies(company="freud")] == ["Freudenberg Group"]
    assert len(server.list_vacancies(company="SAP", status="к отклику")) == 1
    assert len(server.list_vacancies(position="head of")) == 1
    assert len(server.list_vacancies(limit=2)) == 2


def test_date_from_skips_unreadable_dates(env):
    assert {r["Компания"] for r in server.list_vacancies(date_from="20.11.2026")} == {"Freudenberg Group", "SAP SE"}
    with pytest.raises(ValueError):
        server.list_vacancies(date_from="yesterday")


def test_brief_shortens_the_note_and_extracts_refs(env):
    r = server.list_vacancies(company="Freudenberg", brief=True)[0]
    assert "Вывод / причина" not in r and len(r["note_excerpt"]) == 160
    assert r["refs"] == {"job_ids": ["4495500166"], "digests": [{"date": "27.11", "numbers": [2]}]}
    sap = server.list_vacancies(company="SAP", brief=True)[0]["refs"]
    assert sap["digests"] == [{"date": "20.11", "numbers": [3, 4]}, {"date": "17.11", "numbers": [1, 5]}]


# ── digest tools ──────────────────────────────────────────────────────────────
def test_search_lists_each_id_once_newest_first(env):
    found = server.search_digest_postings(company="Freudenberg")
    assert len(found) == 1 and found[0]["digest"] == "27.11" and found[0]["has_text"]
    assert {p["id"] for p in server.search_digest_postings(company="SAP", limit=0)} == {"4400000001", "4400000002"}
    assert [p["id"] for p in server.search_digest_postings(bucket="lang")] == ["4400000002"]
    assert [p["id"] for p in server.search_digest_postings(digest="27.11", limit=0)][:1] == ["4495500166"]


def test_get_text_by_id_digest_number_and_name(env):
    by_id = server.get_vacancy_text(id="4495500166")
    assert by_id["text"].startswith("Lead end-to-end") and by_id["digest"] == "27.11" and by_id["also_in"] == ["digest_2026-11-20"]
    assert server.get_vacancy_text(digest="20.11", number=3)["id"] == "4400000001"
    assert server.get_vacancy_text(company="SAP", position="strategist")["id"] == "4400000001"
    assert server.get_vacancy_text(id="a15719-44596281-1125-S")["text"] == "non-numeric id text"


def test_get_text_candidates_truncation_and_missing(env):
    many = server.get_vacancy_text(company="SAP")
    assert "candidates" in many and "text" not in many
    cut = server.get_vacancy_text(id="4495500166", max_chars=5)
    assert cut["text"] == "Lead " and cut["truncated"] is True
    assert "error" in server.get_vacancy_text(id="nope")
    assert "error" in server.get_vacancy_text()


def test_posting_without_text_returns_the_reason(env):
    r = server.get_vacancy_text(id="4400000002")
    assert r["error"].startswith("text not saved") and "Fluent German" in r["evidence"]
    assert "index_row" in server.get_vacancy_text(id="4493652042")


def test_digest_tools_do_not_touch_the_registry(env):
    before = (env / "vacancies.csv").read_bytes()
    server.search_digest_postings(company="SAP")
    server.get_vacancy_text(id="4495500166")
    assert (env / "vacancies.csv").read_bytes() == before


# ── tools/: clean_text and the markdown -> JSON converter ──────────────────────
def test_clean_text_removes_page_chrome_but_keeps_the_posting():
    raw = "Role (m/f/d)\n\n Email or phone\n Password\n Show \n Forgot password? \n Sign in\n New to LinkedIn? Join now \n" \
          "Fluent German required.\n Show more\n Seniority level\n Mid-Senior level\nstellenangebotsart: ARBEIT\narbeitszeitTeilzeit: False\n"
    assert clean_text(raw) == "Role (m/f/d)\nFluent German required.\nSeniority level\nMid-Senior level\nstellenangebotsart: ARBEIT"


def test_converter_handles_both_families_and_a_stray_heading(tmp_path):
    (tmp_path / "digest_2026-11-05_texts.md").write_text(
        "# Full posting texts\n\n---\n\n## 1. Lead | ACME | Berlin\nID 4400000009 | https://www.linkedin.com/jobs/view/4400000009/\n\n"
        "Intro\n## Tasks and Qualifications:\nDo things\n\n---\n\n## A2. Odd | Bertrandt | \nID w2-4797de_D | https://example.org/x | Criteria on page: y\n\nBody 2\n",
        encoding="utf-8")
    (tmp_path / "digest_2026-10-29_texts.md").write_text(
        "# Texts\n\n---\n\n## 1. SAP: Forward Deployed Expert\n- Location: Garching\n- Link: https://www.linkedin.com/jobs/view/4422021286/\n\nBody old\n",
        encoding="utf-8")
    (tmp_path / "digest_2026-11-05.md").write_text(
        "## Repeats\n\n| Company | Position | Where | Link |\n|---|---|---|---|\n| PERI | PM | digest 24.11 | https://www.linkedin.com/jobs/view/4493652042/ |\n",
        encoding="utf-8")
    made = digest_to_json.convert(str(tmp_path))
    assert {m[0] for m in made} == {"digest_2026-11-05", "digest_2026-10-29"}
    new = {p["id"]: p for p in json.loads((tmp_path / "digest_2026-11-05.json").read_text())["postings"]}
    assert new["4400000009"]["number"] == "1" and "## Tasks and Qualifications:" in new["4400000009"]["text"]
    assert new["w2-4797de_D"]["number"] == "A2" and new["w2-4797de_D"]["text"] == "Body 2"
    assert new["4493652042"]["bucket"] == "repeat" and "digest 24.11" in new["4493652042"]["evidence"] and "text" not in new["4493652042"]
    old = json.loads((tmp_path / "digest_2026-10-29.json").read_text())["postings"][0]
    assert (old["id"], old["company"], old["title"], old["location"]) == ("4422021286", "SAP", "Forward Deployed Expert", "Garching")
    assert digest_to_json.convert(str(tmp_path)) == []                    # never overwrites


def test_refs_from_note_handles_plain_notes():
    assert digests.refs_from_note("") == {"job_ids": [], "digests": []}
    assert digests.refs_from_note("Дайджест 7.11 №2")["digests"] == [{"date": "07.11", "numbers": [2]}]

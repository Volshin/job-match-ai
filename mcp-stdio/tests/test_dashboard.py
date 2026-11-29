import json
import re

import dashboard
from server import _build_dashboard

COLUMNS = ["Дата", "Компания", "Позиция", "Локация", "Источник", "Тип работодателя",
           "Язык (требование)", "Уровень роли", "Статус", "Оценка матча", "Вывод / причина", "Версия CV"]


def row(**kw):
    base = {c: "" for c in COLUMNS}
    base.update({"Дата": "13.07.2026", "Компания": "Acme GmbH", "Позиция": "SAP Lead",
                 "Локация": "Munich (Hybrid)", "Тип работодателя": "A", "Язык (требование)": "EN",
                 "Уровень роли": "Team Lead", "Статус": "новая", "Оценка матча": "хороший",
                 "Вывод / причина": "секретная заметка", "Версия CV": "cv-secret-v3"})
    base.update(kw)
    return base


ROWS = [
    row(Статус="отклонена", **{"Язык (требование)": "DE обязателен"}),
    row(Статус="откликнулся", Дата="21.07.2026"),
    row(Статус="в переписке", Дата="22.07.2026"),
    row(Статус="затухла", Дата="23.07.2026"),
    row(Статус="новая", Дата="~31.08.2026"),
    row(Статус="новая", Позиция="DUPLICATE of Acme"),
]


def counts(data, key="funnel"):
    return [x["count"] for x in data[key]]


def test_funnel_and_duplicates():
    d = dashboard.build_data(ROWS, public=False)
    assert d["meta"]["total"] == 5  # DUPLICATE row is not counted
    # reviewed, passed, applied, replied, dialogue, interview, offer
    assert counts(d) == [5, 4, 3, 1, 1, 0, 0]


def test_weekly_fills_gaps_and_skips_approximate_dates():
    d = dashboard.build_data(ROWS, public=False)
    weeks = {w["week"]: w["count"] for w in d["weekly"]}
    assert weeks["2026-07-13"] == 1
    assert weeks["2026-07-20"] == 3
    assert len(d["weekly"]) == 2  # "~31.08.2026" is ignored


def test_language_only_counts_rejected():
    d = dashboard.build_data(ROWS, public=False)
    assert d["lang"] == [{"label": "Немецкий обязателен", "count": 1}]


def test_roles_responded_and_silent():
    d = dashboard.build_data(ROWS, public=False)
    lead = next(r for r in d["roles"] if r["label"] == "Team Lead")
    assert (lead["total"], lead["responded"], lead["silent"]) == (5, 1, 1)


def test_vacancies_private_vs_public():
    private = dashboard.build_data(ROWS, public=False)["vacancies"]
    public = dashboard.build_data(ROWS, public=True)["vacancies"]
    # every row of the registry is listed; the DUPLICATE row is not
    assert len(private) == len(public) == len(ROWS) - 1
    assert any(o["closed"] for o in private) and any(not o["closed"] for o in private)
    first_open = next(o for o in private if o["company"] == "Acme GmbH")
    assert first_open["note"] == "секретная заметка"
    p = next(o for o in public if o["position"] == "Team Lead")
    assert p["company"] == "Tier A, DE"
    assert not {"note", "cv"} & set(p)


def test_vacancies_sorted_by_date_and_full_company_name():
    rows = [
        row(Статус="новая", Дата="30.10.2026"),
        row(Статус="отказ", Дата="01.12.2026"),
        row(Статус="интервью", Дата="01.09.2026", Компания="SARIA Food &amp; Pharma (через агентство)"),
        row(Статус="к отклику", Дата="04.11.2026"),
        row(Статус="отклонена", Дата="15.10.2026"),
        row(Статус="новая", Дата="~июль 2026"),
    ]
    out = dashboard.build_data(rows, public=False)["vacancies"]
    assert [o["date"] for o in out] == ["2026-12-01", "2026-11-04", "2026-10-30", "2026-10-15", "2026-09-01", ""]
    assert [o["closed"] for o in out] == [True, False, False, True, False, False]
    saria = next(o for o in out if o["status"] == "интервью")
    assert saria["company"] == "SARIA Food & Pharma (через агентство)"  # whole name, entities decoded


def test_country_of():
    assert dashboard.country_of("Amsterdam, NL (Hybrid)") == "NL"
    assert dashboard.country_of("Munich") == "DE"
    assert dashboard.country_of("Sankt Leon-Rot, DE") == "DE"
    assert dashboard.country_of("Москва") == ""


def test_public_html_has_no_private_strings(tmp_path):
    out = tmp_path / "docs" / "index.html"
    msg = _build_dashboard(ROWS, True, out)
    text = out.read_text(encoding="utf-8")
    assert str(out) in msg
    for secret in ("Acme", "секретная заметка", "cv-secret-v3", "SAP Lead"):
        assert secret not in text


def test_private_html_has_details_and_valid_json(tmp_path):
    out = tmp_path / "dashboard.html"
    _build_dashboard(ROWS, False, out)
    text = out.read_text(encoding="utf-8")
    assert "d3@7.9.0" in text and "sha384-" in text
    payload = re.search(r'id="data">(.*?)</script>', text, re.S).group(1)
    data = json.loads(payload)
    assert data["vacancies"][0]["note"] == "секретная заметка"


def test_script_end_tag_in_data_is_escaped(tmp_path):
    out = tmp_path / "x.html"
    _build_dashboard([row(Статус="новая", **{"Вывод / причина": "</script><b>"})], False, out)
    text = out.read_text(encoding="utf-8")
    assert text.count("</script>") == 3  # d3, data, code: none from the note
    payload = re.search(r'id="data">(.*?)</script>', text, re.S).group(1)
    assert json.loads(payload)["vacancies"][0]["note"] == "</script><b>"


def test_empty_registry(tmp_path):
    out = tmp_path / "x.html"
    _build_dashboard([], True, out)
    assert out.exists()


def test_demo_rows_give_a_full_funnel():
    rows = dashboard.demo_rows(today=dashboard.date(2026, 10, 29))
    assert rows == dashboard.demo_rows(today=dashboard.date(2026, 10, 29))  # deterministic
    f = counts(dashboard.build_data(rows, public=True))
    assert f == sorted(f, reverse=True)  # every stage is at most the previous one
    assert f[-1] >= 1  # at least one offer


def test_offer_counts_in_all_later_stages():
    d = dashboard.build_data([row(Статус="оффер")], public=False)
    assert counts(d) == [1, 1, 1, 1, 1, 1, 1]


def test_registry_write_refreshes_personal_dashboard(tmp_path, monkeypatch):
    import server
    monkeypatch.setattr(server, "DATA_DIR", tmp_path)
    monkeypatch.setattr(server, "VACANCIES_FILE", tmp_path / "vacancies.csv")
    monkeypatch.setattr(server, "PRIVATE_DASHBOARD", tmp_path / "dashboard.html")
    server._write_rows([row(Компания="Fresh Corp")])
    assert "Fresh Corp" in (tmp_path / "dashboard.html").read_text(encoding="utf-8")


def test_dashboard_failure_does_not_break_the_write(tmp_path, monkeypatch):
    import server
    monkeypatch.setattr(server, "DATA_DIR", tmp_path)
    monkeypatch.setattr(server, "VACANCIES_FILE", tmp_path / "vacancies.csv")
    monkeypatch.setattr(server, "_build_dashboard", lambda *a: 1 / 0)
    server._write_rows([row()])
    assert (tmp_path / "vacancies.csv").exists()

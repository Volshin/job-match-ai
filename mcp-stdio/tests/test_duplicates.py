import csv

import pytest

import server

COLUMNS = server.COLUMNS


@pytest.fixture
def registry(tmp_path, monkeypatch):
    monkeypatch.setattr(server, "DATA_DIR", tmp_path)
    monkeypatch.setattr(server, "VACANCIES_FILE", tmp_path / "vacancies.csv")
    monkeypatch.setattr(server, "PRIVATE_DASHBOARD", tmp_path / "dashboard.html")

    def rows():
        return list(csv.DictReader(open(tmp_path / "vacancies.csv", encoding="utf-8-sig")))
    return rows


def add(company="Merck KGaA", position="ERP Manufacturing Stream Lead", **kw):
    args = dict(date="30.10.2026", company=company, position=position, location="Darmstadt, DE",
                source="LinkedIn", employer_type="A", language_requirement="EN", status="новая",
                match_score="средний", conclusion="заметка")
    args.update(kw)
    return server.add_vacancy(**args)


def test_same_vacancy_is_not_added_twice(registry):
    assert add().startswith("Добавлена")
    msg = add()
    assert msg.startswith("Такая вакансия уже есть")
    assert "ERP Manufacturing Stream Lead" in msg and "update_vacancy" in msg
    assert len(registry()) == 1


@pytest.mark.parametrize("company,position", [
    ("merck kgaa", "erp manufacturing stream lead"),               # case
    ("Merck KGaA (Darmstadt)", "ERP Manufacturing Stream Lead"),   # note in brackets
    ("Merck KGaA", "ERP Manufacturing Stream Lead (all genders)"), # gender marker
    ("Merck KGaA", "ERP Manufacturing Stream Lead (m/f/d)"),
])
def test_same_vacancy_in_other_spelling(registry, company, position):
    add(company="Merck KGaA", position="ERP Manufacturing Stream Lead")
    assert add(company=company, position=position).startswith("Такая вакансия уже есть")


@pytest.mark.parametrize("other", ["Siemens Energy", "Siemens Healthineers", "Siemens Mobility", "Merck & Co"])
def test_divisions_and_namesakes_are_different_companies(registry, other):
    add(company="Siemens AG", position="SAP Project Manager")
    add(company="Merck KGaA", position="SAP Project Manager")
    assert add(company=other, position="SAP Project Manager").startswith("Добавлена")


def test_legal_form_alone_does_not_make_a_difference(registry):
    add(company="Siemens AG", position="SAP Project Manager")
    assert add(company="Siemens", position="SAP Project Manager").startswith("Такая")


def test_spelling_variant_of_the_title(registry):
    add(company="Sixt", position="Head of SAP Competence Centre (m/f/d)")
    assert add(company="Sixt", position="Head of SAP Competence Center").startswith("Такая")


def test_different_position_or_company_is_fine(registry):
    add()
    assert add(position="ERP Integration Lead").startswith("Добавлена")
    assert add(company="Merz", position="ERP Manufacturing Stream Lead").startswith("Добавлена")
    assert len(registry()) == 3


def test_allow_duplicate_overrides(registry):
    add()
    assert add(allow_duplicate=True).startswith("Добавлена")
    assert len(registry()) == 2


def test_rows_marked_duplicate_do_not_block(registry):
    add()
    server.update_vacancy(company_search="Merck", position_search="Stream", position="DUPLICATE ERP Manufacturing Stream Lead")
    assert add().startswith("Добавлена")


def test_update_cannot_create_a_duplicate(registry):
    add(position="ERP Manufacturing Stream Lead")
    add(position="ERP Integration Lead")
    msg = server.update_vacancy(company_search="Merck", position_search="Integration",
                                position="ERP Manufacturing Stream Lead (all genders)")
    assert "две одинаковые" in msg
    assert {r["Позиция"] for r in registry()} == {"ERP Manufacturing Stream Lead", "ERP Integration Lead"}


def test_status_update_still_works(registry):
    add()
    assert server.update_vacancy(company_search="Merck", position_search="Stream", status="откликнулся").startswith("Обновлена")


def test_date_search_picks_one_of_two_identical_rows(registry):
    add(date="04.08.2026")
    add(date="25.08.2026", status="интервью", allow_duplicate=True)
    ambiguous = server.update_vacancy(company_search="Merck", position_search="Stream", position="DUPLICATE ERP Manufacturing Stream Lead")
    assert ambiguous.startswith("Найдено 2")
    done = server.update_vacancy(company_search="Merck", position_search="Stream", date_search="04.08",
                                 position="DUPLICATE ERP Manufacturing Stream Lead")
    assert done.startswith("Обновлена")
    by_date = {r["Дата"]: r["Позиция"] for r in registry()}
    assert by_date["04.08.2026"].startswith("DUPLICATE") and not by_date["25.08.2026"].startswith("DUPLICATE")

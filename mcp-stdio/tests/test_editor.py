import csv
import http.client
import json
import socket

import pytest

import dashboard
import dictionaries
import server
import webedit

KEY = ["30.10.2026", "Merck KGaA", "ERP Manufacturing Stream Lead"]


@pytest.fixture
def registry(tmp_path, monkeypatch):
    monkeypatch.setattr(server, "DATA_DIR", tmp_path)
    monkeypatch.setattr(server, "VACANCIES_FILE", tmp_path / "vacancies.csv")
    monkeypatch.setattr(server, "PRIVATE_DASHBOARD", tmp_path / "dashboard.html")
    server.add_vacancy(date=KEY[0], company=KEY[1], position=KEY[2], location="Darmstadt, DE", source="LinkedIn",
                       employer_type="A", language_requirement="EN", status="новая", match_score="средний",
                       conclusion="заметка", role_level="AI")

    def rows():
        return list(csv.DictReader(open(tmp_path / "vacancies.csv", encoding="utf-8-sig")))
    return rows


def test_highlighted_level_is_a_dictionary_value():
    assert dashboard.AI_LEVEL in dictionaries.VALUES["role_level"]


def test_ai_flag_and_exact_key(registry):
    data = dashboard.build_data(registry(), False)
    row = data["vacancies"][0]
    assert row["ai"] is True and row["key"] == KEY
    pub = dashboard.build_data(registry(), True)["vacancies"][0]
    assert "key" not in pub and pub["ai"] is True            # the public page never carries the real row id


def test_edit_changes_status_and_comment(registry):
    ok, msg = server._edit_row(KEY, "откликнулся", "новый комментарий")
    assert ok, msg
    r = registry()[0]
    assert r["Статус"] == "откликнулся" and r["Вывод / причина"] == "новый комментарий"


def test_edit_rejects_status_outside_the_dictionary(registry):
    ok, msg = server._edit_row(KEY, "выдуманный статус", "")
    assert not ok and registry()[0]["Статус"] == "новая"


def test_edit_unknown_row(registry):
    ok, msg = server._edit_row(["01.01.2026", "Nobody", "Nothing"], "отказ", "")
    assert not ok and "не найдена" in msg


@pytest.fixture
def web():
    calls = []
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0)); port = s.getsockname()[1]
    url = webedit.start(lambda: "<html>page</html>", lambda k, st, c: (calls.append((k, st, c)) or (True, "Обновлена")), "tok", port)
    assert url

    def call(method, path, body=None, headers=None, host=None):
        c = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
        h = {"Host": host or f"127.0.0.1:{port}", **(headers or {})}
        c.request(method, path, body=body, headers=h)
        r = c.getresponse()
        return r.status, r.read().decode()
    return call, calls, port


def post(web, payload, **kw):
    call, calls, port = web
    h = {"Content-Type": "application/json", **kw.pop("headers", {})}
    return call("POST", "/api/update", json.dumps(payload), h, **kw)


def test_page_is_served_only_for_the_loopback_host(web):
    call, _, _ = web
    assert call("GET", "/")[0] == 200
    assert call("GET", "/", host="evil.example:80")[0] == 403          # DNS rebinding


def test_valid_update_goes_through(web):
    st, _ = post(web, {"token": "tok", "key": KEY, "status": "отказ"})
    assert st == 200 and web[1] == [(KEY, "отказ", "")]


@pytest.mark.parametrize("payload,headers,code", [
    ({"key": KEY, "status": "отказ"}, {}, 403),                                  # no token
    ({"token": "bad", "key": KEY, "status": "отказ"}, {}, 403),                  # wrong token
    ({"token": "tok", "key": KEY, "status": "отказ"}, {"Origin": "https://evil.example"}, 403),
    ({"token": "tok", "key": "not-a-list"}, {}, 400),
])
def test_rejected_requests_change_nothing(web, payload, headers, code):
    st, _ = post(web, payload, headers=headers)
    assert st == code and web[1] == []


def test_form_posts_are_refused(web):
    call, calls, _ = web
    st, _ = call("POST", "/api/update", "token=tok", {"Content-Type": "application/x-www-form-urlencoded"})
    assert st == 415 and calls == []

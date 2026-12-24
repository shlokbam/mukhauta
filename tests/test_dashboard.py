"""The dashboard: what the owner of this computer sees, and who is kept out."""
import json

import pytest

pytest.importorskip("fastapi")
from fastapi.testclient import TestClient  # noqa: E402

from mukhauta import Guard, Vault  # noqa: E402
from mukhauta.dashboard import PAGE, create_app  # noqa: E402

KEY = "k" * 43


@pytest.fixture
def vault(tmp_path):
    return Vault(tmp_path, Vault.new_master_key())


@pytest.fixture
def client(vault):
    loan = Guard(names="basic", store=vault, app="loan-agent", tools={"check_loan": ["PAN"], "web_search": []})
    loan.mask("my name is Rahul Sharma, PAN ABCPE1234F", user="rahul", chat="c")
    loan.tool_call("check_loan", {"pan": "<PAN_1>"}, user="rahul", chat="c")
    loan.tool_call("web_search", {"q": "<PAN_1>"}, user="rahul", chat="c")
    Guard(names="basic", store=vault, app="mail-agent").mask("call 9876543210", user="asha", chat="c")
    client = TestClient(create_app(vault, KEY), base_url="http://127.0.0.1:8484")
    client.get(f"/?key={KEY}")
    return client


def person(client, user):
    return client.post("/api/find", json={"user": user}).json()["person"]


def test_overview_counts_and_never_holds_a_real_value(client):
    body = client.get("/api/overview")
    for secret in ("Rahul", "rahul", "asha", "ABCPE1234F", "9876543210"):
        assert secret not in body.text
    body = body.json()
    assert body["apps"] == ["loan-agent", "mail-agent"]
    assert {(t["type"], t["times"]) for t in body["hidden"]} == {("NAME", 1), ("PAN", 1), ("PHONE", 1)}
    assert {(t["tool"], t["real"], t["labels"]) for t in body["tools"]} == {("check_loan", 1, 0), ("web_search", 0, 1)}
    assert sorted(p["values"] for p in body["people"]) == [1, 2]
    assert body["log"][0]["app"] == "mail-agent" and len(body["log"]) == 5


def test_one_app_can_be_picked(client):
    body = client.get("/api/overview?app=mail-agent").json()
    assert [t["type"] for t in body["hidden"]] == ["PHONE"] and body["tools"] == [] and len(body["log"]) == 1
    assert body["apps"] == ["loan-agent", "mail-agent"] and len(body["people"]) == 1


def test_older_activity_can_be_loaded(client):
    log = client.get("/api/overview").json()["log"]
    older = client.get(f"/api/log?before={log[1]['id']}").json()["log"]
    assert older == log[2:]


def test_real_values_only_when_asked_for(client):
    data = client.get(f"/api/people/{person(client, 'rahul')}").json()["data"]
    assert {d["value"] for d in data} == {"Rahul Sharma", "ABCPE1234F"}


def test_find_and_delete_one_person(client, vault):
    ref = person(client, "rahul")
    receipt = client.delete(f"/api/people/{ref}").json()
    assert receipt["key_destroyed"] is True and receipt["values"] == 2
    assert person(client, "rahul") is None and vault.my_data("rahul") == []
    assert vault.my_data("asha")
    assert client.get(f"/api/people/{ref}").status_code == 404
    assert client.delete(f"/api/people/{ref}").status_code == 404
    # The India pack keeps the log for a year. It holds labels only.
    assert "ABCPE1234F" not in client.get("/api/overview").text


@pytest.mark.parametrize("path", ["/api/overview", "/api/log", "/api/people/x"])
def test_strangers_are_kept_out(client, path):
    app = client.app
    assert TestClient(app, base_url="http://127.0.0.1:8484").get(path).status_code == 403
    wrong = TestClient(app, base_url="http://127.0.0.1:8484")
    assert wrong.get("/?key=wrong").status_code == 403 and wrong.get(path).status_code == 403
    # Another website that points its own name at this computer.
    assert client.get(path, headers={"host": "evil.example"}).status_code == 400


def test_the_key_leaves_the_address_bar(client):
    reply = TestClient(client.app, base_url="http://127.0.0.1:8484").get(f"/?key={KEY}", follow_redirects=False)
    assert reply.status_code == 303 and reply.headers["location"] == "/"
    cookie = reply.headers["set-cookie"].lower()
    assert "httponly" in cookie and "samesite=strict" in cookie


def test_page_is_built_and_locked_down(client):
    page = client.get("/")
    assert page.status_code == 200 and "unsafe" not in page.headers["content-security-policy"]
    assert (PAGE / "index.html").is_file()
    assert client.get("/api/overview").headers["cache-control"] == "no-store"


def test_a_changing_app_name_cannot_break_the_page(vault):
    Guard(names="basic", store=vault, app="<script>").mask("PAN ABCPE1234F", user="u", chat="c")
    client = TestClient(create_app(vault, KEY), base_url="http://127.0.0.1:8484")
    client.get(f"/?key={KEY}")
    assert json.loads(client.get("/api/overview").text)["apps"] == ["<script>"]

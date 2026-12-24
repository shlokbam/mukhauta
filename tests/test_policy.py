"""Policy packs: the same engine, different rules."""
import json
import sqlite3

import pytest

from mukhauta import Guard, PolicyError, Vault
from mukhauta.policy import load_policy

ME = {"user": "u1", "chat": "c1"}


def no_names(text):
    return []


def write(tmp_path, text):
    path = tmp_path / "company.yaml"
    path.write_text(text, encoding="utf-8")
    return path


def test_india_is_the_default():
    guard = Guard(name_finder=no_names)
    assert guard.policy.name == "dpdp"
    assert guard.mask("aadhaar 9999 9999 0019, dni 12345678Z", **ME).text == "aadhaar <AADHAAR_1>, dni 12345678Z"


def test_europe_finds_european_data_only():
    guard = Guard(name_finder=no_names, policy="gdpr")
    text = "dni 12345678Z, IBAN DE89 3704 0044 0532 0130 00, aadhaar 9999 9999 0019"
    assert guard.mask(text, **ME).text == "dni <NATIONAL_ID_1>, IBAN <IBAN_1>, aadhaar 9999 9999 0019"


def test_company_file_changes_only_what_it_names(tmp_path):
    path = write(tmp_path, "extends: dpdp\nname: my-bank\ntools:\n  check_loan: [PAN]\n")
    guard = Guard(name_finder=no_names, policy=path)
    assert guard.policy.name == "my-bank"
    assert guard.policy.find == load_policy("dpdp").find
    guard.mask("pan ABCPE1234F", **ME)
    assert guard.tool_call("check_loan", {"pan": "<PAN_1>"}, **ME) == {"pan": "ABCPE1234F"}
    assert guard.tool_call("web_search", {"q": "<PAN_1>"}, **ME) == {"q": "<PAN_1>"}


def test_one_argument_rule_in_a_file(tmp_path):
    path = write(tmp_path, "extends: dpdp\ntools:\n  send_sms:\n    to: [PHONE]\n")
    guard = Guard(name_finder=no_names, policy=str(path))
    guard.mask("call 9876543210", **ME)
    args = guard.tool_call("send_sms", {"to": "<PHONE_1>", "text": "<PHONE_1>"}, **ME)
    assert args == {"to": "9876543210", "text": "<PHONE_1>"}


def test_find_limits_what_is_masked(tmp_path):
    guard = Guard(policy=write(tmp_path, "name: x\nfind: [PAN]\n"))  # NAME is off, so no model is loaded
    assert guard.mask("my name is Rahul, PAN ABCPE1234F, call 9876543210", **ME).text == (
        "my name is Rahul, PAN <PAN_1>, call 9876543210")
    assert guard.tool_result("t", {"customer_name": "Rahul"}, **ME) == {"customer_name": "Rahul"}
    assert guard.mask("<PAN_1>", **ME).text == "<TEXT_1>"  # this protection cannot be switched off


def test_when_unsure(tmp_path):
    text = "it is 1234 5678 9012"
    assert "<AADHAAR_1>" in Guard(name_finder=no_names).mask(text, **ME).text
    leave = Guard(name_finder=no_names, policy=write(tmp_path, "extends: dpdp\nwhen_unsure: leave\n"))
    assert leave.mask(text, **ME).text == text
    assert "<AADHAAR_1>" in leave.mask("aadhaar 9999 9999 0019", **ME).text


@pytest.mark.parametrize("text,message", [
    ("name: x\nfind: [PANN]\n", "PANN"),
    ("name: x\nfind: []\n", "find"),
    ("name: x\n", "find"),
    ("extends: dpdp\nfnd: [PAN]\n", "fnd"),
    ("extends: nope\n", "nope"),
    ("extends: dpdp\nwhen_unsure: maybe\n", "when_unsure"),
    ("extends: dpdp\nkeep_log_days: -1\n", "keep_log_days"),
    ("extends: dpdp\nkeep_log_days: true\n", "keep_log_days"),
    ("extends: dpdp\nkeep_values_days: soon\n", "keep_values_days"),
    ("extends: dpdp\nkeep_log_after_delete: 3\n", "keep_log_after_delete"),
    ("extends: dpdp\ntools:\n  a: [PAN]\n  a: []\n", "twice"),
    ("extends: dpdp\ntools:\n  a: [IBAN]\n", "IBAN"),
    ("extends: dpdp\ntools: [a]\n", "tools"),
    ("extends: dpdp\ntools:\n  a: PAN\n", "a"),
    ("- a\n", "settings"),
    ("", "settings"),
    ("a: [\n", "read"),
    ("extends: dpdp\nname: !!python/object/apply:os.system ['true']\n", "read"),
])
def test_mistakes_stop_the_start(tmp_path, text, message):
    with pytest.raises(PolicyError, match=message):
        load_policy(write(tmp_path, text))


@pytest.mark.parametrize("source", ["dpdpp", "missing.yaml", "", 5])
def test_unknown_policy(source):
    with pytest.raises(PolicyError, match="dpdp, gdpr"):
        load_policy(source)


@pytest.fixture(params=["memory", "vault"])
def store(request, tmp_path):
    return Vault(tmp_path / "v", Vault.new_master_key()) if request.param == "vault" else None


def later(monkeypatch, days):
    import datetime as real

    import mukhauta.types as types
    now = real.datetime.now(real.timezone.utc) + real.timedelta(days=days)
    monkeypatch.setattr(types, "_clock", lambda: now)


def test_clean_up_follows_the_policy(store, tmp_path, monkeypatch):
    path = write(tmp_path, "extends: dpdp\nkeep_log_days: 30\nkeep_values_days: 10\n")
    guard = Guard(name_finder=no_names, store=store, policy=path)
    guard.mask("pan ABCPE1234F", **ME)
    assert guard.clean_up() == {"values": 0, "log_entries": 0}
    later(monkeypatch, 11)
    assert guard.clean_up() == {"values": 1, "log_entries": 0}
    assert guard.unmask("<PAN_1>", **ME) == "<PAN_1>" and guard.my_data("u1") == []
    later(monkeypatch, 31)
    assert guard.clean_up() == {"values": 0, "log_entries": 1}


def test_a_label_is_never_reused_after_clean_up(store, tmp_path, monkeypatch):
    path = write(tmp_path, "extends: dpdp\nkeep_values_days: 10\n")
    guard = Guard(name_finder=no_names, store=store, policy=path)
    guard.mask("pan ABCPE1234F", **ME)
    later(monkeypatch, 11)
    guard.clean_up()
    # An old message still says <PAN_1>. It must not turn into the new PAN.
    assert guard.mask("pan ZZZPE9999Z", **ME).text == "pan <PAN_2>"


def test_log_can_stay_after_delete_without_a_link_to_the_user(tmp_path):
    for keep, left in (("true", 1), ("false", 0)):
        folder = tmp_path / keep
        path = write(tmp_path, f"extends: dpdp\nkeep_log_after_delete: {keep}\n")
        guard = Guard(name_finder=no_names, store=Vault(folder, Vault.new_master_key()), policy=path)
        guard.mask("pan ABCPE1234F", **ME)
        assert guard.delete("u1")["log_entries"] == 1 - left
        assert guard.history("u1") == []
        guard.mask("pan ABCPE1234F", **ME)
        assert len(guard.history("u1")) == 1  # the old line does not come back
        db = sqlite3.connect(folder / "vault.db")
        assert db.execute("SELECT count(*) FROM log").fetchone() == (left + 1,)
        db.close()


def test_export_is_json_a_user_can_take_away(store):
    guard = Guard(name_finder=no_names, store=store)
    guard.mask("pan ABCPE1234F", **ME)
    data = json.loads(guard.export("u1"))
    assert data["data"][0]["value"] == "ABCPE1234F" and data["history"][0]["action"] == "masked"


def test_rules_can_be_a_dictionary():
    guard = Guard(name_finder=lambda t: [], policy={"extends": "dpdp", "name": "mine", "find": ["PAN"], "tools": {"loan": ["PAN"]}})
    assert guard.mask("PAN ABCPE1234F, 9876543210", user="u", chat="c").text == "PAN <PAN_1>, 9876543210"
    assert guard.tool_call("loan", {"p": "<PAN_1>"}, user="u", chat="c") == {"p": "ABCPE1234F"}
    with pytest.raises(PolicyError):
        Guard(policy={"extends": "dpdp", "surprise": 1})

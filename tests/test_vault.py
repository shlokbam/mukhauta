"""The vault: encrypted on disk, separate for every user, gone after delete."""
import shutil
import sqlite3
import time
import traceback
from concurrent.futures import ThreadPoolExecutor

import pytest

from mukhauta import Guard
from mukhauta.vault import Vault, VaultError

ME = {"user": "user-rahul-77", "chat": "chat-loan-42"}
OTHER = {"user": "user-priya-88", "chat": "chat-loan-42"}
TEXT = "PAN ABCPE1234F, call 9876543210, <PAN_9>"
SECRETS = ["ABCPE1234F", "9876543210", "user-rahul-77", "chat-loan-42", "PAN_9>"]


def no_names(text):
    return []


@pytest.fixture
def key():
    return Vault.new_master_key()


@pytest.fixture
def folder(tmp_path):
    return tmp_path / "data"


def open_guard(folder, key):
    return Guard(name_finder=no_names, store=Vault(folder, key))


def on_disk(folder):
    return b"".join(p.read_bytes() for p in folder.rglob("*") if p.is_file())


def change(folder, sql, *values):
    with sqlite3.connect(folder / "vault.db") as db:
        db.execute(sql, values)
    db.close()


def test_values_survive_a_restart(folder, key):
    masked = open_guard(folder, key).mask(TEXT, **ME).text
    assert "ABCPE1234F" not in masked
    again = open_guard(folder, key)
    assert again.unmask(masked, **ME) == TEXT
    assert again.mask("pan abcpe1234f", **ME).text == "pan <PAN_1>"
    assert again.mask("pan ZZZPE9999Z", **ME).text == "pan <PAN_2>"


def test_nothing_readable_on_disk(folder, key):
    guard = open_guard(folder, key)
    guard.unmask(guard.mask(TEXT, **ME).text, **ME)
    data = on_disk(folder)
    assert data
    for secret in [*SECRETS, key]:
        assert secret.encode() not in data


def test_files_are_private_to_the_owner(folder, key):
    open_guard(folder, key).mask(TEXT, **ME)
    assert folder.stat().st_mode & 0o077 == 0
    for path in folder.iterdir():
        assert path.stat().st_mode & 0o077 == 0


def test_delete_makes_an_old_backup_useless(folder, key, tmp_path):
    guard = open_guard(folder, key)
    masked = guard.mask(TEXT, **ME).text
    guard._store.backup(tmp_path / "backup")
    receipt = guard.delete(ME["user"])
    assert receipt["key_destroyed"] and receipt["values"] == 3

    shutil.copy(tmp_path / "backup/vault.db", folder / "vault.db")
    restored = open_guard(folder, key)
    assert restored.unmask(masked, **ME) == masked
    assert restored.my_data(ME["user"]) == []


def test_backup_works_before_delete_and_never_holds_keys(folder, key, tmp_path):
    guard = open_guard(folder, key)
    masked = guard.mask(TEXT, **ME).text
    guard._store.backup(tmp_path / "backup")
    assert [p.name for p in (tmp_path / "backup").iterdir()] == ["vault.db"]
    shutil.copy(tmp_path / "backup/vault.db", folder / "vault.db")
    assert open_guard(folder, key).unmask(masked, **ME) == TEXT


def test_delete_leaves_other_users_alone(folder, key):
    guard = open_guard(folder, key)
    guard.mask(TEXT, **ME)
    masked = guard.mask("pan ZZZPE9999Z", **OTHER).text
    guard.delete(ME["user"])
    assert guard.unmask(masked, **OTHER) == "pan ZZZPE9999Z"
    assert guard.my_data(ME["user"]) == [] and guard.history(ME["user"]) == []
    assert guard.my_data(OTHER["user"]) and guard.history(OTHER["user"])


def test_deleted_rows_leave_the_file(folder, key):
    guard = open_guard(folder, key)
    guard.mask(TEXT, **ME)
    db = sqlite3.connect(folder / "vault.db")
    locked = [row[0] for row in db.execute("SELECT value FROM items")]
    db.close()
    assert all(value in on_disk(folder) for value in locked)
    guard.delete(ME["user"])
    assert not any(value in on_disk(folder) for value in locked)


def test_destroyed_key_leaves_the_key_file(folder, key):
    guard = open_guard(folder, key)
    guard.mask(TEXT, **ME)
    db = sqlite3.connect(folder / "keys.db")
    [locked_key] = db.execute("SELECT locked_key FROM users").fetchone()
    db.close()
    assert locked_key in on_disk(folder)
    guard.delete(ME["user"])
    assert locked_key not in on_disk(folder)


def test_returning_user_starts_fresh(folder, key):
    guard = open_guard(folder, key)
    guard.mask("pan ABCPE1234F", **ME)
    guard.delete(ME["user"])
    assert guard.mask("pan ZZZPE9999Z", **ME).text == "pan <PAN_1>"
    assert guard.unmask("<PAN_1>", **ME) == "ZZZPE9999Z"


def test_deleting_an_unknown_user_is_harmless(folder, key):
    receipt = open_guard(folder, key).delete("nobody")
    assert receipt["values"] == 0 and not receipt["key_destroyed"]


def test_wrong_master_key_is_refused(folder, key):
    open_guard(folder, key).mask(TEXT, **ME)
    with pytest.raises(VaultError, match="master key"):
        Vault(folder, Vault.new_master_key())


@pytest.mark.parametrize("bad", ["", "short", None, "!" * 44])
def test_bad_master_key_is_refused_without_printing_it(folder, bad):
    with pytest.raises(VaultError) as error:
        Vault(folder, bad)
    assert not bad or bad not in str(error.value)


def test_changed_value_is_refused(folder, key):
    guard = open_guard(folder, key)
    guard.mask(TEXT, **ME)
    change(folder, "UPDATE items SET value = zeroblob(40) WHERE type = 'PAN'")
    with pytest.raises(VaultError) as error:
        guard.unmask("<PAN_1>", **ME)
    assert "ABCPE1234F" not in "".join(traceback.format_exception(error.value))


def test_swapped_values_are_refused(folder, key):
    guard = open_guard(folder, key)
    guard.mask(TEXT, **ME)
    change(folder, "UPDATE items SET value = (SELECT value FROM items WHERE type = 'PHONE') WHERE type = 'PAN'")
    with pytest.raises(VaultError):
        guard.unmask("<PAN_1>", **ME)


def test_users_and_chats_stay_separate(folder, key):
    guard = open_guard(folder, key)
    guard.mask("pan ABCPE1234F", **ME)
    for other in (OTHER, {**ME, "chat": "another"}):
        assert guard.unmask("<PAN_1>", **other) == "<PAN_1>"


def test_two_users_with_the_same_value_cannot_be_linked(folder, key):
    guard = open_guard(folder, key)
    guard.mask("pan ABCPE1234F", **ME)
    guard.mask("pan ABCPE1234F", **OTHER)
    db = sqlite3.connect(folder / "vault.db")
    rows = db.execute("SELECT ref, chat, fingerprint, value FROM items").fetchall()
    db.close()
    assert len(rows) == 2 and all(a != b for a, b in zip(*rows))


def test_many_threads_and_two_open_vaults(folder, key):
    guards = [open_guard(folder, key), open_guard(folder, key)]

    def send(i):
        number = 9876500000 + i % 20
        return number, guards[i % 2].mask(f"call {number}", **ME).text

    with ThreadPoolExecutor(8) as pool:
        results = set(pool.map(send, range(100)))
    assert len(results) == 20 and len({label for _, label in results}) == 20
    for number, masked in results:
        assert guards[0].unmask(masked, **ME) == f"call {number}"


@pytest.mark.parametrize("in_vault", [True, False])
def test_my_data_and_history(folder, key, in_vault):
    guard = open_guard(folder, key) if in_vault else Guard(name_finder=no_names)
    guard.mask("mera pan ABCPE1234F", **ME)
    guard.unmask("ok <PAN_1>", **ME)
    [item] = guard.my_data(ME["user"])
    assert (item["type"], item["label"], item["value"]) == ("PAN", "PAN_1", "ABCPE1234F")
    assert item["added"].startswith("20")
    events = guard.history(ME["user"])
    assert [(e["action"], e["label"], e["type"]) for e in events] == [
        ("masked", "PAN_1", "PAN"), ("unmasked", "PAN_1", "PAN")]
    assert "nearby word" in events[0]["why"]
    assert "ABCPE1234F" not in str(events)
    guard.delete(ME["user"])
    assert guard.my_data(ME["user"]) == [] == guard.history(ME["user"])
    assert guard.unmask("<PAN_1>", **ME) == "<PAN_1>"


def test_delay_is_small(folder, key):
    guard = open_guard(folder, key)
    guard.mask("call 9876543210", **ME)
    start = time.perf_counter()
    for i in range(50):
        guard.mask(f"call {9876500000 + i}", **ME)
    assert (time.perf_counter() - start) / 50 < 0.1

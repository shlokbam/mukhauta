"""One encrypted vault for every app on this computer.

The key is kept in a file next to the vault, readable only by you. It protects
a copied vault.db, not a computer that someone else can already use as you.
On a server, set MUKHAUTA_MASTER_KEY from a secret store instead.
"""
import os
import secrets
from pathlib import Path

from .vault import Vault, VaultError


def home():
    return Path(os.environ.get("MUKHAUTA_HOME") or Path.home() / ".mukhauta")


def open_vault():
    folder = home()
    return Vault(folder, os.environ.get("MUKHAUTA_MASTER_KEY") or _key_file(folder))


def _key_file(folder):
    path = folder / "master.key"
    if not path.exists():
        if (folder / "keys.db").exists():
            raise VaultError(f"the key for this vault is missing. Put back {path}, or set MUKHAUTA_MASTER_KEY")
        folder.mkdir(mode=0o700, parents=True, exist_ok=True)
        # Written in full, then linked: two apps starting together agree on one key.
        draft = folder / f"master.{secrets.token_hex(8)}"
        with os.fdopen(os.open(draft, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600), "w") as file:
            file.write(Vault.new_master_key())
        try:
            os.link(draft, path)
        except FileExistsError:
            pass
        finally:
            draft.unlink()
    return path.read_text().strip()

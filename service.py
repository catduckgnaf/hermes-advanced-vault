"""What the page and the CLI ask for. Never raises to a caller that renders a page: a refused request becomes
``{"ok": False, "message": ..., "code": ...}``. Reads, plus ``create_note`` and ``save_note`` (Markdown notes only,
in a writable vault; see ``core``)."""
from __future__ import annotations

import logging
from typing import Any, Callable

from . import core

log = logging.getLogger("advanced-vault")


def _guard(fn: Callable[[], dict]) -> dict:
    try:
        return {"ok": True, **fn()}
    except core.VaultError as exc:
        return {"ok": False, "message": str(exc), "code": exc.code}
    except Exception as exc:  # a broken note or an unreadable folder must not take the page down
        log.warning("advanced-vault: %s", exc)
        return {"ok": False, "message": "The vault could not be read."}


def vaults() -> dict:
    """The tabs: one per profile with a vault (only the active profile unless ``all_profiles: true``)."""
    return _guard(core.catalog)


def tree(vault: str) -> dict:
    def run() -> dict:
        v = core.open_vault(vault)
        return {"vault": vault, "tree": v.tree(), "truncated": v.truncated}
    return _guard(run)


def note(vault: str, path: str) -> dict:
    return _guard(lambda: {"vault": vault, **core.open_vault(vault).note(path)})


def create_note(vault: str, path: str, text: str) -> dict:
    return _guard(lambda: {"vault": vault, **core.open_vault(vault).create_note(path, text)})


def save_note(vault: str, path: str, text: str, revision: str) -> dict:
    return _guard(lambda: {"vault": vault, **core.open_vault(vault).save_note(path, text, revision)})


def image(vault: str, path: str) -> dict:
    return _guard(lambda: {"vault": vault, **core.open_vault(vault).image(path)})


def search(vault: str, query: str) -> dict:
    return _guard(lambda: {"vault": vault, **core.open_vault(vault).search(query)})


def resolve(vault: str, target: str, source: str = "") -> dict:
    """Where a wikilink target points, for links typed into the page's search box as ``[[Name]]``."""
    def run() -> dict:
        v = core.open_vault(vault)
        return {"vault": vault, "path": v.link_target(target, source)}
    return _guard(run)


def summary() -> list[dict[str, Any]]:
    """One line per vault for the CLI."""
    out = vaults()
    rows = []
    for tab in out.get("tabs") or []:
        for v in tab["vaults"]:
            rows.append({**v, "notes": len(core.Vault(v["path"]).notes()) if v["available"] else 0})
    return rows

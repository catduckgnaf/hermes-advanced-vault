"""advanced-vault (shown as "Obsidian"): your Obsidian vaults as their own page in Hermes Desktop.

The page (``desktop/plugin.js``, route ``/advanced-vault``) shows the active profile's vaults (its ``WIKI_PATH``
and the ``vaults`` setting) as one tree: rendered Markdown, search, wikilinks, backlinks, properties and images,
through ``dashboard/plugin_api.py``. Markdown notes in those vaults can be created and edited (``allow_writes``,
on by default); nothing is ever deleted, renamed or moved. Other profiles' vaults appear only with
``all_profiles: true`` and stay read only. One CLI command; no hooks, no tools.
"""
from __future__ import annotations

import sys
from typing import Any

from . import service


def _cli_setup(parser: Any) -> None:
    sub = parser.add_subparsers(dest="vault_cmd", required=True)
    sub.add_parser("vaults", help="List the vaults this profile's page shows")
    s = sub.add_parser("search", help="Search a vault's notes")
    s.add_argument("vault", help="Vault id from `vaults`, e.g. default/0")
    s.add_argument("query", nargs="+")


def _cli(args: Any) -> None:
    if args.vault_cmd == "vaults":
        rows = service.summary()
        for r in rows:
            state = f"{r['notes']} notes" if r["available"] else "missing"
            print(f"{r['id']:<20} {r['name']:<40} {state:<12} {r['source']}")
        if not rows:
            print("No vault: set WIKI_PATH in this profile's .env or the advanced-vault `vaults` setting.")
        return
    out = service.search(args.vault, " ".join(args.query))
    if not out.get("ok"):
        print(out.get("message"))
        sys.exit(1)
    for r in out["results"]:
        print(f"{r['path']}\n    {r['snippet']}" if r["snippet"] else r["path"])
    if not out["results"]:
        print("No matches.")


def register(ctx: Any) -> None:
    ctx.register_cli_command(name="advanced-vault", help="Your Obsidian vaults: list, search",
                             setup_fn=_cli_setup, handler_fn=_cli)

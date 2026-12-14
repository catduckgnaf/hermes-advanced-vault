"""Advanced Vault backend, mounted by Hermes at ``/api/plugins/advanced-vault/``.

Transport only: ``service.py`` does the work. Hermes mounts this file only when the plugin is in
``plugins.enabled``, and only for authenticated dashboard and Desktop clients. Every route reads; none writes.
"""
from __future__ import annotations

import importlib
import importlib.util
import sys
import threading
from pathlib import Path
from typing import Any

from fastapi import APIRouter, Query

_PKG = Path(__file__).resolve().parent.parent
_NAME = "advanced_vault_backend"
_lock = threading.Lock()

router = APIRouter()


def _service() -> Any:
    """This package's ``service`` module: the live plugin's when Hermes loaded it in this process, else a copy
    of the package loaded by path."""
    target = (_PKG / "service.py").resolve()
    for mod in list(sys.modules.values()):
        try:
            if getattr(mod, "note", None) and getattr(mod, "vaults", None) and Path(mod.__file__).resolve() == target:
                return mod
        except (TypeError, OSError, AttributeError):
            continue
    with _lock:
        if _NAME not in sys.modules:
            spec = importlib.util.spec_from_file_location(_NAME, _PKG / "__init__.py",
                                                          submodule_search_locations=[str(_PKG)])
            pkg = importlib.util.module_from_spec(spec)
            sys.modules[_NAME] = pkg
            try:
                spec.loader.exec_module(pkg)
            except BaseException:
                sys.modules.pop(_NAME, None)
                raise
        return importlib.import_module(f"{_NAME}.service")


# Plain ``def`` routes: FastAPI runs them in its thread pool, since they read files.

@router.get("/vaults")
def vaults() -> dict:
    return _service().vaults()


@router.get("/tree")
def tree(vault: str = Query(max_length=80)) -> dict:
    return _service().tree(vault)


@router.get("/note")
def note(vault: str = Query(max_length=80), path: str = Query(max_length=1024)) -> dict:
    return _service().note(vault, path)


@router.get("/image")
def image(vault: str = Query(max_length=80), path: str = Query(max_length=1024)) -> dict:
    return _service().image(vault, path)


@router.get("/search")
def search(vault: str = Query(max_length=80), q: str = Query(default="", max_length=200)) -> dict:
    return _service().search(vault, q)


@router.get("/resolve")
def resolve(vault: str = Query(max_length=80), target: str = Query(max_length=1024),
            source: str = Query(default="", max_length=1024)) -> dict:
    return _service().resolve(vault, target, source)

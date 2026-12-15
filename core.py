"""advanced-vault core: read and write access to Obsidian vaults, one or more per Hermes profile.

Where the vaults are: the active profile's ``WIKI_PATH`` (read through ``agent.secret_scope.get_secret``) and
the plugin setting ``vaults``. Other profiles' vaults are listed only when the active profile sets
``all_profiles: true``; each is then read under that profile's own home override, so its own config and its own
secret scope decide where its vault is.

Reads never write. Writes exist for Markdown notes only (create and save; no delete, rename or move), only in a
vault of the active profile that is ``writable`` (the ``allow_writes`` setting), and never in ``.obsidian/`` or
any hidden or ignored path. Every path a caller names is checked against the vault root first (no absolute
paths, no ``..``, no hidden segments). A write walks the folders with ``O_NOFOLLOW`` file descriptors, so it
never passes through a symlink, writes a temp file in the target folder, fsyncs it and renames it over the note
(or links it in, for a new note), and refuses a note that changed since it was opened. Stdlib only; frontmatter
goes through Hermes' ``hermes_yaml.safe_load``.
"""
from __future__ import annotations

import base64
import errno
import fnmatch
import hashlib
import logging
import os
import re
import secrets
import stat
import threading
import time
import urllib.parse
from datetime import date, datetime
from pathlib import Path
from typing import Any, Optional

PLUGIN = "advanced-vault"
log = logging.getLogger("advanced-vault")
WIKI_ENV = "WIKI_PATH"
DEFAULTS: dict[str, Any] = {"vaults": [], "all_profiles": False, "use_wiki_path": True, "ignore": [],
                            "allow_writes": True}
NOTE_EXT = ".md"
IMAGES = {".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".gif": "image/gif",
          ".webp": "image/webp", ".svg": "image/svg+xml", ".bmp": "image/bmp", ".avif": "image/avif"}
MAX_NOTE_BYTES = 2 * 1024 * 1024
MAX_IMAGE_BYTES = 10 * 1024 * 1024
MAX_FILES = 20_000
MAX_RESULTS = 50
SEARCH_SECONDS = 4.0
MAX_NAME_BYTES = 255
MAX_DEPTH = 12                # folders and the note name in one path
REV_RE = re.compile(r"^[0-9a-f]{64}$")
# Characters Obsidian and common filesystems refuse in a name, plus # ^ [ ] which break wikilinks.
BAD_NAME_CHARS = re.compile(r'[<>:"|?*#^\[\]\x00-\x1f\x7f]')
# Writes walk folders with directory file descriptors and O_NOFOLLOW; without them (Windows) writing is off.
# (``os.replace`` and ``os.link`` take src_dir_fd/dst_dir_fd, which ``os.supports_dir_fd`` does not list; they are
# there wherever ``open``, ``mkdir``, ``stat`` and ``unlink`` take ``dir_fd``.)
CAN_WRITE = (hasattr(os, "O_NOFOLLOW") and hasattr(os, "O_DIRECTORY")
             and all(fn in os.supports_dir_fd for fn in (os.open, os.mkdir, os.stat, os.unlink)))
_write_lock = threading.Lock()
NO_LINKS = "This folder's filesystem has no hard links, so notes cannot be saved here without risking another program's edit. Nothing was saved."
OBSIDIAN_UP = 6            # how many parent folders to look through for the vault's .obsidian folder
ID_RE = re.compile(r"^([A-Za-z0-9_.-]{1,64})/(\d{1,3})$")


class VaultError(Exception):
    """A request the vault refuses: unknown vault, a path outside it, a file too large. The message is safe to
    show on the page. ``code`` tells the page why: ``refused``, ``readonly`` or ``conflict``."""
    code = "refused"


class VaultReadOnly(VaultError):
    code = "readonly"


class VaultConflict(VaultError):
    """The note changed (or appeared) since the caller read it. Nothing was written."""
    code = "conflict"


# --------------------------------------------------------------------------- profiles and settings

def profile_home() -> Path:
    """The active profile's home, resolved on every call."""
    from hermes_constants import get_hermes_home
    return Path(get_hermes_home()).expanduser()


def root_home() -> Path:
    from hermes_constants import get_default_hermes_root
    return Path(get_default_hermes_root(home=profile_home())).expanduser()


def profile_name(home: Optional[Path] = None) -> str:
    from hermes_constants import profile_name_for_home
    return profile_name_for_home(home or profile_home()) or "default"


def profiles() -> list[tuple[str, Path]]:
    """Every live profile under the root home, ``default`` (the root itself) first."""
    root = root_home()
    out = [("default", root)]
    try:
        from hermes_constants import named_profile_is_live
    except ImportError:  # older cores: a profile is a folder with a config
        named_profile_is_live = lambda home: (Path(home) / "config.yaml").is_file()  # noqa: E731
    try:
        entries = sorted((root / "profiles").iterdir(), key=lambda p: p.name.lower())
    except OSError:
        entries = []
    for home in entries:
        try:
            if home.is_dir() and not home.name.startswith(".") and named_profile_is_live(home):
                out.append((home.name, home))
        except OSError:
            continue
    return out


def _list(value: Any) -> list[str]:
    """A list setting given as a YAML list or as one string (one entry per line or ``;``)."""
    if isinstance(value, str):
        value = re.split(r"[\n;]", value)
    if not isinstance(value, (list, tuple)):
        return []
    return [str(v).strip() for v in value if isinstance(v, (str, int, float)) and str(v).strip()]


def settings() -> dict:
    """This plugin's settings from the active profile's config (read-only), over the defaults."""
    out = {k: (list(v) if isinstance(v, list) else v) for k, v in DEFAULTS.items()}
    try:
        from hermes_cli.config import load_config_readonly
        plugins = (load_config_readonly() or {}).get("plugins") or {}
        entry = ((plugins.get("entries") or {}) if isinstance(plugins, dict) else {}).get(PLUGIN) or {}
        given = entry.get("settings") if isinstance(entry, dict) else None
        if isinstance(given, dict):
            out.update({k: v for k, v in given.items() if k in DEFAULTS and v is not None})
    except Exception:
        pass
    out["vaults"], out["ignore"] = _list(out["vaults"]), _list(out["ignore"])
    out["all_profiles"] = out["all_profiles"] is True
    out["allow_writes"] = out["allow_writes"] is not False
    out["use_wiki_path"] = out["use_wiki_path"] is not False
    return out


def active_wiki_path() -> str:
    """``WIKI_PATH`` for the active profile, through Hermes' scoped secret lookup."""
    try:
        from agent.secret_scope import get_secret
        return (get_secret(WIKI_ENV) or "").strip()
    except Exception:
        return ""


def _vault_specs(conf: dict, wiki: str) -> list[dict]:
    """The vaults one profile's own config names: its ``WIKI_PATH`` first, then ``vaults``."""
    specs, seen = [], set()
    candidates = ([("WIKI_PATH", wiki)] if conf.get("use_wiki_path") and wiki else []) + \
                 [("settings", v) for v in conf.get("vaults") or []]
    for source, raw in candidates:
        path = Path(os.path.expanduser(raw))
        if not path.is_absolute():
            continue  # a relative vault path would depend on the gateway's working directory
        key = os.path.normcase(os.path.normpath(str(path)))
        if key in seen:
            continue
        seen.add(key)
        specs.append({"path": str(path), "source": source, "ignore": list(conf.get("ignore") or [])})
    return specs


def own_vault_specs() -> list[dict]:
    return _vault_specs(settings(), active_wiki_path())


def other_profile_vault_specs(home: Path) -> list[dict]:
    """Another profile's vaults, read under that profile's home override: its config, its secret scope."""
    from agent.secret_scope import override_home_secret, override_scope_read
    from hermes_constants import reset_hermes_home_override, set_hermes_home_override
    token = set_hermes_home_override(home)
    try:
        with override_scope_read():
            return _vault_specs(settings(), (override_home_secret(WIKI_ENV) or "").strip())
    finally:
        reset_hermes_home_override(token)


def _same(a: Path, b: Path) -> bool:
    try:
        return a.resolve() == b.resolve()
    except OSError:
        return str(a) == str(b)


def catalog() -> dict:
    """The page's tabs: the active profile's own vaults, then (only with ``all_profiles: true``) every other
    profile that names one."""
    conf = settings()
    me_home = profile_home()
    me = profile_name(me_home)
    tabs = [{"profile": me, "active": True, "vaults": [describe(me, i, s) for i, s in enumerate(own_vault_specs())]}]
    if conf["all_profiles"]:
        for name, home in profiles():
            if name == me or _same(home, me_home):
                continue
            try:
                specs = other_profile_vault_specs(home)
            except Exception:
                continue  # a profile this process may not switch to (hosted scope) is simply not listed
            if specs:
                tabs.append({"profile": name, "active": False,
                             "vaults": [describe(name, i, s) for i, s in enumerate(specs)]})
    return {"active_profile": me, "all_profiles": conf["all_profiles"], "tabs": tabs}


def writes_allowed(profile: str) -> bool:
    """Only the active profile's own vaults can be written, and only while its ``allow_writes`` is on."""
    return bool(CAN_WRITE and profile == profile_name(profile_home()) and settings()["allow_writes"])


def describe(profile: str, index: int, spec: dict) -> dict:
    path = Path(spec["path"])
    ok = path.is_dir()
    name, _prefix = obsidian_vault(path) if ok else (None, "")
    label = path.name if path.name.lower() != "wiki" or not path.parent.name else f"{path.parent.name} / {path.name}"
    return {"id": f"{profile}/{index}", "profile": profile, "name": label, "path": str(path),
            "source": spec["source"], "available": ok, "obsidian_vault": name,
            "writable": ok and writes_allowed(profile)}


def open_vault(vault_id: str) -> "Vault":
    """The vault behind an id from ``catalog``. Ids are looked up again on every call, never trusted."""
    m = ID_RE.match(str(vault_id or ""))
    if not m:
        raise VaultError("Not a vault id.")
    profile, index = m.group(1), int(m.group(2))
    me_home = profile_home()
    if profile == profile_name(me_home):
        specs = own_vault_specs()
    else:
        if not settings()["all_profiles"]:
            raise VaultError("Other profiles' vaults are off. Set all_profiles: true to show them.")
        homes = dict(profiles())
        if profile not in homes:
            raise VaultError("No such profile.")
        specs = other_profile_vault_specs(homes[profile])
    if index >= len(specs):
        raise VaultError("No such vault.")
    return Vault(specs[index]["path"], ignore=specs[index]["ignore"], vault_id=vault_id,
                 writable=writes_allowed(profile))


def obsidian_vault(path: Path) -> tuple[Optional[str], str]:
    """The Obsidian vault holding ``path`` (the nearest folder with ``.obsidian/``) and ``path``'s place in it.
    Only looks for the folder; never reads it. ``(None, "")`` when there is none: no guessed vault name, so the
    page shows no Open in Obsidian button rather than a link to a vault that does not exist."""
    try:
        here = path.resolve()
    except OSError:
        return None, ""
    for up, folder in enumerate([here, *here.parents]):
        if up > OBSIDIAN_UP:
            break
        if (folder / ".obsidian").is_dir():
            rel = here.relative_to(folder).as_posix()
            return folder.name, "" if rel == "." else rel
    return None, ""


# --------------------------------------------------------------------------- the vault

_cache_lock = threading.Lock()
_link_cache: dict[tuple, list[str]] = {}       # (file, mtime_ns, size) -> raw link targets
_LINK_CACHE_MAX = 50_000


class Vault:
    """One vault root. Every path in and out is relative to it, with ``/`` separators."""

    def __init__(self, path: str, ignore: Optional[list[str]] = None, vault_id: str = "", writable: bool = False):
        try:
            self.root = Path(path).expanduser().resolve(strict=True)
        except (OSError, RuntimeError):
            raise VaultError("The vault folder is missing.")
        if not self.root.is_dir():
            raise VaultError("The vault path is not a folder.")
        self.id = vault_id
        self.writable = bool(writable and CAN_WRITE)
        self.ignore = [p.strip().strip("/") for p in (ignore or []) if p and p.strip().strip("/")]
        self.obsidian_name, self.obsidian_prefix = obsidian_vault(self.root)
        self._files: Optional[list[str]] = None
        self._fileset: Optional[set[str]] = None
        self._names_cache: Optional[dict[str, list[str]]] = None
        self.truncated = False

    # ------------------------------------------------------------------ paths

    def ignored(self, rel: str) -> bool:
        parts = rel.split("/")
        for pat in self.ignore:
            if fnmatch.fnmatch(rel, pat) or any(fnmatch.fnmatch(p, pat) for p in parts):
                return True
        return False

    def _parts(self, rel: Any) -> list[str]:
        """The segments of a vault path, or VaultError for an absolute path, ``..``, a hidden segment (``.obsidian``)
        or an ignored path."""
        if not isinstance(rel, str) or not rel or len(rel) > 1024 or "\x00" in rel or "\\" in rel:
            raise VaultError("Not a vault path.")
        if rel.startswith("/") or re.match(r"^[A-Za-z]:", rel) or "://" in rel:
            raise VaultError("Absolute paths are not allowed.")
        parts = rel.split("/")
        if any(p in ("", ".", "..") for p in parts):
            raise VaultError("Not a vault path.")
        if any(p.startswith(".") for p in parts):
            raise VaultError("Hidden files are not shown.")
        if self.ignored(rel):
            raise VaultError("That path is ignored.")
        return parts

    def resolve(self, rel: Any) -> Path:
        """The file ``rel`` names inside the vault, or VaultError. Refuses absolute paths, ``..``, hidden
        segments (``.obsidian``), ignored paths and anything a symlink takes outside the vault."""
        self._parts(rel)
        try:
            real = (self.root / rel).resolve(strict=True)
        except (OSError, RuntimeError):
            raise VaultError("No such file in the vault.")
        if real != self.root and self.root not in real.parents:
            raise VaultError("That path leaves the vault.")
        if not self._visible_target(real):
            raise VaultError("Hidden files are not shown.")  # a link into .obsidian/ or an ignored folder
        if not real.is_file():
            raise VaultError("Not a file.")
        return real

    def _visible_target(self, real: Path) -> bool:
        """False when a resolved path inside the vault sits under a hidden or ignored segment."""
        try:
            rel = real.relative_to(self.root).as_posix()
        except ValueError:
            return False
        if rel == ".":
            return True
        return not any(p.startswith(".") for p in rel.split("/")) and not self.ignored(rel)

    def _inside(self, path: Path) -> bool:
        """A symlink counts only when its target is in the vault and not under a hidden or ignored segment."""
        try:
            real = path.resolve(strict=True)
        except (OSError, RuntimeError):
            return False
        return (real == self.root or self.root in real.parents) and self._visible_target(real)

    def _inside_visible(self, path: Path) -> bool:
        """A symlink counts only when its target is in the vault and not under a hidden or ignored segment."""
        try:
            real = path.resolve(strict=True)
        except (OSError, RuntimeError):
            return False
        return (real == self.root or self.root in real.parents) and self._visible_target(real)

    def files(self) -> list[str]:
        """Every visible file, relative, sorted. Hidden and ignored entries are skipped; a symlink counts only
        when it stays inside the vault; directory symlinks are never followed."""
        if self._files is not None:
            return self._files
        out: list[str] = []
        for top, dirs, names in os.walk(self.root, followlinks=False):
            base = Path(top)
            rel_top = base.relative_to(self.root).as_posix()
            rel_top = "" if rel_top == "." else rel_top + "/"
            dirs[:] = sorted(d for d in dirs if not d.startswith(".") and not self.ignored(rel_top + d)
                             and not (base / d).is_symlink())
            for n in sorted(names):
                rel = rel_top + n
                if n.startswith(".") or self.ignored(rel):
                    continue
                if (base / n).is_symlink() and not self._inside_visible(base / n):
                    continue
                out.append(rel)
                if len(out) >= MAX_FILES:
                    self.truncated = True
                    self._files = out
                    return out
        self._files = out
        return out

    def notes(self) -> list[str]:
        return [f for f in self.files() if f.lower().endswith(NOTE_EXT)]

    def tree(self) -> dict:
        """Folders, notes, images and other files as a nested tree (folders first)."""
        root: dict = {"name": self.root.name, "path": "", "type": "dir", "children": []}
        folders = {"": root}
        for rel in self.files():
            parts = rel.split("/")
            for i in range(1, len(parts)):
                key = "/".join(parts[:i])
                if key not in folders:
                    node = {"name": parts[i - 1], "path": key, "type": "dir", "children": []}
                    folders["/".join(parts[:i - 1])]["children"].append(node)
                    folders[key] = node
            folders["/".join(parts[:-1])]["children"].append(
                {"name": parts[-1], "path": rel, "type": kind_of(rel)})

        def order(node: dict) -> None:
            kids = node.get("children")
            if kids is None:
                return
            kids.sort(key=lambda n: (n["type"] != "dir", n["name"].lower()))
            for k in kids:
                order(k)
        order(root)
        return root

    # ------------------------------------------------------------------ links

    def _names(self) -> dict[str, list[str]]:
        """Lower-cased link names -> files: notes by name without ``.md``, every file by its full name."""
        if self._names_cache is not None:
            return self._names_cache
        names: dict[str, list[str]] = {}
        for rel in self.files():
            leaf = rel.rsplit("/", 1)[-1].lower()
            names.setdefault(leaf, []).append(rel)
            if leaf.endswith(NOTE_EXT):
                names.setdefault(leaf[:-len(NOTE_EXT)], []).append(rel)
        self._names_cache = names
        return names

    def link_target(self, target: str, source: str = "", names: Optional[dict] = None,
                    relative: bool = False) -> Optional[str]:
        """Where ``[[target]]`` in ``source`` points, the way Obsidian picks: an exact path first, then a name
        match, nearest to the source folder. A relative Markdown link (``relative=True``) is read from the
        source note's folder first, then from the vault root, and never by name alone."""
        target = urllib.parse.unquote(target.split("#", 1)[0].split("|", 1)[0]).strip().replace("\\", "/")
        if not target:
            return source or None
        if self._fileset is None:
            self._fileset = set(self.files())
        files = self._fileset
        folder = source.rsplit("/", 1)[0] if "/" in source else ""
        tries = [target, target + NOTE_EXT]
        if folder and not target.startswith("/"):
            beside = [f"{folder}/{target}", f"{folder}/{target}{NOTE_EXT}"]
            tries = beside + tries if relative else tries + beside
        for t in tries:
            t = _normal(t)
            if t and t in files:
                return t
        if relative:  # a Markdown link names a path, never a bare note name
            return None
        names = self._names() if names is None else names
        leaf = target.rsplit("/", 1)[-1].lower()
        found = names.get(leaf) or []
        if "/" in target:  # a partial path: must end with it
            suffix = target.lower().lstrip("/")
            found = [f for f in found if f.lower().endswith(suffix) or f.lower().endswith(suffix + NOTE_EXT)]
        if not found:
            return None
        return sorted(found, key=lambda f: (not f.startswith(folder + "/") if folder else False, f.count("/"), f))[0]

    def _raw_links(self, rel: str) -> list[tuple[str, bool]]:
        path = self.root / rel
        try:
            st = path.stat()
        except OSError:
            return []
        key = (str(path), st.st_mtime_ns, st.st_size)
        with _cache_lock:
            hit = _link_cache.get(key)
        if hit is not None:
            return hit
        if st.st_size > MAX_NOTE_BYTES:
            links: list[tuple[str, bool]] = []
        else:
            links = raw_link_refs(_read_text(path))
        with _cache_lock:
            if len(_link_cache) > _LINK_CACHE_MAX:
                _link_cache.clear()
            _link_cache[key] = links
        return links

    def backlinks(self, rel: str) -> list[dict]:
        """Notes that link to ``rel``."""
        names = self._names()
        out = []
        for other in self.notes():
            if other == rel:
                continue
            if any(self.link_target(t, other, names, relative=r) == rel for t, r in self._raw_links(other)):
                out.append({"path": other, "title": title_of(other)})
        return sorted(out, key=lambda r: r["title"].lower())

    # ------------------------------------------------------------------ reading

    def note(self, rel: str) -> dict:
        path = self.resolve(rel)
        if not rel.lower().endswith(NOTE_EXT):
            raise VaultError("Not a note.")
        st = path.stat()
        if st.st_size > MAX_NOTE_BYTES:
            raise VaultError("That note is too large to show (over 2 MB).")
        with open(path, "rb") as fh:
            raw = fh.read(MAX_NOTE_BYTES + 1)
        text = raw.decode("utf-8", errors="replace").replace("\r\n", "\n").replace("\r", "\n")
        try:
            raw.decode("utf-8")
            clean = True
        except UnicodeDecodeError:
            clean = False
        # Editable only when writing is on here, the bytes are valid UTF-8, and no symlink lies on the way.
        editable = bool(self.writable and clean and path == self.root.joinpath(*rel.split("/")))
        meta, body = split_frontmatter(text)
        names = self._names()
        blocks = Renderer(self, rel, names).blocks(body)
        return {"path": rel, "title": title_of(rel), "frontmatter": meta, "blocks": blocks,
                "backlinks": self.backlinks(rel), "modified": st.st_mtime, "size": st.st_size,
                "obsidian_url": self.obsidian_url(rel), "writable": self.writable, "editable": editable,
                "revision": hashlib.sha256(raw).hexdigest(), "text": text if editable else None}

    # ------------------------------------------------------------------ writing

    def _write_target(self, rel: Any) -> tuple[list[str], str]:
        """``(folders, leaf)`` for a Markdown note path a write may name, or VaultError."""
        if not self.writable:
            raise VaultReadOnly("This vault is read only here.")
        parts = self._parts(rel)
        if len(parts) > MAX_DEPTH:
            raise VaultError("That path is nested too deeply.")
        leaf = parts[-1]
        if not leaf.lower().endswith(NOTE_EXT) or len(leaf) <= len(NOTE_EXT):
            raise VaultError("Only Markdown notes (.md) can be written.")
        for p in parts:
            if BAD_NAME_CHARS.search(p) or p != p.strip() or p.endswith(".") \
                    or len(p.encode("utf-8", "replace")) > MAX_NAME_BYTES:
                raise VaultError("A name in that path has characters a vault cannot use (# ^ [ ] | : * ? < > \\ \").")
        return parts[:-1], leaf

    def _open_dir(self, folders: list[str], create: bool) -> int:
        """A directory fd for ``folders`` below the vault root, walked one segment at a time with ``O_NOFOLLOW``
        so no symlink is ever crossed. Missing folders are made only when ``create`` is set."""
        flags = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW | getattr(os, "O_CLOEXEC", 0)
        fd = os.open(self.root, flags)
        try:
            for name in folders:
                try:
                    nxt = os.open(name, flags, dir_fd=fd)
                except FileNotFoundError:
                    if not create:
                        raise VaultError("No such folder in the vault.")
                    os.mkdir(name, 0o777, dir_fd=fd)
                    nxt = os.open(name, flags, dir_fd=fd)
                except OSError:
                    raise VaultError("A folder in that path is a link or not a folder.")
                os.close(fd)
                fd = nxt
            return fd
        except BaseException:
            os.close(fd)
            raise

    @staticmethod
    def _read_leaf(dfd: int, leaf: str) -> Optional[tuple[bytes, os.stat_result]]:
        """The note's bytes and stat read through ``dfd`` without following a symlink; ``None`` if absent."""
        try:
            fd = os.open(leaf, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK | getattr(os, "O_CLOEXEC", 0), dir_fd=dfd)
        except FileNotFoundError:
            return None
        except OSError as exc:
            if exc.errno in (errno.ELOOP, getattr(errno, "EMLINK", -1)):
                raise VaultError("That note is a link, and links are not written through.")
            raise
        try:
            st = os.fstat(fd)
            if not stat.S_ISREG(st.st_mode):
                raise VaultError("Not a file.")
            if st.st_size > MAX_NOTE_BYTES:
                raise VaultError("That note is too large to edit (over 2 MB).")
            with os.fdopen(fd, "rb", closefd=False) as fh:
                return fh.read(MAX_NOTE_BYTES + 1), st
        finally:
            os.close(fd)

    @classmethod
    def _swap_in(cls, dfd: int, leaf: str, tmp: str, revision: Optional[str]) -> None:
        """Put ``tmp`` in place of ``leaf`` without overwriting a change made by another process. POSIX has no
        compare-and-swap rename, so the note is first moved aside (an atomic rename, which takes exactly the file
        that was there), the moved file is checked against the revision, and only then is the new text linked in
        (a link never replaces a name that appeared meanwhile). A changed note is put back and nothing is saved."""
        probe = f".{secrets.token_hex(8)}.probe"
        try:  # a filesystem without hard links cannot put a moved-aside note back safely: refuse before moving it
            os.link(tmp, probe, src_dir_fd=dfd, dst_dir_fd=dfd)
        except OSError as exc:
            log.warning("advanced-vault: hard link failed: %s", exc)
            raise VaultError(NO_LINKS)
        os.unlink(probe, dir_fd=dfd)
        bak = f".{secrets.token_hex(8)}.bak"
        try:
            os.rename(leaf, bak, src_dir_fd=dfd, dst_dir_fd=dfd)
        except FileNotFoundError:
            raise VaultConflict("This note was moved or removed since you opened it.")
        done = False
        try:
            moved = cls._read_leaf(dfd, bak)
            if moved is None or hashlib.sha256(moved[0]).hexdigest() != revision:
                raise VaultConflict("This note changed on disk while it was being saved. Nothing was saved.")
            try:
                os.link(tmp, leaf, src_dir_fd=dfd, dst_dir_fd=dfd)
            except FileExistsError:
                raise VaultConflict("This note was changed on disk while it was being saved. Nothing was saved.")
            done = True
        finally:
            if done:
                os.unlink(bak, dir_fd=dfd)
            else:  # restore the note that was moved aside, unless another process already made a new one
                try:
                    os.link(bak, leaf, src_dir_fd=dfd, dst_dir_fd=dfd)
                    os.unlink(bak, dir_fd=dfd)
                except FileExistsError:
                    # A concurrent writer claimed the original name. Keep that note and surface the
                    # displaced original under a visible conflict name instead of leaving it hidden.
                    while True:
                        conflict = f"conflict-{secrets.token_hex(8)}.md"
                        try:
                            os.link(bak, conflict, src_dir_fd=dfd, dst_dir_fd=dfd)
                            break
                        except FileExistsError:
                            continue
                    os.unlink(bak, dir_fd=dfd)
                    log.warning("advanced-vault: original note preserved as %s after a concurrent write", conflict)
                    raise VaultConflict(f"This note changed on disk while it was being saved. The original was preserved as {conflict}.")
                except OSError as exc:
                    log.warning("advanced-vault: could not restore %s: %s", bak, exc)

    def create_note(self, rel: Any, text: Any) -> dict:
        """Make a new note (and any missing folders). Refuses a name that already exists."""
        return self._write(rel, text, None, create=True)

    def save_note(self, rel: Any, text: Any, revision: Any) -> dict:
        """Replace a note's text. ``revision`` is the value ``note`` returned; a note that changed since is a
        VaultConflict and nothing is written."""
        if not isinstance(revision, str) or not REV_RE.match(revision):
            raise VaultError("Missing note revision; reload the note first.")
        return self._write(rel, text, revision, create=False)

    def _write(self, rel: Any, text: Any, revision: Optional[str], create: bool) -> dict:
        folders, leaf = self._write_target(rel)
        if not isinstance(text, str) or "\x00" in text:
            raise VaultError("Not note text.")
        try:
            data = text.replace("\r\n", "\n").replace("\r", "\n").encode("utf-8")
        except UnicodeEncodeError:
            raise VaultError("The text has characters that cannot be saved as UTF-8.")
        if len(data) > MAX_NOTE_BYTES:
            raise VaultError("That note is too large to save (over 2 MB).")
        with _write_lock:
            try:
                return self._write_locked(rel, folders, leaf, data, revision, create)
            except VaultError:
                raise
            except OSError as exc:
                log.warning("advanced-vault: write failed: %s", exc)
                raise VaultError("The note could not be written.")

    def _write_locked(self, rel: str, folders: list[str], leaf: str, data: bytes, revision: Optional[str],
                      create: bool) -> dict:
        dfd = self._open_dir(folders, create)
        tmp: Optional[str] = None
        try:
            current = self._read_leaf(dfd, leaf)
            before = None
            if create:
                if current is not None:
                    raise VaultConflict("A note with that name already exists.")
            else:
                if current is None:
                    raise VaultConflict("This note was moved or removed since you opened it.")
                raw, before = current
                if hashlib.sha256(raw).hexdigest() != revision:
                    raise VaultConflict("This note changed on disk since you opened it. Nothing was saved.")
                try:
                    raw.decode("utf-8")
                except UnicodeDecodeError:
                    raise VaultError("That note is not valid UTF-8, so it is not edited here.")
                if b"\r\n" in raw:  # keep a Windows-style file Windows-style
                    data = data.replace(b"\n", b"\r\n")
            tmp = f".{secrets.token_hex(8)}.tmp"
            fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW | getattr(os, "O_CLOEXEC", 0),
                         0o666 if create else 0o600, dir_fd=dfd)
            with os.fdopen(fd, "wb") as fh:
                fh.write(data)
                fh.flush()
                if before is not None:
                    os.fchmod(fh.fileno(), stat.S_IMODE(before.st_mode))
                os.fsync(fh.fileno())
            if create:
                try:
                    os.link(tmp, leaf, src_dir_fd=dfd, dst_dir_fd=dfd)  # fails if the name appeared meanwhile
                except FileExistsError:
                    raise VaultConflict("A note with that name already exists.")
                except OSError as exc:  # no hard links here, so there is no way to create without overwriting
                    log.warning("advanced-vault: hard link failed: %s", exc)
                    raise VaultError(NO_LINKS)
            else:
                self._swap_in(dfd, leaf, tmp, revision)
            try:
                os.fsync(dfd)
            except OSError:
                pass
            st = os.stat(leaf, dir_fd=dfd, follow_symlinks=False)
            return {"path": rel, "created": create, "revision": hashlib.sha256(data).hexdigest(),
                    "modified": st.st_mtime, "size": st.st_size}
        finally:
            if tmp is not None:
                try:
                    os.unlink(tmp, dir_fd=dfd)
                except OSError:
                    pass
            os.close(dfd)

    def image(self, rel: str) -> dict:
        path = self.resolve(rel)
        mime = IMAGES.get(path.suffix.lower())
        if not mime:
            raise VaultError("Not an image.")
        size = path.stat().st_size
        if size > MAX_IMAGE_BYTES:
            raise VaultError("That image is too large to show (over 10 MB).")
        with open(path, "rb") as fh:
            data = fh.read(MAX_IMAGE_BYTES + 1)
        return {"path": rel, "mime": mime, "size": size,
                "data_url": f"data:{mime};base64,{base64.b64encode(data).decode('ascii')}"}

    def obsidian_url(self, rel: str) -> Optional[str]:
        if not self.obsidian_name:
            return None
        inside = f"{self.obsidian_prefix}/{rel}" if self.obsidian_prefix else rel
        if inside.lower().endswith(NOTE_EXT):
            inside = inside[:-len(NOTE_EXT)]
        q = urllib.parse.urlencode({"vault": self.obsidian_name, "file": inside}, quote_via=urllib.parse.quote)
        return f"obsidian://open?{q}"

    def search(self, query: str, limit: int = MAX_RESULTS) -> dict:
        """Notes whose name or text holds every word of ``query`` (case-insensitive), name matches first."""
        words = [w for w in str(query or "").lower().split() if w]
        if not words or sum(len(w) for w in words) < 2:
            return {"query": query, "results": [], "partial": False}
        started, partial = time.monotonic(), False
        by_name, by_text = [], []
        for rel in self.notes():
            if len(by_name) + len(by_text) >= limit * 4:
                partial = True
                break
            if time.monotonic() - started > SEARCH_SECONDS:
                partial = True
                break
            name = rel.lower()
            if all(w in name for w in words):
                by_name.append({"path": rel, "title": title_of(rel), "snippet": ""})
                continue
            path = self.root / rel
            try:
                if path.stat().st_size > MAX_NOTE_BYTES:
                    continue
            except OSError:
                continue
            text = _read_text(path)
            low = text.lower()
            if all(w in low for w in words):
                by_text.append({"path": rel, "title": title_of(rel), "snippet": snippet(text, low.find(words[0]))})
        return {"query": query, "results": (by_name + by_text)[:limit], "partial": partial}


# --------------------------------------------------------------------------- text helpers

def _normal(rel: str) -> str:
    parts: list[str] = []
    for p in rel.strip("/").split("/"):
        if p in ("", "."):
            continue
        if p == "..":
            if not parts:
                return ""
            parts.pop()
        else:
            parts.append(p)
    return "/".join(parts)


def _read_text(path: Path) -> str:
    with open(path, "rb") as fh:
        raw = fh.read(MAX_NOTE_BYTES + 1)
    return raw.decode("utf-8", errors="replace").replace("\r\n", "\n").replace("\r", "\n")


def kind_of(rel: str) -> str:
    ext = os.path.splitext(rel)[1].lower()
    return "note" if ext == NOTE_EXT else "image" if ext in IMAGES else "file"


def title_of(rel: str) -> str:
    leaf = rel.rsplit("/", 1)[-1]
    return leaf[:-len(NOTE_EXT)] if leaf.lower().endswith(NOTE_EXT) else leaf


def snippet(text: str, at: int, width: int = 160) -> str:
    at = max(at, 0)
    start = max(0, at - width // 3)
    piece = re.sub(r"\s+", " ", text[start:start + width]).strip()
    return ("…" if start else "") + piece + ("…" if start + width < len(text) else "")


WIKILINK_RE = re.compile(r"!?\[\[([^\[\]\n]+?)\]\]")
MDLINK_RE = re.compile(r"!?\[[^\]\n]*\]\(([^)\s]+)(?:\s+\"[^\"]*\")?\)")
FENCE_RE = re.compile(r"^(\s*)(```|~~~)")


def raw_links(text: str) -> list[str]:
    """Every link target in a note (wikilinks and relative Markdown links), outside code."""
    return [t for t, _ in raw_link_refs(text)]


def raw_link_refs(text: str) -> list[tuple[str, bool]]:
    """``(target, relative)`` for every link in a note, outside code; ``relative`` is true for Markdown links."""
    _, body = split_frontmatter(text)
    body = re.sub(r"(?ms)^([ \t]*)(```|~~~).*?^\1\2[ \t]*$", "", body)
    body = re.sub(r"`[^`\n]*`", "", body)
    out = [(m.group(1), False) for m in WIKILINK_RE.finditer(body)]
    out += [(m.group(1), True) for m in MDLINK_RE.finditer(body) if not _external(m.group(1))]
    return out


def _external(href: str) -> bool:
    return bool(re.match(r"^[a-zA-Z][a-zA-Z0-9+.-]*:", href)) or href.startswith("#")


def split_frontmatter(text: str) -> tuple[dict, str]:
    """``(properties, body)``. Properties come from a leading ``---`` YAML block."""
    if not text.startswith("---\n"):
        return {}, text
    end = re.search(r"^(---|\.\.\.)\s*$", text[4:], re.M)
    if not end:
        return {}, text
    raw, body = text[4:4 + end.start()], text[4 + end.end():].lstrip("\n")
    return _json_safe(parse_yaml(raw)), body


def parse_yaml(raw: str) -> dict:
    try:
        from hermes_yaml import safe_load
        data = safe_load(raw)
        return data if isinstance(data, dict) else {}
    except Exception:
        return _simple_yaml(raw)


def _simple_yaml(raw: str) -> dict:
    """``key: value`` and ``- item`` lists, for when Hermes' YAML loader is not there."""
    out: dict = {}
    key = None
    for line in raw.split("\n"):
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        m = re.match(r"^([^\s:#][^:]*):\s*(.*)$", line)
        if m:
            key, value = m.group(1).strip(), m.group(2).strip()
            if value.startswith("[") and value.endswith("]"):
                out[key] = [v.strip().strip("'\"") for v in value[1:-1].split(",") if v.strip()]
            else:
                out[key] = value.strip("'\"") if value else []
        elif key and re.match(r"^\s*-\s+", line):
            if not isinstance(out.get(key), list):
                out[key] = []
            out[key].append(re.sub(r"^\s*-\s+", "", line).strip().strip("'\""))
    return out


def _json_safe(value: Any, depth: int = 0) -> Any:
    if depth > 6:
        return str(value)
    if isinstance(value, dict):
        return {str(k): _json_safe(v, depth + 1) for k, v in value.items()}
    if isinstance(value, (list, tuple, set)):
        return [_json_safe(v, depth + 1) for v in value]
    if isinstance(value, (datetime, date)):
        return value.isoformat()
    if value is None or isinstance(value, (bool, int, float, str)):
        return value
    return str(value)


def slug(text: str) -> str:
    return re.sub(r"[^\w\- ]", "", text.lower()).strip().replace(" ", "-")


# --------------------------------------------------------------------------- Markdown -> page nodes

class Renderer:
    """Obsidian Markdown to a small JSON tree the page draws with React elements (never as raw HTML).

    Blocks: ``h`` (level, id, c), ``p`` (c), ``code`` (lang, text), ``quote`` (c), ``callout`` (kind, title, c,
    folded), ``list`` (ordered, start, items: [{task, c}]), ``table`` (align, head, rows), ``hr``.
    Inlines: ``text`` (v), ``b``/``i``/``s``/``mark`` (c), ``code`` (v), ``br``, ``link`` (href, c),
    ``wikilink`` (path, anchor, c, missing), ``tag`` (v), ``image`` (path, alt, width), ``embed`` (path, kind,
    target, missing)."""

    LIST_RE = re.compile(r"^( *)([-*+]|\d{1,9}[.)])(?: +(.*))?$")
    HR_RE = re.compile(r"^ {0,3}([-*_])( *\1){2,} *$")
    TABLE_SEP_RE = re.compile(r"^ *\|? *:?-{2,}:? *(\| *:?-{2,}:? *)*\|? *$")
    INLINE_RE = re.compile(
        r"(?P<code>`+)(?P<codev>.+?)(?P=code)"
        r"|(?P<embed>!\[\[(?P<embedv>[^\[\]\n]+?)\]\])"
        r"|(?P<img>!\[(?P<imgalt>[^\]\n]*)\]\((?P<imgsrc>[^)\s]+)(?:\s+\"[^\"]*\")?\))"
        r"|(?P<wl>\[\[(?P<wlv>[^\[\]\n]+?)\]\])"
        r"|(?P<link>\[(?P<linktext>[^\]\n]+)\]\((?P<linkhref>[^)\s]+)(?:\s+\"[^\"]*\")?\))"
        r"|(?P<auto><(?P<autov>https?://[^>\s]+)>)"
        r"|(?P<url>(?<![\w(<\"'])https?://[^\s<>()\[\]]+[^\s<>()\[\].,;:!?'\"])"
        r"|(?P<bold>\*\*(?P<boldv>[^\s*](?:.*?[^\s*])?)\*\*|__(?P<boldv2>[^\s_](?:.*?[^\s_])?)__)"
        r"|(?P<strike>~~(?P<strikev>.+?)~~)"
        r"|(?P<mark>==(?P<markv>[^=\n]+?)==)"
        r"|(?P<ital>\*(?P<italv>[^\s*](?:[^*]*?[^\s*])?)\*|(?<![\w])_(?P<italv2>[^\s_](?:[^_]*?[^\s_])?)_(?![\w]))"
        r"|(?P<tag>(?<![\w&#/])#(?P<tagv>[A-Za-z_][\w/-]*))"
        r"|(?P<math>(?<![\\$])\$(?P<mathv>[^$\s](?:[^$\n]*?[^$\s])?)\$(?!\d))"
        r"|(?P<brk>\\\n| {2,}\n|\n)"
        r"|(?P<esc>\\(?P<escv>[\\`*_{}\[\]()#+\-.!|=~<>$]))")

    def __init__(self, vault: Vault, source: str, names: Optional[dict] = None):
        self.vault, self.source = vault, source
        self.names = names if names is not None else vault._names()

    # ------------------------------------------------------------------ blocks

    def blocks(self, text: str, depth: int = 0) -> list[dict]:
        text = re.sub(r"(?s)%%.*?%%", "", text)  # Obsidian comments
        lines = text.split("\n")
        out: list[dict] = []
        i = 0
        while i < len(lines):
            line = lines[i]
            if not line.strip():
                i += 1
                continue
            fence = FENCE_RE.match(line)
            if fence:
                mark, indent = fence.group(2), len(fence.group(1))
                lang = line.strip()[3:].strip().split(" ")[0]
                body, i = [], i + 1
                while i < len(lines) and not lines[i].strip().startswith(mark):
                    body.append(lines[i][indent:] if lines[i][:indent].strip() == "" else lines[i])
                    i += 1
                out.append({"t": "code", "lang": lang[:30], "text": "\n".join(body)})
                i += 1
                continue
            if line.strip() == "$$":
                body, i = [], i + 1
                while i < len(lines) and lines[i].strip() != "$$":
                    body.append(lines[i])
                    i += 1
                out.append({"t": "code", "lang": "math", "text": "\n".join(body)})
                i += 1
                continue
            m = re.match(r"^ {0,3}(#{1,6})\s+(.*?)\s*#*\s*$", line)
            if m:
                out.append({"t": "h", "level": len(m.group(1)), "id": slug(m.group(2)), "c": self.inline(m.group(2))})
                i += 1
                continue
            if self.HR_RE.match(line):
                out.append({"t": "hr"})
                i += 1
                continue
            if line.lstrip().startswith(">"):
                quoted = []
                while i < len(lines) and lines[i].lstrip().startswith(">"):
                    quoted.append(re.sub(r"^\s*> ?", "", lines[i]))
                    i += 1
                out.append(self._quote(quoted, depth))
                continue
            first = self.LIST_RE.match(line)
            if first and not self.HR_RE.match(line):
                ordered = first.group(2)[0].isdigit()
                chunk = [line]
                i += 1
                while i < len(lines):
                    nxt = lines[i]
                    other = self.LIST_RE.match(nxt)
                    if other and len(other.group(1)) <= len(first.group(1)) and other.group(2)[0].isdigit() != ordered:
                        break  # a list of the other kind starts here
                    if not nxt.strip():
                        if i + 1 < len(lines) and (lines[i + 1].startswith(" ") or self.LIST_RE.match(lines[i + 1])):
                            chunk.append(nxt)
                            i += 1
                            continue
                        break
                    if self.LIST_RE.match(nxt) or nxt.startswith(" ") or nxt.startswith("\t"):
                        chunk.append(nxt.replace("\t", "    "))
                        i += 1
                        continue
                    break
                out.append(self._list(chunk, depth))
                continue
            if "|" in line and i + 1 < len(lines) and self.TABLE_SEP_RE.match(lines[i + 1]) and "-" in lines[i + 1]:
                rows = [line, lines[i + 1]]
                i += 2
                while i < len(lines) and "|" in lines[i] and lines[i].strip():
                    rows.append(lines[i])
                    i += 1
                out.append(self._table(rows))
                continue
            para = [line]
            i += 1
            while i < len(lines) and lines[i].strip() and not self._starts_block(lines, i):
                para.append(lines[i])
                i += 1
            out.append({"t": "p", "c": self.inline("\n".join(para))})
        return out

    def _starts_block(self, lines: list[str], i: int) -> bool:
        line = lines[i]
        return bool(FENCE_RE.match(line) or re.match(r"^ {0,3}#{1,6}\s", line) or self.HR_RE.match(line)
                    or line.lstrip().startswith(">") or self.LIST_RE.match(line) or line.strip() == "$$")

    def _quote(self, lines: list[str], depth: int) -> dict:
        m = re.match(r"^\[!(\w[\w-]*)\]([+-]?)\s*(.*)$", lines[0].strip()) if lines else None
        inner = self.blocks("\n".join(lines[1:] if m else lines), depth + 1) if depth < 8 else []
        if m:
            kind = m.group(1).lower()
            return {"t": "callout", "kind": kind, "folded": m.group(2) == "-",
                    "title": self.inline(m.group(3) or kind.capitalize()), "c": inner}
        return {"t": "quote", "c": inner}

    def _list(self, lines: list[str], depth: int) -> dict:
        first = self.LIST_RE.match(lines[0])
        base = len(first.group(1))
        ordered = first.group(2)[0].isdigit()
        items: list[list[str]] = []
        for line in lines:
            m = self.LIST_RE.match(line)
            if m and len(m.group(1)) <= base + 1 and (m.group(2)[0].isdigit() == ordered):
                items.append([m.group(3) or ""])
            elif items:
                items[-1].append(line[base + 2:] if line[:base + 2].strip() == "" else line.strip())
        out = []
        for item in items:
            head = item[0]
            task = None
            tm = re.match(r"^\[([ xX/-])\]\s?(.*)$", head)
            if tm:
                task, head = tm.group(1) != " ", tm.group(2)
            rest = "\n".join(item[1:])
            content = [{"t": "p", "c": self.inline(head)}] if head.strip() else []
            if rest.strip():
                # Continuation lines without a list marker belong to the first paragraph.
                cont, more = [], rest.split("\n")
                while more and more[0].strip() and not self.LIST_RE.match(more[0]) and not more[0].startswith(" "):
                    cont.append(more.pop(0))
                if cont and content:
                    content[0]["c"] += [{"t": "br"}] + self.inline("\n".join(cont))
                elif cont:
                    content.append({"t": "p", "c": self.inline("\n".join(cont))})
                if depth < 8:
                    content += self.blocks(_dedent("\n".join(more)), depth + 1)
            out.append({"task": task, "c": content})
        start = int(re.match(r"\d+", first.group(2)).group(0)) if ordered else 1
        return {"t": "list", "ordered": ordered, "start": start, "items": out}

    def _table(self, rows: list[str]) -> dict:
        def cells(row: str) -> list[str]:
            row = row.strip()
            if row.startswith("|"):
                row = row[1:]
            if row.endswith("|") and not row.endswith("\\|"):
                row = row[:-1]
            return [c.strip() for c in re.split(r"(?<!\\)\|", row)]
        align = []
        for c in cells(rows[1]):
            align.append("center" if c.startswith(":") and c.endswith(":") else "right" if c.endswith(":")
                         else "left" if c.startswith(":") else "")
        head = [self.inline(c) for c in cells(rows[0])]
        body = [[self.inline(c) for c in cells(r)] for r in rows[2:]]
        return {"t": "table", "align": align, "head": head, "rows": body}

    # ------------------------------------------------------------------ inlines

    def inline(self, text: str, depth: int = 0) -> list[dict]:
        out: list[dict] = []
        pos = 0

        def text_node(v: str) -> None:
            if not v:
                return
            if out and out[-1]["t"] == "text":
                out[-1]["v"] += v
            else:
                out.append({"t": "text", "v": v})

        for m in self.INLINE_RE.finditer(text):
            text_node(text[pos:m.start()])
            pos = m.end()
            g = m.lastgroup
            if m.group("code"):
                out.append({"t": "code", "v": m.group("codev").strip() if len(m.group("code")) > 1 else m.group("codev")})
            elif m.group("embed"):
                out.append(self._embed(m.group("embedv")))
            elif m.group("img"):
                out.append(self._image(m.group("imgsrc"), m.group("imgalt")))
            elif m.group("wl"):
                out.append(self._wikilink(m.group("wlv")))
            elif m.group("link"):
                out.append(self._link(m.group("linkhref"), m.group("linktext"), depth))
            elif m.group("auto"):
                out.append({"t": "link", "href": m.group("autov"), "c": [{"t": "text", "v": m.group("autov")}]})
            elif m.group("url"):
                out.append({"t": "link", "href": m.group("url"), "c": [{"t": "text", "v": m.group("url")}]})
            elif m.group("bold"):
                out.append({"t": "b", "c": self._nest(m.group("boldv") or m.group("boldv2"), depth)})
            elif m.group("strike"):
                out.append({"t": "s", "c": self._nest(m.group("strikev"), depth)})
            elif m.group("mark"):
                out.append({"t": "mark", "c": self._nest(m.group("markv"), depth)})
            elif m.group("ital"):
                out.append({"t": "i", "c": self._nest(m.group("italv") or m.group("italv2"), depth)})
            elif m.group("tag"):
                out.append({"t": "tag", "v": m.group("tagv")})
            elif m.group("math"):
                out.append({"t": "code", "v": m.group("mathv")})
            elif m.group("brk"):
                out.append({"t": "br"})
            elif m.group("esc"):
                text_node(m.group("escv"))
            else:  # pragma: no cover - every alternative is named above
                text_node(m.group(0) if g else "")
        text_node(text[pos:])
        return out

    def _nest(self, text: str, depth: int) -> list[dict]:
        return self.inline(text, depth + 1) if depth < 6 else [{"t": "text", "v": text}]

    def _wikilink(self, raw: str) -> dict:
        target, _, alias = raw.partition("|")
        name, _, anchor = target.partition("#")
        path = self.vault.link_target(target, self.source, self.names)
        label = alias.strip() or (f"{name.strip()} › {anchor.strip()}" if anchor and name.strip() else
                                  anchor.strip() if anchor else name.strip())
        return {"t": "wikilink", "path": path, "anchor": slug(anchor.lstrip("^")) if anchor else "",
                "missing": path is None, "c": [{"t": "text", "v": label}]}

    def _embed(self, raw: str) -> dict:
        target, _, size = raw.partition("|")
        path = self.vault.link_target(target, self.source, self.names)
        kind = kind_of(path) if path else kind_of(target.split("#", 1)[0])
        if kind == "image":
            width = int(size.split("x")[0]) if re.match(r"^\d{1,4}(x\d{1,4})?$", size.strip()) else None
            return {"t": "image", "path": path, "alt": target, "width": width, "missing": path is None}
        return {"t": "embed", "path": path, "kind": kind, "target": target.strip(), "missing": path is None}

    def _image(self, src: str, alt: str) -> dict:
        if _external(src):  # remote images are not fetched: shown as a link instead
            return {"t": "link", "href": src, "c": [{"t": "text", "v": alt or src}]}
        path = self.vault.link_target(urllib.parse.unquote(src), self.source, self.names, relative=True)
        width = int(alt.rsplit("|", 1)[1]) if re.match(r"^.*\|\d{1,4}$", alt) else None
        return {"t": "image", "path": path, "alt": alt.split("|")[0], "width": width, "missing": path is None}

    def _link(self, href: str, label: str, depth: int) -> dict:
        content = self._nest(label, depth)
        if _external(href):
            if href.startswith("#"):
                return {"t": "wikilink", "path": self.source, "anchor": slug(urllib.parse.unquote(href[1:])),
                        "missing": False, "c": content}
            scheme = href.split(":", 1)[0].lower()
            if scheme not in ("http", "https", "mailto", "obsidian"):
                return {"t": "text", "v": label}
            return {"t": "link", "href": href, "c": content}
        target, _, anchor = href.partition("#")
        path = self.vault.link_target(target, self.source, self.names, relative=True)
        return {"t": "wikilink", "path": path, "anchor": slug(urllib.parse.unquote(anchor)) if anchor else "",
                "missing": path is None, "c": content}


def _dedent(text: str) -> str:
    lines = text.split("\n")
    widths = [len(l) - len(l.lstrip(" ")) for l in lines if l.strip()]
    cut = min(widths) if widths else 0
    return "\n".join(l[cut:] for l in lines)


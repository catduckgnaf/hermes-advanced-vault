"""Writing notes: confinement, symlinks, atomic writes, conflicts, read-only vaults. Every test works in a
temporary vault; nothing here touches a real one."""
import hashlib
import os
import sys
from pathlib import Path

import pytest

core = sys.modules["advanced_vault"].core
service = sys.modules["advanced_vault"].service

needs_nofollow = pytest.mark.skipif(not core.CAN_WRITE, reason="no O_NOFOLLOW directory fds here")


def test_writing_is_available_on_posix():
    """Guards against every write test being skipped because the capability probe is wrong."""
    if os.name == "posix":
        assert core.CAN_WRITE, "O_NOFOLLOW directory-fd writes should be available on POSIX"


def write(root: Path, rel: str, text: str = "") -> Path:
    path = root / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return path


def snapshot(root: Path) -> dict:
    return {str(p.relative_to(root)): (p.read_bytes() if p.is_file() and not p.is_symlink() else None)
            for p in sorted(root.rglob("*"))}


@pytest.fixture
def root(tmp_path):
    r = tmp_path / "Garden" / "Wiki"
    write(r, "index.md", "# Home\n")
    write(r, "plants/Tomatoes.md", "# Tomatoes\n")
    (r.parent / ".obsidian").mkdir()
    (r.parent / ".obsidian" / "app.json").write_text("{}")
    write(r, ".trash/old.md", "old\n")
    write(tmp_path / "outside", "secret.md", "outside\n")
    return r


@pytest.fixture
def vault(root):
    return core.Vault(str(root), writable=True)


def rev(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


# --------------------------------------------------------------------------- create and save

@needs_nofollow
def test_create_makes_note_and_missing_folders(vault, root):
    out = vault.create_note("ideas/2026/New idea.md", "# New\r\nbody\n")
    assert (root / "ideas/2026/New idea.md").read_bytes() == b"# New\nbody\n"
    assert out["created"] and out["size"] == 11 and out["revision"] == rev(root / "ideas/2026/New idea.md")
    assert "ideas/2026/New idea.md" in core.Vault(str(root)).files()


@needs_nofollow
def test_create_refuses_an_existing_name(vault, root):
    with pytest.raises(core.VaultConflict):
        vault.create_note("index.md", "clobber")
    assert (root / "index.md").read_text() == "# Home\n"


@needs_nofollow
def test_save_replaces_text_and_returns_new_revision(vault, root):
    note = vault.note("index.md")
    assert note["editable"] and note["text"] == "# Home\n" and note["revision"] == rev(root / "index.md")
    out = vault.save_note("index.md", "# Home\nmore\n", note["revision"])
    assert (root / "index.md").read_text() == "# Home\nmore\n"
    assert out["revision"] == rev(root / "index.md") and not out["created"]
    vault.save_note("index.md", "again\n", out["revision"])  # the returned revision is good for the next save


@needs_nofollow
def test_save_keeps_mode_and_crlf_line_endings(vault, root):
    path = root / "dos.md"
    path.write_bytes(b"a\r\nb\r\n")
    path.chmod(0o640)
    vault.save_note("dos.md", "a\nb\nc\n", rev(path))
    assert path.read_bytes() == b"a\r\nb\r\nc\r\n"
    assert path.stat().st_mode & 0o777 == 0o640


@needs_nofollow
def test_stale_revision_is_a_conflict_and_writes_nothing(vault, root):
    note = vault.note("index.md")
    (root / "index.md").write_text("# edited elsewhere\n")  # Obsidian saved in the meantime
    with pytest.raises(core.VaultConflict):
        vault.save_note("index.md", "mine\n", note["revision"])
    assert (root / "index.md").read_text() == "# edited elsewhere\n"
    leftovers = [p.name for p in root.iterdir() if p.name.endswith(".tmp")]
    assert leftovers == []


@needs_nofollow
@pytest.mark.parametrize("bad", ["", "nothex", "A" * 64, None, 5])
def test_save_needs_a_real_revision(vault, bad):
    with pytest.raises(core.VaultError):
        vault.save_note("index.md", "x", bad)


@needs_nofollow
def test_save_of_a_missing_note_is_a_conflict(vault, root):
    with pytest.raises(core.VaultConflict):
        vault.save_note("gone.md", "x", "0" * 64)
    assert not (root / "gone.md").exists()


@needs_nofollow
def test_non_utf8_note_is_not_editable_and_not_saved(vault, root):
    path = root / "latin.md"
    path.write_bytes(b"caf\xe9\n")
    note = vault.note("latin.md")
    assert note["editable"] is False and note["text"] is None
    with pytest.raises(core.VaultError):
        vault.save_note("latin.md", "x", rev(path))
    assert path.read_bytes() == b"caf\xe9\n"


@needs_nofollow
def test_size_limit(vault, root):
    with pytest.raises(core.VaultError):
        vault.create_note("big.md", "x" * (core.MAX_NOTE_BYTES + 1))
    assert not (root / "big.md").exists()


# --------------------------------------------------------------------------- atomicity

@needs_nofollow
def test_failed_replace_keeps_the_old_note_and_cleans_the_temp_file(vault, root, monkeypatch):
    note = vault.note("index.md")
    real = os.link

    def boom(src, dst, **k):
        if src.endswith(".tmp"):  # the new text cannot be linked in; restoring the old note must still work
            raise OSError(28, "No space left on device")
        return real(src, dst, **k)
    monkeypatch.setattr(core.os, "link", boom)
    with pytest.raises(core.VaultError):
        vault.save_note("index.md", "new text\n", note["revision"])
    monkeypatch.setattr(core.os, "link", real)
    assert (root / "index.md").read_text() == "# Home\n"
    assert [p.name for p in root.iterdir() if p.name.endswith((".tmp", ".bak"))] == []


@needs_nofollow
def test_save_goes_through_a_temp_file_in_the_same_folder(vault, root, monkeypatch):
    seen = []
    real = os.link

    def spy(src, dst, **k):
        if dst == "index.md":
            seen.append((src, dst, (root / src).read_text()))  # new text is complete before it is linked in
        return real(src, dst, **k)
    monkeypatch.setattr(core.os, "link", spy)
    note = vault.note("index.md")
    vault.save_note("index.md", "after\n", note["revision"])
    (src, dst, new_text), = seen
    assert src.startswith(".") and src.endswith(".tmp") and dst == "index.md"
    assert new_text == "after\n" and (root / "index.md").read_text() == "after\n"
    assert [p.name for p in root.iterdir() if p.name.endswith((".tmp", ".bak"))] == []


@needs_nofollow
def test_external_save_after_the_check_is_not_overwritten(vault, root, monkeypatch):
    """Another process saves the note after the revision was read but before the swap: its text survives."""
    note = vault.note("index.md")
    real = os.rename

    def external_save_then_rename(src, dst, **k):
        if src == "index.md":
            (root / "index.md").write_text("# Home\nedited in Obsidian\n")
        return real(src, dst, **k)
    monkeypatch.setattr(core.os, "rename", external_save_then_rename)
    with pytest.raises(core.VaultConflict):
        vault.save_note("index.md", "my text\n", note["revision"])
    assert (root / "index.md").read_text() == "# Home\nedited in Obsidian\n"
    assert [p.name for p in root.iterdir() if p.name.endswith((".tmp", ".bak"))] == []


@needs_nofollow
def test_no_hard_links_refuses_create_and_save_and_changes_nothing(vault, root, monkeypatch):
    note = vault.note("index.md")

    def nolink(*a, **k):
        raise OSError(1, "Operation not permitted")
    monkeypatch.setattr(core.os, "link", nolink)
    with pytest.raises(core.VaultError):
        vault.create_note("fresh.md", "x\n")
    with pytest.raises(core.VaultError):
        vault.save_note("index.md", "y\n", note["revision"])
    assert not (root / "fresh.md").exists()
    assert (root / "index.md").read_text() == "# Home\n"
    assert [p.name for p in root.iterdir() if p.name.startswith(".") and p.suffix in (".tmp", ".bak", ".probe")] == []


@needs_nofollow
def test_new_file_appearing_in_the_swap_gap_is_kept(vault, root, monkeypatch):
    note = vault.note("index.md")
    real = os.link

    def appears(src, dst, **k):
        if dst == "index.md" and src.endswith(".tmp"):
            (root / "index.md").write_text("made by another process\n")
        return real(src, dst, **k)
    monkeypatch.setattr(core.os, "link", appears)
    with pytest.raises(core.VaultConflict):
        vault.save_note("index.md", "my text\n", note["revision"])
    assert (root / "index.md").read_text() == "made by another process\n"


@needs_nofollow
def test_original_note_is_visible_after_swap_collision(vault, root, monkeypatch):
    note = vault.note("index.md")
    real = os.link

    def appears(src, dst, **k):
        if dst == "index.md" and src.endswith(".tmp"):
            (root / "index.md").write_text("external")
        return real(src, dst, **k)
    monkeypatch.setattr(core.os, "link", appears)
    with pytest.raises(core.VaultConflict, match="preserved as conflict-"):
        vault.save_note("index.md", "mine", note["revision"])
    assert (root / "index.md").read_text() == "external"
    conflicts = list(root.glob("conflict-*.md"))
    assert len(conflicts) == 1
    assert conflicts[0].read_text().startswith("# Home")
    assert not list(root.glob(".*.bak"))


@needs_nofollow
def test_create_does_not_overwrite_a_note_that_appears_during_the_write(vault, root, monkeypatch):
    real = os.link

    def racing(src, dst, **k):
        (root / dst).write_text("someone else's note\n")
        return real(src, dst, **k)
    monkeypatch.setattr(core.os, "link", racing)
    with pytest.raises(core.VaultConflict):
        vault.create_note("race.md", "mine\n")
    assert (root / "race.md").read_text() == "someone else's note\n"
    assert [p.name for p in root.iterdir() if p.name.endswith(".tmp")] == []


# --------------------------------------------------------------------------- confinement

BAD_PATHS = ["../outside/secret.md", "/etc/passwd.md", "C:/x.md", "plants/../../x.md", "plants\\x.md",
             ".obsidian/app.md", ".trash/old.md", ".hidden.md", "plants/.hidden/x.md", "", "plants//x.md",
             "./x.md", "file:///x.md", "a\x00b.md", "notes.txt", "plants/x.png", "plants", ".md", "a/.md",
             "bad#name.md", "bad^name.md", "bad[name].md", "bad|name.md", "trail. /x.md", " lead.md",
             "x" * 300 + ".md", "/".join(["d"] * 20) + "/x.md"]


@needs_nofollow
@pytest.mark.parametrize("bad", BAD_PATHS)
def test_writes_refuse_bad_paths_and_change_nothing(vault, root, tmp_path, bad):
    before, outside = snapshot(root), snapshot(tmp_path / "outside")
    with pytest.raises(core.VaultError):
        vault.create_note(bad, "x")
    with pytest.raises(core.VaultError):
        vault.save_note(bad, "x", "0" * 64)
    assert snapshot(root) == before and snapshot(tmp_path / "outside") == outside
    assert (root.parent / ".obsidian" / "app.json").read_text() == "{}"


@needs_nofollow
def test_ignored_paths_are_not_writable(root):
    v = core.Vault(str(root), ignore=["private", "*.canvas.md"], writable=True)
    for rel in ("private/a.md", "plants/private/a.md", "x.canvas.md"):
        with pytest.raises(core.VaultError):
            v.create_note(rel, "x")
    assert not (root / "private").exists()


# --------------------------------------------------------------------------- symlinks

@needs_nofollow
def test_never_writes_through_a_file_symlink_out_of_the_vault(vault, root, tmp_path):
    target = tmp_path / "outside" / "secret.md"
    link = root / "escape.md"
    try:
        link.symlink_to(target)
    except (OSError, NotImplementedError):
        pytest.skip("no symlinks here")
    with pytest.raises(core.VaultError):
        vault.save_note("escape.md", "pwned\n", rev(target))
    with pytest.raises(core.VaultError):
        vault.create_note("escape.md", "pwned\n")
    assert target.read_text() == "outside\n" and link.is_symlink()


@needs_nofollow
def test_never_writes_through_a_dangling_symlink(vault, root, tmp_path):
    link = root / "dangling.md"
    try:
        link.symlink_to(tmp_path / "outside" / "new.md")
    except (OSError, NotImplementedError):
        pytest.skip("no symlinks here")
    with pytest.raises(core.VaultError):
        vault.create_note("dangling.md", "x\n")
    assert not (tmp_path / "outside" / "new.md").exists()


@needs_nofollow
def test_never_writes_through_a_folder_symlink(vault, root, tmp_path):
    try:
        (root / "elsewhere").symlink_to(tmp_path / "outside", target_is_directory=True)
        (root / "inside_alias").symlink_to(root / "plants", target_is_directory=True)
    except (OSError, NotImplementedError):
        pytest.skip("no symlinks here")
    before = snapshot(tmp_path / "outside")
    for rel in ("elsewhere/new.md", "elsewhere/secret.md", "inside_alias/new.md", "elsewhere/deeper/new.md"):
        with pytest.raises(core.VaultError):
            vault.create_note(rel, "x")
    with pytest.raises(core.VaultError):
        vault.save_note("elsewhere/secret.md", "x", "0" * 64)
    assert snapshot(tmp_path / "outside") == before and not (root / "plants" / "new.md").exists()


@needs_nofollow
def test_in_vault_file_symlink_is_not_written_through(vault, root):
    link = root / "alias.md"
    try:
        link.symlink_to(root / "index.md")
    except (OSError, NotImplementedError):
        pytest.skip("no symlinks here")
    note = vault.note("alias.md")  # readable, but not editable
    assert note["editable"] is False and note["text"] is None
    with pytest.raises(core.VaultError):
        vault.save_note("alias.md", "x", note["revision"])
    assert link.is_symlink() and (root / "index.md").read_text() == "# Home\n"


@needs_nofollow
def test_symlinked_vault_root_still_works(tmp_path, root):
    """A configured vault folder that is itself a link is the owner's own choice: the root resolves, writes
    stay under the resolved root."""
    alias = tmp_path / "VaultLink"
    try:
        alias.symlink_to(root, target_is_directory=True)
    except (OSError, NotImplementedError):
        pytest.skip("no symlinks here")
    v = core.Vault(str(alias), writable=True)
    v.create_note("viaLink.md", "x\n")
    assert (root / "viaLink.md").read_text() == "x\n"


@needs_nofollow
def test_symlink_to_a_hidden_target_is_not_listed_or_readable(vault, root):
    """The review finding on the read-only 0.1.0: public.md -> .obsidian/private.md."""
    (root / ".obsidian").mkdir()
    (root / ".obsidian" / "private.md").write_text("private\n")
    for name, target in (("public.md", root / ".obsidian" / "private.md"), ("bin.md", root / ".trash" / "old.md")):
        try:
            (root / name).symlink_to(target)
        except (OSError, NotImplementedError):
            pytest.skip("no symlinks here")
    assert "public.md" not in vault.files() and "bin.md" not in vault.files()
    for name in ("public.md", "bin.md"):
        with pytest.raises(core.VaultError):
            vault.note(name)
    assert vault.search("private")["results"] == [] and vault.search("old")["results"] == []


@needs_nofollow
def test_symlink_to_an_ignored_target_is_not_listed_or_readable(root):
    v = core.Vault(str(root), ignore=["plants"])
    try:
        (root / "tom.md").symlink_to(root / "plants" / "Tomatoes.md")
    except (OSError, NotImplementedError):
        pytest.skip("no symlinks here")
    assert "tom.md" not in v.files()
    with pytest.raises(core.VaultError):
        v.note("tom.md")


# --------------------------------------------------------------------------- read-only vaults

def test_read_only_vault_refuses_every_write(root):
    v = core.Vault(str(root))
    before = snapshot(root)
    note = v.note("index.md")
    assert note["writable"] is False and note["editable"] is False and note["text"] is None
    with pytest.raises(core.VaultReadOnly):
        v.create_note("new.md", "x")
    with pytest.raises(core.VaultReadOnly):
        v.save_note("index.md", "x", note["revision"])
    assert snapshot(root) == before


def test_reads_still_never_write(root):
    v = core.Vault(str(root), writable=True)
    before = {p: p.stat().st_mtime_ns for p in root.rglob("*")}
    v.tree(), v.note("index.md"), v.search("home")
    assert {p: p.stat().st_mtime_ns for p in root.rglob("*")} == before


# --------------------------------------------------------------------------- service and settings

@pytest.fixture
def hermes_root(tmp_path, monkeypatch, root):
    home = tmp_path / "hermes"
    home.mkdir()
    law = tmp_path / "Law"
    write(law, "Cases.md", "# Cases\n")
    prof = home / "profiles" / "law"
    prof.mkdir(parents=True)
    (prof / ".env").write_text(f'WIKI_PATH="{law}"\n')
    (prof / "config.yaml").write_text("model: {}\n")
    monkeypatch.setenv("HERMES_HOME", str(home))
    monkeypatch.setenv("WIKI_PATH", str(root))
    return home, law


def settings(home: Path, **values):
    lines = ["plugins:", "  entries:", "    advanced-vault:", "      settings:"]
    lines += [f"        {k}: {str(v).lower() if isinstance(v, bool) else v}" for k, v in values.items()]
    (home / "config.yaml").write_text("\n".join(lines) + "\n")


@needs_nofollow
def test_service_create_and_save_round_trip(hermes_root, root):
    home, _ = hermes_root
    settings(home)
    out = service.create_note("default/0", "inbox/Idea.md", "# Idea\n")
    assert out["ok"] and out["created"]
    note = service.note("default/0", "inbox/Idea.md")
    assert note["ok"] and note["editable"] and note["text"] == "# Idea\n"
    saved = service.save_note("default/0", "inbox/Idea.md", "# Idea\nmore\n", note["revision"])
    assert saved["ok"] and (root / "inbox/Idea.md").read_text() == "# Idea\nmore\n"
    stale = service.save_note("default/0", "inbox/Idea.md", "late\n", note["revision"])
    assert stale["ok"] is False and stale["code"] == "conflict"
    assert (root / "inbox/Idea.md").read_text() == "# Idea\nmore\n"


@needs_nofollow
def test_allow_writes_false_makes_every_vault_read_only(hermes_root, root):
    home, _ = hermes_root
    settings(home, allow_writes=False)
    vaults = service.vaults()
    assert all(v["writable"] is False for t in vaults["tabs"] for v in t["vaults"])
    out = service.create_note("default/0", "new.md", "x")
    assert out["ok"] is False and out["code"] == "readonly" and not (root / "new.md").exists()
    assert service.note("default/0", "index.md")["editable"] is False


@needs_nofollow
def test_other_profiles_vaults_stay_read_only(hermes_root):
    home, law = hermes_root
    settings(home, all_profiles=True)
    tabs = {t["profile"]: t for t in service.vaults()["tabs"]}
    assert tabs["default"]["vaults"][0]["writable"] is True
    assert tabs["law"]["vaults"][0]["writable"] is False
    out = service.create_note("law/0", "new.md", "x")
    assert out["ok"] is False and out["code"] == "readonly"
    note = service.note("law/0", "Cases.md")
    assert note["ok"] and note["editable"] is False
    assert not (law / "new.md").exists() and (law / "Cases.md").read_text() == "# Cases\n"


@needs_nofollow
def test_service_refuses_bad_vault_ids_and_paths(hermes_root, tmp_path):
    home, _ = hermes_root
    settings(home)
    for bad in ("default/9", "../x/0", "nobody/0", ""):
        assert not service.create_note(bad, "a.md", "x")["ok"]
        assert not service.save_note(bad, "a.md", "x", "0" * 64)["ok"]
    assert not service.create_note("default/0", "../../escape.md", "x")["ok"]
    assert not (tmp_path / "escape.md").exists()


@needs_nofollow
def test_vaults_setting_gives_several_writable_roots(hermes_root, tmp_path):
    home, _ = hermes_root
    extra = tmp_path / "Extra"
    write(extra, "a.md", "x")
    settings(home, vaults=f"[{extra}]")
    vs = service.vaults()["tabs"][0]["vaults"]
    assert [v["id"] for v in vs] == ["default/0", "default/1"] and all(v["writable"] for v in vs)
    assert service.create_note("default/1", "b.md", "y")["ok"] and (extra / "b.md").read_text() == "y"

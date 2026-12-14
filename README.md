![Obsidian (advanced-vault)](assets/catalog-banner.png)

# Obsidian

Your Obsidian vaults as their own page in Hermes Desktop: every configured vault in one tree, with Markdown notes you can read, create and edit. It sits in the sidebar as **Obsidian** (route `/advanced-vault`), under Advanced Inbox and GitHub if you have them.

The name you see is **Obsidian**. The plugin id stays `advanced-vault`: the package, the install command, the route, the backend mount, the `hermes advanced-vault` command and every config key are unchanged, so nothing you already set up breaks.

The agent already writes to the vault (an LLM Wiki, research notes, logs). This lets you read what it wrote, and fix or add a note, without leaving Hermes or opening Obsidian on the machine where the vault lives.

> **This plugin can write.** This version adds creating and editing Markdown notes (the first draft, PR #1, was read only). What it may write, and how to turn that off, is under [Writing notes](#writing-notes) and [Disclosure](#disclosure).

![The Obsidian page in Hermes Desktop](assets/screenshot.png)

*Sample data, rendered by `tools/make_screenshot.py`; no real vault.*

## What it does

- **One tree for every configured vault.** Each vault root (`WIKI_PATH` first, then the `vaults` setting) is a top-level node you open and close; below it are folders first, then notes, images and other files, with the folders above the open note expanded. Which folders are open is remembered. Search covers all of them.
- **Create and edit notes.** **New note** makes a Markdown note (with any missing folders); **Edit** opens a note's text, **Save** (or Ctrl/Cmd+S) writes it. See [Writing notes](#writing-notes).
- **Rendered Markdown** the way Obsidian writes it: headings, lists and task lists, tables, code blocks, quotes and callouts (folded ones stay folded), highlights, tags, `%%comments%%` hidden.
- **`[[Wikilinks]]`** resolved like Obsidian does (exact path first, then by name, nearest to the note), including `[[Note#Heading]]`, `[[Note|alias]]` and relative Markdown links. Links to notes that do not exist are shown dimmed.
- **Backlinks** under every note.
- **Properties:** the note's YAML frontmatter as a property list.
- **Images:** `![[image.png]]` and `![](image.png)` embeds from the vault, with `|300` widths. Remote images are never fetched; they show as links.
- **Search** across note names and text (every word must match; name matches first).
- **Open in Obsidian** (`obsidian://open?vault=...&file=...`) for the machine that has Obsidian. The vault name is the nearest folder above the note that holds `.obsidian/`; a vault without one on the gateway host gets no button rather than a guessed link.
- **Back** through the notes you followed; the page remembers the last note you had open.

Reading never writes. Nothing is ever written to `.obsidian/`, and there is no cache on disk.

## Which vaults it shows

**By default, only the active profile's own vaults.** For the profile the Desktop is talking to, the page shows:

1. the folder in that profile's `WIKI_PATH` (its `.env`, read through Hermes' scoped secret lookup), unless `use_wiki_path` is off, then
2. every absolute folder in the plugin setting `vaults`.

**Other profiles' vaults are opt-in, and read only.** Set `all_profiles: true` in a profile and its page gets one tab per profile that names a vault. You can read those vaults but never write to them from this profile's page. Each other profile's vault is found under that profile's own home: its own config and its own `WIKI_PATH`, never the active profile's. Leave it off when profiles hold things that should stay apart (law and personal notes, say).

## Install

Needs Hermes Agent and Hermes Desktop 1.0 or newer.

1. **Agent half**, on the machine that runs the gateway (the vaults are read there):

   ```bash
   hermes plugins install catduckgnaf/hermes-advanced-vault --enable
   ```

   A gateway serving several profiles loads each profile's dashboard plugins from that profile's `plugins.enabled`, so enable it in every profile you point Desktop at too: `hermes -p <profile> plugins enable advanced-vault`.

2. **Point it at one or more vaults.** Set `WIKI_PATH` in the profile's `.env` (the LLM Wiki skill uses the same variable), or add folders with `hermes plugins config advanced-vault`.

3. **Restart the gateway** once. The backend (`dashboard/plugin_api.py`) mounts only at start-up.

4. **Desktop half.** When Desktop runs on a different machine than the gateway, install the page there too: **Hermes Market → Plugins → Install from Git**, enter `catduckgnaf/hermes-advanced-vault`, keep the Desktop target checked, then switch it on under **Plugins** (it ships switched off).

**Obsidian** appears in the sidebar.

### Updating

- **Agent half:** `hermes plugins update advanced-vault`, then restart the gateway.
- **Desktop half:** run **Install from Git** again with the same repository and check **force reinstall**. The page reloads by itself.

## Configure

Under `plugins.entries.advanced-vault.settings`, or `hermes plugins config advanced-vault`:

| Key | Default | Meaning |
| --- | --- | --- |
| `vaults` | `[]` | more vault folders for this profile (absolute paths), shown after its `WIKI_PATH` |
| `use_wiki_path` | `true` | show the folder in this profile's `WIKI_PATH` as its first vault |
| `all_profiles` | `false` | `true` adds a tab for every other profile that names a vault |
| `allow_writes` | `true` | `false` makes every vault read only: no New note, no Edit, and the backend refuses writes |
| `ignore` | `[]` | folder or file patterns to leave out (fnmatch: `raw`, `_archive`, `*.canvas`); dot folders such as `.obsidian` and `.trash` are always hidden |

## Writing notes

- **What can be written:** Markdown notes (`.md`) only, inside a vault root you configured for the active profile. Create a note with **New note** (type `folder/Name`; `.md` is added and missing folders are made) or change one with **Edit** and **Save**.
- **What cannot:** anything outside the configured vault folders; `.obsidian/`, `.trash/`, `.git/` and any other dot folder or file; paths matched by `ignore`; images and other non-Markdown files; other profiles' vaults. There is **no delete, rename or move**: the plugin never removes or relocates a file.
- **Paths:** absolute paths, `..`, backslashes, empty or `.` segments, names with `# ^ [ ] | : * ? < > "` or control characters, and over-long names are refused.
- **Symlinks:** a write never goes through a symlink. It opens each folder from the vault root with `O_NOFOLLOW`, so a linked folder or linked note is refused rather than followed, even one that points back inside the vault. A note that is a symlink is shown read only. (A configured vault folder that is itself a link is your own setting and resolves normally; writes stay under its target.) Read paths also refuse a symlink whose target is a hidden or ignored file.
- **Atomic and safe:** the text is written to a temporary file in the note's own folder, flushed to disk, then renamed over the note, so a crash leaves the old note or the new one, never half of one. A new note is linked in without overwriting an existing name. File mode and CRLF line endings of an existing note are kept.
- **No lost edits:** **Save** sends the revision (a SHA-256 of the file) it opened. If the note changed on disk since, for example Obsidian or the agent saved it, nothing is written and the page says so; you can discard your edit and reload.
- **Limits:** notes over 2 MB and files that are not valid UTF-8 are shown but not edited here. Windows has no `O_NOFOLLOW` directory access in Python, so writing is switched off there (read only).
- **Turn it off:** set `allow_writes: false` for the profile (`hermes plugins config advanced-vault`). The page then shows no New note or Edit button, and the backend answers every write with a refusal.

## Commands

| Command | What it does |
| --- | --- |
| `hermes advanced-vault vaults` | The vaults this profile's page shows, with ids and note counts |
| `hermes advanced-vault search <id> <words>` | Search one vault from the terminal |

## Disclosure

- **Reads outside the plugin's own data:** the vault folders named above, and only below them. Every path the page asks for is checked against the vault root first: absolute paths, `..`, backslashes, hidden segments (`.obsidian`, `.trash`, `.git`), ignored paths and symlinks that lead outside the vault or to a hidden or ignored target are refused; folder symlinks are never followed. To find the Obsidian vault name it checks whether a `.obsidian` folder exists in up to six parent folders; it never opens one.
- **Cross-profile reads:** off by default. Only with `all_profiles: true` does it list other profiles and read their vault settings, each under that profile's own home override (`hermes_constants.set_hermes_home_override`) with that profile's own secret scope (`agent.secret_scope.override_home_secret`). A profile the process may not switch to is skipped.
- **Files written (new in this version):** Markdown notes (`.md`) you create or save from the page, inside the active profile's configured vault folders, and the folders a new note needs. Nothing else: no delete, rename or move; never `.obsidian/` or any hidden or ignored path; no other profile's vault; no database or cache file. Each write uses a short-lived temporary file named `.<random>.tmp` in the note's own folder, which is renamed over the note or removed. Writes happen only when you press Create or Save, and are off entirely with `allow_writes: false`. Link lists are kept in memory, keyed by file modification time.
- **Credentials:** none. `WIKI_PATH` is read with `agent.secret_scope.get_secret`, never from `os.environ` or a `.env` file directly.
- **Network:** none. Remote images in notes are shown as links and never fetched by the backend or the page.
- **Backend:** `GET /api/plugins/advanced-vault/vaults`, `/tree`, `/note`, `/image`, `/search` and `/resolve`, plus `POST /note/create` and `POST /note/save` (the only routes that write), inside Hermes' authenticated dashboard mount. There is no delete route. Notes are returned as a small JSON tree, with the note's plain text and revision when it can be edited; images as `data:` URLs (up to 10 MB); notes over 2 MB are refused.
- **Capabilities:** none declared. The plugin uses no Hermes `capabilities:` surface (no tool override, no LLM access). Its one privileged behavior is writing Markdown notes as the gateway user, described above, and `plugin.yaml` says so in its description and the `allow_writes` setting.
- **Hooks and tools:** none. One CLI command, `hermes advanced-vault`, which only lists and searches.
- **Desktop page (`desktop/plugin.js`):** imports only `@hermes/plugin-sdk`, `react` and `react/jsx-runtime`; talks only to its own backend through `ctx.rest`; draws notes with React elements (no raw HTML); opens links and `obsidian://` with `ctx.os.openExternal`; registers one page, one sidebar row (order 53, label Obsidian) and one palette command (Open Obsidian); sends note text to its own backend only when you press Create or Save; asks before discarding an unsaved edit; keeps the chosen tab, expanded folders and last note in `ctx.storage`.
- **Core modules used:** `hermes_constants` (`get_hermes_home`, `get_default_hermes_root`, `profile_name_for_home`, `named_profile_is_live`, `set_hermes_home_override`, `reset_hermes_home_override`), `hermes_cli.config.load_config_readonly`, `agent.secret_scope` (`get_secret`, `override_home_secret`, `override_scope_read`) and `hermes_yaml.safe_load` for frontmatter; the writes use only the Python standard library (`os`, `hashlib`). All are in Hermes' published plugin API; no private internals, no PyYAML.

## Uninstall

`hermes plugins disable advanced-vault` (and `hermes plugins remove advanced-vault`), then switch its Desktop half off under Plugins. It leaves nothing behind except the notes you created or edited, which are ordinary files in your vault.

## License

MIT

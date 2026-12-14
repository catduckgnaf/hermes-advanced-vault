![advanced-vault](assets/catalog-banner.png)

# Advanced Vault

Your Obsidian vault as its own page in Hermes Desktop, read only. It sits in the sidebar as **Vault** (route `/advanced-vault`), under Advanced Inbox and GitHub if you have them.

The agent already writes to the vault (an LLM Wiki, research notes, logs). This lets you read what it wrote without leaving Hermes or opening Obsidian on the machine where the vault lives.

![The Vault page in Hermes Desktop](assets/screenshot.png)

*Sample data, rendered by `tools/make_screenshot.py`; no real vault.*

## What it does

- **File tree** of the vault (folders first; notes, images and other files), with the folders above the open note expanded.
- **Rendered Markdown** the way Obsidian writes it: headings, lists and task lists, tables, code blocks, quotes and callouts (folded ones stay folded), highlights, tags, `%%comments%%` hidden.
- **`[[Wikilinks]]`** resolved like Obsidian does (exact path first, then by name, nearest to the note), including `[[Note#Heading]]`, `[[Note|alias]]` and relative Markdown links. Links to notes that do not exist are shown dimmed.
- **Backlinks** under every note.
- **Properties:** the note's YAML frontmatter as a property list.
- **Images:** `![[image.png]]` and `![](image.png)` embeds from the vault, with `|300` widths. Remote images are never fetched; they show as links.
- **Search** across note names and text (every word must match; name matches first).
- **Open in Obsidian** (`obsidian://open?vault=...&file=...`) for the machine that has Obsidian. The vault name is the nearest folder above the note that holds `.obsidian/`; a vault without one on the gateway host gets no button rather than a guessed link.
- **Back** through the notes you followed; the page remembers the last note per vault.

Nothing is ever written: not the notes, not `.obsidian/`, not a cache on disk.

## Which vaults it shows

**By default, only the active profile's own vaults.** For the profile the Desktop is talking to, the page shows:

1. the folder in that profile's `WIKI_PATH` (its `.env`, read through Hermes' scoped secret lookup), unless `use_wiki_path` is off, then
2. every absolute folder in the plugin setting `vaults`.

**Other profiles' vaults are opt-in.** Set `all_profiles: true` in a profile and its page gets one tab per profile that names a vault. Each other profile's vault is found under that profile's own home: its own config and its own `WIKI_PATH`, never the active profile's. Leave it off when profiles hold things that should stay apart (law and personal notes, say).

## Install

Needs Hermes Agent and Hermes Desktop 1.0 or newer.

1. **Agent half**, on the machine that runs the gateway (the vaults are read there):

   ```bash
   hermes plugins install catduckgnaf/hermes-advanced-vault --enable
   ```

   A gateway serving several profiles loads each profile's dashboard plugins from that profile's `plugins.enabled`, so enable it in every profile you point Desktop at too: `hermes -p <profile> plugins enable advanced-vault`.

2. **Point it at a vault.** Set `WIKI_PATH` in the profile's `.env` (the LLM Wiki skill uses the same variable), or add folders with `hermes plugins config advanced-vault`.

3. **Restart the gateway** once. The backend (`dashboard/plugin_api.py`) mounts only at start-up.

4. **Desktop half.** When Desktop runs on a different machine than the gateway, install the page there too: **Hermes Market → Plugins → Install from Git**, enter `catduckgnaf/hermes-advanced-vault`, keep the Desktop target checked, then switch it on under **Plugins** (it ships switched off).

**Vault** appears in the sidebar.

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
| `ignore` | `[]` | folder or file patterns to leave out (fnmatch: `raw`, `_archive`, `*.canvas`); dot folders such as `.obsidian` and `.trash` are always hidden |

## Commands

| Command | What it does |
| --- | --- |
| `hermes advanced-vault vaults` | The vaults this profile's page shows, with ids and note counts |
| `hermes advanced-vault search <id> <words>` | Search one vault from the terminal |

## Disclosure

- **Reads outside the plugin's own data:** the vault folders named above, and only below them. Every path the page asks for is checked against the vault root first: absolute paths, `..`, backslashes, hidden segments (`.obsidian`, `.trash`, `.git`), ignored paths and symlinks that lead outside the vault are refused; folder symlinks are never followed. To find the Obsidian vault name it checks whether a `.obsidian` folder exists in up to six parent folders; it never opens one.
- **Cross-profile reads:** off by default. Only with `all_profiles: true` does it list other profiles and read their vault settings, each under that profile's own home override (`hermes_constants.set_hermes_home_override`) with that profile's own secret scope (`agent.secret_scope.override_home_secret`). A profile the process may not switch to is skipped.
- **Files written:** none. No database, no cache files, no changes to the vault or `.obsidian/`. Link lists are kept in memory, keyed by file modification time.
- **Credentials:** none. `WIKI_PATH` is read with `agent.secret_scope.get_secret`, never from `os.environ` or a `.env` file directly.
- **Network:** none. Remote images in notes are shown as links and never fetched by the backend or the page.
- **Backend:** `GET /api/plugins/advanced-vault/vaults`, `/tree`, `/note`, `/image`, `/search` and `/resolve`, inside Hermes' authenticated dashboard mount. Notes are returned as a small JSON tree; images as `data:` URLs (up to 10 MB); notes over 2 MB are refused.
- **Hooks and tools:** none. One CLI command, `hermes advanced-vault`.
- **Desktop page (`desktop/plugin.js`):** imports only `@hermes/plugin-sdk`, `react` and `react/jsx-runtime`; talks only to its own backend through `ctx.rest`; draws notes with React elements (no raw HTML); opens links and `obsidian://` with `ctx.os.openExternal`; registers one page, one sidebar row (order 53) and one palette command; keeps the chosen tab, expanded folders and last note per vault in `ctx.storage`.
- **Core modules used:** `hermes_constants` (`get_hermes_home`, `get_default_hermes_root`, `profile_name_for_home`, `named_profile_is_live`, `set_hermes_home_override`, `reset_hermes_home_override`), `hermes_cli.config.load_config_readonly`, `agent.secret_scope` (`get_secret`, `override_home_secret`, `override_scope_read`) and `hermes_yaml.safe_load` for frontmatter. All are in Hermes' published plugin API; no private internals, no PyYAML.

## Uninstall

`hermes plugins disable advanced-vault` (and `hermes plugins remove advanced-vault`), then switch its Desktop half off under Plugins. It leaves nothing behind.

## License

MIT

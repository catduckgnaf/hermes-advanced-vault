# Changelog

## Unreleased

- **Renamed in the interface to Obsidian.** The sidebar row, page title, palette command (Open Obsidian), plugin label, manifest label, README and banner now say Obsidian. The plugin id `advanced-vault`, the package, route `/advanced-vault`, backend mount, `hermes advanced-vault` command and every setting key are unchanged.
- **One tree for all configured vaults.** Each vault root of the active profile (`WIKI_PATH`, then `vaults`) is a top-level node in a single file tree; the vault switcher is gone. Search covers every vault. The page now remembers the last note across vaults.
- **Read and write.** New note, Edit and Save for Markdown notes (`POST /note/create`, `POST /note/save`). Writes are confined to the active profile's configured vault folders, refuse absolute paths, `..`, hidden and ignored paths, and never follow symlinks (each folder is opened from the vault root with `O_NOFOLLOW`). They are atomic (temp file in the same folder, fsync, rename; a new note is linked in without overwriting; a filesystem without hard links refuses writes rather than risk it), keep file mode and CRLF endings, and refuse to save over a note that changed on disk since it was opened (SHA-256 revision). The check runs on the file taken aside just before the swap, so an external save between check and replace is kept, not overwritten. Cancel in the editor asks before discarding unsaved text. Notes over 2 MB or not valid UTF-8 stay read only. No delete, rename or move. Other profiles' vaults (`all_profiles`) stay read only. New setting `allow_writes` (default `true`); `false` makes everything read only. No writing on platforms without `O_NOFOLLOW` directory access (Windows).
- **Security:** reading no longer lists or opens an in-vault symlink whose target is a hidden or ignored file (for example `public.md -> .obsidian/private.md`), the finding on the first review of PR #1. Tests cover it.
- README Disclosure, `plugin.yaml` and the settings schema describe the write access; the banner and screenshot show the new page.

## 0.1.0

- First version: a read-only Obsidian vault viewer as a Hermes Desktop page with its own sidebar row (order 53). File tree, rendered Markdown (lists, tasks, tables, code, callouts, highlights, tags), `[[wikilinks]]` with headings and aliases, backlinks, frontmatter properties, embedded images, search, Back, and Open in Obsidian (only when the vault's `.obsidian/` folder is found, never a guessed vault name).
- Vaults come from the active profile's `WIKI_PATH` (through `get_secret`) and the `vaults` setting. Other profiles' tabs appear only with `all_profiles: true`, each read under that profile's own home and secrets.
- Paths are confined to the vault: no absolute paths, `..`, hidden folders or symlinks out, and a symlink whose target sits under a hidden or ignored folder (such as `.obsidian/`) is not listed, read or searched. Nothing is written.
- `hermes advanced-vault vaults|search`.

# Changelog

## 0.1.0

- First version: a read-only Obsidian vault viewer as a Hermes Desktop page with its own sidebar row (order 53). File tree, rendered Markdown (lists, tasks, tables, code, callouts, highlights, tags), `[[wikilinks]]` with headings and aliases, backlinks, frontmatter properties, embedded images, search, Back, and Open in Obsidian (only when the vault's `.obsidian/` folder is found, never a guessed vault name).
- Vaults come from the active profile's `WIKI_PATH` (through `get_secret`) and the `vaults` setting. Other profiles' tabs appear only with `all_profiles: true`, each read under that profile's own home and secrets.
- Paths are confined to the vault: no absolute paths, `..`, hidden folders or symlinks out. Nothing is written.
- `hermes advanced-vault vaults|search`.

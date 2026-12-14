// Obsidian (plugin id advanced-vault): your Obsidian vaults as their own Desktop page. Every configured vault of
// the active profile is a root in one file tree (other profiles' vaults only when the backend's all_profiles
// setting is on, and those stay read only). Files, notes, search and images come from this plugin's backend
// (dashboard/plugin_api.py at /api/plugins/advanced-vault/); notes arrive as a small JSON tree and are drawn
// with React elements, never as raw HTML. Markdown notes can be created and edited in a writable vault; the
// backend decides what is writable and refuses everything else. There is no delete, rename or move.
import {
  Badge, Button, Codicon, ConfirmDialog, EmptyState, ErrorState, GlyphSpinner, host, Input, PALETTE_AREA,
  queryClient, relativeTime, ROUTES_AREA, SegmentedControl, SIDEBAR_NAV_AREA, useMutation, useQuery
} from '@hermes/plugin-sdk'
import { useEffect, useRef, useState } from 'react'
import { Fragment, jsx, jsxs } from 'react/jsx-runtime'

const ID = 'advanced-vault'            // plugin id, config key and route stay as they were
const PATH = '/advanced-vault'
const TITLE = 'Obsidian'
const KEY = [ID]
const STALE_MS = 30_000

// Disk plugins are not scanned by Tailwind: layout lives here, colors come from theme variables only.
const CSS = `
.avt{height:100%;display:flex;flex-direction:column;color:var(--ui-text-primary);min-height:0}
.avt-head{display:flex;align-items:center;gap:10px;flex-wrap:wrap;padding:16px 24px 10px}
.avt-title{font-size:15px;font-weight:600;margin:0}
.avt-sub{font-size:12px;color:var(--ui-text-tertiary);flex:1;min-width:120px;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
.avt-search{width:240px}
.avt-tabs{display:flex;gap:8px;flex-wrap:wrap;align-items:center;padding:0 24px 10px}
.avt-body{flex:1;display:flex;min-height:0;border-top:1px solid var(--ui-stroke-secondary)}
.avt-side{width:280px;flex:none;overflow-y:auto;padding:10px 8px 24px 16px;border-right:1px solid var(--ui-stroke-secondary)}
.avt-main{flex:1;overflow-y:auto;padding:20px 32px 48px;min-width:0}
.avt-doc{max-width:780px;margin:0 auto}
.avt-node{display:flex;align-items:center;gap:6px;padding:3px 6px;border-radius:6px;font-size:13px;line-height:18px;cursor:pointer;user-select:none;color:var(--ui-text-secondary);white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.avt-node:hover{background:var(--ui-bg-secondary)}
.avt-node[data-on=true]{background:var(--ui-bg-secondary);color:var(--ui-text-primary);font-weight:600}
.avt-node[data-kind=file]{cursor:default;color:var(--ui-text-quaternary)}
.avt-node .codicon{flex:none;font-size:13px;color:var(--ui-text-tertiary)}
.avt-kids{padding-left:12px}
.avt-hit{padding:8px 6px;border-radius:6px;cursor:pointer}
.avt-hit:hover{background:var(--ui-bg-secondary)}
.avt-hit b{font-size:13px;display:block}
.avt-hit span{font-size:12px;color:var(--ui-text-tertiary);display:block;margin-top:2px;overflow-wrap:anywhere}
.avt-crumbs{display:flex;align-items:center;gap:8px;flex-wrap:wrap;font-size:12px;color:var(--ui-text-tertiary);margin-bottom:6px}
.avt-crumbs .avt-fill{flex:1}
.avt-h1{font-size:26px;font-weight:700;line-height:1.2;margin:0 0 14px}
.avt-props{display:grid;grid-template-columns:minmax(90px,max-content) 1fr;gap:4px 16px;font-size:12.5px;padding:10px 12px;border-radius:8px;background:var(--ui-bg-secondary);margin-bottom:18px}
.avt-props dt{color:var(--ui-text-tertiary)}
.avt-props dd{margin:0;overflow-wrap:anywhere;display:flex;gap:4px;flex-wrap:wrap}
.avt-md{font-size:14.5px;line-height:1.65}
.avt-md h1,.avt-md h2,.avt-md h3,.avt-md h4,.avt-md h5,.avt-md h6{line-height:1.3;margin:1.4em 0 .5em;font-weight:650}
.avt-md h1{font-size:1.6em}.avt-md h2{font-size:1.35em}.avt-md h3{font-size:1.15em}.avt-md h4,.avt-md h5,.avt-md h6{font-size:1em}
.avt-md p{margin:.6em 0}
.avt-md ul,.avt-md ol{margin:.4em 0;padding-left:1.5em}
.avt-md li{margin:.15em 0}
.avt-md li>p{margin:0}
.avt-md li[data-task]{list-style:none;margin-left:-1.3em}
.avt-md li[data-task] .avt-check{display:inline-block;width:12px;height:12px;border:1.5px solid var(--ui-text-tertiary);border-radius:3px;margin-right:8px;vertical-align:-1px}
.avt-md li[data-task=true] .avt-check{background:var(--ui-accent);border-color:var(--ui-accent)}
.avt-md li[data-task=true]>p{color:var(--ui-text-tertiary);text-decoration:line-through}
.avt-md code{font-family:var(--font-mono,ui-monospace,monospace);font-size:.88em;padding:1px 5px;border-radius:4px;background:var(--ui-bg-secondary)}
.avt-md pre{background:var(--ui-bg-secondary);border-radius:8px;padding:12px 14px;overflow-x:auto;font-size:12.5px;line-height:1.55;margin:.8em 0}
.avt-md pre code{padding:0;background:none;font-size:inherit}
.avt-md blockquote{margin:.8em 0;padding:2px 14px;border-left:3px solid var(--ui-stroke-primary,var(--ui-stroke-secondary));color:var(--ui-text-secondary)}
.avt-md hr{border:0;border-top:1px solid var(--ui-stroke-secondary);margin:1.6em 0}
.avt-md table{border-collapse:collapse;margin:.8em 0;font-size:13px;display:block;overflow-x:auto}
.avt-md th,.avt-md td{border:1px solid var(--ui-stroke-secondary);padding:5px 10px}
.avt-md th{background:var(--ui-bg-secondary);font-weight:600}
.avt-md mark{background:color-mix(in srgb,var(--ui-accent) 28%,transparent);color:inherit;border-radius:3px;padding:0 2px}
.avt-md img{max-width:100%;border-radius:6px;display:block;margin:.6em 0}
.avt-link{color:var(--ui-accent);cursor:pointer;text-decoration:none}
.avt-link:hover{text-decoration:underline}
.avt-link[data-missing=true]{color:var(--ui-text-tertiary);text-decoration:underline dotted;cursor:default}
.avt-tag{color:var(--ui-accent);font-size:.92em}
.avt-callout{margin:.9em 0;padding:8px 14px 8px 12px;border-radius:8px;border-left:3px solid var(--ui-accent);background:var(--ui-bg-secondary)}
.avt-callout summary,.avt-callout .avt-ctitle{font-weight:600;cursor:pointer;display:flex;gap:8px;align-items:center}
.avt-callout .avt-ctitle{cursor:default}
.avt-callout[data-kind=warning],.avt-callout[data-kind=caution],.avt-callout[data-kind=attention]{border-left-color:var(--ui-warn,var(--ui-accent))}
.avt-callout[data-kind=danger],.avt-callout[data-kind=error],.avt-callout[data-kind=bug],.avt-callout[data-kind=failure]{border-left-color:var(--ui-destructive,var(--ui-accent))}
.avt-callout[data-kind=success],.avt-callout[data-kind=check],.avt-callout[data-kind=done],.avt-callout[data-kind=tip]{border-left-color:var(--ui-success,var(--ui-accent))}
.avt-embed{margin:.6em 0;padding:8px 12px;border:1px dashed var(--ui-stroke-secondary);border-radius:8px;font-size:13px;display:flex;gap:8px;align-items:center}
.avt-back{margin-top:36px;padding-top:14px;border-top:1px solid var(--ui-stroke-secondary)}
.avt-back h3{font-size:12px;font-weight:600;letter-spacing:.04em;text-transform:uppercase;color:var(--ui-text-tertiary);margin:0 0 8px}
.avt-back ul{list-style:none;margin:0;padding:0;display:flex;flex-direction:column;gap:4px;font-size:13px}
.avt-note{font-size:12px;line-height:18px;color:var(--ui-text-secondary);padding:8px 12px;border-radius:8px;background:var(--ui-bg-secondary);margin:8px 0}
.avt-foot{font-size:11px;color:var(--ui-text-quaternary);margin-top:28px}
.avt-imgview img{max-width:100%;border-radius:8px}
.avt-root{font-weight:600;color:var(--ui-text-primary)}
.avt-root small{font-weight:400;color:var(--ui-text-quaternary);margin-left:auto;padding-left:8px}
.avt-edit{width:100%;min-height:55vh;resize:vertical;box-sizing:border-box;font-family:var(--font-mono,ui-monospace,monospace);font-size:13px;line-height:1.6;padding:12px 14px;border-radius:8px;border:1px solid var(--ui-stroke-secondary);background:var(--ui-bg-secondary);color:var(--ui-text-primary);tab-size:4}
.avt-edit:focus{outline:2px solid var(--ui-accent);outline-offset:-1px}
.avt-bar{display:flex;gap:8px;align-items:center;flex-wrap:wrap;margin:10px 0}
.avt-warn{color:var(--ui-warn,var(--ui-text-secondary))}
.avt-form{display:flex;flex-direction:column;gap:10px;max-width:520px}
.avt-form label{font-size:12px;color:var(--ui-text-tertiary)}
.avt-group{font-size:11px;font-weight:600;letter-spacing:.04em;text-transform:uppercase;color:var(--ui-text-tertiary);padding:8px 6px 2px}
`

const ICON = { dir: 'folder', open: 'folder-opened', note: 'markdown', image: 'file-media', file: 'file',
               root: 'root-folder', rootOpen: 'root-folder-opened' }

function open(ctx, url) {
  void ctx.os.openExternal(url).then(ok => { if (!ok) host.notify({ kind: 'info', message: url }) })
}

function rest(ctx, path, params) {
  const q = new URLSearchParams(params).toString()
  return ctx.rest(`${path}${q ? `?${q}` : ''}`)
}

function okOrThrow(res) {
  if (res && res.ok === false) {
    const err = new Error(res.message || 'The vault did not answer')
    err.code = res.code
    throw err
  }
  return res
}

// ------------------------------------------------------------------ Markdown tree -> React

function Inlines({ nodes, go }) {
  return (nodes || []).map((n, i) => jsx(Inline, { n, go }, i))
}

function Inline({ n, go }) {
  switch (n.t) {
    case 'text': return n.v
    case 'br': return jsx('br', {})
    case 'b': return jsx('strong', { children: jsx(Inlines, { nodes: n.c, go }) })
    case 'i': return jsx('em', { children: jsx(Inlines, { nodes: n.c, go }) })
    case 's': return jsx('del', { children: jsx(Inlines, { nodes: n.c, go }) })
    case 'mark': return jsx('mark', { children: jsx(Inlines, { nodes: n.c, go }) })
    case 'code': return jsx('code', { children: n.v })
    case 'tag': return jsx('span', { className: 'avt-tag', children: `#${n.v}` })
    case 'link':
      return jsx('a', { className: 'avt-link', href: n.href, title: n.href,
        onClick: e => { e.preventDefault(); go.external(n.href) }, children: jsx(Inlines, { nodes: n.c, go }) })
    case 'wikilink':
      return jsx('a', { className: 'avt-link', 'data-missing': !!n.missing, href: '#',
        title: n.missing ? 'Not in this vault' : n.path,
        onClick: e => { e.preventDefault(); if (!n.missing) go.note(n.path, n.anchor) },
        children: jsx(Inlines, { nodes: n.c, go }) })
    case 'image':
      return n.missing
        ? jsx('span', { className: 'avt-link', 'data-missing': true, children: `![[${n.alt}]]` })
        : jsx(VaultImage, { path: n.path, alt: n.alt, width: n.width, go })
    case 'embed':
      return jsxs('span', { className: 'avt-embed', children: [
        jsx(Codicon, { name: ICON[n.kind] || 'file' }),
        n.missing
          ? jsx('span', { className: 'avt-link', 'data-missing': true, children: n.target })
          : jsx('a', { className: 'avt-link', href: '#', onClick: e => { e.preventDefault(); if (n.kind === 'note') go.note(n.path) },
            children: n.target })
      ] })
    default: return null
  }
}

function Blocks({ blocks, go }) {
  return (blocks || []).map((b, i) => jsx(Block, { b, go }, i))
}

function Block({ b, go }) {
  switch (b.t) {
    case 'h': return jsx(`h${b.level}`, { id: `avt-${b.id}`, children: jsx(Inlines, { nodes: b.c, go }) })
    case 'p': return jsx('p', { children: jsx(Inlines, { nodes: b.c, go }) })
    case 'hr': return jsx('hr', {})
    case 'code': return jsx('pre', { 'data-lang': b.lang || undefined, children: jsx('code', { children: b.text }) })
    case 'quote': return jsx('blockquote', { children: jsx(Blocks, { blocks: b.c, go }) })
    case 'callout': {
      const title = jsx(Inlines, { nodes: b.title, go })
      if (b.folded) {
        return jsxs('details', { className: 'avt-callout', 'data-kind': b.kind, children: [
          jsx('summary', { children: title }), jsx(Blocks, { blocks: b.c, go })] })
      }
      return jsxs('div', { className: 'avt-callout', 'data-kind': b.kind, children: [
        jsx('div', { className: 'avt-ctitle', children: title }), jsx(Blocks, { blocks: b.c, go })] })
    }
    case 'list': {
      const items = b.items.map((it, i) => jsxs('li', { 'data-task': it.task === null || it.task === undefined ? undefined : it.task,
        children: [it.task !== null && it.task !== undefined && jsx('span', { className: 'avt-check' }),
          jsx(Blocks, { blocks: it.c, go })] }, i))
      return b.ordered ? jsx('ol', { start: b.start, children: items }) : jsx('ul', { children: items })
    }
    case 'table':
      return jsxs('table', { children: [
        jsx('thead', { children: jsx('tr', { children: b.head.map((c, i) =>
          jsx('th', { style: b.align[i] ? { textAlign: b.align[i] } : undefined, children: jsx(Inlines, { nodes: c, go }) }, i)) }) }),
        jsx('tbody', { children: b.rows.map((row, r) => jsx('tr', { children: row.map((c, i) =>
          jsx('td', { style: b.align[i] ? { textAlign: b.align[i] } : undefined, children: jsx(Inlines, { nodes: c, go }) }, i)) }, r)) })
      ] })
    default: return null
  }
}

function VaultImage({ path, alt, width, go }) {
  const q = useQuery({ queryKey: [...KEY, 'image', go.vault, path], staleTime: STALE_MS,
    queryFn: () => rest(go.ctx, '/image', { vault: go.vault, path }).then(okOrThrow) })
  if (q.isError) return jsx('span', { className: 'avt-link', 'data-missing': true, title: String(q.error?.message || ''), children: alt || path })
  if (!q.data) return jsx(GlyphSpinner, { ariaLabel: 'Loading image' })
  return jsx('img', { src: q.data.data_url, alt: alt || path, title: path, style: width ? { width: `${width}px` } : undefined })
}

// ------------------------------------------------------------------ tree and search

const key = (vault, path) => `${vault}::${path}`

function TreeNode({ node, depth, state, vault }) {
  const isDir = node.type === 'dir'
  const opened = state.expanded.has(key(vault, node.path))
  const row = jsxs('div', { className: 'avt-node', 'data-kind': node.type,
    'data-on': !!state.here && state.here.vault === vault && state.here.path === node.path,
    style: { paddingLeft: 6 + depth * 12 }, title: node.path,
    onClick: () => {
      if (isDir) state.toggle(key(vault, node.path))
      else if (node.type !== 'file') state.go.note(node.path, '', vault)
    },
    children: [jsx(Codicon, { name: isDir ? (opened ? ICON.open : ICON.dir) : ICON[node.type] }),
      node.type === 'note' ? node.name.replace(/\.md$/i, '') : node.name] })
  if (!isDir || !opened) return row
  return jsxs(Fragment, { children: [row, ...(node.children || []).map(k =>
    jsx(TreeNode, { node: k, depth: depth + 1, state, vault }, k.path))] })
}

// One vault root and, when it is open, that vault's files. A root with a missing folder says so.
function VaultRoot({ ctx, vault, state }) {
  const open = !state.closed.has(vault.id)
  const q = useQuery({ queryKey: [...KEY, 'tree', vault.id], staleTime: STALE_MS, enabled: open && vault.available,
    queryFn: () => rest(ctx, '/tree', { vault: vault.id }).then(okOrThrow) })
  const kids = q.data?.tree?.children || []
  return jsxs(Fragment, { children: [
    jsxs('div', { className: 'avt-node avt-root', title: vault.path, onClick: () => state.toggleRoot(vault.id),
      children: [jsx(Codicon, { name: open ? ICON.rootOpen : ICON.root }), vault.name,
        jsx('small', { children: vault.writable ? '' : 'read only' })] }),
    open && !vault.available && jsx('div', { className: 'avt-note', children: 'Folder missing on the gateway host.' }),
    open && vault.available && q.isError && jsx('div', { className: 'avt-note', children: String(q.error?.message || 'No tree') }),
    open && vault.available && !q.data && !q.isError && jsx(GlyphSpinner, { ariaLabel: 'Loading files' }),
    open && q.data && kids.length === 0 && jsx('div', { className: 'avt-note', children: 'No files yet.' }),
    open && q.data && kids.map(k => jsx(TreeNode, { node: k, depth: 1, state, vault: vault.id }, k.path)),
    open && q.data?.truncated && jsx('div', { className: 'avt-note', children: 'Only the first 20,000 files are listed.' })
  ] })
}

function Tree({ ctx, vaults, here, go }) {
  const [expanded, setExpanded] = useState(() => new Set(ctx.storage.get('expanded', [])))
  const [closed, setClosed] = useState(() => new Set(ctx.storage.get('closedRoots', [])))
  useEffect(() => {  // open the folders above the note on screen
    if (!here || !here.path.includes('/')) return
    const parts = here.path.split('/').slice(0, -1)
    const need = parts.map((_, i) => key(here.vault, parts.slice(0, i + 1).join('/'))).filter(p => !expanded.has(p))
    if (need.length) setExpanded(prev => new Set([...prev, ...need]))
    if (closed.has(here.vault)) setClosed(prev => { const n = new Set(prev); n.delete(here.vault); return n })
  }, [here?.vault, here?.path])
  const flip = (set, setSet, name, k) => {
    const next = new Set(set)
    next.has(k) ? next.delete(k) : next.add(k)
    setSet(next)
    ctx.storage.set(name, [...next])
  }
  const state = { expanded, closed, here, go,
    toggle: k => flip(expanded, setExpanded, 'expanded', k),
    toggleRoot: k => flip(closed, setClosed, 'closedRoots', k) }
  return jsx(Fragment, { children: vaults.map(v => jsx(VaultRoot, { ctx, vault: v, state }, v.id)) })
}

function VaultResults({ ctx, vault, query, go, label }) {
  const q = useQuery({ queryKey: [...KEY, 'search', vault.id, query], staleTime: STALE_MS, enabled: vault.available,
    queryFn: () => rest(ctx, '/search', { vault: vault.id, q: query }).then(okOrThrow) })
  if (q.isError) return jsx('div', { className: 'avt-note', children: String(q.error?.message || 'Search failed') })
  if (!q.data) return jsx(GlyphSpinner, { ariaLabel: 'Searching' })
  const rows = q.data.results || []
  return jsxs(Fragment, { children: [
    label && rows.length > 0 && jsx('div', { className: 'avt-group', children: vault.name }),
    ...rows.map(r => jsxs('div', { className: 'avt-hit', onClick: () => go.note(r.path, '', vault.id), title: r.path, children: [
      jsx('b', { children: r.title }), jsx('span', { children: r.snippet || r.path })] }, r.path)),
    q.data.partial && jsx('div', { className: 'avt-note', children: 'Showing the first matches; narrow the search for more.' })
  ] })
}

function Results({ ctx, vaults, query, go }) {
  return jsx(Fragment, { children: vaults.filter(v => v.available).map(v =>
    jsx(VaultResults, { ctx, vault: v, query, go, label: vaults.length > 1 }, v.id)) })
}

// ------------------------------------------------------------------ note and image views

function Properties({ meta }) {
  const keys = Object.keys(meta || {})
  if (!keys.length) return null
  const show = v => Array.isArray(v)
    ? v.map((x, i) => jsx(Badge, { variant: 'muted', size: 'xs', children: typeof x === 'object' ? JSON.stringify(x) : String(x) }, i))
    : typeof v === 'object' && v !== null ? JSON.stringify(v) : String(v)
  return jsx('dl', { className: 'avt-props', children: keys.flatMap(k => [
    jsx('dt', { children: k }, `${k}-k`), jsx('dd', { children: show(meta[k]) }, `${k}-v`)]) })
}

// The editor: plain text of the note, saved only against the revision it was loaded from.
function Editor({ ctx, vault, note, go, onDone, setDirty }) {
  const [text, setText] = useState(note.text || '')
  const [conflict, setConflict] = useState('')
  const dirty = text !== (note.text || '')
  useEffect(() => { setDirty(dirty); return () => setDirty(false) }, [dirty])
  const save = useMutation({
    mutationFn: () => ctx.rest('/note/save', { method: 'POST',
      body: { vault, path: note.path, text, revision: note.revision } }).then(okOrThrow),
    onSuccess: () => { setConflict(''); setDirty(false); queryClient.invalidateQueries({ queryKey: KEY }); onDone(true) },
    onError: err => {
      if (err?.code === 'conflict') setConflict(err.message)
      else host.notifyError(err, 'The note was not saved')
    }
  })
  const onKey = e => {
    if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === 's') { e.preventDefault(); if (dirty && !save.isPending) save.mutate() }
  }
  return jsxs('div', { children: [
    jsxs('div', { className: 'avt-bar', children: [
      jsx(Button, { size: 'sm', onClick: () => save.mutate(), disabled: !dirty || save.isPending,
        children: save.isPending ? 'Saving' : 'Save' }),
      jsx(Button, { size: 'sm', variant: 'ghost', onClick: () => go.guard(() => onDone(false)), disabled: save.isPending, children: 'Cancel' }),
      jsx('span', { className: 'avt-foot', style: { margin: 0 }, children: dirty ? 'Unsaved changes' : 'No changes' })
    ] }),
    conflict && jsxs('div', { className: 'avt-note avt-warn', children: [conflict + ' ',
      jsx(Button, { size: 'sm', variant: 'outline', onClick: () => { setDirty(false); queryClient.invalidateQueries({ queryKey: KEY }); onDone(false) },
        children: 'Discard my edit and reload' })] }),
    jsx('textarea', { className: 'avt-edit', value: text, spellCheck: false, autoFocus: true, 'aria-label': `Edit ${note.title}`,
      onChange: e => setText(e.target.value), onKeyDown: onKey })
  ] })
}

function NoteView({ ctx, vault, path, anchor, go, canBack, edit, setDirty }) {
  const q = useQuery({ queryKey: [...KEY, 'note', vault, path], staleTime: STALE_MS,
    queryFn: () => rest(ctx, '/note', { vault, path }).then(okOrThrow) })
  const [editing, setEditing] = useState(!!edit)
  const top = useRef(null)
  useEffect(() => {
    if (!q.data || editing) return
    const el = anchor ? document.getElementById(`avt-${anchor}`) : null
    if (el) el.scrollIntoView({ block: 'start' })
    else top.current?.scrollIntoView({ block: 'start' })
  }, [q.data, anchor, editing])
  if (q.isError) return jsx(ErrorState, { title: 'Could not open this note', description: String(q.error?.message || '') })
  if (!q.data) return jsx(GlyphSpinner, { ariaLabel: 'Loading note' })
  const n = q.data
  const canEdit = !!n.editable
  return jsxs('article', { className: 'avt-doc', ref: top, children: [
    jsxs('div', { className: 'avt-crumbs', children: [
      canBack && jsx(Button, { size: 'sm', variant: 'ghost', onClick: go.back, children: '← Back' }),
      jsx('span', { children: n.path.split('/').slice(0, -1).join(' / ') || 'Vault root' }),
      jsx('span', { className: 'avt-fill' }),
      n.modified && jsx('span', { children: `edited ${relativeTime(n.modified * 1000)}` }),
      canEdit && !editing && jsx(Button, { size: 'sm', onClick: () => setEditing(true), children: 'Edit' }),
      !canEdit && jsx(Badge, { variant: 'muted', size: 'xs', title: n.writable
        ? 'This note cannot be edited here (a link, or not UTF-8 text).'
        : 'Writing is off for this vault.', children: 'Read only' }),
      n.obsidian_url && jsx(Button, { size: 'sm', variant: 'outline', title: n.obsidian_url,
        onClick: () => open(ctx, n.obsidian_url), children: 'Open in Obsidian' })
    ] }),
    jsx('h1', { className: 'avt-h1', children: n.title }),
    editing && canEdit
      ? jsx(Editor, { ctx, vault, note: n, go, setDirty, onDone: () => setEditing(false) })
      : jsxs(Fragment, { children: [
        jsx(Properties, { meta: n.frontmatter }),
        jsx('div', { className: 'avt-md', children: jsx(Blocks, { blocks: n.blocks, go }) }),
        jsxs('section', { className: 'avt-back', children: [
          jsx('h3', { children: `Backlinks · ${n.backlinks.length}` }),
          n.backlinks.length
            ? jsx('ul', { children: n.backlinks.map(b => jsx('li', { children: jsx('a', { className: 'avt-link', href: '#', title: b.path,
              onClick: e => { e.preventDefault(); go.note(b.path) }, children: b.title }) }, b.path)) })
            : jsx('div', { className: 'avt-foot', children: 'No other note links here.' })
        ] })
      ] })
  ] })
}

function ImageView({ path, go, canBack }) {
  return jsxs('div', { className: 'avt-doc avt-imgview', children: [
    jsxs('div', { className: 'avt-crumbs', children: [
      canBack && jsx(Button, { size: 'sm', variant: 'ghost', onClick: go.back, children: '← Back' }),
      jsx('span', { children: path })] }),
    jsx(VaultImage, { path, alt: path, go })
  ] })
}

// A new Markdown note: pick a writable vault, type a path such as projects/Idea (".md" is added).
function NewNote({ ctx, vaults, start, go, onCancel }) {
  const writable = vaults.filter(v => v.writable && v.available)
  const [vid, setVid] = useState((writable.find(v => v.id === start.vault) || writable[0])?.id || '')
  const [name, setName] = useState(start.folder ? `${start.folder}/` : '')
  const [problem, setProblem] = useState('')
  const rel = (() => { const t = name.trim().replace(/^\/+/, ''); return /\.md$/i.test(t) ? t : `${t}.md` })()
  const title = rel.split('/').pop().replace(/\.md$/i, '')
  const create = useMutation({
    mutationFn: () => ctx.rest('/note/create', { method: 'POST', body: { vault: vid, path: rel, text: `# ${title}\n\n` } }).then(okOrThrow),
    onSuccess: () => { queryClient.invalidateQueries({ queryKey: KEY }); go.note(rel, '', vid, true) },
    onError: err => setProblem(String(err?.message || 'The note was not created'))
  })
  if (!writable.length) {
    return jsx(EmptyState, { title: 'No writable vault', description: 'Every vault here is read only. Writing is on by default for this profile\'s own vaults; check the allow_writes setting.' })
  }
  return jsxs('div', { className: 'avt-doc avt-form', children: [
    jsx('h1', { className: 'avt-h1', children: 'New note' }),
    writable.length > 1 && jsx(SegmentedControl, { value: vid, onChange: setVid, options: writable.map(v => ({ id: v.id, label: v.name })) }),
    jsx('label', { children: 'Path inside the vault (folders are created as needed)' }),
    jsx(Input, { value: name, placeholder: 'folder/Note name', autoFocus: true,
      onChange: e => { setName(e.target.value); setProblem('') },
      onKeyDown: e => { if (e.key === 'Enter' && name.trim() && !create.isPending) create.mutate() } }),
    problem && jsx('div', { className: 'avt-note avt-warn', children: problem }),
    jsxs('div', { className: 'avt-bar', children: [
      jsx(Button, { size: 'sm', disabled: !name.trim() || create.isPending, onClick: () => create.mutate(),
        children: create.isPending ? 'Creating' : 'Create' }),
      jsx(Button, { size: 'sm', variant: 'ghost', onClick: onCancel, children: 'Cancel' })
    ] })
  ] })
}

// ------------------------------------------------------------------ the page

function VaultPage({ ctx }) {
  const vq = useQuery({ queryKey: [...KEY, 'vaults'], staleTime: STALE_MS,
    queryFn: () => rest(ctx, '/vaults').then(okOrThrow) })
  const tabs = vq.data?.tabs || []
  const [profile, setProfile] = useState(() => ctx.storage.get('profile', ''))
  const tab = tabs.find(t => t.profile === profile) || tabs[0]
  const vaults = tab?.vaults || []
  const [stack, setStack] = useState(() => {      // [{vault, path, anchor, edit}] newest last
    const last = ctx.storage.get('last', null)
    return last && last.vault && last.path ? [{ vault: last.vault, path: last.path, anchor: '' }] : []
  })
  const [creating, setCreating] = useState(false)
  const [text, setText] = useState('')
  const [query, setQuery] = useState('')
  const [dirty, setDirty] = useState(false)
  const [ask, setAsk] = useState(null)             // an action waiting for "discard your edit?"
  useEffect(() => { const t = setTimeout(() => setQuery(text.trim()), 250); return () => clearTimeout(t) }, [text])

  const here = stack[stack.length - 1]
  const hereVault = here && vaults.find(v => v.id === here.vault)
  const guarded = fn => { if (dirty) setAsk(() => fn); else fn() }
  const go = {
    ctx, vault: here?.vault || '',
    note: (path, anchor = '', vault = here?.vault || vaults[0]?.id || '', edit = false) => guarded(() => {
      if (!path || !vault) return
      setCreating(false)
      setStack(s => (s.length && s[s.length - 1].vault === vault && s[s.length - 1].path === path
        ? [...s.slice(0, -1), { vault, path, anchor, edit }] : [...s.slice(-49), { vault, path, anchor, edit }]))
      ctx.storage.set('last', { vault, path })
    }),
    back: () => guarded(() => setStack(s => s.slice(0, -1))),
    guard: guarded,
    external: url => open(ctx, url)
  }
  const pickProfile = p => guarded(() => { setProfile(p); ctx.storage.set('profile', p); setText(''); setStack([]); setCreating(false) })
  const refresh = () => queryClient.invalidateQueries({ queryKey: KEY })
  const anyWritable = vaults.some(v => v.writable && v.available)
  const folder = here && here.path.includes('/') ? here.path.split('/').slice(0, -1).join('/') : ''

  const status = tab ? [`${vaults.length} ${vaults.length === 1 ? 'vault' : 'vaults'}`, tab.profile,
    anyWritable ? 'read/write' : 'read only'].join(' · ') : ''
  const header = jsxs('header', { className: 'avt-head', children: [
    jsx('h2', { className: 'avt-title', children: TITLE }),
    jsx('span', { className: 'avt-sub', title: vaults.map(v => v.path).join('\n'), children: status }),
    (vq.isFetching) && jsx(GlyphSpinner, { ariaLabel: 'Refreshing' }),
    anyWritable && jsx(Button, { size: 'sm', onClick: () => guarded(() => setCreating(true)), children: 'New note' }),
    jsx(Input, { className: 'avt-search', containerClassName: 'avt-search', value: text, placeholder: 'Search notes',
      onChange: e => setText(e.target.value), onKeyDown: e => { if (e.key === 'Escape') setText('') } }),
    jsx(Button, { size: 'sm', variant: 'ghost', onClick: refresh, children: 'Refresh' })
  ] })

  const switcher = tabs.length > 1 && jsx('div', { className: 'avt-tabs', children:
    jsx(SegmentedControl, { value: tab?.profile, onChange: pickProfile, options: tabs.map(t => ({ id: t.profile, label: t.profile })) }) })

  let body
  if (vq.isError && !vq.data) {
    body = jsx(ErrorState, { title: 'Obsidian unavailable',
      description: 'The backend did not answer for this agent. Enable advanced-vault in this profile ' +
        '(hermes -p <profile> plugins enable advanced-vault) and restart the gateway once.' })
  } else if (!vq.data) {
    body = jsx(GlyphSpinner, { ariaLabel: 'Loading' })
  } else if (!vaults.length) {
    body = jsx(EmptyState, { title: 'No vault for this profile',
      description: "Set WIKI_PATH in this profile's .env, or list folders under the advanced-vault vaults setting " +
        '(hermes plugins config advanced-vault).' })
  } else {
    let main
    if (creating) {
      main = jsx(NewNote, { ctx, vaults, start: { vault: here?.vault, folder }, go, onCancel: () => setCreating(false) })
    } else if (here && hereVault && hereVault.available) {
      const hg = { ...go, vault: here.vault }
      const id = `${here.vault}:${here.path}`
      main = /\.md$/i.test(here.path)
        ? jsx(NoteView, { ctx, vault: here.vault, path: here.path, anchor: here.anchor, go: hg, canBack: stack.length > 1,
          edit: here.edit, setDirty }, id)
        : jsx(ImageView, { path: here.path, go: hg, canBack: stack.length > 1 }, id)
    } else {
      main = jsx(StartNote, { ctx, vault: vaults.find(v => v.available)?.id || '', go })
    }
    body = jsxs('div', { className: 'avt-body', children: [
      jsx('nav', { className: 'avt-side', children: query.length >= 2
        ? jsx(Results, { ctx, vaults, query, go })
        : jsx(Tree, { ctx, vaults, here, go }, tab.profile) }),
      jsx('main', { className: 'avt-main', children: main })
    ] })
  }
  return jsxs('div', { className: 'avt', children: [header, switcher, body,
    ask && jsx(ConfirmDialog, { open: true, destructive: true, title: 'Discard changes?',
      description: 'The note you are editing has unsaved changes. They will be lost.', confirmLabel: 'Discard',
      onClose: () => setAsk(null), onConfirm: () => { const fn = ask; setAsk(null); setDirty(false); fn() } })] })
}

// With no note picked yet: the first vault's index.md (LLM Wiki and most vaults have one), else a hint.
function StartNote({ ctx, vault, go }) {
  const q = useQuery({ queryKey: [...KEY, 'resolve', vault, 'index'], staleTime: STALE_MS, enabled: !!vault,
    queryFn: () => rest(ctx, '/resolve', { vault, target: 'index' }).then(okOrThrow) })
  useEffect(() => { if (q.data?.path) go.note(q.data.path, '', vault) }, [q.data?.path])
  if (!vault || (q.data && !q.data.path)) {
    return jsx(EmptyState, { title: 'Pick a note', description: 'Choose a note from the tree, or search.' })
  }
  return jsx(GlyphSpinner, { ariaLabel: 'Loading' })
}

export default {
  id: ID,
  name: TITLE,
  description: 'Your Obsidian vaults in their own page: a tree of every configured vault, notes, search, wikilinks and backlinks. Create and edit Markdown notes.',
  defaultEnabled: false,
  register(ctx) {
    const style = document.createElement('style')
    style.textContent = CSS
    document.head.append(style)
    ctx.onDispose(() => style.remove())
    ctx.registerMany([
      { id: 'page', area: ROUTES_AREA, data: { path: PATH }, render: () => jsx(VaultPage, { ctx }) },
      // After Advanced Inbox (51) and GitHub (52).
      { id: 'nav', area: SIDEBAR_NAV_AREA, order: 53, data: { path: PATH, label: TITLE, codicon: 'book' } },
      { id: 'open', area: PALETTE_AREA, data: { id: `${ID}.open`, label: 'Open Obsidian',
        keywords: ['obsidian', 'vault', 'notes', 'wiki', 'markdown', 'backlinks', 'edit'], run: () => host.navigate(PATH) } }
    ])
  }
}

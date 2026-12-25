import { useState } from 'react'
import type { Counts, Folder, Scope, Tag } from '../lib/types.ts'
import { Icon, type IconName } from './icons.tsx'
import { DRAG_TYPE } from './Table.tsx'
import { tr } from './i18n.ts'

const FILTERS: [keyof Counts, string, IconName][] = [
  ['all', tr('All', 'Todos'), 'all'], ['recent', tr('Recently added', 'Adicionados recentemente'), 'recent'], ['favorites', tr('Favorites', 'Favoritos'), 'star'],
  ['unread', tr('Unread', 'Não lidos'), 'unread'], ['unfiled', tr('Unfiled', 'Sem pasta'), 'unfiled'], ['review', tr('Needs review', 'Revisar dados'), 'review'],
]

type Editing =
  | { kind: 'folder' | 'tag'; id: number }
  | { kind: 'folder'; id: null; parentId: number | null }
  | { kind: 'tag'; id: null }

interface Props {
  scope: Scope
  counts: Counts | null
  folders: Folder[]
  tags: Tag[]
  onScope: (scope: Scope) => void
  onDropOnFolder: (folderId: number, ids: number[]) => void
  onCreateFolder: (name: string, parentId: number | null) => void
  onRenameFolder: (id: number, name: string) => void
  onDeleteFolder: (folder: Folder) => void
  onCreateTag: (name: string) => void
  onRenameTag: (id: number, name: string) => void
  onDeleteTag: (tag: Tag) => void
}

function NameInput({ initial, label, onDone }: { initial: string; label: string; onDone: (name: string | null) => void }) {
  return (
    <input
      className="name-input"
      aria-label={label}
      autoFocus
      defaultValue={initial}
      onFocus={(e) => e.target.select()}
      onBlur={(e) => {
        const name = e.target.value.trim()
        onDone(name && name !== initial ? name : null)
      }}
      onKeyDown={(e) => {
        if (e.key === 'Enter') e.currentTarget.blur()
        if (e.key === 'Escape') {
          e.currentTarget.value = initial
          e.currentTarget.blur()
        }
      }}
    />
  )
}

export function Sidebar(props: Props) {
  const { scope, counts, folders, tags } = props
  const [closed, setClosed] = useState(new Set<number>())
  const [editing, setEditing] = useState<Editing | null>(null)
  const [over, setOver] = useState<number | null>(null)

  function item(target: Scope, icon: IconName, label: string, count: number | undefined, extra?: React.ButtonHTMLAttributes<HTMLButtonElement>) {
    return (
      <button className="item" aria-current={scope === target ? 'page' : undefined} onClick={() => props.onScope(target)} {...extra}>
        <Icon name={icon} />
        <span className="label">{label}</span>
        <span className="count">{count}</span>
      </button>
    )
  }

  function action(icon: IconName, label: string, run: () => void) {
    return (
      <button className="action" aria-label={label} title={label} onClick={run}>
        <Icon name={icon} />
      </button>
    )
  }

  function newFolder(parentId: number | null, depth: number) {
    if (editing?.kind !== 'folder' || editing.id !== null || editing.parentId !== parentId) return null
    return (
      <li className="node" style={{ paddingLeft: depth * 14 + 20 }}>
        <Icon name="folder" />
        <NameInput initial="" label={tr('New folder name', 'Nome da nova pasta')} onDone={(name) => {
          setEditing(null)
          if (name) props.onCreateFolder(name, parentId)
        }} />
      </li>
    )
  }

  function tree(parentId: number | null, depth: number): React.ReactNode {
    return folders
      .filter((f) => f.parentId === parentId)
      .sort((a, b) => a.name.localeCompare(b.name, 'pt-BR'))
      .map((folder) => {
        const parent = folders.some((f) => f.parentId === folder.id)
        const open = !closed.has(folder.id)
        const rename = editing?.kind === 'folder' && editing.id === folder.id
        const startRename = () => setEditing({ kind: 'folder', id: folder.id })
        const addChild = () => {
          setClosed((c) => new Set([...c].filter((id) => id !== folder.id)))
          setEditing({ kind: 'folder', id: null, parentId: folder.id })
        }
        return (
          <li key={folder.id}>
            <div
              className={`node ${scope === `folder:${folder.id}` ? 'current' : ''} ${over === folder.id ? 'drop' : ''}`}
              style={{ paddingLeft: depth * 14 + 4 }}
              onDragOver={(e) => {
                if (!e.dataTransfer.types.includes(DRAG_TYPE)) return
                e.preventDefault()
                setOver(folder.id)
              }}
              onDragLeave={(e) => {
                if (!e.currentTarget.contains(e.relatedTarget as Node | null)) setOver(null)
              }}
              onDrop={(e) => {
                e.preventDefault()
                setOver(null)
                const data = e.dataTransfer.getData(DRAG_TYPE)
                if (data) props.onDropOnFolder(folder.id, JSON.parse(data) as number[])
              }}
            >
              {parent ? (
                <button
                  className="twisty"
                  aria-expanded={open}
                  aria-label={`${open ? tr('Collapse', 'Recolher') : tr('Expand', 'Expandir')} ${folder.name}`}
                  onClick={() => setClosed((c) => {
                    const next = new Set(c)
                    if (!next.delete(folder.id)) next.add(folder.id)
                    return next
                  })}
                >
                  <Icon name={open ? 'down' : 'right'} />
                </button>
              ) : (
                <span className="twisty" />
              )}
              {rename ? (
                <>
                  <Icon name="folder" />
                  <NameInput initial={folder.name} label={tr('New name for the folder', 'Novo nome da pasta')} onDone={(name) => {
                    setEditing(null)
                    if (name) props.onRenameFolder(folder.id, name)
                  }} />
                </>
              ) : (
                <>
                  {item(`folder:${folder.id}`, 'folder', folder.name, folder.count, {
                    title: folder.name,
                    onDoubleClick: startRename,
                    onKeyDown: (e) => {
                      if (e.key === 'F2') startRename()
                      if (e.key === 'Delete') props.onDeleteFolder(folder)
                    },
                  })}
                  <span className="actions">
                    {action('plus', tr(`New subfolder in ${folder.name}`, `Nova subpasta em ${folder.name}`), addChild)}
                    {action('edit', tr(`Rename folder ${folder.name}`, `Renomear pasta ${folder.name}`), startRename)}
                    {action('trash', tr(`Delete folder ${folder.name}`, `Excluir pasta ${folder.name}`), () => props.onDeleteFolder(folder))}
                  </span>
                </>
              )}
            </div>
            {open && (
              <ul>
                {tree(folder.id, depth + 1)}
                {newFolder(folder.id, depth + 1)}
              </ul>
            )}
          </li>
        )
      })
  }

  return (
    <nav className="sidebar" aria-label={tr('Library', 'Biblioteca')}>
      <h2>{tr('My library', 'Minha biblioteca')}</h2>
      <ul>
        {FILTERS.map(([key, label, icon]) => (
          <li key={key} className={`node ${scope === key ? 'current' : ''}`}>
            {item(key as Scope, icon, label, counts?.[key])}
          </li>
        ))}
      </ul>
      <h2>
        {tr('Folders', 'Pastas')}
        {action('plus', tr('New folder', 'Nova pasta'), () => setEditing({ kind: 'folder', id: null, parentId: null }))}
      </h2>
      <ul>
        {tree(null, 0)}
        {newFolder(null, 0)}
      </ul>
      {!folders.length && !editing && <p className="hint">{tr('No folders.', 'Nenhuma pasta.')}</p>}
      <h2>
        {tr('Tags', 'Etiquetas')}
        {action('plus', tr('New tag', 'Nova etiqueta'), () => setEditing({ kind: 'tag', id: null }))}
      </h2>
      <ul>
        {tags.map((tag) => {
          const startRename = () => setEditing({ kind: 'tag', id: tag.id })
          return (
            <li key={tag.id} className={`node ${scope === `tag:${tag.id}` ? 'current' : ''}`}>
              {editing?.kind === 'tag' && editing.id === tag.id ? (
                <>
                  <Icon name="tag" />
                  <NameInput initial={tag.name} label={tr('New name for the tag', 'Novo nome da etiqueta')} onDone={(name) => {
                    setEditing(null)
                    if (name) props.onRenameTag(tag.id, name)
                  }} />
                </>
              ) : (
                <>
                  {item(`tag:${tag.id}`, 'tag', tag.name, tag.count, {
                    title: tag.name,
                    onDoubleClick: startRename,
                    onKeyDown: (e) => {
                      if (e.key === 'F2') startRename()
                      if (e.key === 'Delete') props.onDeleteTag(tag)
                    },
                  })}
                  <span className="actions">
                    {action('edit', tr(`Rename tag ${tag.name}`, `Renomear etiqueta ${tag.name}`), startRename)}
                    {action('trash', tr(`Delete tag ${tag.name}`, `Excluir etiqueta ${tag.name}`), () => props.onDeleteTag(tag))}
                  </span>
                </>
              )}
            </li>
          )
        })}
        {editing?.kind === 'tag' && editing.id === null && (
          <li className="node">
            <Icon name="tag" />
            <NameInput initial="" label={tr('New tag name', 'Nome da nova etiqueta')} onDone={(name) => {
              setEditing(null)
              if (name) props.onCreateTag(name)
            }} />
          </li>
        )}
      </ul>
      {!tags.length && !editing && <p className="hint">{tr('No tags.', 'Nenhuma etiqueta.')}</p>}
    </nav>
  )
}

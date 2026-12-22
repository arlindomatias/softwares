import { useEffect, useLayoutEffect, useRef, useState } from 'react'

export interface MenuItem {
  label: string
  run?: () => void
  items?: MenuItem[]
  danger?: boolean
  disabled?: boolean
  /** Draws a line above the item. */
  line?: boolean
}

export interface MenuState {
  x: number
  y: number
  items: MenuItem[]
}

export function menuBelow(element: Element, items: MenuItem[]): MenuState {
  const box = element.getBoundingClientRect()
  return { x: box.left, y: box.bottom + 2, items }
}

export function Menu({ menu, onClose }: { menu: MenuState; onClose: () => void }) {
  const ref = useRef<HTMLDivElement>(null)
  const [sub, setSub] = useState<MenuItem | null>(null)
  const items = sub?.items ?? menu.items
  const [previous] = useState(() => document.activeElement as HTMLElement | null)

  useEffect(() => {
    const outside = (e: Event) => {
      if (!ref.current?.contains(e.target as Node)) onClose()
    }
    addEventListener('mousedown', outside, true)
    addEventListener('resize', onClose)
    return () => {
      removeEventListener('mousedown', outside, true)
      removeEventListener('resize', onClose)
      if (!document.activeElement || document.activeElement === document.body) previous?.focus()
    }
  }, [onClose, previous])

  useLayoutEffect(() => {
    const el = ref.current!
    el.style.left = `${Math.max(2, Math.min(menu.x, innerWidth - el.offsetWidth - 4))}px`
    el.style.top = `${Math.max(2, Math.min(menu.y, innerHeight - el.offsetHeight - 4))}px`
    el.querySelector<HTMLButtonElement>('button:not(:disabled)')?.focus()
  }, [menu, sub])

  return (
    <div
      className="menu"
      role="menu"
      ref={ref}
      onContextMenu={(e) => e.preventDefault()}
      onKeyDown={(e) => {
        const buttons = [...ref.current!.querySelectorAll<HTMLButtonElement>('button:not(:disabled)')]
        const at = buttons.indexOf(document.activeElement as HTMLButtonElement)
        if (e.key === 'ArrowDown') buttons[(at + 1) % buttons.length]?.focus()
        else if (e.key === 'ArrowUp') buttons[(at - 1 + buttons.length) % buttons.length]?.focus()
        else if (e.key === 'ArrowLeft' && sub) setSub(null)
        else if (e.key === 'Escape' || e.key === 'Tab') onClose()
        else return
        e.preventDefault()
        e.stopPropagation()
      }}
    >
      {sub && (
        <button role="menuitem" className="back" onClick={() => setSub(null)}>
          ‹ {sub.label}
        </button>
      )}
      {items.map((item, i) => (
        <button
          key={i}
          role="menuitem"
          className={`${item.danger ? 'danger' : ''} ${item.line ? 'line' : ''}`}
          disabled={item.disabled || item.items?.length === 0}
          onClick={() => {
            if (item.items) return setSub(item)
            onClose()
            item.run?.()
          }}
        >
          <span>{item.label}</span>
          {item.items && <span aria-hidden="true">›</span>}
        </button>
      ))}
    </div>
  )
}

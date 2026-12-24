const PATHS = {
  all: 'M3 2h3v12H3zM7 2h3v12H7zM11 3l2.5-.6 2 11-2.500.6z',
  recent: 'M8 2a6 6 0 1 0 0 12A6 6 0 0 0 8 2zm0 2.500V8l2.500 1.500',
  star: 'M8 1.800l1.900 3.900 4.300.6-3.100 3 .7 4.300L8 11.600l-3.800 2 .7-4.300-3.100-3 4.300-.6z',
  unread: 'M8 4.500a3.500 3.500 0 1 0 0 7 3.500 3.500 0 0 0 0-7z',
  unfiled: 'M2 9l2-6h8l2 6v4H2zm0 0h4l1 2h2l1-2h4',
  review: 'M8 2l6.500 11.500h-13zM8 6.500v3M8 11.500v.5',
  folder: 'M1.500 3.500h5l1.500 2h6.500v8h-13z',
  tag: 'M2 2h5.500l6.500 6.500-5.500 5.500L2 7.500zM5 5h.1',
  plus: 'M8 3v10M3 8h10',
  edit: 'M3 13l1-3.500 7-7L13.500 5l-7 7zM9.500 4L12 6.500',
  trash: 'M3 4h10M6 4V2.500h4V4M4.500 4l.5 9.500h6l.5-9.500',
  close: 'M4 4l8 8M12 4l-8 8',
  right: 'M6 4l4 4-4 4',
  down: 'M4 6l4 4 4-4',
  up: 'M4 10l4-4 4 4',
  search: 'M7 2.500a4.500 4.500 0 1 0 0 9 4.500 4.500 0 0 0 0-9zM10.300 10.300L14 14',
  import: 'M8 2v8M4.500 6.500L8 10l3.500-3.500M2.500 11v3h11v-3',
  export: 'M8 10V2M4.500 5.500L8 2l3.500 3.500M2.500 11v3h11v-3',
  database: 'M3 4c0-2.500 10-2.500 10 0s-10 2.500-10 0v8c0 2.500 10 2.500 10 0V4M3 8c0 2.500 10 2.500 10 0',
  pdf: 'M3.500 1.500h6l3 3v10h-9zM9.500 1.500v3h3M5.500 8h5M5.500 10.500h5',
}

export type IconName = keyof typeof PATHS

export function Icon({ name, filled }: { name: IconName; filled?: boolean }) {
  return (
    <svg className="icon" viewBox="0 0 16 16" aria-hidden="true" fill={filled ? 'currentColor' : 'none'}>
      <path d={PATHS[name]} stroke="currentColor" strokeWidth="1.3" strokeLinejoin="round" strokeLinecap="round" />
    </svg>
  )
}

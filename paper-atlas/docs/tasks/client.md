# Task: client

Build the interface in `src/client/` (entry `main.tsx`) against `docs/api.md`. The server agent is working now, so use a throwaway mock outside the repository if you need one.

- Layout from the brief: sidebar, table, details. Resizable columns between the three panes.
- Look: dense like Mendeley Desktop 1.x. 12 to 13 px system font, light grays, thin borders, toolbar with subtle gradient, rows about 24 px,
  dark red accent `#8c1d2f` for selection and primary actions. No cards, large radii, shadows or emojis. Inline SVG icons.
- Sidebar: fixed filters with counts, including `Revisar dados`, then the folder tree and the tags. Create, rename and delete in place. Drop rows on a folder to add them.
- Table: favorite star, read dot, authors, title, year, journal, added. Sort by header. Click, Ctrl, Shift, Ctrl+A, arrows, Delete. Double click opens the PDF.
  It must stay fast with 5000 rows, so render only the visible ones.
- Selection bar or context menu: folders, tags, read state, favorite, citation, export, delete with confirmation.
- Scope, field, term, sort and direction live in the URL query. Reload and back restore them. Debounce typing and ignore stale responses.
- Details: every field editable in place, saved on blur, Escape cancels. Authors one per line as `Sobrenome, Nome`. Tags as chips.
  Buttons: update via DOI, view PDF, open in the system viewer, open folder, attach or remove PDF, copy citation by style.
  With several rows selected, show the count and the bulk actions.
- Built-in PDF viewer: an `iframe` on `/api/articles/:id/pdf` that covers the table area and can be closed.
- Add dialog with three tabs: DOI, PDF, Manual. PDFs can also be dropped on the window. Show the result per file. On a duplicate, link to the existing article.
- Import shows the summary. Export asks for format and range: library, current folder or selection.
- Library dialog: current path, folder browser over `/fs`, and open, create, move. It must also work when the library cannot be opened.
- Labels on controls, visible focus, dialogs that trap focus and close on Escape. Empty, loading and error states.
- Check with `npm run typecheck` and `npm run build`.

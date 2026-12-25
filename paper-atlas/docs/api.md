# HTTP API

Base `/api`, JSON unless stated. Types are in `src/lib/types.ts`.
Errors return `ApiError` with status 400, 404, 409 (duplicate, conflict), 502 (network) or 500.
`message` can be shown to the user. It is English, or Portuguese with `Accept-Language: pt`.

| Method and path | Body or query | Returns |
|---|---|---|
| GET `/articles` | `scope`, `q`, `field`, `sort`, `dir=asc\|desc` | `ArticleSummary[]` |
| GET `/articles/:id` | | `Article` |
| POST `/articles` | `Partial<ArticleData>`, title required | 201 `Article` |
| POST `/articles/doi` | `{doi}` | 201 `Article`. 409 `duplicate`, 404 `doi_not_found`, 502 `network` |
| POST `/articles/pdf` | multipart, repeated `files` | `PdfUploadResult[]` |
| PATCH `/articles/:id` | any `ArticleData` field, `read`, `favorite`, `needsReview` | `Article` |
| POST `/articles/:id/refresh` | | `Article`, refetched by DOI. Empty Crossref fields keep the old value. Clears `needsReview` |
| POST `/articles/bulk` | `{ids, action}`, see below | `{affected}` |
| GET `/articles/:id/pdf` | | PDF bytes, `inline`, supports `Range` |
| PUT `/articles/:id/pdf` | multipart, one `file` | `Article` |
| DELETE `/articles/:id/pdf` | | `Article` |
| POST `/articles/:id/open` | `{target: "viewer" \| "directory"}` | `{path}` |
| GET `/counts` | | `Counts` |
| GET, POST `/folders` | POST `{name, parentId}` | `Folder[]`, `Folder` |
| PATCH, DELETE `/folders/:id` | PATCH `{name?, parentId?}` | `Folder`, 204 |
| GET, POST `/tags` | POST `{name}` | `Tag[]`, `Tag` (the existing one if the name matches) |
| PATCH, DELETE `/tags/:id` | PATCH `{name}` | `Tag`, 204 |
| POST `/citations` | `{ids, style}` | `{text}`, in the order of `ids` |
| POST `/import` | multipart, one `file` (.bib or .ris) | `ImportSummary` |
| POST `/export` | `{format, ids}` or `{format, scope}` | attachment |
| GET `/app` | | `{name, canQuit}` |
| POST `/quit` | | 204. Stops the program after open requests end. 404 unless `canQuit` |
| GET `/library` | | `LibraryInfo` |
| POST `/library` | `{path, mode: "open" \| "create" \| "move"}` | `LibraryInfo` |
| GET `/fs` | `dir`, default home | `{dir, parent, directories: string[], libraries: string[]}` (names) |

Bulk `action`: `{type:"delete"}`, `{type:"read", value}`, `{type:"favorite", value}`,
`{type:"addFolder", folderId}`, `{type:"removeFolder", folderId}`, `{type:"moveFolder", from, to}`,
`{type:"addTag", tagId}`, `{type:"removeTag", tagId}`.

## Rules

- `scope=recent` is the last 30 days. `folder:<id>` includes its subfolders, and so does its count.
- `q` is normalized and split on spaces. Every word must match in the field. `all` lets each word match any field.
- `%`, `_` and `\` in `q` are literal.
- Empty values sort last in both directions. `authors` sorts by the first author's last name.
- A folder cannot become a child of itself or of its descendants (409 `conflict`).
- A new article cannot reuse a DOI. A PATCH that would do so returns 409 `duplicate`.
- PDF upload: extract the text of the first 3 pages and look for a DOI.
  Found and new: fill from Crossref, status `added`. Crossref fails: keep the DOI, set `needsReview`, status `review`.
  Not found: title is the filename without extension, `needsReview`, status `review`.
  DOI exists: `attached` if that article had no PDF, else `duplicate`. Not a PDF: `error`.
- `open` extracts the PDF to `~/.cache/paper-atlas/<content hash>/<filename>`, keeps an existing copy, and calls `xdg-open` on the file or its folder.
- The filename comes from the user. Reduce it to a safe basename before writing.

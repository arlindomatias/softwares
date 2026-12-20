# ADR-008: Search uses one direct ESearch request through `nquire`

Status: Accepted on 2026-12-20; extends ADR-002 and ADR-006.

## Context

Search ran `esearch`, then `esearch | efetch -format uid -start -stop` for the page, and optionally `esearch | efetch | epost` for a history session. `efetch -format uid` always sorts the IDs numerically, so the Sort option had no effect, and the whole ID list was downloaded for every page. The Entrez Direct 27.0 scripts also accept none of the ESearch paging, sort, or session parameters. `nquire`, which ships with Entrez Direct, sends such parameters straight to the NCBI service. Live checks against Entrez Direct 27.0 showed:

- `nquire -url https://eutils.ncbi.nlm.nih.gov/entrez/eutils/ esearch.fcgi -db ... -term ... -retstart ... -retmax ... -sort ... -usehistory y` returns `eSearchResult` XML with the count, the IDs in NCBI order, the query translation, optional warnings, and the session.
- A value that starts with `-` is read as an option, and `nquire` removes one leading backslash. A term that starts with `-` or `\` therefore needs one more backslash.
- A term with accents (for example `café`) reaches NCBI empty; the same term without the accent works.
- An invalid database ends with exit code 0 and an `<ERROR>` element. A search without results has count 0 and warnings, which is a normal result.
- PubMed serves only records 0 to 9,998 of a result, and its history session holds at most 9,999 records.
- `-WebEnv` and `-query_key` are accepted and combine the stored query with the term by AND.
- `nquire` does not read `NCBI_API_KEY` for ESearch.

## Decision

- Search runs one `nquire` request (count, page, query translation, warnings, optional session) and then one `esummary` for a page of 1 to 100 IDs. Titles, authors, and years come from the summaries. Larger pages (old saved searches) skip the summaries and add a warning.
- `nquire` is internal to Search. Its URL is a constant in the command builders; no payload field reaches it. It is part of binary discovery and diagnostics, and Free Command rejects it with `FORBIDDEN_EXECUTABLE` (`FreeCommandExecutable` excludes it).
- The term is sent with accents removed and one extra leading backslash when it starts with `-` or `\`. A term that keeps non-ASCII characters is rejected with `VALIDATION_ERROR` before any process starts. `Journal` is sent as `JournalName` for PubMed; `Title` and `Volume` stay in the schema for old saved searches and NCBI's own "ignored" message reaches the user.
- The API key and the email never go into argv. They stay in the environment overlay.
- One `AbortController` and one deadline cover every step of a search, including the time between steps. A failure of the summary step keeps the IDs and adds a warning; cancellation and the timeout end the whole search with `CANCELLED` or `TIMEOUT`.
- For a PubMed result of more than 9,999 records, the history session is still built with `esearch | efetch -format uid | epost`, because the session from the request is capped.
- Page changes in the UI rerun the last executed payload with a new `retstart` and without `useHistory`, so they do not create new history sessions.

## Consequences

- Sort now works, and a page costs two requests instead of two or three plus the full ID list.
- Searches run at the rate without an API key.
- A missing `nquire` makes Search fail with the normal binary-not-found error; the other views keep working.
- Entrez Direct versions that change `nquire` option handling must be rechecked together with the flag fixtures.

## Verification

Criteria SEARCH-04 to SEARCH-07 in `docs/acceptance.md`.

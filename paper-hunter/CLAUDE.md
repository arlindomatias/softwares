# paper-hunter

Installable web app that follows journals and PubMed searches. React and TypeScript on Cloudflare Workers and D1.
Folder of `arlindomatias/softwares`. Structure: none (a tool, not a data analysis).
Setup steps are in `README.md`. This file replaces the old `PLANEJAMENTO.md`, which stays in the git history.

## How to run
- `npm ci`, then `npm run dev`. Opens on http://localhost:8787. Node.js 24 or later.
- Checks: `npm run typecheck`, `npm test`, `npm run build`. The tests never contact PubMed.
- Release: run the checks, then `npx wrangler d1 migrations apply DB --remote`, then `npx wrangler deploy`. Migrations go first.
- Production: https://paper-hunter.matias-apps.workers.dev

## Status (2026-12-24)
- In production since today, as a personal pilot. Google login, NCBI key and first collections work.
- Latest results: 27 tests pass.

## Decisions
- One person per installation. Interface in English. Free plans only, with no paid services.
- No AI recommendations, automatic translation or generated summaries.
- PubMed is the only source. PDFs open on their own site and are never hosted.
- Home sorts by entry in PubMed, then by PMID. Each PMID appears once.
- Opening an article marks it as read. Scrolling or saving does not.
- Unfollowing a feed or editing a search keeps saved articles and reading marks.
- A cut collection is never shown as complete. The feed says `Partial coverage`.
- Unsaved articles leave after 90 days, or after the longer history a feed asks for.

## How collection works
- The schedule runs every minute and does one small step. Each feed updates every six hours.
- Each update repeats the last 48 hours. A weekly review looks for changed records.
- Progress is saved per batch, so a failure resumes where it stopped.
- PubMed requests try twice more on HTTP 429 and 5xx.
- After a failed step the wait doubles, up to six hours. A manual refresh skips it, except on HTTP 429.
- The 04:00 UTC run only cleans up old data.

## Limits and pitfalls
- Free Workers plan: 10 ms of CPU per run and 100,000 requests a day.
- Free D1 plan: 5 million rows read and 100,000 written a day. It resets at 00:00 UTC. All apps in the account share it.
- An XML parser took 178 ms for 100 articles. Direct extraction in `extract.ts` took 2.5 ms.
- Keep batches at 25 articles. On Cloudflare they took 5 to 14 ms.
- PubMed refuses most requests from Cloudflare without an NCBI key.
- PubMed serves at most 9,999 records per search. Larger windows are split by date.
- Queries in the schedule run 1,440 times a day. Check the rows they read before adding one.
- With 30 feeds and 12,000 articles, an idle schedule reads 0.95 million rows a day. Without the index of migration 0002 it read 9.2 million.
- In the same simulation, each load of the feed list reads 29,500 rows.
- `usage.ts` wraps the database to count rows. It supports `prepare` and `batch` only.
- The service worker keeps `/icon-*` files forever. A changed icon needs a new file name.
- Wrangler keeps one local database per `database_id`. Changing the ID starts an empty one.
- Localhost and production have separate logins, feeds and NCBI keys.
- Changing `APP_SECRET` makes the stored NCBI key unreadable.

## Pending
Code:
1. Include the contact email and each feed's history start in the backup.
2. Postpone collection at 80% of the daily quota. `usage` already holds the numbers.

Pilot, to confirm by hand:
- [ ] A feed updates overnight with the app closed.
- [ ] Install the app on the phone and on the computer. Record the browsers used.
- [ ] Save on the phone and open on the computer. Mark as unread and check the phone.
- [ ] Open a saved article offline, change it, and sync after reconnecting.
- [ ] Edit, pause and unfollow a journal and a search.
- [ ] Export a backup and restore it without duplicates.
- [ ] Record seven days of quota use, with no charge.
- [ ] Compare one feed's PMIDs with the same search and dates in PubMed.

Ideas for later:
- Europe PMC as a second source, and RSS for journals that reach PubMed late.
- Collections, notes, RIS export for Zotero and filters by study type.
- Dark theme, notifications per feed and author following.

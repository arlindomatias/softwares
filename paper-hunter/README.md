# Paper Hunter

Follow biomedical journals and PubMed searches in one chronological feed. Installable web app for phone and desktop. No AI and no monthly cost.

Each installation serves one person. You use your own free accounts and your own NCBI API key.

Status: pilot. In daily use on Cloudflare since 24 December 2026.

## Features

- Follow journals by name or ISSN, and follow any PubMed search.
- Read abstracts, and open the free PDF when one exists.
- Save articles and keep reading marks in sync between devices.
- Open saved articles offline.
- Collect new articles every six hours, even with the app closed.
- Export and import a backup of feeds, saved articles and reading marks.
- See what is left of the free daily database quota in Settings.

## Run locally

Requires Node.js 24 or later.

```bash
npm ci
cp .dev.vars.example .dev.vars   # set APP_SECRET to a long random value
npm run dev
```

Open http://localhost:8787. With `DEV_LOGIN=true`, localhost skips Google. Then add your NCBI API key in Settings.

Local runs have no schedule. Use **Refresh** to collect articles. The local database and login are separate from the published app.

## Install on Cloudflare

1. Create a free Cloudflare account and open Workers once, so it gives you a `workers.dev` subdomain.
2. Run `npx wrangler login`, then `npx wrangler d1 create paper-hunter`.
3. Put the returned `database_id` in `wrangler.jsonc`.
4. In Google Cloud, open **Google Auth Platform**. Add your email under **Audience**, **Test users**. Under **Clients**, create a client of type Web application. Its authorized redirect URI is `https://paper-hunter.<subdomain>.workers.dev/auth/callback`.
5. Run `npx wrangler d1 migrations apply DB --remote`.
6. Run `npm run build`, then `npx wrangler deploy`.
7. Set each secret with `npx wrangler secret put <name>`: `APP_SECRET`, `OWNER_EMAIL`, `GOOGLE_CLIENT_ID` and `GOOGLE_CLIENT_SECRET`. Do not set `DEV_LOGIN`.
8. Sign in with the Google account in `OWNER_EMAIL`. The first login binds the app to that account.
9. Add your NCBI API key in Settings.

To update, run `npx wrangler d1 migrations apply DB --remote`, then `npm run build` and `npx wrangler deploy`.

To install the app on a device, open the site and choose **Install app** or **Add to Home screen** in the browser menu.

Changing `APP_SECRET` signs you out and makes the stored API key unreadable. Enter the key again after a change.

## Checks

```bash
npm run typecheck
npm test
npm run build
```

The tests use a local database and never contact PubMed.

## Structure

| Path | Contents |
|---|---|
| `src/client/` | React interface, offline copies and pending changes |
| `src/worker/` | API, login, PubMed collection and storage |
| `src/shared/` | Data types and the search builder |
| `migrations/` | Database schema |
| `public/` | Icons, install manifest and service worker |
| `tests/` | Automated tests |
| `CLAUDE.md` | Decisions, limits and pending work |

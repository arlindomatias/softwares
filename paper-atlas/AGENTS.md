# Paper Atlas: rules for every agent

Local article library in the style of the legacy Mendeley Desktop. The product brief is `CLAUDE.MD`.
Decisions are in `docs/plan.md` and win over the brief. Read both, `docs/api.md`, `src/lib/types.ts`, then your task file.

| Agent | Writes only |
|---|---|
| orchestrator | `src/lib/types.ts`, `src/lib/normalize.ts`, `src/server/schema.sql`, `docs/`, root files, `data/` |
| lib | the other files in `src/lib/`, `tests/lib/` |
| server | `src/server/`, `tests/server/` |
| client | `src/client/` |

- Do not change contracts, install packages or commit. Report what you need instead.
- Dependencies are recent majors. Check their types in `node_modules` before using an API.
- Node runs the server without a build: imports end in `.ts`, types use `import type`, no enums or parameter properties.
- Code and comments are English, few comments. Text shown to the user is `tr(english, portuguese)`. English is the default.
- Simplest code that works. No extra features.
- Never send personal data, such as an email, to Crossref or any other service.
- Tests never touch the network, the real config, the real cache or `xdg-open`.
- Stop only the processes you started.
- Done means `npm run typecheck` has no errors in your files and your tests pass.
- Final report, bullets only: files, test results, contract problems, known gaps.

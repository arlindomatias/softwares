# Plan

Orchestrator: Opus 5.5. Agents run as OpenCode subagents, each owning one package (see `AGENTS.md`).
Wave 1 used free models (stopped by the free-tier limit); since wave 2 every agent uses Sonnet 5.5 (medium).

## Milestone 1: first playable, realistic tank

- [x] orchestrator: contracts (`core/`), terrain geometry, main loop, placeholders, checks, task specs
- [x] orchestrator, FIRST when agents run again (image itself still to generate): `docs/tasks/backdrop.md` (water to 75 % of the
      height, `WATER_TOP = 180`, terrain rework, generated photo-like backdrop `assets/backdrop.png`),
      then update every task spec before relaunching agents
- [ ] render (DeepSeek V4.1 Flash, max): `docs/tasks/render.md` (stopped by the free-tier limit, nothing written)
- [ ] hardscape (Muse Ember 1.1, high): `docs/tasks/hardscape.md` (code written, to review)
- [ ] plants (Iceman; Tidepool Alpha unavailable): `docs/tasks/plants.md` (code written, to review)
- [ ] creatures (Hy4 flash, high): `docs/tasks/creatures.md` (stopped by the limit, partial, working)
- [ ] behavior (Big Pickle): `docs/tasks/behavior.md` (stopped by the limit, partial, not wired)
- [ ] ecosystem (SubQ Savant 1.4, high): `docs/tasks/ecosystem.md` (code written, to review)
- [ ] ui (MiMo-V2.6-Flash): `docs/tasks/ui.md` (stopped by the limit, nothing written)
- [~] audio (Nemotron 3.5 Lightning): `docs/tasks/audio.md` (done; fix volume of `food_eaten`, pan, bubble loop, continuous scrub/siphon)
- [ ] orchestrator: review, integrate, frame budget
- [ ] tests (Flint 1.1): `docs/tasks/tests.md`
- [ ] visual QA (Nemotron 3.5 Super VL, high): `docs/tasks/visual_qa.md`, 2–3 rounds of fixes

Reserve models if an agent fails: Nemotron 3.5 Super VL, local Ollama (gemma4 12B).
The OpenCode free tier has an account-level usage limit: plan waves so that the most important
modules run first.

## Session 4 (2026-12-17): Claude Code subagents (Sonnet, medium)

- [x] orchestrator: full screen (F11 / Alt+Enter, Esc leaves it, `--fullscreen`, `events.FULLSCREEN`)
- [x] ui: full-screen toolbar button, help line, toast
- [x] render: diver bubble column reviewed, 4.2–4.6 ms (budget 5), disk cache (warm build ~0.45 s)
- [x] tests: 86 module tests (`--runslow` for the performance test); one xfail: PROPS paints past `WRECK_BOX`
- [x] orchestrator: cache entries per seed, atomic publish (suite 41 s cold, 22 s warm)
- [ ] visual QA round 1 (`docs/qa/round-1.md`), then fix rounds by owner module

# Plan

Orchestrator: Opus 5.5. Agents run as OpenCode subagents with free models; each owns one package
(see `AGENTS.md`).

## Milestone 1: first playable, realistic tank

- [x] orchestrator: contracts (`core/`), terrain geometry, main loop, placeholders, checks, task specs
- [ ] render (DeepSeek V4.1 Flash, max): `docs/tasks/render.md`
- [ ] hardscape (Muse Ember 1.1, high): `docs/tasks/hardscape.md`
- [ ] plants (Tidepool Alpha, high): `docs/tasks/plants.md`
- [ ] creatures (Hy4 flash, high): `docs/tasks/creatures.md`
- [ ] behavior (Big Pickle): `docs/tasks/behavior.md`
- [ ] ecosystem (SubQ Savant 1.4, high): `docs/tasks/ecosystem.md`
- [ ] ui (MiMo-V2.6-Flash): `docs/tasks/ui.md`
- [ ] audio (Nemotron 3.5 Lightning): `docs/tasks/audio.md`
- [ ] orchestrator: review, integrate, frame budget
- [ ] tests (Flint 1.1): `docs/tasks/tests.md`
- [ ] visual QA (Nemotron 3.5 Super VL, high): `docs/tasks/visual_qa.md`, 2–3 rounds of fixes

Reserve models if an agent fails: Iceman, Nemotron 3.5 Super VL, local Ollama (gemma4 12B).

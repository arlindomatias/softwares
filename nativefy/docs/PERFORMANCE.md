# Performance budgets and measurement

[Plan](../PLANNING.md) · Targets for engineering validation. No figures in the tables below are measured results.

Use an x86_64 dual-core system with 4 GB RAM and integrated graphics as the minimum reference. Start on Ubuntu 26.04. Record exact CPU, storage, power mode, RAM, compositor, scaling, backend, build flags, package versions and active rules. Repeat on Windows 10 and 11 when available. No dedicated GPU requirement. Record installer, expanded and optional resource sizes without a hard distribution cap.

| Settled state | RAM ceiling |
|---|---:|
| Resident, editor closed and engines released | 25 MB |
| Empty editor | 80 MB |
| 1,000 words | 150 MB |
| 10,000 words | 180 MB |
| 50,000 words | 350 MB |

Sum proportional set size for Linux processes in the application and report RSS separately. Record Windows private working set separately, without equating the metrics. Use decimal MB. Record peak, settled and post-release memory. Report the relevant state after 30 seconds of inactivity and separately after configured eviction. Never count hidden dirty buffers as unloaded standby. Benchmark general dictionaries first, then publish incremental costs for scientific packs and optional neural models.

| Event | Target p95 | Start and end |
|---|---:|---|
| Global menu | <100 ms | Shortcut activation to usable menu |
| Resident editor | <500 ms | Activation to interactive editor |
| Cold launch | <2 s | Process spawn to interactive window |
| Warm 100 words | <50 ms | Snapshot submitted to findings ready |
| Warm 1,000 words | <250 ms | Same |
| Warm 10,000 words | <2 s | Same |
| Warm 50,000 words | <10 s | Same |
| Edited paragraph | <50 ms | Worker dispatch to revised findings |

Proposed measurement convention uses p95 and reports p50 alongside it. Record first complete analysis after cold activation separately so lazy loading cannot hide wait time. Include projection, queueing and finding merge. Report presentation delay and end-to-end latency including the configurable 400 ms debounce separately. Network time is excluded from local metrics.

## Reproducible run

1. Use a release build, fixed synthetic and redistributable corpora, controlled error density and stable fixture hashes. Include scientific vocabulary, UTF-8, long lines and markup. Pin profile, model and dictionary versions.
2. Separate fresh processes from warm runs. Record cache conditions. Run at least 30 repetitions per timed case for initial screening, increase counts near thresholds and retain raw timings. Change one factor at a time.
3. Sample idle CPU and wakeups for five minutes with no input. Aim for near-zero CPU and no recurring app polling or redraw loop. Inspect worker cancellation and rendering under rapid typing. Repeat normal and power-saving modes.
4. Compare release-to-release results and investigate misses by component. Check throughput, precision and memory after any optimization. Publish measured exceptions and remediation tasks. Never lower precision silently to meet latency.

Do not claim superiority over Grammarly from these budgets. Any future comparison needs the same hardware, test texts, available feature scope, versions, network conditions and documented methodology.

## Measured so far

See [review loop](#review-loop-nat-011) for the whole application.

The offline engine alone holds 122 MB PSS once loaded and 119 MB after release. The empty editor does not load it. Warm 100, 1,000, 10,000 and 50,000 words meet the time targets on a faster machine than the reference. See [adapter cost](HARPER_AUDIT.md#adapter-cost). 

**Decision, 2026-12-28.** The maintainer raised the 1,000 word ceiling from 120 to 150 MB. Larger texts keep their ceilings. The 25 MB resident ceiling cannot hold once the engine has run in the same process. NAT-016 therefore moved it to [a process of its own](#without-a-window-nat-016).

### Incremental analysis (NAT-010)

2026-12-28, release build, default profile. AMD Ryzen 5 3400G, Ubuntu 26.04.1, faster than the reference machine. Load average 1 to 3. Synthetic Markdown with paragraphs of about ten sentences. 40 repetitions per case. No debounce. Times run from `submit` to the report, so they include queueing, projection, analysis and merge. Harper keeps a cache per sentence part, and the synthetic sentences repeat.

```sh
cargo run --release -p nativefy-engine --example schedule
```

Times in ms, p50 / p95.

| Words | Warm new text, complete | Warm, first report | Edited paragraph |
|---:|---:|---:|---:|
| 100 | 1.9 / 2.8 | 0.9 / 2.7 | 0.4 / 1.1 |
| 1,000 | 17 / 18 | 1.4 / 2.9 | 0.5 / 0.7 |
| 10,000 | 171 / 198 | 2.4 / 5.9 | 3.6 / 5.2 |
| 50,000 | 882 / 954 | 6.2 / 7.7 | 8.4 / 9.0 |

All are inside the targets. Loading with a one word text took 667 ms, one run. The user also waits 400 ms of debounce after the last keystroke.

A block is a run of lines without a blank one. A text without blank lines is one block, and an edit checks all of it.

| Words in one block | Edited paragraph | Target p95 |
|---:|---:|---:|
| 100 | 1.9 / 2.1 | 50 |
| 1,000 | 15 / 15 | 50 |
| 10,000 | 149 / 155 | 50, missed |
| 50,000 | 944 / 972 | 50, missed |

**UI thread per keystroke.** `Editor::update` alone, without layout or drawing. 200 keystrokes. "Busy" means a full check was running.

```sh
cargo test --release -p nativefy-gui --bin nativefy -- --ignored --nocapture keystroke
```

| Words | Analysis off | On, waiting | On, busy |
|---:|---:|---:|---:|
| 1,000 | 0.006 / 0.006 | 0.006 / 0.009 | 0.024 / 0.041 |
| 10,000 | 0.09 / 0.18 | 0.10 / 0.11 | 0.13 / 0.17 |
| 50,000 | 0.23 / 0.57 | 0.32 / 0.35 | 0.52 / 0.64 |

**Memory and idle.** Release binary in an isolated headless KWin with scratch XDG folders. One run per size. Settled 30 s, then sampled for 60 s instead of five minutes.

| Words | PSS MB | RSS MB | Ceiling | Idle CPU s | Context switches | Surface commits |
|---:|---:|---:|---:|---:|---:|---:|
| 0 | 13.6 | 20.4 | 80 | 0.06 | 1135 | 120 |
| 1,000 | 136.8 | 143.6 | 150 | 0.00 | 240 | 0 |
| 10,000 | 156.7 | 163.5 | 180 | 0.00 | 240 | 0 |
| 50,000 | 245.2 | 252.0 | 350 | 0.01 | 240 | 0 |

The build without analysis gave the same commits and switches for 0 words, 1132 switches. The commits follow the caret blink. The empty window does not load Harper. The same baseline held 15.7 MB PSS with 1,000 words.

### Review loop (NAT-011)

2026-12-28, release builds, same machine. "Before" is `main` with NAT-010.

**UI thread per keystroke with layout.** Update, view, layout and draw calls. No rasterization. 200 keystrokes at 1280×800. Each paragraph holds twelve findings. Times in ms, p50 / p95.

```sh
cargo test --release -p nativefy-gui --bin nativefy -- --ignored --nocapture --test-threads=1
```

| Words | Findings | Before | After |
|---|---:|---:|---:|
| 1,000 TXT | 120 | 0.27 / 0.82 | 0.83 / 2.24 |
| 10,000 TXT | 1,248 | 0.30 / 0.37 | 0.99 / 1.27 |
| 50,000 TXT | 6,240 | 0.48 / 0.56 | 1.62 / 1.71 |
| 50,000 Markdown | 6,240 | 0.47 / 0.49 | 1.18 / 1.25 |

`Editor::update` alone went from 0.38 / 0.50 to 1.26 / 1.35 at 50,000 words, busy. Counting Markdown parses the whole text. It cost about 4.5 ms per key at 50,000 words. So Markdown counts now wait for the report.

**Memory and idle.** Isolated headless KWin, 1280×900, one run per size. Synthetic Markdown, one error sentence in ten. Settled 35 s, then sampled for 60 s.

| Words | PSS MB before | PSS MB after | Ceiling | Idle CPU s after | Surface commits after |
|---:|---:|---:|---:|---:|---:|
| 0 | 15.8 | 16.4 | 80 | 0.07 | 120 |
| 1,000 | 139.3 | 140.8 | 150 | 0.08 | 120 |
| 10,000 | 158.5 | 162.0 | 180 | 0.08 | 120 |
| 50,000 | 243.4 | 255.9 | 350 | 0.09 | 120 |

The editor now keeps the focus when a file opens. The commits follow the caret blink. Before, loaded files made no commits. The empty editor does not load Harper.

A first build shaped every line of the mirror. It used 184.5 MB at 10,000 words and 370 MB at 50,000. Both broke the ceiling. A test now bounds the shaped lines.

### Without a window (NAT-016)

2026-12-29, release build, same machine. Isolated headless GNOME and KWin, 1280×800. One run per size. PSS over the window and analyzer processes, in decimal MB.

```sh
base=$(mktemp -d)
PROBE_ARG=$PWD/target/release/nativefy probes/desktop/iso.sh "$base" kde probes/desktop/scenarios/resident.sh
```

| Words in the open file | Window, Plasma | Window, GNOME | Tray, Plasma | Tray, GNOME |
|---:|---:|---:|---:|---:|
| 0 | 18.7 | 21.0 | 15.0 | 15.1 |
| 840 | 142.7 | 144.9 | 15.8 | 16.0 |
| 8,400 | not run | 163.9 | not run | 17.1 |
| 42,000 | 240.2 | 242.3 | 15.5 | 20.4 |

Each value was read 30 s after the last action. The ceiling in the tray is 25 MB. The documents stay in memory there.

**Idle in the tray.** 60 s on each desktop: no context switch and no CPU time in any thread. Before, two threads of the `blocking` crate woke 240 times. See [dependencies](DEPENDENCIES.md#desktop-platform). This was one minute, not five.

**Opening the window from the tray.** From the menu entry until the compositor lists the window. Ten runs after the first. Times in ms, median / longest.

| Words | Plasma | GNOME | Target |
|---:|---:|---:|---:|
| 0 | 28 / 39 | 7 / 12 | 500 |
| 840 | 51 / 75 | 21 / 27 | 500 |
| 42,000 | 430 / 442 | 370 / 389 | 500 |

The first drawn frame was not timed. A long text is laid out before the window opens.

**Analyzer in its own process.** `cargo run --release -p nativefy-engine --example schedule`, with `-- thread` for the old way. 40 repetitions, one run each. Times in ms, p50 / p95.

| Case | Own process | Thread |
|---|---:|---:|
| Load with one word, one run | 653 | 673 |
| 1,000 words, new text | 19 / 22 | 19 / 22 |
| 10,000 words, new text | 191 / 228 | 180 / 188 |
| 50,000 words, new text | 984 / 1,062 | 905 / 1,016 |
| 50,000 words, edited paragraph | 11 / 18 | 9 / 10 |

All stay inside the targets. After the analyzer was freed, the next check also waits for the load.

Not measured: power saving, the reference machine and five idle minutes.

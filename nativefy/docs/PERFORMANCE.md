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

The offline engine alone holds 122 MB PSS once loaded and 119 MB after release. The empty editor does not load it. Warm 100, 1,000, 10,000 and 50,000 words meet the time targets on a faster machine than the reference. See [adapter cost](HARPER_AUDIT.md#adapter-cost). 

**Decision, 2026-12-28.** The maintainer raised the 1,000 word ceiling from 120 to 150 MB. Larger texts keep their ceilings. The 25 MB resident ceiling cannot hold once the engine has run in the same process. NAT-016 must assess a separate engine process that returns its memory on exit.

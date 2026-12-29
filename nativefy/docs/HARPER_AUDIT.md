# Harper audit (NAT-002)

[Plan](../PLANNING.md) · [Dependencies](DEPENDENCIES.md) · [Analysis contract](LINGUISTIC_ENGINE.md)

Date: 2026-12-28. This is an engineering assessment, not legal advice.

## Decision

**harper-core 3.2.0 is cleared with conditions, without its trained models.**

The published `harper-brill` embeds models trained on non commercial treebanks. Cargo features cannot remove them. On 2026-12-28 the maintainer chose to replace that crate. `third_party/harper-brill` is a stand-in with no model. The workspace applies it through `[patch.crates-io]`.

| Part | Status |
|---|---|
| Harper code | Cleared. Apache-2.0. |
| Curated dictionary and affix rules | Cleared with notices. Origin is inferred. Later additions are UNKNOWN. |
| Trained POS tagger and chunkers in the published `harper-brill` | Blocked. Not built or shipped. |
| Transitive crates | Cleared with notices. |

Conditions:

1. Ship the [notices](#notices-to-ship) below with the first binary.
2. Keep the patch. `known_misses` in `audit.rs` fails if the models return.
3. Recheck this file and the stand-in on every Harper upgrade.

### MIT distribution

Nativefy's original code stays MIT. A binary that contains Harper is not MIT only. Each component keeps its own terms and notices.

## Pin

| Item | Value |
|---|---|
| Crate | `harper-core = "=3.2.0"`, latest on crates.io that day |
| Features | `default-features = false` |
| harper-core checksum | `e297ce4ebe1d64b3dc938cf02e7b6b692634c069dc4c67549941bd5cf7b85754` |
| harper-brill | Local stand-in `third_party/harper-brill` |
| Upstream commit | `ea9ab1b8f95be99a5d4040c53be92a6c2ad7f7f3`, tag `v3.2.0` |

- `thesaurus` is off. Its data is not embedded and was not audited.
- `concurrent` is off. It switches `Rc` to `Arc` and adds `boxcar`. NAT-008 did not need it, so `boxcar` is not audited.
- The repository also has tags `v3.3.0` and `v3.4.0`. crates.io listed 3.2.0 as latest.

## Resource inventory

This lists the published crates. The three `harper-brill` rows are not in our build.

Paths are inside the published crate unless noted. "Upstream" is <https://github.com/Automattic/harper>.

| Resource | Size in bytes | Origin and terms | Source for the statement |
|---|---|---|---|
| `harper-core/dictionary.dict` | 794,944 | Inferred: Hunspell en_US, derived from SCOWL. Then edited by contributors. | See below |
| Affix rules in `harper-core/annotations.json` | 17,586 | Inferred: started from the same Hunspell en_US affix file. | See below |
| Word properties in `annotations.json` | included | Written in the Harper repository. Apache-2.0. | Upstream history. No other source found. |
| `irregular_nouns.json`, `irregular_verbs.json`, `proper_noun_rules.json` | 24,403 | Harper repository, Apache-2.0. Any outside list is UNKNOWN. | Files have no attribution |
| `default_config.json`, `src/linting/weir_rules` | small | Harper rules, Apache-2.0 | Upstream `LICENSE` |
| `harper-brill/trained_tagger_model.json` | 659,686 | Trained on UD English GUM. Includes a 26,900 word tag map. | [PR 1344](https://github.com/Automattic/harper/pull/1344) |
| `harper-brill/trained_chunker_model.json` | 52,717 | Training treebank UNKNOWN | No statement found |
| `harper-brill/finished_chunker/model.mpk` and `vocab.json` | 1,434,305 | Neural chunker trained on GUM, EWT and LinES | [Author's article](https://elijahpotter.dev/articles/training_a_chunker_with_burn), [PR 1579](https://github.com/Automattic/harper/pull/1579) added the files |

No separate frequency file was found. The models hold counts learned from the treebanks. No font or thesaurus is embedded.

The article predates the model commit by two weeks. That the committed model used those sets is an inference. Later retraining is UNKNOWN.

### Treebank licenses

Read from each `master` branch on 2026-12-28. Versions used in training are UNKNOWN.

| Treebank | License |
|---|---|
| [UD English LinES](https://github.com/UniversalDependencies/UD_English-LinES/blob/master/LICENSE.txt) | CC BY-NC-SA 4.0 |
| [UD English GUM](https://github.com/UniversalDependencies/UD_English-GUM/blob/master/LICENSE.txt) | CC BY-NC-SA 4.0. Some source texts carry other CC terms. |
| [UD English EWT](https://github.com/UniversalDependencies/UD_English-EWT/blob/master/LICENSE.txt) | CC BY-SA 4.0 |

Whether model weights are adapted material of a corpus is unsettled. Harper declares the crate Apache-2.0. That declaration cannot grant rights Harper does not hold. No statement from the treebank owners was found.

### Dictionary provenance

- The first import is upstream commit `ecb2534e`, 2024-01-20. It added Hunspell format `dictionary.dict` and `dictionary.aff`. The commit message names no source.
- Its `PFX` and `SFX` rules match Ubuntu's `hunspell-en-us` `en_US.aff`. A whitespace insensitive diff was empty.
- 49,164 of its 49,558 distinct words are in that `en_US.dic`, 99.2%.
- 49,255 of them remain in the 3.2.0 dictionary, which has 55,042 distinct entries.
- Debian's `hunspell-en-us` copyright file names SCOWL by Kevin Atkinson. It includes Ispell (BSD style), WordNet and UK Advanced Cryptics notices.
- British words arrived in commit `0c7c3e79`, 1,150 lines. Their source is UNKNOWN. The en_GB Hunspell list is LGPL. No copy from it was established or ruled out.
- Some word comments mention Wiktionary (CC BY-SA). Whether entries were copied is UNKNOWN.
- Upstream has no attribution file. [Issue 4851](https://github.com/Automattic/harper/issues/4851) asks for the sources. It was open and unanswered.

SCOWL permits use and redistribution with its notices. That makes the inferred origin acceptable. The UNKNOWN items are a residual risk.

## Transitive crates

`cargo tree -p nativefy-engine -e normal,build --target x86_64-unknown-linux-gnu` lists 132 third party crates with the stand-in. Before it there were 215. License fields come from the crate manifests.

Most are MIT, Apache-2.0 or a choice including them. The others:

| License | Crates | Note |
|---|---|---|
| MPL-2.0 | `cssparser`, `dtoa-short` | File level copyleft. Say where the source is. Publish changes to those files. |
| Unicode-3.0 | 18 ICU4X and related crates, also part of `unicode-ident` | Permissive. Ship the notice. |
| Zlib | `foldhash`, `zlib-rs` | Permissive |
| Apache-2.0 only | `harper-core`, the `harper-brill` stand-in, `is-macro`, `zopfli` | Ship license text |

No GPL, LGPL, AGPL or non commercial crate license appears. Advisories were not checked. Bundled third party data inside other crates was not audited file by file.

Network and build behavior:

- No HTTP or TLS client crate is in the tree.
- A search of the three Harper crates found no `std::net` use.
- Harper's `build.rs` only lists local rule files. A pattern search of the other build scripts found no download code. Each script was not read in full.

## Notices to ship

1. Apache-2.0 text with "Copyright 2024 Automattic Inc.". The crates contain no `LICENSE`, so copy it from upstream. Upstream has no `NOTICE` file.
2. The Debian or SCOWL copyright text for the dictionary, with Atkinson, Ispell, WordNet and other notices. Mark the list as modified.
3. License and copyright texts for every linked crate. `cfg_aliases` also has a notices file. Some crates ship no license file.
4. MPL-2.0 text and source locations. Unicode-3.0 text.

The package carries them since NAT-013. See [packaging](../packaging/README.md). The unknown sources above remain a residual risk.

## Coverage

Probes are a few synthetic sentences. **They are not a precision or recall measurement.** "Supported" means the probes passed with no false positive seen. Regression cases are in [`audit.rs`](../crates/nativefy-engine/tests/audit.rs).

| Capability | en-US | en-GB | Observed |
|---|---|---|---|
| Spelling | Supported | Supported | `recieve`, `dont`, `childs` found |
| Capitalization | Partial | Partial | `i` and `london` found. Lowercase `it` after a period missed. |
| Punctuation | Partial | Partial | Space before comma found. Little else probed. |
| Spacing | Supported | Supported | Double space found |
| Repetitions | Partial | Partial | `is is` found. Intentional `had had` flagged. |
| Apostrophes | Supported | Supported | `dont`, `cant`, possessive `it's` |
| Subject and verb | Partial | Partial | `She go`, `He have`, `She don't` found. `results indicates`, `results was` missed. |
| Articles | Supported | Supported | `a apple`, `an test`, `an banana`. Clean `a university`, `an hour`. |
| Plurals | Supported | Supported | `childs` |
| Pronouns | Missing | Missing | `Me went` missed |
| Tenses | Partial | Partial | `have went`, `had went` found. Only participle form probed. |
| Prepositions | Partial | Partial | Fixed phrases `depend of`, `discussed about` found |
| Comparatives | Supported | Supported | `more better`, `more taller`. Two rules report the same edit. |
| Homophones | Missing | Missing | `Their going`, `Your going`, `to much` missed |
| Confused words | Partial | Partial | `adverse affect` found. Clinical `flat affect` wrongly flagged. |
| Double negatives | Missing | Missing | `don't know nothing` |
| Fragments | Missing | Missing | `Because the sample.` |
| Redundancy | Missing | Missing | `return back` |
| Regional spelling | Supported | Partial | British accepts `organized` and `analyzed` |
| Quoted titles kept | Supported | Missing | British flags `Color` in a quoted title |

British `-ize` is valid Oxford spelling. `analyzed` is not usual British. There is no British consistency check for either.

Other observed behavior for NAT-008:

- The plain English parser flags words in backticks and in `snake_case` quotes. Gene name `BRCA1` is flagged as a spelling error.
- A URL is skipped. A later `@` on the same line defeats that.
- A decomposed accent splits the word. `naïve` in NFD gives two findings. Precomposed text is clean.
- British suggestions for `liters` did not include `litres`.
- `childs` gets two conflicting suggestion lists from two rules.
- Spans count characters with an exclusive end. `OffsetIndex` in core converts them. A test covers accents and emoji.

This table and list describe full curated Harper. The adapter differs, see below.

## Adapter (NAT-008)

`crates/nativefy-engine` runs 27 rules listed in `rules.rs`. All other rules stay off. Each listed rule passed a probe in `eval/tuning.tsv`. Scores are in [LANGUAGE_REPORT.md](LANGUAGE_REPORT.md).

Harper facts that shape it, read in the 3.2.0 source:

- Single rules are private. The adapter builds the whole `LintGroup` and enables its list.
- The dictionary lives in statics, about two copies of the word map. It cannot be freed. A fork would be needed.
- Building the group also builds those statics. A custom dictionary would only add a copy.
- `release` drops the rules and caches. It then calls glibc `malloc_trim`.

`Analyzer` is not `Send`. A worker thread creates and owns it. `Snapshot` goes in and findings come out. This needs no `concurrent` feature. A panic inside Harper would end that thread.

| Observed above | Adapter |
|---|---|
| Later `@` defeats URL skipping | Fixed. The adapter drops findings on URLs, email and paths. |
| Backticks, `snake_case`, `BRCA1` | Fixed. Code is masked. Identifiers and tokens with digits are skipped. |
| Decomposed accents split words | Fixed. Harper reads NFC. Ranges map back to source graphemes. |
| Quoted title flagged in British | Fixed for capitalized words the dictionary knows. |
| `had had`, `that that` | Suppressed. A true double of these is missed. |
| Clinical `flat affect` | Suppressed after a short list of clinical words. |
| Conflicting lists for `childs` | Merged. The specific rule leads. |
| `cant` also read as a verb | Only the apostrophe fix is offered. |

Still wrong or missing:

- Unknown names, accented loanwords and many scientific terms are flagged.
- Non-English passages are not detected.
- A personal term matches one word. Phrases, hyphenated terms and possessives are not covered.
- All capitals text and any inner capital are never checked.
- A real typo next to code may be missed by grammar rules.
- British `liters` suggestions and `-ize` consistency are unchanged.

### Adapter cost

Release build, thin default profile. AMD Ryzen 5 3400G, Ubuntu 26.04.1. Other builds were running, load average 2 to 7. 30 fresh processes per size. PSS in decimal MB, median. The process holds the engine alone, no window.

| Words | Before load | Loaded | After text | After release |
|---:|---:|---:|---:|---:|
| 100 | 1.2 | 121.9 | 123.6 | 119.3 |
| 1,000 | 1.2 | 121.9 | 124.2 | 119.3 |
| 10,000 | 1.2 | 121.9 | 132.8 | 119.4 |
| 50,000 | 1.2 | 121.9 | 163.9 | 119.8 |

RSS was 2.5 MB above PSS throughout.

| Time in ms, p50 / p95 | 100 words | 1,000 | 10,000 | 50,000 |
|---|---|---|---|---|
| Load with a first one word check | 782 / 840 | 793 / 1119 | 794 / 846 | 750 / 836 |
| First text after load | 30 / 42 | 50 / 80 | 242 / 275 | 1057 / 1323 |
| Warm, new text | 1.2 / 2.2 | 21 / 38 | 211 / 243 | 1016 / 1216 |
| Warm, after a dialect switch | 1.4 / 2.2 | 23 / 41 | 221 / 249 | 1026 / 1152 |

A dialect switch reloads only the rules, about 9 ms. The text is synthetic and repetitive. Times cover `analyze` only.

- `malloc_trim` after load saves about 41 MB. Without it PSS stayed near 161 MB.
- Release frees 4 to 44 MB. About 119 MB of dictionary remains until exit.
- Building only listed rules would save little. The rules cost about 3 MB.
- Only ending the process returns the dictionary. A separate engine process could do that.

```sh
cargo run --release -p nativefy-engine --example memory -- 1000
```

## Cost

These figures are for the published crate, with models. See the next section for the stand-in.

Method: release build, default profile. A temporary example read `VmRSS` from `/proc/self/status` around each step, in three runs. AMD Ryzen 5 3400G, Ubuntu 26.04.1. Other builds were running, so times are rough.

| Step | Resident memory | Time |
|---|---|---|
| Process start | 3 MB | |
| Curated dictionary loaded | 124 MB | 1.2 to 1.4 s |
| First check, with models and linter | 170 MB | 0.35 to 0.57 s |
| Second check, new linter | 170 MB | 21 to 88 ms |

MB here means 1,000 of the reported kB. The stripped example was 11,619,608 bytes. An empty one was 337,200 bytes.

This conflicts with [the budgets](PERFORMANCE.md): 80 MB empty editor, 120 MB at 1,000 words. NAT-008 loads lazily. See [adapter cost](#adapter-cost). The maintainer then raised the 1,000 word ceiling to 150 MB.

## The stand-in for the blocked models

`harper-core` uses only the `UPOS` type, two traits and two functions from `harper-brill`. The stand-in holds just those. `upos.rs` is copied from `harper-pos-utils` 3.2.0 and stays Apache-2.0. No word gets a tag and no noun phrase is found. Harper then falls back to its dictionary.

Compared on 2026-12-28 in both dialects. The input was 66 probe sentences and 401 paragraphs of project documents, 17,931 words in total.

| Measure | Published | Stand-in |
|---|---:|---:|
| Locked packages in the workspace | 737 | 426 |
| Stripped test program | 11,640,792 bytes | 5,870,288 bytes |
| Peak memory, one short sentence, 3 runs | 181.0 MB | 164.7 to 165.5 MB |
| Findings, both dialects | 2,312 | 2,302 |

Changes per dialect, judged by reading each one:

- Lost and correct: `it's` for `its`, twice. The second was a quote of the first.
- Lost and wrong: five false alarms from `MissingTo` and `MissingPreposition`.
- New: `Otherwise` at sentence start, twice. A comma there is a style choice.

This is technical prose with few grammar errors. It is not a precision or recall measurement. NAT-008 owns the held-out evaluation.

Other engines, checked only for license and release date on crates.io:

| Option | Result |
|---|---|
| `spellbook` 0.4.2, MPL-2.0, with SCOWL word lists | Spelling only. Keeps both dialects. No grammar. |
| `nlprule` 0.6.4, MIT or Apache-2.0 code | Last release 2021. Its rules derive from LanguageTool (LGPL). |
| LanguageTool | LGPL and needs Java. The plan avoids both. |

None is a cleared replacement with grammar rules.

## Offline check

The audit and adapter test binaries passed under `bwrap --unshare-net`, where only the loopback interface exists. `unshare -rn` was not permitted on this machine.

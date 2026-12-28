# Harper audit (NAT-002)

[Plan](../PLANNING.md) · [Dependencies](DEPENDENCIES.md) · [Analysis contract](LINGUISTIC_ENGINE.md)

Date: 2026-12-28. This is an engineering assessment, not legal advice.

## Decision

**harper-core 3.2.0 is cleared for development, with conditions. It is not cleared for binary distribution as published.**

The blocker is `harper-brill`. It embeds trained models built from non commercial treebanks. Cargo features cannot remove it.

| Part | Status |
|---|---|
| Harper code | Cleared. Apache-2.0. |
| Curated dictionary and affix rules | Cleared with notices. Origin is inferred. Later additions are UNKNOWN. |
| Trained POS tagger and chunkers in `harper-brill` | Blocked. Training data terms are not permissive. |
| Transitive crates | Cleared with notices. |

Conditions before the first binary release:

1. Remove the trained models, or get a documented maintainer or legal decision to ship them. Upstream clarification would also help.
2. Ship the [notices](#notices-to-ship) below.
3. Recheck this file on every Harper upgrade.

NAT-008 may build on this pin if the models are treated as replaceable.

### MIT distribution

Nativefy's original code stays MIT. A binary that contains Harper is not MIT only. Each component keeps its own terms and notices. The CC licensed model question above must be settled first. `docs/DEPENDENCIES.md` says to exclude unclear artifacts.

## Pin

| Item | Value |
|---|---|
| Crate | `harper-core = "=3.2.0"`, latest on crates.io that day |
| Features | `default-features = false` |
| harper-core checksum | `e297ce4ebe1d64b3dc938cf02e7b6b692634c069dc4c67549941bd5cf7b85754` |
| harper-brill 3.2.0 checksum | `e1fcd4306560f4cf50c3e73e96a09a0fb503cd59213e158166fcaba62c1d1c85` |
| harper-pos-utils 3.2.0 checksum | `d8560ee17f2c045dd24149f803454fd9c99ac7658d51f6b2d115cdc6a4a115ec` |
| Upstream commit | `ea9ab1b8f95be99a5d4040c53be92a6c2ad7f7f3`, tag `v3.2.0` |

- `thesaurus` is off. Its data is not embedded and was not audited.
- `concurrent` is off. It switches `Rc` to `Arc`. NAT-008 may need it for threads. It adds `boxcar`, not audited here.
- The repository also has tags `v3.3.0` and `v3.4.0`. crates.io listed 3.2.0 as latest.
- The `Cargo.lock` change only adds packages. No locked version changed.

## Resource inventory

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

`cargo tree -p nativefy-engine -e normal,build --target x86_64-unknown-linux-gnu` lists 215 third party crates. 208 are normal dependencies. License fields come from the crate manifests.

Most are MIT, Apache-2.0 or a choice including them. The others:

| License | Crates | Note |
|---|---|---|
| MPL-2.0 | `colored`, `cssparser`, `dtoa-short` | File level copyleft. Say where the source is. Publish changes to those files. |
| Unicode-3.0 | 18 ICU4X and related crates, also part of `unicode-ident` | Permissive. Ship the notice. |
| Zlib | `foldhash` (two versions), `zlib-rs` | Permissive |
| Apache-2.0 only | `harper-core`, `harper-brill`, `harper-pos-utils`, `is-macro`, `zopfli` | Ship license text |
| CC0-1.0 | `tiny-keccak` | Public domain dedication |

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
5. If any model stays, its treebank attribution and terms.

No notice bundle exists yet. This belongs to packaging.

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
- Spans count characters with an exclusive end. `byte_range` converts them. A test covers accents and emoji.

## Cost

Method: release build, default profile. A temporary example read `VmRSS` from `/proc/self/status` around each step, in three runs. AMD Ryzen 5 3400G, Ubuntu 26.04.1. Other builds were running, so times are rough.

| Step | Resident memory | Time |
|---|---|---|
| Process start | 3 MB | |
| Curated dictionary loaded | 124 MB | 1.2 to 1.4 s |
| First check, with models and linter | 170 MB | 0.35 to 0.57 s |
| Second check, new linter | 170 MB | 21 to 88 ms |

MB here means 1,000 of the reported kB. The stripped example was 11,619,608 bytes. An empty one was 337,200 bytes.

This conflicts with [the budgets](PERFORMANCE.md): 80 MB empty editor, 120 MB at 1,000 words. NAT-008 needs lazy loading and a decision on the budget.

## Alternatives for the blocked models

Tested in a scratch copy, not committed: `[patch.crates-io]` replaced `harper-brill` with a stub. The stub has an empty tagger and a chunker that marks nothing.

- All tests in `audit.rs` passed.
- The same 68 probe sentences ran in both dialects. Only `wagged it's tail` changed: it was no longer flagged.
- Resident memory after the first check was about 159 MB.

This is the preferred path. It keeps spelling and most probed grammar. The effect on real precision and recall is unmeasured. It means maintaining a small patch crate. Another path is retraining on permissively licensed data. EWT alone is share alike, so it needs its own review.

Other engines, checked only for license and release date on crates.io:

| Option | Result |
|---|---|
| `spellbook` 0.4.2, MPL-2.0, with SCOWL word lists | Spelling only. Keeps both dialects. No grammar. |
| `nlprule` 0.6.4, MIT or Apache-2.0 code | Last release 2021. Its rules derive from LanguageTool (LGPL). |
| LanguageTool | LGPL and needs Java. The plan avoids both. |

None is a cleared replacement with grammar rules.

## Offline check

The audit test binary passed under `bwrap --unshare-net`, where only the loopback interface exists. `unshare -rn` was not permitted on this machine.

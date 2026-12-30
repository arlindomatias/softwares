# Biomedical Core pack (NAT-020)

[Packs](RESOURCES.md) · [Prose report](PROSE_REPORT.md) · [Notice](../packs/biomedical-core/NOTICE.txt) · [Script](../packs/build.py)

Version 1 was built on 2026-12-30. It holds 253,983 words in 3.2 MB. It affects spelling only.

## Sources

| Source | File | SHA-256 |
|---|---|---|
| [SPECIALIST Lexicon 2027](https://lhncbc.nlm.nih.gov/LSG/Projects/lexicon/current/web/release/2027.html) | `LRAGR` | `e65bc62d48d9bfc58f710b8d18e72c8034f6bdb6c64daf8c5136c14187fce371` |
| [MeSH 2027](https://nlmpubs.nlm.nih.gov/projects/mesh/MESH_FILES/xmlmesh/) | `desc2027.xml` | `00b79e2785b9f2ffb344cb7f6681e0ff5b9344c0858637d89b6b5687d4a79cbe` |

Both are free to redistribute with credit, the version and the changes. See the [Lexicon terms](https://lhncbc.nlm.nih.gov/LSG/Projects/lexicon/current/web/termsAndConditions.html) and the [MeSH terms](https://www.nlm.nih.gov/databases/download/terms_and_conditions_mesh.html). The notice must be published next to the pack.

## Selection

The Lexicon also lists misspellings, such as `occured` and `histocompatability`. So it cannot be used whole.

- Take single words of five letters or more that Nativefy lacks.
- Accept a word that is also in MeSH.
- Hold back a word one typo away from a known word or a MeSH word. Plurals and regional forms of MeSH words pass.
- Hold back rare spelling variants.
- 55,476 words were held back. The script writes them to `quarantine.tsv` with the reason.

`reviewed.txt` lists 497 words to include. Most were seen in at least three of 16,661 PLOS abstracts of 2020 to 2022. `dropped.txt` removes eight errors. Claude reviewed both lists. No specialist has.

## Quality

Alerts per 1,000 words, without regional ones. Both variants gave the same numbers.

| Text | Words | Without | With |
|---|---:|---:|---:|
| New PLOS abstracts, February to May 2024 | 141,385 | 11.5 | 2.6 |
| PLOS abstracts, held-out half | 73,192 | 12.2 | 2.7 |
| News, held-out half | 27,124 | 8.5 | 8.4 |

| Missed errors | Without | With |
|---|---:|---:|
| Known misspellings found, held-out half | 1535/1554 = 98.8% | 1521/1554 = 97.9% |
| Random typos in common words hidden by the pack | | 0.08% |
| Random typos in pack words hidden by the pack | | 0.44% |

- The five misspellings lost are Lexicon entries, such as `inbetween` and `restauration`.
- Real errors in the abstracts, such as `researhers`, are still found.
- The lists were tuned on the other half and on the 2020 to 2022 abstracts. The held-out sets were scored during development, but no word was added from them.

## Cost

About 10 MB of memory in the running program, from 140 to 150 MB on GNOME. The engine alone takes 3 MB more.

Nativefy 0.3.0 used the pack on isolated GNOME and Plasma sessions. It kept `plasmid` and `epitope` and fixed `teh` and `recieved`.

## Limits

- British and American forms are both accepted, such as `haemolysis` and `hemolysis`. The pack has no variant.
- Drug names and genes are covered only as far as the two sources list them.
- Some correct terms are still reported, such as `panicle`. Add them to the personal dictionary.
- Only PLOS abstracts were tested, no full papers.

## Build

```sh
cargo run --release -p nativefy-engine --example words > known.tsv
python3 packs/build.py known.tsv LRAGR desc2027.xml packs/biomedical-core OUT
python3 packs/catalog.py OUT SERIAL APP_VERSION DATE
minisign -S -s KEY -m OUT/catalog.toml
cargo run -p nativefy-resources --example catalog -- OUT PUBLIC_KEY APP_VERSION EMPTY_FOLDER
```

The same input gives the same bytes. The last command checks everything as the program does.

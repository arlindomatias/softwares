# Scientific writing and optional resources

[Plan](../PLANNING.md) · [AI safeguards](AI_INTEGRATION.md)

Researchers in biomedical sciences are the first audience. Keep the general installation useful across fields. A Biomedical profile works with built-in rules alone and offers relevant packages without fetching anything automatically.

## Language Resources

Show installed US and UK resources, Biomedical Core, discipline packs, contextual n-grams and optional small offline neural classifiers. Display source, license, version, installed and download size, compatibility, purpose and status. Support manual installation, update, disable and removal for optional packs. Bundle base updates with the application or provide a validated update with fallback to bundled data.

Start with Biomedical Core. Organize the catalog around medicine, molecular biology, biochemistry, genetics and genomics, microbiology, immunology, pharmacology, anatomy and physiology, neuroscience, biotechnology, bioinformatics, epidemiology, statistics and biostatistics, chemistry and taxonomy. Accept additional PubMed-relevant fields through the same review pipeline.

For each release, document source and license, retain provenance, normalize variants without discarding case, quarantine ambiguous short tokens, build a deterministic index and measure added false positives and missed misspellings. A scientific term may be a valid word in a different sense. Never suppress all grammar checks around a recognized term.

Use GitHub Releases initially behind a configurable catalog source. Fetch on user request. Check authenticated manifest, digest, size, schema and engine compatibility before extraction. Stage within limits, test load, then atomically switch versions. Keep the working version on failure. Lazy-load only enabled indexes. Community packs may provide declarative dictionaries, bounded rules, styles and profiles. Review provider adapters and executable extensions separately before any future plugin support.

## Profile policy

General provides a neutral baseline. Academic emphasizes clarity and references. Biomedical adds terminology and default scientific safeguards. Professional emphasizes concision, Casual relaxes register, Technical tolerates identifiers and Custom allows explicit overrides. Persist selected dialect separately. Resolve preferences in order from baseline through profile, selected editorial guide and explicit user overrides. Protected content and network policy always win.

| Local check family | Behavior and test |
|---|---|
| Quantitative notation | Check p-value style, number–unit spacing, decimal consistency within comparable data, ranges and statistical or mathematical signs. Flag “5mg” under a spaced style. Never change magnitude or significance. |
| Nomenclature | Review taxonomic capitalization, hyphenation and Latin number. Preserve case-sensitive gene and protein forms. |
| Definitions | Index abbreviations and first definitions, detect use before definition, conflicting expansions and inconsistent terminology. Reset scope for abstracts when configured. |
| Readability | Flag informal expressions, long sentences, repeated academic filler and heavy passive use as optional advice. Keep passive constructions available for methods. |
| Cross-references | Compare figure and table labels with references in scope. Report missing targets only when the complete relevant document is available. |

Spelling exclusions for numbers, units and acronyms do not suppress dedicated scientific checks. Those checks may inspect protected text and offer explanations without automatic changes.

Later style packs cover APA, AMA, Vancouver, Nature, Science, The Lancet and PLOS. Record guide version, article type, source, applicable rules and exceptions. Test conflicting conventions with different profiles. Report partial coverage explicitly. Avoid claims of publisher endorsement, scientific accuracy or submission compliance.

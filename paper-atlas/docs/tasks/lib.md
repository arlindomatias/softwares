# Task: lib

Replace the stubs in `doi.ts`, `crossref.ts`, `citations.ts`, `bibtex.ts` and `ris.ts`. Keep the signatures. Pure functions, no dependencies.

- DOI: keep balanced parentheses, such as `10.1016/s0140-6736(05)12345-6`. Drop trailing punctuation.
- Crossref: map types, `container-title`, `published` dates, `article-number` when there are no pages, `subject` as keywords.
  Group authors (`name`) go in `last` with an empty `first`. Clean markup from titles too.
- ABNT (NBR 6023:2018): `SILVA, João A.; SOUZA, Maria. Título. Revista, v. 1, n. 2, p. 3-4, 2021. DOI: ...`. More than 3 authors: first and `et al.`
- APA 7: initials, `&` before the last author, 21 or more authors shortened, DOI as a link.
- Vancouver: `Silva JA, Souza M. Title. Journal. 2021;1(2):3-4. doi:...`. More than 6 authors: 6 and `et al.`
- Handle particles and suffixes sensibly (`de Souza`, `Silva Júnior`). Missing fields leave no stray punctuation.
- Cover each `ArticleType` in the citation styles and in both file formats.
- BibTeX reading: nested braces, quoted values, `@string`, `#`, month macros, LaTeX accents, `and` inside braces,
  `@comment`, both name orders. One bad entry goes to `errors` and the rest still loads.
- BibTeX writing: escape special characters, UTF-8 output.
- RIS: TY to ER, repeated AU and KW, SP and EP, common aliases (T1, JO, JF, T2, Y1, N2), CRLF and BOM.
- Tests in `tests/lib/`, including write then read round trips for both formats.

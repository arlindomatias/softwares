// src/renderer/lib/databases.ts
// Well-known NCBI database hints offered through a datalist. Per
// docs/contracts.md section 11 these are UI hints only, never a hard
// allowlist, so new NCBI databases still work.

export const DATABASE_HINTS: readonly string[] = [
  'pubmed',
  'pmc',
  'protein',
  'nuccore',
  'nucleotide',
  'gene',
  'gds',
  'sra',
  'taxonomy',
  'genome',
  'snp',
  'clinvar',
  'bioproject',
  'biosample',
  'mesh',
  'omim',
  'books',
  'cdd',
  'geo',
  'homologene',
  'medgen',
  'nlmcatalog',
  'popset',
  'probe',
  'structure',
  'unigene',
  'uniprot',
];

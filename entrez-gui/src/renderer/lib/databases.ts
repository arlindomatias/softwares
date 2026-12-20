// src/renderer/lib/databases.ts
// NCBI Entrez databases offered by the database picker. Source: `einfo -dbs`
// run on 2026-12-20. Per docs/contracts.md section 11 these are UI hints only,
// never a hard allowlist, so new NCBI databases still work as typed text.
// The common databases come first; the rest are alphabetical by name.
// Removed since the previous list (no longer reported by NCBI): geo,
// homologene, popset, probe, unigene, uniprot.

export interface DatabaseHint {
  readonly name: string;
  readonly label: string;
}

export const DATABASE_HINTS: readonly DatabaseHint[] = [
  { name: 'pubmed', label: 'PubMed' },
  { name: 'pmc', label: 'PubMed Central' },
  { name: 'gene', label: 'Gene' },
  { name: 'protein', label: 'Protein' },
  { name: 'nuccore', label: 'Nucleotide' },
  { name: 'gds', label: 'GEO DataSets' },
  { name: 'sra', label: 'Sequence Read Archive' },
  { name: 'clinvar', label: 'ClinVar' },
  { name: 'snp', label: 'SNP (dbSNP)' },
  { name: 'taxonomy', label: 'Taxonomy' },
  { name: 'assembly', label: 'Assembly' },
  { name: 'bioproject', label: 'BioProject' },
  { name: 'biosample', label: 'BioSample' },
  { name: 'mesh', label: 'MeSH' },
  { name: 'annotinfo', label: 'AnnotInfo' },
  { name: 'biocollections', label: 'BioCollections' },
  { name: 'blastdbinfo', label: 'BLAST database info' },
  { name: 'books', label: 'Books' },
  { name: 'cdd', label: 'Conserved Domains' },
  { name: 'dbvar', label: 'dbVar' },
  { name: 'gap', label: 'dbGaP' },
  { name: 'genome', label: 'Genome' },
  { name: 'geoprofiles', label: 'GEO Profiles' },
  { name: 'grasp', label: 'GRASP' },
  { name: 'gtr', label: 'Genetic Testing Registry' },
  { name: 'ipg', label: 'Identical Protein Groups' },
  { name: 'medgen', label: 'MedGen' },
  { name: 'nlmcatalog', label: 'NLM Catalog' },
  { name: 'nucleotide', label: 'Nucleotide (same as nuccore)' },
  { name: 'omim', label: 'OMIM' },
  { name: 'orgtrack', label: 'Orgtrack' },
  { name: 'pcassay', label: 'PubChem BioAssay' },
  { name: 'pccompound', label: 'PubChem Compound' },
  { name: 'pcsubstance', label: 'PubChem Substance' },
  { name: 'proteinclusters', label: 'Protein Clusters' },
  { name: 'protfam', label: 'Protein Family Models' },
  { name: 'seqannot', label: 'SeqAnnot' },
  { name: 'structure', label: 'Structure' },
];

// src/renderer/lib/freeCommandPresets.ts
// Ready-made Free Command pipelines. Each one was timed against live NCBI at
// 3 to 5 s, so it ends well inside the default 30 s timeout; a broad search
// downloads its whole ID list first and can reach the timeout.

export interface Preset {
  id: string;
  label: string;
  text: string;
}

export const PRESETS: readonly Preset[] = [
  {
    id: 'summarize',
    label: 'Search and summarize',
    text: 'esearch -db pubmed -query asthma -datetype pdat -mindate 2024/01 -maxdate 2024/01 | efetch -format uid -start 1 -stop 20 | esummary -db pubmed',
  },
  {
    id: 'fasta',
    label: 'Fetch FASTA records',
    text: 'esearch -db protein -query "insulin [PROT] AND human [ORGN]" | efetch -db protein -format fasta -start 1 -stop 5',
  },
  {
    id: 'titles',
    label: 'Extract article titles',
    text: 'esearch -db pubmed -query asthma -datetype pdat -mindate 2024/01 -maxdate 2024/01 | efetch -format uid -start 1 -stop 10 | esummary -db pubmed | xtract -pattern DocumentSummary -element Title',
  },
  {
    id: 'links',
    label: 'List available links',
    text: 'einfo -db pubmed',
  },
];

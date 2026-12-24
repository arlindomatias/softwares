// tests/unit/renderer/helpers/fixtures.ts
// Typed fixture builders for renderer component tests. Every value matches
// the frozen contract types in src/shared/** so tests fail loudly if the
// contract changes.

import type { AppSettings, AppStatus, DiagnosticsReport, SecretStatus } from '../../../../src/shared/app';
import type {
  CommandExecutionMeta,
  CommandStageOutcome,
  NormalizedError,
  RawOutput,
} from '../../../../src/shared/errors';
import type { CommandPreview } from '../../../../src/shared/app';
import type {
  FetchResult,
  LinksResult,
  SearchResult,
  SummaryResult,
} from '../../../../src/shared/domain';
import type { FreeCommandExecutedResult, FreeCommandPreview } from '../../../../src/shared/free-command';
import type { HistoryListResult, LocalHistoryEntry, NcbiHistoryEntry } from '../../../../src/shared/history';
import type { ParserOutput, XmlNode } from '../../../../src/shared/parser';

export const TEST_ISO_DATE = '2026-01-02T03:04:05Z';

export function stageOutcome(overrides: Partial<CommandStageOutcome> = {}): CommandStageOutcome {
  return { index: 0, exitCode: 0, signal: null, killedBy: 'none', ...overrides };
}

export function execution(overrides: Partial<CommandExecutionMeta> = {}): CommandExecutionMeta {
  return {
    startedAt: TEST_ISO_DATE,
    finishedAt: TEST_ISO_DATE,
    durationMs: 420,
    stageOutcomes: [stageOutcome()],
    stdoutBytes: 1024,
    stderrBytes: 0,
    ...overrides,
  };
}

export function raw(overrides: Partial<RawOutput> = {}): RawOutput {
  return {
    stdout: 'stdout captured from the tool',
    stderr: '',
    stdoutTruncated: false,
    stderrTruncated: false,
    ...overrides,
  };
}

export function commandPreview(overrides: Partial<CommandPreview> = {}): CommandPreview {
  return {
    display: 'esearch -db pubmed -query asthma -retmax 20 | esummary -db pubmed',
    stages: [
      { tool: 'esearch', argv: ['esearch', '-db', 'pubmed', '-query', 'asthma', '-retmax', '20'] },
      { tool: 'esummary', argv: ['esummary', '-db', 'pubmed'] },
    ],
    warnings: [],
    ...overrides,
  };
}

export function searchResult(overrides: Partial<SearchResult> = {}): SearchResult {
  return {
    requestId: 'req_search_000001',
    warnings: [],
    execution: execution(),
    raw: raw({ stdout: '<eSearchResult><Count>3</Count></eSearchResult>' }),
    preview: commandPreview(),
    db: 'pubmed',
    count: 1234,
    retstart: 0,
    retmax: 20,
    ids: ['111', '222', '333'],
    queryTranslation: 'asthma[All Fields]',
    ...overrides,
  };
}

export function summaryResult(overrides: Partial<SummaryResult> = {}): SummaryResult {
  return {
    requestId: 'req_summary_00001',
    warnings: [],
    execution: execution(),
    raw: raw({ stdout: '<eSummaryResult><DocumentSummary>…</DocumentSummary></eSummaryResult>' }),
    preview: commandPreview(),
    db: 'pubmed',
    rows: [
      { uid: '111', fields: { title: 'Asthma study', pubdate: '2020' } },
      { uid: '222', fields: { title: 'Second article', pubdate: '2021' } },
    ],
    totalRows: 2,
    ...overrides,
  };
}

export function xmlRoot(overrides: Partial<XmlNode> = {}): XmlNode {
  return {
    name: 'PubmedArticleSet',
    attributes: {},
    text: '',
    children: [
      {
        name: 'PubmedArticle',
        attributes: { Status: 'MEDLINE' },
        text: '',
        children: [{ name: 'PMID', attributes: {}, text: '111', children: [] }],
      },
    ],
    ...overrides,
  };
}

export function treeParser(overrides: Partial<ParserOutput> = {}): ParserOutput {
  return {
    schema: 'efetch-pubmed',
    view: { kind: 'tree', root: xmlRoot() },
    recordCount: 1,
    warnings: [],
    ...overrides,
  };
}

export function fetchResult(overrides: Partial<FetchResult> = {}): FetchResult {
  return {
    requestId: 'req_fetch_000001',
    warnings: [],
    execution: execution(),
    raw: raw({ stdout: '<PubmedArticleSet><PubmedArticle /></PubmedArticleSet>' }),
    preview: commandPreview(),
    db: 'pubmed',
    format: 'xml',
    parser: treeParser(),
    records: [{ uid: '111', title: 'Asthma study' }],
    totalRecords: 1,
    ...overrides,
  };
}

export function linksResult(overrides: Partial<LinksResult> = {}): LinksResult {
  return {
    requestId: 'req_links_000001',
    warnings: [],
    execution: execution(),
    raw: raw({ stdout: '<eLinkResult><LinkSet /></eLinkResult>' }),
    preview: commandPreview(),
    mode: 'neighbors',
    groups: [
      {
        sourceDb: 'pubmed',
        targetDb: 'gene',
        links: [{ sourceUid: '111', targetUids: ['100', '101'] }],
        truncated: false,
      },
    ],
    availableTargets: ['gene', 'protein'],
    ...overrides,
  };
}

export function appSettings(overrides: Partial<AppSettings> = {}): AppSettings {
  return {
    schemaVersion: 1,
    binaryPath: null,
    binaryDirectory: null,
    allowWindowsScriptWrappers: true,
    timeoutMs: 30_000,
    stdoutLimitBytes: 8_388_608,
    stderrLimitBytes: 1_048_576,
    maxRows: 1_000,
    defaultFetchFormat: 'xml',
    theme: 'system',
    locale: 'en',
    ...overrides,
  };
}

export function secretStatus(overrides: Partial<SecretStatus> = {}): SecretStatus {
  return {
    apiKeyPresent: false,
    emailPresent: false,
    backend: 'memory-only',
    persisted: false,
    ...overrides,
  };
}

export function diagnosticsReport(overrides: Partial<DiagnosticsReport> = {}): DiagnosticsReport {
  return {
    platform: 'linux',
    edirectHomeDisplay: '~/edirect',
    pathDirectoryCount: 4,
    secrets: secretStatus(),
    binaries: [
      {
        tool: 'esearch',
        path: '~/edirect/esearch',
        source: 'edirectHome',
        kind: 'script',
        readable: true,
        executable: true,
        usable: true,
      },
      {
        tool: 'esummary',
        path: '~/edirect/esummary',
        source: 'edirectHome',
        kind: 'script',
        readable: true,
        executable: true,
        usable: false,
        reason: 'not executable',
      },
    ],
    issues: [],
    ...overrides,
  };
}

export function appStatus(overrides: Partial<AppStatus> = {}): AppStatus {
  return {
    appVersion: '0.1.0',
    apiVersion: 1,
    schemaVersion: 1,
    platform: 'linux',
    resultCacheMaxEntries: 3,
    resultCacheMaxBytes: 67_108_864,
    ...overrides,
  };
}

export function ncbiEntry(overrides: Partial<NcbiHistoryEntry> = {}): NcbiHistoryEntry {
  return {
    id: 'histncbi001',
    kind: 'ncbi',
    label: 'Asthma search',
    db: 'pubmed',
    createdAt: TEST_ISO_DATE,
    lastUsedAt: TEST_ISO_DATE,
    webEnv: 'MCjk0NDg3Nzg5fGV4YW1wbGV3ZWJlbnZ2YWx1ZQ',
    queryKey: 1,
    count: 500,
    query: 'asthma',
    ...overrides,
  };
}

export function localEntry(overrides: Partial<LocalHistoryEntry> = {}): LocalHistoryEntry {
  return {
    id: 'histlocal001',
    kind: 'local',
    label: 'Search pubmed: asthma',
    db: 'pubmed',
    createdAt: TEST_ISO_DATE,
    lastUsedAt: TEST_ISO_DATE,
    operation: 'search',
    request: {
      operation: 'search',
      db: 'pubmed',
      summary: 'asthma',
      params: { term: 'asthma', retmax: 20 },
    },
    summary: { count: 10, idsPreview: ['111', '222'], truncated: false },
    rawRef: 'snapshot001.txt',
    ...overrides,
  };
}

export function historyList(entries: Array<NcbiHistoryEntry | LocalHistoryEntry>): HistoryListResult {
  return { requestId: 'req_histlist0001', warnings: [], entries };
}

export function freePreview(overrides: Partial<FreeCommandPreview> = {}): FreeCommandPreview {
  return {
    display: 'esearch -db pubmed -query asthma -retmax 20 | esummary -db pubmed',
    stages: [
      { tool: 'esearch', argv: ['esearch', '-db', 'pubmed', '-query', 'asthma', '-retmax', '20'] },
      { tool: 'esummary', argv: ['esummary', '-db', 'pubmed'] },
    ],
    warnings: [],
    ...overrides,
  };
}

export function freeExecutedResult(
  overrides: Partial<FreeCommandExecutedResult> = {},
): FreeCommandExecutedResult {
  return {
    requestId: 'req_free_000001',
    warnings: [],
    execution: execution(),
    raw: raw({ stdout: '<eSearchResult><Count>1</Count></eSearchResult>' }),
    preview: commandPreview(),
    dryRun: false,
    parser: treeParser({ schema: 'generic-xml' }),
    ...overrides,
  };
}

export function normalizedError(
  code: NormalizedError['code'],
  overrides: Partial<NormalizedError> = {},
): NormalizedError {
  return {
    code,
    message: `Simulated ${code} from the backend.`,
    stage: 'pipeline',
    retryable: false,
    correlationId: 'req_err0000001',
    ...overrides,
  };
}

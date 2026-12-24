// src/core/discovery/binaryDiscovery.ts
// Deterministic binary discovery with the contract precedence:
// configuredPath -> configuredDirectory -> EDIRECT_HOME -> PATH.
// Discovery never executes a tool.

import type { BinaryCandidate, BinaryKind, BinaryName, BinarySource } from '../../shared/app';
import type { FreeCommandExecutable } from '../../shared/free-command';

export interface BinaryFileSystem {
  existsSync(path: string): boolean;
  statSync(path: string): { isFile(): boolean; isDirectory(): boolean; mode: number } | null;
}

export interface BinarySearchSettings {
  binaryPath?: string | null;
  binaryDirectory?: string | null;
  allowWindowsScriptWrappers?: boolean;
}

export interface BinarySearchEnv {
  platform: 'win32' | 'darwin' | 'linux';
  edirectHome?: string;
  pathEntries?: string[];
}

export interface BinarySearchOptions {
  settings: BinarySearchSettings;
  env: BinarySearchEnv;
  fs: BinaryFileSystem;
}

export const BINARY_TOOLS: readonly BinaryName[] = [
  'esearch',
  'esummary',
  'efetch',
  'elink',
  'epost',
  'einfo',
  'xtract',
  'nquire',
];

/** Tools that Free Command may run. nquire is internal to Search and excluded. */
export const FREE_COMMAND_TOOLS: readonly FreeCommandExecutable[] = [
  'esearch',
  'esummary',
  'efetch',
  'elink',
  'epost',
  'einfo',
  'xtract',
];

export function candidateFileNames(
  tool: BinaryName,
  platform: BinarySearchEnv['platform'],
  allowWrappers: boolean,
): string[] {
  if (platform === 'win32') {
    if (tool === 'xtract') return ['xtract.exe'];
    return [`${tool}.exe`, ...(allowWrappers ? [`${tool}.cmd`, `${tool}.bat`] : [])];
  }
  return [tool, `${tool}.pl`, `${tool}.sh`];
}

export function redactDisplayPath(filePath: string, home: string): string {
  if (home && filePath.startsWith(home)) return `~${filePath.slice(home.length)}`;
  return filePath;
}

interface FileInfo {
  isFile: boolean;
  mode: number;
}

const inspectFile = (fs: BinaryFileSystem, filePath: string): FileInfo | null => {
  if (!fs.existsSync(filePath)) return null;
  const st = fs.statSync(filePath);
  if (!st) return null;
  return { isFile: st.isFile(), mode: st.mode };
};

const buildCandidate = (
  tool: BinaryName,
  filePath: string,
  source: BinarySource,
  platform: BinarySearchEnv['platform'],
  fs: BinaryFileSystem,
): BinaryCandidate => {
  const info = inspectFile(fs, filePath);
  let kind: BinaryKind = 'unknown';
  let executable: boolean | null = null;
  let usable = false;
  let reason: string | undefined;
  if (!info) {
    reason = 'file does not exist';
  } else if (!info.isFile) {
    reason = 'not a file';
  } else {
    const lower = filePath.toLowerCase();
    if (lower.endsWith('.exe')) {
      kind = 'exe';
      executable = true;
      usable = true;
    } else if (lower.endsWith('.cmd') || lower.endsWith('.bat')) {
      kind = lower.endsWith('.cmd') ? 'cmd' : 'bat';
      executable = null; // Windows wrappers: executable bit is not meaningful
      usable = true;
    } else {
      kind = 'script';
      executable = (info.mode & 0o111) !== 0;
      usable = executable;
      if (!usable) reason = 'missing execute bit';
    }
  }
  return {
    tool,
    path: filePath,
    source,
    kind,
    readable: info !== null,
    executable,
    usable,
    reason,
  };
};

export interface BinaryDiscoveryOutcome {
  candidates: BinaryCandidate[];
  resolved?: BinaryCandidate;
  error?: { code: string; message: string };
}

const joinDir = (dir: string, name: string): string => {
  if (dir.endsWith('/') || dir.endsWith('\\')) return `${dir}${name}`;
  return `${dir}/${name}`;
};

export function discoverBinary(tool: BinaryName, options: BinarySearchOptions): BinaryDiscoveryOutcome {
  const { settings, env, fs } = options;
  const allowWrappers = settings.allowWindowsScriptWrappers !== false;

  // 1. configuredPath (fail closed)
  if (settings.binaryPath) {
    const filePath = settings.binaryPath;
    const info = inspectFile(fs, filePath);
    if (!info || !info.isFile) {
      return {
        candidates: [],
        error: {
          code: 'BINARY_NOT_FOUND',
          message: `configured path is not a file: ${redactDisplayPath(filePath, env.edirectHome ?? '')}`,
        },
      };
    }
    const candidate = buildCandidate(tool, filePath, 'configuredPath', env.platform, fs);
    if (!candidate.usable) {
      return {
        candidates: [candidate],
        error: { code: 'BINARY_NOT_EXECUTABLE', message: 'configured path is not executable' },
      };
    }
    return { candidates: [candidate], resolved: candidate };
  }

  const searchDirectory = (dir: string, source: BinarySource): BinaryCandidate[] => {
    const found: BinaryCandidate[] = [];
    for (const name of candidateFileNames(tool, env.platform, allowWrappers)) {
      const full = joinDir(dir, name);
      if (inspectFile(fs, full)?.isFile) found.push(buildCandidate(tool, full, source, env.platform, fs));
    }
    return found;
  };

  // 2. configuredDirectory
  if (settings.binaryDirectory) {
    const found = searchDirectory(settings.binaryDirectory, 'configuredDirectory');
    const resolved = found.find((c) => c.usable);
    if (resolved) return { candidates: found, resolved };
    const hasNonExecutable = found.some((c) => c.readable && c.executable === false);
    return {
      candidates: found,
      error: hasNonExecutable
        ? { code: 'BINARY_NOT_EXECUTABLE', message: `found ${tool} in configured directory but it is not executable` }
        : { code: 'BINARY_NOT_FOUND', message: 'no usable binary in configured directory' },
    };
  }

  // 3. EDIRECT_HOME (treated as a directory)
  const edirectCandidates: BinaryCandidate[] = [];
  if (env.edirectHome) {
    edirectCandidates.push(...searchDirectory(env.edirectHome, 'edirectHome'));
    const resolved = edirectCandidates.find((c) => c.usable);
    if (resolved) return { candidates: edirectCandidates, resolved };
  }

  // 4. PATH
  const pathEntries = env.pathEntries ?? [];
  const pathCandidates: BinaryCandidate[] = [];
  for (const dir of pathEntries) {
    for (const name of candidateFileNames(tool, env.platform, allowWrappers)) {
      const full = joinDir(dir, name);
      if (inspectFile(fs, full)?.isFile) pathCandidates.push(buildCandidate(tool, full, 'path', env.platform, fs));
    }
  }
  const resolvedPath = pathCandidates.find((c) => c.usable);
  const all = [...edirectCandidates, ...pathCandidates];
  if (resolvedPath) return { candidates: all, resolved: resolvedPath };
  const hasNonExecutable = all.some((c) => c.readable && c.executable === false);
  return {
    candidates: all,
    error: hasNonExecutable
      ? { code: 'BINARY_NOT_EXECUTABLE', message: `found ${tool} but it is not executable` }
      : { code: 'BINARY_NOT_FOUND', message: `no usable ${tool} binary found` },
  };
}

export function discoverBinaries(options: BinarySearchOptions): BinaryCandidate[] {
  const out: BinaryCandidate[] = [];
  for (const tool of BINARY_TOOLS) {
    const outcome = discoverBinary(tool, options);
    if (outcome.resolved) out.push(outcome.resolved);
    else out.push(...outcome.candidates);
  }
  return out;
}

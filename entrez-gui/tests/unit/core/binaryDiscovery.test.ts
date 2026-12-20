import { describe, it, expect } from 'vitest';
import { BINARY_TOOLS, FREE_COMMAND_TOOLS, discoverBinary, discoverBinaries, candidateFileNames } from '../../../src/core/discovery/binaryDiscovery';
import type { BinaryFileSystem } from '../../../src/core/discovery/binaryDiscovery';

function fakeFs(files: Record<string, { mode?: number; isFile?: boolean }>): BinaryFileSystem {
  return {
    existsSync: (p) => Object.prototype.hasOwnProperty.call(files, p),
    statSync: (p) => {
      const entry = files[p];
      if (!entry) return null;
      const isFile = entry.isFile ?? true;
      return {
        isFile: () => isFile,
        isDirectory: () => !isFile,
        mode: entry.mode ?? 0o755,
      };
    },
  };
}

describe('candidateFileNames', () => {
  it('prefers .exe then wrappers on Windows', () => {
    expect(candidateFileNames('esearch', 'win32', true)).toEqual(['esearch.exe', 'esearch.cmd', 'esearch.bat']);
  });

  it('returns only exe for xtract on Windows', () => {
    expect(candidateFileNames('xtract', 'win32', true)).toEqual(['xtract.exe']);
  });

  it('returns script candidates on linux', () => {
    expect(candidateFileNames('esearch', 'linux', true)).toEqual(['esearch', 'esearch.pl', 'esearch.sh']);
  });
});

describe('nquire discovery', () => {
  it('is a discovered binary with the same candidate names as the other scripts', () => {
    expect(BINARY_TOOLS).toContain('nquire');
    expect(BINARY_TOOLS).toHaveLength(8);
    expect(candidateFileNames('nquire', 'linux', true)).toEqual(['nquire', 'nquire.pl', 'nquire.sh']);
    expect(candidateFileNames('nquire', 'win32', true)).toEqual(['nquire.exe', 'nquire.cmd', 'nquire.bat']);
  });

  it('is not a Free Command tool', () => {
    expect(FREE_COMMAND_TOOLS).toEqual(['esearch', 'esummary', 'efetch', 'elink', 'epost', 'einfo', 'xtract']);
    expect(FREE_COMMAND_TOOLS).not.toContain('nquire');
  });

  it('is resolved from the configured directory and reported by discoverBinaries', () => {
    const files: Record<string, { mode?: number }> = {};
    for (const tool of BINARY_TOOLS) files[`/opt/edirect/${tool}`] = {};
    const options = { settings: { binaryDirectory: '/opt/edirect' }, env: { platform: 'linux' as const, pathEntries: [] }, fs: fakeFs(files) };
    expect(discoverBinary('nquire', options).resolved?.path).toBe('/opt/edirect/nquire');
    expect(discoverBinaries(options).map((c) => c.tool)).toEqual([...BINARY_TOOLS]);
  });

  it('fails closed with BINARY_NOT_FOUND when it is missing', () => {
    const out = discoverBinary('nquire', { settings: { binaryDirectory: '/opt/edirect' }, env: { platform: 'linux', pathEntries: [] }, fs: fakeFs({}) });
    expect(out.resolved).toBeUndefined();
    expect(out.error?.code).toBe('BINARY_NOT_FOUND');
  });
});

describe('discoverBinary', () => {
  it('fails closed when configuredPath is not a file', () => {
    const out = discoverBinary('esearch', {
      settings: { binaryPath: '/opt/missing/esearch' },
      env: { platform: 'linux', pathEntries: [] },
      fs: fakeFs({}),
    });
    expect(out.resolved).toBeUndefined();
    expect(out.error?.code).toBe('BINARY_NOT_FOUND');
  });

  it('resolves configuredPath when executable', () => {
    const out = discoverBinary('esearch', {
      settings: { binaryPath: '/opt/edirect/esearch' },
      env: { platform: 'linux', pathEntries: [] },
      fs: fakeFs({ '/opt/edirect/esearch': { mode: 0o755 } }),
    });
    expect(out.resolved?.path).toBe('/opt/edirect/esearch');
    expect(out.resolved?.source).toBe('configuredPath');
  });

  it('finds binary in configuredDirectory', () => {
    const out = discoverBinary('efetch', {
      settings: { binaryDirectory: '/tools' },
      env: { platform: 'linux', pathEntries: [] },
      fs: fakeFs({ '/tools/efetch': { mode: 0o755 } }),
    });
    expect(out.resolved?.path).toBe('/tools/efetch');
    expect(out.resolved?.source).toBe('configuredDirectory');
  });

  it('falls back to PATH', () => {
    const out = discoverBinary('esummary', {
      settings: {},
      env: { platform: 'linux', pathEntries: ['/usr/bin', '/usr/local/bin'] },
      fs: fakeFs({ '/usr/local/bin/esummary': { mode: 0o755 } }),
    });
    expect(out.resolved?.path).toBe('/usr/local/bin/esummary');
    expect(out.resolved?.source).toBe('path');
  });

  it('marks non-executable script as unusable on linux', () => {
    const out = discoverBinary('esearch', {
      settings: { binaryPath: '/opt/edirect/esearch' },
      env: { platform: 'linux', pathEntries: [] },
      fs: fakeFs({ '/opt/edirect/esearch': { mode: 0o644 } }),
    });
    expect(out.resolved).toBeUndefined();
    expect(out.error?.code).toBe('BINARY_NOT_EXECUTABLE');
  });

  it('returns BINARY_NOT_EXECUTABLE when configuredDirectory contains non-executable candidate', () => {
    const out = discoverBinary('esearch', {
      settings: { binaryDirectory: '/tools' },
      env: { platform: 'linux', pathEntries: [] },
      fs: fakeFs({ '/tools/esearch': { mode: 0o644 } }),
    });
    expect(out.resolved).toBeUndefined();
    expect(out.error?.code).toBe('BINARY_NOT_EXECUTABLE');
    expect(out.candidates[0]?.reason).toBe('missing execute bit');
  });

  it('returns BINARY_NOT_EXECUTABLE when PATH contains non-executable candidate', () => {
    const out = discoverBinary('efetch', {
      settings: {},
      env: { platform: 'linux', pathEntries: ['/usr/bin'] },
      fs: fakeFs({ '/usr/bin/efetch': { mode: 0o644 } }),
    });
    expect(out.resolved).toBeUndefined();
    expect(out.error?.code).toBe('BINARY_NOT_EXECUTABLE');
  });

  it('resolves executable script with shebang directly when executable bit is set', () => {
    const out = discoverBinary('esearch', {
      settings: { binaryPath: '/opt/edirect/esearch' },
      env: { platform: 'linux', pathEntries: [] },
      fs: fakeFs({ '/opt/edirect/esearch': { mode: 0o755 } }),
    });
    expect(out.resolved?.path).toBe('/opt/edirect/esearch');
    expect(out.resolved?.usable).toBe(true);
  });

  it('prefers configuredPath over configuredDirectory, EDIRECT_HOME, and PATH when all have usable candidates', () => {
    const out = discoverBinary('esearch', {
      settings: { binaryPath: '/opt/configured/esearch', binaryDirectory: '/opt/dir' },
      env: { platform: 'linux', edirectHome: '/opt/edirect', pathEntries: ['/usr/bin', '/usr/local/bin'] },
      fs: fakeFs({
        '/opt/configured/esearch': { mode: 0o755 },
        '/opt/dir/esearch': { mode: 0o755 },
        '/opt/edirect/esearch': { mode: 0o755 },
        '/usr/bin/esearch': { mode: 0o755 },
        '/usr/local/bin/esearch': { mode: 0o755 },
      }),
    });
    expect(out.resolved?.source).toBe('configuredPath');
    expect(out.resolved?.path).toBe('/opt/configured/esearch');
  });

  it('prefers configuredDirectory over EDIRECT_HOME and PATH when binaryPath is absent', () => {
    const out = discoverBinary('esearch', {
      settings: { binaryDirectory: '/opt/dir' },
      env: { platform: 'linux', edirectHome: '/opt/edirect', pathEntries: ['/usr/bin', '/usr/local/bin'] },
      fs: fakeFs({
        '/opt/dir/esearch': { mode: 0o755 },
        '/opt/edirect/esearch': { mode: 0o755 },
        '/usr/bin/esearch': { mode: 0o755 },
        '/usr/local/bin/esearch': { mode: 0o755 },
      }),
    });
    expect(out.resolved?.source).toBe('configuredDirectory');
    expect(out.resolved?.path).toBe('/opt/dir/esearch');
  });

  it('prefers EDIRECT_HOME over PATH when binaryPath and binaryDirectory are absent', () => {
    const out = discoverBinary('esearch', {
      settings: {},
      env: { platform: 'linux', edirectHome: '/opt/edirect', pathEntries: ['/usr/bin', '/usr/local/bin'] },
      fs: fakeFs({
        '/opt/edirect/esearch': { mode: 0o755 },
        '/usr/bin/esearch': { mode: 0o755 },
        '/usr/local/bin/esearch': { mode: 0o755 },
      }),
    });
    expect(out.resolved?.source).toBe('edirectHome');
    expect(out.resolved?.path).toBe('/opt/edirect/esearch');
  });

  it('uses PATH when binaryPath, binaryDirectory, and EDIRECT_HOME are absent', () => {
    const out = discoverBinary('esearch', {
      settings: {},
      env: { platform: 'linux', pathEntries: ['/usr/bin', '/usr/local/bin'] },
      fs: fakeFs({
        '/usr/local/bin/esearch': { mode: 0o755 },
      }),
    });
    expect(out.resolved?.source).toBe('path');
    expect(out.resolved?.path).toBe('/usr/local/bin/esearch');
  });
});

import { describe, it, expect, vi, afterEach } from 'vitest';
import { registerHandlers } from '../../src/main/handlers';
import { createRouteTable } from '../../src/main/routes';
import { handleMessage } from '../../src/main/ipc';
import { IPC_REQUEST_CHANNELS } from '../../src/shared/ipc';
import { parseFreeCommand, FreeCommandValidationError } from '../../src/core/freeCommand/parser';
import type { ProcessRunner, ProcessRunOptions } from '../../src/core/runner/types';
import type { FreeCommandRunResult } from '../../src/shared/free-command';
import type { IpcResult } from '../../src/shared/errors';
import { cleanupTmpDirs, loadCoreFixture, makeContext, makeRun, req } from './helpers';

vi.mock('electron', () => ({
  dialog: { showSaveDialog: vi.fn(async () => ({ canceled: true, filePath: undefined })) },
}));

function loadInjectionCorpus(): string[] {
  return loadCoreFixture('free-command.injection.txt')
    .split('\n')
    .map((line) => line.replace(/\r$/, ''))
    .filter((line) => line.length > 0 && !line.startsWith('#'))
    .map((line) => line.replace(/\{\{NL\}\}/g, '\n').replace(/\{\{NUL\}\}/g, '\0'));
}

function loadValidPipeline(): string {
  return loadCoreFixture('free-command.valid.txt').trim();
}

describe('free command integration', () => {
  afterEach(() => {
    cleanupTmpDirs();
  });

  it('FREE-07: dryRun returns preview and spawns zero processes', async () => {
    let calls = 0;
    const runner: ProcessRunner = {
      async run(options) {
        calls += 1;
        return makeRun(options);
      },
    };
    const ctx = makeContext(runner);
    const routes = createRouteTable();
    registerHandlers(routes, ctx.deps);
    const text = loadValidPipeline();
    const result = (await handleMessage(
      IPC_REQUEST_CHANNELS.FREE_RUN,
      req('req_free_dry01', { text, dryRun: true }),
      routes,
    )) as IpcResult<FreeCommandRunResult>;
    expect(result.ok).toBe(true);
    if (result.ok) {
      expect(result.data.dryRun).toBe(true);
      expect(result.data.preview.stages).toHaveLength(3);
      expect(result.data.preview.stages.map((s) => s.tool)).toEqual(['esearch', 'efetch', 'xtract']);
    }
    expect(calls).toBe(0);
  });

  it('FREE-08: real run returns the dry-run preview and executes the displayed argv arrays', async () => {
    let captured: ProcessRunOptions | undefined;
    const runner: ProcessRunner = {
      async run(options) {
        captured = options;
        return makeRun(options, { stdout: Buffer.from('12345\n') });
      },
    };
    const ctx = makeContext(runner);
    const routes = createRouteTable();
    registerHandlers(routes, ctx.deps);
    const text = loadValidPipeline();

    const dry = (await handleMessage(
      IPC_REQUEST_CHANNELS.FREE_RUN,
      req('req_free_dry02', { text, dryRun: true }),
      routes,
    )) as IpcResult<FreeCommandRunResult>;
    expect(dry.ok).toBe(true);
    expect(captured).toBeUndefined();

    const real = (await handleMessage(
      IPC_REQUEST_CHANNELS.FREE_RUN,
      req('req_free_run02', { text, dryRun: false }),
      routes,
    )) as IpcResult<FreeCommandRunResult>;
    expect(real.ok).toBe(true);
    if (!real.ok || !dry.ok) throw new Error('expected ok results');
    expect(real.data.dryRun).toBe(false);
    expect(real.data.preview.display).toBe(dry.data.preview.display);
    expect(real.data.preview.stages.map((s) => s.argv)).toEqual(dry.data.preview.stages.map((s) => s.argv));
    expect(captured).toBeDefined();
    expect(captured!.stages).toHaveLength(3);
    const spawnedArgv = captured!.stages.map((s) => s.command.argv.slice(1));
    expect(spawnedArgv).toEqual(real.data.preview.stages.map((s) => s.argv.slice(1)));
    for (const stage of captured!.stages) {
      expect(Array.isArray(stage.command.argv)).toBe(true);
    }
  });

  it('FREE-09: two- and three-stage allowlisted pipelines execute with argument arrays', async () => {
    let captured: ProcessRunOptions | undefined;
    const runner: ProcessRunner = {
      async run(options) {
        captured = options;
        return makeRun(options, { stdout: Buffer.from('PMID\t1\n') });
      },
    };
    const ctx = makeContext(runner);
    const routes = createRouteTable();
    registerHandlers(routes, ctx.deps);

    const twoStage = 'efetch -db pubmed -id 1 -format xml | xtract -pattern PubmedArticle -element MedlineCitation/PMID';
    const two = (await handleMessage(
      IPC_REQUEST_CHANNELS.FREE_RUN,
      req('req_free_two01', { text: twoStage, dryRun: false }),
      routes,
    )) as IpcResult<FreeCommandRunResult>;
    expect(two.ok).toBe(true);
    if (two.ok) {
      expect(two.data.preview.stages.map((s) => s.tool)).toEqual(['efetch', 'xtract']);
      expect(two.data.preview.warnings).toContain('xtract output will be treated as raw text');
      expect(two.data.preview.warnings).toContain('pipeline has no history stage');
    }
    expect(captured?.stages).toHaveLength(2);

    const threeStage = loadValidPipeline();
    const three = (await handleMessage(
      IPC_REQUEST_CHANNELS.FREE_RUN,
      req('req_free_three01', { text: threeStage, dryRun: false }),
      routes,
    )) as IpcResult<FreeCommandRunResult>;
    expect(three.ok).toBe(true);
    if (three.ok) {
      expect(three.data.preview.stages).toHaveLength(3);
      expect(three.data.preview.display).toContain('|');
      expect(three.data.preview.stages.map((s) => s.tool)).toEqual(['esearch', 'efetch', 'xtract']);
    }
    expect(captured?.stages).toHaveLength(3);
  });

  it('FREE-03: every injection corpus vector is rejected and the runner is never called', async () => {
    let calls = 0;
    const runner: ProcessRunner = {
      async run(options) {
        calls += 1;
        return makeRun(options);
      },
    };
    const ctx = makeContext(runner);
    const routes = createRouteTable();
    registerHandlers(routes, ctx.deps);
    const vectors = loadInjectionCorpus();
    expect(vectors.length).toBeGreaterThanOrEqual(20);

    for (const vector of vectors) {
      const result = (await handleMessage(
        IPC_REQUEST_CHANNELS.FREE_RUN,
        req('req_free_inject', { text: vector, dryRun: false }),
        routes,
      )) as IpcResult<FreeCommandRunResult>;
      expect(result.ok, `should reject: ${JSON.stringify(vector)}`).toBe(false);
      if (!result.ok) {
        expect(['INVALID_FREE_COMMAND', 'FORBIDDEN_EXECUTABLE', 'FORBIDDEN_OPTION', 'VALIDATION_ERROR']).toContain(
          result.error.code,
        );
        expect(result.error.stage).toBe('validation');
        expect(result.error.retryable).toBe(false);
        if (result.error.code !== 'VALIDATION_ERROR') {
          const details = result.error.details as Record<string, unknown>;
          expect(details.reason).toBeTruthy();
          expect(typeof details.position).toBe('number');
          expect(details.column).toBe((details.position as number) + 1);
        }
      }
    }
    expect(calls).toBe(0);
  });

  it('FREE-06: explicit forbidden executable, option, metacharacter, and URL vectors throw in parser', () => {
    const vectors: Array<{ text: string; reason: string }> = [
      { text: 'esearch -db pubmed -query a; echo hi', reason: 'SHELL_METACHARACTER' },
      { text: 'esearch -db pubmed -query a && efetch -format xml', reason: 'SHELL_METACHARACTER' },
      { text: 'esearch -db pubmed -query a > out.txt', reason: 'SHELL_METACHARACTER' },
      { text: 'efetch -db pubmed < ids.txt', reason: 'SHELL_METACHARACTER' },
      { text: 'esearch -db pubmed -query $(whoami)', reason: 'SHELL_METACHARACTER' },
      { text: 'esearch -db pubmed -query `whoami`', reason: 'SHELL_METACHARACTER' },
      { text: 'esearch -db pubmed -query $HOME', reason: 'SHELL_METACHARACTER' },
      { text: 'curl https://example.com', reason: 'UNKNOWN_EXECUTABLE' },
      { text: '/usr/bin/esearch -db pubmed -query a', reason: 'UNKNOWN_EXECUTABLE' },
      { text: 'xtract -input foo.xml', reason: 'FORBIDDEN_OPTION' },
      { text: 'xtract -transform foo.xsl', reason: 'FORBIDDEN_OPTION' },
      { text: 'xtract -output out.txt', reason: 'FORBIDDEN_OPTION' },
      { text: 'xtract -save out.txt', reason: 'FORBIDDEN_OPTION' },
      { text: 'xtract -split-by-tag foo', reason: 'FORBIDDEN_OPTION' },
      { text: 'xtract -script foo.txt', reason: 'FORBIDDEN_OPTION' },
      { text: 'xtract -exec foo', reason: 'FORBIDDEN_OPTION' },
      { text: 'efetch -url https://example.com', reason: 'FORBIDDEN_OPTION' },
      { text: 'xtract -pattern PubmedArticle -urlopen https://example.com', reason: 'FORBIDDEN_OPTION' },
    ];
    for (const vector of vectors) {
      let caught: unknown;
      try {
        parseFreeCommand(vector.text);
      } catch (err) {
        caught = err;
      }
      expect(caught, vector.text).toBeInstanceOf(FreeCommandValidationError);
      if (caught instanceof FreeCommandValidationError) {
        expect(caught.reason).toBe(vector.reason);
        expect(caught.details.column).toBe(caught.details.position + 1);
      }
    }
  });

  it('FREE-10: INVALID_FREE_COMMAND carries positional details through IPC normalization', async () => {
    const ctx = makeContext({
      async run() {
        throw new Error('runner must not be called');
      },
    });
    const routes = createRouteTable();
    registerHandlers(routes, ctx.deps);
    const text = 'esearch -db pubmed -query "unterminated';
    const result = (await handleMessage(
      IPC_REQUEST_CHANNELS.FREE_RUN,
      req('req_free_pos01', { text, dryRun: false }),
      routes,
    )) as IpcResult<FreeCommandRunResult>;
    expect(result.ok).toBe(false);
    if (!result.ok) {
      expect(result.error.code).toBe('INVALID_FREE_COMMAND');
      const details = result.error.details as Record<string, unknown>;
      expect(details.reason).toBe('UNBALANCED_QUOTE');
      expect(typeof details.position).toBe('number');
      expect(details.column).toBe((details.position as number) + 1);
    }
  });
});

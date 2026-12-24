import { describe, it, expect } from 'vitest';
import { EventEmitter } from 'node:events';
import { PassThrough } from 'node:stream';
import type { ChildProcess } from 'node:child_process';
import * as fs from 'node:fs';
import * as os from 'node:os';
import * as path from 'node:path';
import { createRealRunner } from '../../../src/core/runner/realRunner';

class MockChild extends EventEmitter {
  stdout = new PassThrough();
  stderr = new PassThrough();
  stdin = new PassThrough();
  killed: Array<string | undefined> = [];
  kill(signal?: NodeJS.Signals) {
    this.killed.push(signal);
    // simulate termination
    queueMicrotask(() => {
      this.stdout.end();
      this.stderr.end();
      this.emit('close', null, signal ?? 'SIGTERM');
    });
    return true;
  }
}

describe('realRunner pipeline (mocked spawn)', () => {
  it('pipes stdout->stdin across 3 stages, final stdout matches, stderr aggregated with stage indices', async () => {
    const children: MockChild[] = [];
    const runner = createRealRunner({
      spawn: () => {
        const c = new MockChild();
        children.push(c);
        return c as unknown as ChildProcess;
      },
    });

    const p = runner.run({
      stages: [
        { index: 0, command: { argv: ['esearch', '-db', 'pubmed', '-query', 'cancer'] } },
        { index: 1, command: { argv: ['efetch', '-format', 'xml'] } },
        { index: 2, command: { argv: ['esummary', '-db', 'pubmed'] } },
      ],
      timeoutMs: 2000,
      maxStdoutBytes: 1024 * 1024,
      maxStderrBytes: 1024 * 1024,
    });

    // Wait for children to be created
    await new Promise((r) => setTimeout(r, 0));
    expect(children).toHaveLength(3);

    // Stage 0 emits stdout that should flow to stage 1 stdin
    children[0].stderr.write('warn0');
    children[0].stdout.write('OUT0');
    children[0].stdout.end();
    children[0].stderr.end();
    children[0].emit('close', 0, null);

    // Stage 1 should receive OUT0 on stdin
    let stage1Input = '';
    children[1].stdin.on('data', (d) => { stage1Input += String(d); });
    // give pipe time
    await new Promise((r) => setTimeout(r, 10));
    expect(stage1Input).toContain('OUT0');

    children[1].stderr.write('warn1');
    children[1].stdout.write('OUT1');
    children[1].stdout.end();
    children[1].stderr.end();
    children[1].emit('close', 0, null);

    let stage2Input = '';
    children[2].stdin.on('data', (d) => { stage2Input += String(d); });
    await new Promise((r) => setTimeout(r, 10));
    expect(stage2Input).toContain('OUT1');

    children[2].stderr.write('warn2');
    children[2].stdout.write('FINAL');
    children[2].stdout.end();
    children[2].stderr.end();
    children[2].emit('close', 0, null);

    const result = await p;
    expect(result.stdout.toString('utf8')).toBe('FINAL');
    // stderr aggregated with stage indices
    const stderr = result.stderr.toString('utf8');
    expect(stderr).toContain('[stage 0 stderr]');
    expect(stderr).toContain('warn0');
    expect(stderr).toContain('[stage 1 stderr]');
    expect(stderr).toContain('warn1');
    expect(stderr).toContain('[stage 2 stderr]');
    expect(stderr).toContain('warn2');
    expect(result.stageOutcomes.map((s) => s.exitCode)).toEqual([0, 0, 0]);
  });

  it('marks truncation and kills pipeline when stdout exceeds limit', async () => {
    const children: MockChild[] = [];
    const runner = createRealRunner({
      spawn: () => {
        const c = new MockChild();
        children.push(c);
        return c as unknown as ChildProcess;
      },
    });

    const p = runner.run({
      stages: [{ index: 0, command: { argv: ['efetch', '-db', 'pubmed'] } }],
      timeoutMs: 2000,
      maxStdoutBytes: 10,
      maxStderrBytes: 1024,
    });

    await new Promise((r) => setTimeout(r, 0));
    children[0].stdout.write('0123456789ABCDEF'); // exceeds 10 bytes
    // close will be triggered by kill in our mock
    const result = await p;
    expect(result.outputLimited).toBe(true);
    expect(result.stdoutTruncated).toBe(true);
    expect(result.stdout.length).toBeLessThanOrEqual(10);
    expect(result.stageOutcomes[0].killedBy).toBe('output-limit');
  });

  it('captures spawn error code (ENOENT) as spawnErrorCode', async () => {
    const runner = createRealRunner({
      spawn: () => {
        const c = new MockChild();
        queueMicrotask(() => {
          const err = Object.assign(new Error('spawn esearch ENOENT'), { code: 'ENOENT' });
          c.emit('error', err);
          c.emit('close', null, null);
        });
        return c as unknown as ChildProcess;
      },
    });

    const result = await runner.run({
      stages: [{ index: 0, command: { argv: ['esearch', '-db', 'pubmed'] } }],
      timeoutMs: 1000,
    });

    expect(result.stageOutcomes[0].spawnErrorCode).toBe('ENOENT');
    expect(result.stderr.toString('utf8')).toContain('ENOENT');
  });

  it('uses fixed-argv cmd.exe adapter for .cmd wrappers on Windows (EXEC-04)', async () => {
    const originalPlatform = process.platform;
    const originalComSpec = process.env.ComSpec;
    const calls: Array<{ command: string; args: string[]; options: Record<string, unknown> }> = [];
    try {
      Object.defineProperty(process, 'platform', { value: 'win32', configurable: true });
      process.env.ComSpec = 'C:\\Windows\\System32\\cmd.exe';

      const runner = createRealRunner({
        spawn: (command, args, options) => {
          calls.push({ command, args, options });
          const c = new MockChild();
          queueMicrotask(() => {
            c.stdout.write('ok');
            c.stdout.end();
            c.stderr.end();
            c.emit('close', 0, null);
          });
          return c as unknown as ChildProcess;
        },
      });

      const result = await runner.run({
        stages: [{ index: 0, command: { argv: ['C:\\tools\\esearch.cmd', '-db', 'pubmed', '-query', 'cancer'] } }],
        timeoutMs: 1000,
      });

      expect(result.stageOutcomes[0].exitCode).toBe(0);
      expect(calls).toHaveLength(1);
      expect(calls[0].command).toBe('C:\\Windows\\System32\\cmd.exe');
      expect(calls[0].args[0]).toBe('/d');
      expect(calls[0].args[1]).toBe('/s');
      expect(calls[0].args[2]).toBe('/c');
      expect(calls[0].args[3]).toContain('C:\\tools\\esearch.cmd');
      expect(calls[0].args[3]).toContain('-db');
      expect(calls[0].args[3]).toContain('pubmed');
      expect(calls[0].options.shell).toBe(false);
    } finally {
      Object.defineProperty(process, 'platform', { value: originalPlatform, configurable: true });
      if (originalComSpec === undefined) delete process.env.ComSpec;
      else process.env.ComSpec = originalComSpec;
    }
  });
});

describe.skipIf(process.platform === 'win32')('realRunner with real processes that close stdin early', () => {
  const node = process.execPath;
  const exitNow = (code: number) => ({ argv: [node, '-e', `process.exit(${code})`] });
  // Far more than the OS pipe buffer, so the writer must notice the closed pipe.
  const bytes = 4 * 1024 * 1024;

  it('reports the exit code instead of raising EPIPE when the first stage ignores its input', async () => {
    const result = await createRealRunner().run({
      stages: [{ index: 0, command: exitNow(3) }],
      input: 'x'.repeat(bytes),
      timeoutMs: 20_000,
    });
    expect(result.timedOut).toBe(false);
    expect(result.stageOutcomes[0]).toMatchObject({ exitCode: 3, killedBy: 'pipeline-error' });
  }, 30_000);

  it('drains the upstream stage when the downstream stage exits early', async () => {
    const writer = `process.stdout.write('x'.repeat(${bytes}))`;
    const result = await createRealRunner().run({
      stages: [
        { index: 0, command: { argv: [node, '-e', writer] } },
        { index: 1, command: exitNow(4) },
      ],
      timeoutMs: 20_000,
    });
    expect(result.timedOut).toBe(false);
    expect(result.stageOutcomes.map((s) => s.exitCode)).toEqual([0, 4]);
  }, 30_000);

  it('applies the stdout cap to the final stage only', async () => {
    const writer = { argv: [node, '-e', `process.stdout.write('x'.repeat(${bytes}))`] };
    const counter = { argv: [node, '-e', "let n = 0; process.stdin.on('data', (d) => { n += d.length; }).on('end', () => console.log(n))"] };
    const limits = { timeoutMs: 20_000, maxStdoutBytes: 1024 };

    const piped = await createRealRunner().run({
      stages: [{ index: 0, command: writer }, { index: 1, command: counter }],
      ...limits,
    });
    expect(piped.outputLimited).toBe(false);
    expect(piped.stdout.toString('utf8').trim()).toBe(String(bytes));

    const single = await createRealRunner().run({ stages: [{ index: 0, command: writer }], ...limits });
    expect(single.outputLimited).toBe(true);
    expect(single.stdout.length).toBe(1024);
  }, 60_000);

  it('connects xtract through a real pipe, as the xtract binary requires', async () => {
    const dir = fs.mkdtempSync(path.join(os.tmpdir(), 'entrez-gui-xtract-'));
    const xtract = path.join(dir, 'xtract');
    fs.writeFileSync(xtract, '#!/bin/sh\n[ -p /dev/stdin ] || exit 9\nwc -c\n', { mode: 0o755 });
    try {
      const result = await createRealRunner().run({
        stages: [
          { index: 0, command: { argv: [node, '-e', `process.stdout.write('x'.repeat(${bytes}))`] } },
          { index: 1, command: { argv: [xtract] } },
        ],
        timeoutMs: 20_000,
      });
      expect(result.stageOutcomes.map((s) => s.exitCode)).toEqual([0, 0]);
      expect(result.stdout.toString('utf8').trim()).toBe(String(bytes));
    } finally {
      fs.rmSync(dir, { recursive: true, force: true });
    }
  }, 30_000);

  it('reports ENOENT when a missing binary is given input', async () => {
    const result = await createRealRunner().run({
      stages: [{ index: 0, command: { argv: ['/nonexistent/entrez-gui-tool'] } }],
      input: 'x'.repeat(bytes),
      timeoutMs: 20_000,
    });
    expect(result.stageOutcomes[0].spawnErrorCode).toBe('ENOENT');
  }, 30_000);
});

import { describe, it, expect } from 'vitest';
import { EventEmitter } from 'node:events';
import { PassThrough } from 'node:stream';
import type { ChildProcess } from 'node:child_process';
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
        { index: 2, command: { argv: ['xtract', '-pattern', 'PubmedArticle'] } },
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
});

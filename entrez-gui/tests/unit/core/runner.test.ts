import { describe, it, expect } from 'vitest';
import { FakeProcessRunner } from '../../../src/core/runner/fakeRunner';
import { createRealRunner } from '../../../src/core/runner/realRunner';
import { EventEmitter } from 'node:events';
import type { ChildProcess } from 'node:child_process';

class FakeChild extends EventEmitter {
  stdout = new EventEmitter();
  stderr = new EventEmitter();
  stdin = Object.assign(new EventEmitter(), { write: (_d: unknown) => true, end: (_d?: unknown) => undefined });
  killCalls: string[] = [];
  kill(signal?: string) {
    this.killCalls.push(signal ?? 'SIGTERM');
    // Simulate process exit after kill.
    setTimeout(() => this.emit('close', null, signal ?? 'SIGTERM'), 0);
    return true;
  }
}

describe('FakeProcessRunner', () => {
  it('returns deterministic output without spawning', async () => {
    const runner = new FakeProcessRunner({ stdout: 'hello', stderr: '', exitCode: 0 });
    const result = await runner.run({ stages: [{ index: 0, command: { argv: ['esearch'] } }] });
    expect(result.stdout.toString('utf8')).toBe('hello');
    expect(result.timedOut).toBe(false);
    expect(result.stageOutcomes[0].exitCode).toBe(0);
  });
});

describe('createRealRunner (mocked spawn)', () => {
  it('spawns with shell:false and argument array', async () => {
    const calls: Array<{ command: string; args: string[]; options: Record<string, unknown> }> = [];
    const runner = createRealRunner({
      spawn: (command, args, options) => {
        calls.push({ command, args, options });
        const child = new FakeChild();
        setTimeout(() => {
          child.stdout.emit('data', Buffer.from('ok'));
          child.emit('close', 0, null);
        }, 0);
        return child as unknown as ChildProcess;
      },
    });

    const result = await runner.run({
      stages: [{ index: 0, command: { argv: ['esearch', '-db', 'pubmed', '-query', 'cancer'] } }],
      timeoutMs: 1000,
    });

    expect(calls).toHaveLength(1);
    expect(calls[0].command).toBe('esearch');
    expect(calls[0].args).toEqual(['-db', 'pubmed', '-query', 'cancer']);
    expect(calls[0].options.shell).toBe(false);
    expect(result.stdout.toString('utf8')).toBe('ok');
    expect(result.stageOutcomes[0].exitCode).toBe(0);
  });

  it('marks timeout and kills process', async () => {
    const runner = createRealRunner({
      spawn: () => {
        const child = new FakeChild();
        // Never emits close on its own; kill() will emit close.
        return child as unknown as ChildProcess;
      },
    });

    const result = await runner.run({
      stages: [{ index: 0, command: { argv: ['esearch', '-db', 'pubmed'] } }],
      timeoutMs: 10,
      killGraceMs: 10,
    });

    expect(result.timedOut).toBe(true);
    expect(result.stageOutcomes[0].killedBy).toBe('timeout');
  });
});

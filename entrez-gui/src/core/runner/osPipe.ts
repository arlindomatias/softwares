// src/core/runner/osPipe.ts
// Real operating-system pipe between two child processes. Node's 'pipe' stdio
// is a socket pair on Unix, and the xtract binary rejects stdin unless it is a
// FIFO or a regular file.

import { spawnSync } from 'node:child_process';
import * as fs from 'node:fs';
import * as os from 'node:os';
import * as path from 'node:path';

export interface OsPipe {
  readFd: number;
  writeFd: number;
}

/** Returns null when a FIFO cannot be created; callers fall back to Node pipes. */
export function createOsPipe(): OsPipe | null {
  const opened: number[] = [];
  let dir: string | undefined;
  try {
    dir = fs.mkdtempSync(path.join(os.tmpdir(), 'entrez-gui-pipe-'));
    const fifo = path.join(dir, 'fifo');
    const made = spawnSync('mkfifo', ['-m', '600', fifo], {
      shell: false,
      stdio: 'ignore',
      timeout: 5_000,
      env: { PATH: `/usr/bin:/bin:${process.env.PATH ?? ''}` },
    });
    if (made.status !== 0) return null;
    // A temporary non-blocking reader lets the writer, and then the blocking
    // reader handed to the child, open without waiting for a peer.
    const keeper = fs.openSync(fifo, fs.constants.O_RDONLY | fs.constants.O_NONBLOCK);
    opened.push(keeper);
    const writeFd = fs.openSync(fifo, 'w');
    opened.push(writeFd);
    const readFd = fs.openSync(fifo, 'r');
    opened.push(readFd);
    fs.closeSync(keeper);
    return { readFd, writeFd };
  } catch {
    for (const fd of opened) closeFd(fd);
    return null;
  } finally {
    // The open descriptors keep working after the path is removed.
    if (dir) fs.rmSync(dir, { recursive: true, force: true });
  }
}

export function closeFd(fd: number | undefined): void {
  if (fd === undefined) return;
  try {
    fs.closeSync(fd);
  } catch {
    /* already closed */
  }
}

// src/core/history/localHistoryStore.ts
// Local history persistence (list/save/delete/touch/clear/getRaw) with an
// injected filesystem port; the index is persisted as HistoryIndexV1.

import type { HistoryEntry, LocalHistoryEntry, NewLocalHistoryEntry, HistoryGetRawResult } from '../../shared/history';
import type { HistoryIndexV1 } from '../../shared/persistence';
import type { RawOutput } from '../../shared/errors';

export interface HistoryFileSystemPort {
  readFile(filePath: string): Promise<string | null>;
  writeFile(filePath: string, data: string): Promise<void>;
  deleteFile?(filePath: string): Promise<void>;
}

export interface LocalHistoryStoreDeps {
  dir: string;
  fs: HistoryFileSystemPort;
  now?: () => string;
}

const genId = (): string => `hist_${Math.random().toString(36).slice(2, 10)}_${Date.now().toString(36)}`;

export class LocalHistoryStore {
  private entries = new Map<string, HistoryEntry>();
  private readonly dir: string;
  private readonly fs: HistoryFileSystemPort;
  private readonly now: () => string;

  constructor(deps: LocalHistoryStoreDeps) {
    this.dir = deps.dir;
    this.fs = deps.fs;
    this.now = deps.now ?? (() => new Date().toISOString());
  }

  async load(): Promise<void> {
    const raw = await this.fs.readFile(`${this.dir}/index.json`);
    if (!raw) return;
    try {
      const parsed = JSON.parse(raw) as HistoryIndexV1;
      if (parsed.schemaVersion !== 1 || !Array.isArray(parsed.entries)) return;
      this.entries = new Map(parsed.entries.map((e: HistoryEntry) => [e.id, e]));
    } catch {
      // Corrupt index is ignored (main quarantines it).
    }
  }

  private toIndex(): HistoryIndexV1 {
    return {
      schemaVersion: 1,
      entries: [...this.entries.values()],
      updatedAt: this.now(),
    };
  }

  private persist(): Promise<void> {
    return this.fs.writeFile(`${this.dir}/index.json`, JSON.stringify(this.toIndex()));
  }

  async save(entry: NewLocalHistoryEntry): Promise<LocalHistoryEntry> {
    const now = this.now();
    const full: LocalHistoryEntry = {
      id: genId(),
      label: entry.label,
      db: entry.db,
      createdAt: now,
      lastUsedAt: now,
      kind: 'local',
      operation: entry.operation,
      request: entry.request,
      summary: entry.summary,
    };
    if (entry.rawSnapshot !== undefined) {
      const rawRef = `${full.id}.txt`;
      await this.fs.writeFile(`${this.dir}/raw/${rawRef}`, entry.rawSnapshot);
      full.rawRef = rawRef;
    }
    this.entries.set(full.id, full);
    await this.persist();
    return full;
  }

  async saveNcbi(entry: import('../../shared/history').NcbiHistoryEntry): Promise<void> {
    this.entries.set(entry.id, entry);
    await this.persist();
  }

  list(): Promise<HistoryEntry[]> {
    return Promise.resolve([...this.entries.values()]);
  }

  async delete(id: string): Promise<boolean> {
    const existing = this.entries.get(id);
    const removed = this.entries.delete(id);
    if (removed) {
      if (existing && existing.kind === 'local' && existing.rawRef) {
        try {
          if (this.fs.deleteFile) await this.fs.deleteFile(`${this.dir}/raw/${existing.rawRef}`);
          else await this.fs.writeFile(`${this.dir}/raw/${existing.rawRef}`, '');
        } catch { /* ignore */ }
      }
      await this.persist();
    }
    return removed;
  }

  async touch(id: string): Promise<void> {
    const entry = this.entries.get(id);
    if (!entry) return;
    entry.lastUsedAt = this.now();
    await this.persist();
  }

  async getRaw(id: string): Promise<HistoryGetRawResult | null> {
    const entry = this.entries.get(id);
    if (!entry || entry.kind !== 'local' || !entry.rawRef) return null;
    const raw = await this.fs.readFile(`${this.dir}/raw/${entry.rawRef}`);
    if (raw === null) return null;
    const output: RawOutput = { stdout: raw, stderr: '', stdoutTruncated: false, stderrTruncated: false };
    return { requestId: id, warnings: [], raw: output };
  }

  async clear(): Promise<number> {
    const count = this.entries.size;
    this.entries.clear();
    await this.persist();
    return count;
  }

  async clearLocal(): Promise<number> {
    const toDelete: string[] = [];
    for (const [id, entry] of this.entries) {
      if (entry.kind === 'local') toDelete.push(id);
    }
    for (const id of toDelete) {
      const existing = this.entries.get(id);
      this.entries.delete(id);
      if (existing && existing.kind === 'local' && existing.rawRef && this.fs.deleteFile) {
        try { await this.fs.deleteFile(`${this.dir}/raw/${existing.rawRef}`); } catch { /* ignore */ }
      }
    }
    await this.persist();
    return toDelete.length;
  }
}

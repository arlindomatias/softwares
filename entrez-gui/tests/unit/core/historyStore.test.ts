import { describe, it, expect } from 'vitest';
import { LocalHistoryStore } from '../../../src/core/history/localHistoryStore';
import type { HistoryFileSystemPort } from '../../../src/core/history/localHistoryStore';

function memoryFs(): HistoryFileSystemPort & { files: Map<string, string> } {
  const files = new Map<string, string>();
  return {
    files,
    async readFile(filePath: string) {
      return files.get(filePath) ?? null;
    },
    async writeFile(filePath: string, data: string) {
      files.set(filePath, data);
    },
  };
}

const baseEntry = () => ({
  kind: 'local' as const,
  operation: 'search' as const,
  label: 'test search',
  db: 'pubmed',
  request: {
    operation: 'search' as const,
    db: 'pubmed',
    summary: 'insulin',
    params: { term: 'insulin' },
  },
  summary: { count: 1, idsPreview: ['123'], truncated: false },
});

describe('LocalHistoryStore', () => {
  it('saves, lists, touches, gets raw, and deletes entries', async () => {
    const fs = memoryFs();
    const store = new LocalHistoryStore({ dir: '/tmp/history', fs, now: () => '2026-01-01T00:00:00.000Z' });

    const saved = await store.save({ ...baseEntry(), rawSnapshot: 'RAW' });
    expect(saved.id).toMatch(/^hist_/);
    expect(saved.createdAt).toBe('2026-01-01T00:00:00.000Z');
    expect(saved.rawRef).toBe(`${saved.id}.txt`);

    const list = await store.list();
    expect(list).toHaveLength(1);
    expect(list[0].id).toBe(saved.id);

    await store.touch(saved.id);
    const raw = await store.getRaw(saved.id);
    expect(raw?.raw.stdout).toBe('RAW');
    expect(raw?.requestId).toBe(saved.id);

    const removed = await store.delete(saved.id);
    expect(removed).toBe(true);
    expect(await store.list()).toHaveLength(0);
  });

  it('clears entries', async () => {
    const fs = memoryFs();
    const store = new LocalHistoryStore({ dir: '/tmp/history', fs });
    await store.save(baseEntry());
    await store.save({ ...baseEntry(), label: 'second' });
    const count = await store.clear();
    expect(count).toBe(2);
    expect(await store.list()).toHaveLength(0);
  });

  it('loads persisted index', async () => {
    const fs = memoryFs();
    const store1 = new LocalHistoryStore({ dir: '/tmp/history', fs, now: () => '2026-01-01T00:00:00.000Z' });
    const saved = await store1.save(baseEntry());

    const store2 = new LocalHistoryStore({ dir: '/tmp/history', fs });
    await store2.load();
    const list = await store2.list();
    expect(list.map((e) => e.id)).toContain(saved.id);
  });
});

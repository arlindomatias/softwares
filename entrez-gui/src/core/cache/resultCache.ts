/**
 * Bounded in-memory result cache for export/history-save by reference (ADR-007).
 */
import { LIMITS } from '../../shared/limits';

export interface CachedResult {
  resultId: string;
  createdAt: number;
  bytes: number;
  stdout: string;
  stderr: string;
  formatHint?: string;
  // Structured rows/text for export
  structured?: unknown;
}

export class ResultCache {
  private readonly entries = new Map<string, CachedResult>();
  private totalBytes = 0;

  constructor(
    private readonly maxEntries = LIMITS.RESULT_CACHE_MAX_ENTRIES,
    private readonly maxBytes = LIMITS.RESULT_CACHE_MAX_BYTES,
  ) {}

  set(entry: CachedResult): void {
    // replace existing
    if (this.entries.has(entry.resultId)) {
      this.delete(entry.resultId);
    }
    this.entries.set(entry.resultId, entry);
    this.totalBytes += entry.bytes;
    this.evict();
  }

  get(resultId: string): CachedResult | undefined {
    const v = this.entries.get(resultId);
    if (!v) return undefined;
    // refresh recency
    this.entries.delete(resultId);
    this.entries.set(resultId, v);
    return v;
  }

  delete(resultId: string): void {
    const existing = this.entries.get(resultId);
    if (!existing) return;
    this.entries.delete(resultId);
    this.totalBytes -= existing.bytes;
    if (this.totalBytes < 0) this.totalBytes = 0;
  }

  private evict(): void {
    while (this.entries.size > this.maxEntries || this.totalBytes > this.maxBytes) {
      const oldestKey = this.entries.keys().next().value as string | undefined;
      if (!oldestKey) break;
      this.delete(oldestKey);
    }
  }

  stats(): { entries: number; bytes: number } {
    return { entries: this.entries.size, bytes: this.totalBytes };
  }
}

import { describe, it, expect } from 'vitest';
import { ResultCache } from '../../../src/core/cache/resultCache';

describe('ResultCache', () => {
  it('stores and retrieves results', () => {
    const cache = new ResultCache(3, 1024);
    cache.set({ resultId: 'r1', createdAt: 1, bytes: 10, stdout: 'hello', stderr: '' });
    expect(cache.get('r1')?.stdout).toBe('hello');
  });

  it('evicts oldest when over entry limit', () => {
    const cache = new ResultCache(2, 1024);
    cache.set({ resultId: 'r1', createdAt: 1, bytes: 1, stdout: 'a', stderr: '' });
    cache.set({ resultId: 'r2', createdAt: 2, bytes: 1, stdout: 'b', stderr: '' });
    cache.set({ resultId: 'r3', createdAt: 3, bytes: 1, stdout: 'c', stderr: '' });
    expect(cache.get('r1')).toBeUndefined();
    expect(cache.get('r2')?.stdout).toBe('b');
    expect(cache.get('r3')?.stdout).toBe('c');
  });

  it('returns undefined for missing id', () => {
    const cache = new ResultCache();
    expect(cache.get('nope')).toBeUndefined();
  });
});

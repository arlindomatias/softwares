// src/main/adapters/fs.ts
// Node filesystem adapter implementing the core BinaryFileSystem port.

import * as fs from 'node:fs';
import * as path from 'node:path';

export function createNodeBinaryFileSystem(): {
  existsSync(path: string): boolean;
  statSync(path: string): { isFile(): boolean; isDirectory(): boolean; mode: number } | null;
} {
  return {
    existsSync: (p: string) => fs.existsSync(p),
    statSync: (p: string) => {
      try {
        const st = fs.statSync(p);
        return { isFile: () => st.isFile(), isDirectory: () => st.isDirectory(), mode: st.mode };
      } catch {
        return null;
      }
    },
  };
}

export { path };

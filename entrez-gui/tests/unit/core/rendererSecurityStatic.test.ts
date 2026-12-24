import { describe, it, expect } from 'vitest';
import fs from 'node:fs';
import path from 'node:path';

const REPO_ROOT = path.resolve(__dirname, '../../..');

function normalizeWhitespace(value: string): string {
  return value.replace(/\s+/g, ' ').trim();
}

function readRepoFile(relativePath: string): string {
  return fs.readFileSync(path.join(REPO_ROOT, relativePath), 'utf8');
}

function listFilesRecursive(dir: string): string[] {
  const out: string[] = [];
  for (const entry of fs.readdirSync(dir, { withFileTypes: true })) {
    const full = path.join(dir, entry.name);
    if (entry.isDirectory()) out.push(...listFilesRecursive(full));
    else out.push(full);
  }
  return out;
}

describe('renderer security static checks (SEC-03/SEC-10)', () => {
  it('index.html contains the exact production CSP and no unsafe/dev/inline relaxations', () => {
    const html = readRepoFile('src/renderer/index.html');

    const expectedCsp =
      "default-src 'none'; base-uri 'none'; form-action 'none'; frame-ancestors 'none'; " +
      "object-src 'none'; script-src 'self'; style-src 'self'; img-src 'self' data:; " +
      "font-src 'self'; connect-src 'self'; worker-src 'none'; manifest-src 'self'";

    const match = html.match(/<meta\s+http-equiv="Content-Security-Policy"\s+content="([^"]+)"\s*\/>/i);
    expect(match).not.toBeNull();
    const actualCsp = match![1];

    expect(normalizeWhitespace(actualCsp)).toBe(normalizeWhitespace(expectedCsp));

    // No unsafe eval or inline relaxations.
    expect(actualCsp).not.toContain('unsafe-eval');
    expect(actualCsp).not.toContain('unsafe-inline');

    // No remote origins / dev websocket exceptions.
    expect(actualCsp).not.toMatch(/\bhttps?:/i);
    expect(actualCsp).not.toMatch(/\bws:/i);
    expect(actualCsp).not.toMatch(/\bwss:/i);
    expect(actualCsp.toLowerCase()).not.toContain('localhost');

    // No inline script/style tags or inline style attributes.
    const scriptTags = [...html.matchAll(/<script\b([^>]*)>([\s\S]*?)<\/script>/gi)];
    expect(scriptTags.length).toBe(1);
    const scriptAttrs = scriptTags[0][1];
    const scriptBody = scriptTags[0][2];
    expect(scriptAttrs).toMatch(/\bsrc=/i);
    expect(scriptAttrs).toMatch(/\btype="module"/i);
    expect(scriptBody.trim()).toBe('');

    expect(html).not.toMatch(/<style\b/i);
    expect(html).not.toMatch(/\sstyle\s*=/i);
  });

  it('renderer source files do not import node:, electron, or core modules', () => {
    const rendererDir = path.join(REPO_ROOT, 'src/renderer');
    const files = listFilesRecursive(rendererDir).filter((f) => /\.(ts|tsx|js|jsx|mts|cts)$/.test(f));
    expect(files.length).toBeGreaterThan(0);

    const forbiddenPatterns: Array<{ name: string; pattern: RegExp }> = [
      { name: 'node: import', pattern: /from\s+['"]node:/ },
      { name: 'electron import', pattern: /from\s+['"]electron['"]/ },
      { name: 'core import', pattern: /from\s+['"][^'"]*\/core\// },
      { name: 'node: require', pattern: /require\(\s*['"]node:/ },
      { name: 'electron require', pattern: /require\(\s*['"]electron['"]\s*\)/ },
    ];

    for (const file of files) {
      const source = fs.readFileSync(file, 'utf8');
      for (const { name, pattern } of forbiddenPatterns) {
        expect(source, `${path.relative(REPO_ROOT, file)} contains forbidden ${name}`).not.toMatch(pattern);
      }
    }
  });
});

/**
 * Main-process domain handlers (Stage 2). Owns wiring of core services.
 * No shell:true. No secret leakage.
 */
import type { RouteTable } from './ipc';
import { createHandlerContext, type HandlerDeps } from './handlers/context';
import { registerSystem } from './handlers/system';
import { registerSearch } from './handlers/search';
import { registerRecords } from './handlers/records';
import { registerFreeCommand } from './handlers/freeCommand';
import { registerHistory } from './handlers/history';

export type { HandlerDeps } from './handlers/context';

export function registerHandlers(routes: RouteTable, deps: HandlerDeps): void {
  const ctx = createHandlerContext(deps);
  const { inFlight, getWin } = ctx;

  // Cancel all in-flight commands on window close/dispose.
  const win = getWin();
  if (win && !win.isDestroyed()) {
    win.once('close', () => {
      for (const [, ac] of inFlight) {
        try { ac.abort(); } catch { /* ignore */ }
      }
      inFlight.clear();
    });
  }

  registerSystem(routes, ctx);
  registerSearch(routes, ctx);
  registerRecords(routes, ctx);
  registerFreeCommand(routes, ctx);
  registerHistory(routes, ctx);
}

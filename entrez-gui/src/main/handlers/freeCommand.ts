/** Free Command handlers: preview, run and command cancel. */
import type { RouteTable } from '../ipc';
import { IPC_REQUEST_CHANNELS } from '../../shared/ipc';
import type { BinaryName } from '../../shared/app';
import { parseFreeCommand } from '../../core/freeCommand/parser';
import { parseEntrezText } from '../../core/parser/xml';
import type { FreeCommandPreviewPayload, FreeCommandRunPayload, FreeCommandRunResult } from '../../shared/free-command';
import { limitsFor, makeExecution, runChecked } from './execution';
import { setHandler, type HandlerContext } from './context';

export function registerFreeCommand(routes: RouteTable, ctx: HandlerContext): void {
  const { deps, inFlight, emitProgress, cacheResult } = ctx;

  // --- free preview/run ---
  setHandler(routes, IPC_REQUEST_CHANNELS.FREE_PREVIEW, async (payload) => {
    const p = payload as FreeCommandPreviewPayload;
    return parseFreeCommand(p.text);
  });

  setHandler(routes, IPC_REQUEST_CHANNELS.FREE_RUN, async (payload, request) => {
    const p = payload as FreeCommandRunPayload;
    const settings = deps.getSettings();
    const preview = parseFreeCommand(p.text);
    if (p.dryRun) {
      const result: FreeCommandRunResult = { requestId: request.requestId, warnings: preview.warnings, dryRun: true, preview };
      return result;
    }
    const plan = { stages: preview.stages.map((s) => ({ tool: s.tool as BinaryName, argv: s.argv })), display: preview.display };
    const started = Date.now();
    emitProgress(request.requestId, 'validating', 'Validating request');
    const { run, raw: redactedRaw } = await runChecked(ctx, request.requestId, plan, limitsFor(p, settings));
    emitProgress(request.requestId, 'parsing', 'Parsing output');
    const parser = parseEntrezText(redactedRaw.stdout, undefined, settings.maxRows);
    const result: FreeCommandRunResult = {
      requestId: request.requestId,
      warnings: [...preview.warnings, ...parser.warnings].slice(0, 32),
      execution: makeExecution(started, run, redactedRaw.stdout.length, redactedRaw.stderr.length),
      raw: redactedRaw,
      preview, // same validated preview as dry-run
      dryRun: false,
      parser,
    };
    cacheResult(request.requestId, redactedRaw, result, 'text');
    emitProgress(request.requestId, 'done', 'Done');
    return result;
  });

  // --- command cancel ---
  setHandler(routes, IPC_REQUEST_CHANNELS.COMMAND_CANCEL, async (payload) => {
    const p = payload as { targetRequestId: string };
    const ac = inFlight.get(p.targetRequestId);
    if (!ac) return { cancelled: false };
    ac.abort();
    return { cancelled: true };
  });
}

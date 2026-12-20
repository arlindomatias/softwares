/** Free Command handlers: preview, run and command cancel. */
import type { RouteTable } from '../ipc';
import { IPC_REQUEST_CHANNELS } from '../../shared/ipc';
import type { BinaryName } from '../../shared/app';
import { parseFreeCommand } from '../../core/freeCommand/parser';
import { parseEntrezText } from '../../core/parser/xml';
import type { FreeCommandPreviewPayload, FreeCommandRunPayload, FreeCommandRunResult } from '../../shared/free-command';
import { failFromRun, makeExecution, rawFromRun, runPlan, successRun } from './execution';
import type { HandlerContext } from './context';

export function registerFreeCommand(routes: RouteTable, ctx: HandlerContext): void {
  const { deps, inFlight, emitProgress, redactText, redactDeep, cacheResult } = ctx;

  // --- free preview/run ---
  routes.set(IPC_REQUEST_CHANNELS.FREE_PREVIEW, {
    channel: IPC_REQUEST_CHANNELS.FREE_PREVIEW,
    schema: routes.get(IPC_REQUEST_CHANNELS.FREE_PREVIEW)!.schema,
    handler: async (payload) => {
      const p = payload as FreeCommandPreviewPayload;
      return parseFreeCommand(p.text);
    },
  });

  routes.set(IPC_REQUEST_CHANNELS.FREE_RUN, {
    channel: IPC_REQUEST_CHANNELS.FREE_RUN,
    schema: routes.get(IPC_REQUEST_CHANNELS.FREE_RUN)!.schema,
    handler: async (payload, request) => {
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
      const out = await runPlan(ctx, request.requestId, plan, p.timeoutMs ?? settings.timeoutMs, p.stdoutLimitBytes ?? settings.stdoutLimitBytes, p.stderrLimitBytes ?? settings.stderrLimitBytes);
      if ('error' in out) { emitProgress(request.requestId, 'error', 'Command failed'); throw Object.assign(new Error(out.error.message), { normalized: await redactDeep(out.error) }); }
      const { run } = out;
      const raw = rawFromRun(run, p.stdoutLimitBytes ?? settings.stdoutLimitBytes, p.stderrLimitBytes ?? settings.stderrLimitBytes);
      const redactedRaw = { ...raw, stdout: await redactText(raw.stdout), stderr: await redactText(raw.stderr) };
      if (!successRun(run)) await failFromRun(ctx, request.requestId, run, p.stdoutLimitBytes ?? settings.stdoutLimitBytes, p.stderrLimitBytes ?? settings.stderrLimitBytes);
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
    },
  });

  // --- command cancel ---
  routes.set(IPC_REQUEST_CHANNELS.COMMAND_CANCEL, {
    channel: IPC_REQUEST_CHANNELS.COMMAND_CANCEL,
    schema: routes.get(IPC_REQUEST_CHANNELS.COMMAND_CANCEL)!.schema,
    handler: async (payload) => {
      const p = payload as { targetRequestId: string };
      const ac = inFlight.get(p.targetRequestId);
      if (!ac) return { cancelled: false };
      ac.abort();
      return { cancelled: true };
    },
  });
}

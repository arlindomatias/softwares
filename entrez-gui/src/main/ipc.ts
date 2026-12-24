// src/main/ipc.ts
// Main-process IPC routing with the ordered pipeline from
// docs/architecture.md section 4.4: sender check, envelope validation,
// per-route payload validation, domain call, and normalized result.

import type { IpcMain } from 'electron';
import type { IpcRequestChannel } from '../shared/ipc';
import { parseIpcEnvelope, isAllowedSender, validatePayload } from '../core/ipc/validate';
import { normalizeError } from '../core/redaction';
import type { NormalizedError, IpcResult, IpcRequest } from '../shared/errors';
import type { z } from 'zod';

export interface AllowedSenderInfo {
  webContentsId?: number;
  url?: string;
}

export interface RouteDef {
  channel: IpcRequestChannel;
  schema: z.ZodTypeAny;
  handler?: (payload: unknown, request: IpcRequest<unknown>) => Promise<unknown>;
}

export type RouteTable = Map<IpcRequestChannel, RouteDef>;

export interface IpcInstallOptions {
  routes: RouteTable;
  allowedSender: AllowedSenderInfo;
}

const originOf = (url: string | undefined): string | null => {
  if (!url) return null;
  try {
    const u = new URL(url);
    if (u.origin && u.origin !== 'null') return u.origin;
    // Non-special schemes (like app://) have opaque origin "null"; fall back to protocol+host.
    return `${u.protocol}//${u.host}`;
  } catch {
    return null;
  }
};

const notFound = (channel: IpcRequestChannel, correlationId: string): NormalizedError => ({
  code: 'NOT_FOUND',
  message: `route ${channel} is not implemented`,
  stage: 'unknown',
  retryable: false,
  correlationId,
});

export async function handleMessage(
  channel: IpcRequestChannel,
  envelope: IpcRequest<unknown>,
  routes: RouteTable,
): Promise<IpcResult<unknown>> {
  const route = routes.get(channel);
  if (!route) {
    return { ok: false, error: notFound(channel, envelope.requestId) };
  }
  const payloadResult = validatePayload(route.schema, envelope.payload);
  if (!payloadResult.ok) {
    return {
      ok: false,
      error: normalizeError(new Error(payloadResult.message), {
        stage: 'validation',
        code: 'VALIDATION_ERROR',
        correlationId: envelope.requestId,
      }),
    };
  }
  if (!route.handler) {
    return { ok: false, error: notFound(channel, envelope.requestId) };
  }
  try {
    const data = await route.handler(payloadResult.data, envelope);
    return { ok: true, data };
  } catch (err) {
    return {
      ok: false,
      error: normalizeError(err, { stage: 'unknown', correlationId: envelope.requestId }),
    };
  }
}

function senderFrameFromEvent(event: unknown): { webContentsId?: number; url?: string; isMainFrame: boolean } {
  if (event === null || typeof event !== 'object') return { isMainFrame: false };
  const e = event as {
    sender?: { id?: number; getURL?: () => string; mainFrame?: unknown };
    senderFrame?: { url?: string } | null;
  };
  if (!e.sender) return { isMainFrame: false };
  const senderFrame = e.senderFrame ?? null;
  const mainFrame = e.sender.mainFrame ?? null;
  // Reject when the sending frame is missing or is not the owned window's main frame.
  const isMainFrame = senderFrame !== null && mainFrame !== null && senderFrame === mainFrame;
  // Prefer the actual sender frame URL; fall back to webContents URL only when unavailable.
  const frameUrl = typeof senderFrame?.url === 'string' ? senderFrame.url : undefined;
  const senderUrl = typeof e.sender.getURL === 'function' ? e.sender.getURL() : undefined;
  return {
    webContentsId: e.sender.id,
    url: frameUrl ?? senderUrl,
    isMainFrame,
  };
}

export function installIpc(main: Pick<IpcMain, 'handle'>, options: IpcInstallOptions): void {
  const { routes, allowedSender } = options;
  const allowedOrigins = [originOf(allowedSender.url)].filter((v): v is string => v !== null);
  for (const [channel] of routes) {
    main.handle(channel, async (event: unknown, request: unknown) => {
      const frame = senderFrameFromEvent(event);
      if (!isAllowedSender(frame, { webContentsId: allowedSender.webContentsId, allowedOrigins })) {
        return {
          ok: false,
          error: {
            code: 'IPC_REJECTED',
            message: 'sender is not the owned main frame',
            stage: 'ipc',
            retryable: false,
            correlationId: 'unknown',
          } satisfies NormalizedError,
        } satisfies IpcResult<never>;
      }
      const envelope = parseIpcEnvelope(request);
      if (!envelope.ok) {
        return {
          ok: false,
          error: {
            code: 'VALIDATION_ERROR',
            message: envelope.message,
            stage: 'validation',
            retryable: false,
            correlationId: 'unknown',
          } satisfies NormalizedError,
        } satisfies IpcResult<never>;
      }
      return handleMessage(channel, envelope.value, routes);
    });
  }
}

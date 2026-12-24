// src/core/ipc/validate.ts
// Pure validation helpers for the main-process IPC pipeline: envelope
// validation and sender-frame checks. No Electron imports.

import type { z } from 'zod';
import { IpcRequestEnvelopeSchema } from '../../shared/schemas';
import type { IpcRequest } from '../../shared/errors';

export interface EnvelopeParseOk {
  ok: true;
  value: IpcRequest<unknown>;
}

export interface EnvelopeParseFail {
  ok: false;
  message: string;
}

export type EnvelopeParseResult = EnvelopeParseOk | EnvelopeParseFail;

export function parseIpcEnvelope(value: unknown): EnvelopeParseResult {
  const parsed = IpcRequestEnvelopeSchema.safeParse(value);
  if (!parsed.success) {
    return { ok: false, message: 'invalid IpcRequest envelope' };
  }
  return { ok: true, value: parsed.data as IpcRequest<unknown> };
}

export interface SenderFrameInfo {
  webContentsId?: number;
  url?: string;
  // True only when the message comes from the owned window's main frame.
  // Subframes and missing frame info are rejected (fail closed).
  isMainFrame?: boolean;
}

export interface AllowedSender {
  webContentsId?: number;
  allowedOrigins: string[];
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

export function isAllowedSender(frame: unknown, allowed: AllowedSender): boolean {
  if (frame === null || typeof frame !== 'object') return false;
  const f = frame as SenderFrameInfo;
  if (f.isMainFrame !== true) return false;
  if (allowed.webContentsId !== undefined && f.webContentsId !== allowed.webContentsId) return false;
  const origin = originOf(f.url);
  if (!origin) return false;
  return allowed.allowedOrigins.includes(origin);
}

// Schema-driven payload validation used by the dispatch table.
export function validatePayload<S extends z.ZodTypeAny>(
  schema: S,
  payload: unknown,
): { ok: true; data: z.infer<S> } | { ok: false; message: string } {
  const result = schema.safeParse(payload);
  if (!result.success) return { ok: false, message: 'payload failed schema validation' };
  return { ok: true, data: result.data };
}

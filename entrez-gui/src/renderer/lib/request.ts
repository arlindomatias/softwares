// src/renderer/lib/request.ts
// Builds typed IpcRequest envelopes for the window.entrezGui bridge.

import type { IpcRequest } from '../../shared/errors';
import { LIMITS } from '../../shared/limits';

let requestCounter = 0;

/**
 * Generates a unique request id matching PATTERNS.REQUEST_ID
 * (8..64 characters of [A-Za-z0-9_-]). Uniqueness only; not a security token.
 */
export function makeRequestId(): string {
  requestCounter += 1;
  const time = Date.now().toString(36);
  const seq = requestCounter.toString(36);
  const random = Math.random().toString(36).slice(2, 10);
  return `req_${time}_${seq}_${random}`;
}

/** Wraps a payload in the versioned request envelope expected by main. */
export function envelope<P>(payload: P): IpcRequest<P> {
  return { apiVersion: LIMITS.API_VERSION, requestId: makeRequestId(), payload };
}

// src/renderer/hooks/useCommandRun.ts
// Shared execution state machine for every command view: builds a unique
// request envelope, tracks loading/data/error/progress, supports cancel via
// the typed bridge, and cleans up its progress subscription on unmount.

import { useCallback, useEffect, useRef, useState } from 'react';
import type { CommandProgress } from '../../shared/app';
import type { IpcRequest, IpcResult, NormalizedError } from '../../shared/errors';
import { envelope } from '../lib/request';

export interface CommandRunState<TRes> {
  loading: boolean;
  data: TRes | null;
  error: NormalizedError | null;
  progress: CommandProgress | null;
}

export interface CommandRun<TReq, TRes> extends CommandRunState<TRes> {
  execute: (payload: TReq) => Promise<IpcResult<TRes>>;
  cancel: () => Promise<void>;
  reset: () => void;
}

const IDLE: CommandRunState<never> = {
  loading: false,
  data: null,
  error: null,
  progress: null,
};

/**
 * Normalizes an unexpected bridge-level throw into the contract error shape.
 * Preload rejects are not part of the contract; this keeps the UI resilient.
 */
function thrownToNormalized(err: unknown): NormalizedError {
  const message = err instanceof Error ? err.message : 'Unexpected renderer error.';
  return {
    code: 'INTERNAL_ERROR',
    message: message.slice(0, 512),
    stage: 'unknown',
    retryable: false,
    correlationId: 'renderer-thrown-error',
  };
}

function isIpcResult<T>(value: unknown): value is IpcResult<T> {
  if (typeof value !== 'object' || value === null) return false;
  const candidate = value as { ok?: unknown };
  if (candidate.ok === true) return 'data' in value;
  if (candidate.ok === false) return 'error' in value;
  return false;
}

export function useCommandRun<TReq, TRes>(
  run: (req: IpcRequest<TReq>) => Promise<IpcResult<TRes>>,
): CommandRun<TReq, TRes> {
  const [state, setState] = useState<CommandRunState<TRes>>({ ...IDLE } as CommandRunState<TRes>);
  const requestIdRef = useRef<string | null>(null);

  // One progress subscription per view; unsubscribed on unmount.
  useEffect(() => {
    const unsubscribe = window.entrezGui.events.onProgress((event) => {
      if (event.requestId === requestIdRef.current) {
        setState((prev) => ({ ...prev, progress: event }));
      }
    });
    return unsubscribe;
  }, []);

  const execute = useCallback(
    async (payload: TReq): Promise<IpcResult<TRes>> => {
      const req = envelope(payload);
      requestIdRef.current = req.requestId;
      setState({ loading: true, data: null, error: null, progress: null });
      let result: IpcResult<TRes>;
      try {
        const raw: unknown = await run(req);
        if (!isIpcResult<TRes>(raw)) {
          throw new Error('The bridge returned an invalid response.');
        }
        result = raw;
      } catch (err) {
        result = { ok: false, error: thrownToNormalized(err) };
      }
      setState({
        loading: false,
        data: result.ok ? result.data : null,
        error: result.ok ? null : result.error,
        progress: null,
      });
      return result;
    },
    [run],
  );

  const cancel = useCallback(async (): Promise<void> => {
    const target = requestIdRef.current;
    if (!target) return;
    try {
      await window.entrezGui.commands.cancel(envelope({ targetRequestId: target }));
    } catch {
      // Cancellation is best-effort; the run promise still resolves.
    }
  }, []);

  const reset = useCallback(() => {
    requestIdRef.current = null;
    setState({ ...IDLE } as CommandRunState<TRes>);
  }, []);

  return { ...state, execute, cancel, reset };
}

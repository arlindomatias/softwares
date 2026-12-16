// src/core/freeCommand/validate.ts
// Backward-compatible Stage 1 entry point. Stage 2 full parser lives in parser.ts.

export { FreeCommandValidationError, assertSafeFreeCommandText, parseFreeCommand, tokenizeFreeCommand, FREE_COMMAND_OPTION_ALLOWLIST } from './parser';
export type { ParseFreeCommandOptions } from './parser';

import { BINARY_TOOLS } from '../discovery/binaryDiscovery';
import type { BinaryName } from '../../shared/app';

export function isBinaryName(value: string): value is BinaryName {
  return (BINARY_TOOLS as readonly string[]).includes(value);
}


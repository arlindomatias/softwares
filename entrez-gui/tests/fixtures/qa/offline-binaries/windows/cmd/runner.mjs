#!/usr/bin/env node
// Shared runner for Windows cmd wrappers.
// Reads scenario descriptors from tests/fixtures/qa/scenarios/*.json
// selected via ENTREZ_QA_SCENARIO env var or argv[1] (tool name).
// Emits fixture bytes, stderr, exit codes, and sleep delays for timeout/cancel.

import { readFileSync, existsSync } from 'node:fs';
import { join } from 'node:path';
import process from 'node:process';

const scenarioName = process.env.ENTREZ_QA_SCENARIO || process.argv[2] || 'success';
const tool = process.argv[3] || 'esearch';

const scenariosDir = join(process.cwd(), 'tests', 'fixtures', 'qa', 'scenarios');
const scenarioFile = existsSync(join(scenariosDir, `${scenarioName}.json`))
  ? join(scenariosDir, `${scenarioName}.json`)
  : null;

if (!scenarioFile) {
  process.stderr.write(`Scenario '${scenarioName}' not found in ${scenariosDir}\n`);
  process.exit(1);
}

let scenario;
try {
  scenario = JSON.parse(readFileSync(scenarioFile, 'utf8'));
} catch (error) {
  process.stderr.write(`Failed to load scenario ${scenarioName} for tool ${tool}: ${String(error)}\n`);
  process.exit(1);
}

process.stdout.write(scenario.stdout ?? '');
process.stderr.write(scenario.stderr ?? '');

const delayMs = scenario.delayMs ?? 0;
const sleepMs = scenario.sleepMs ?? 0;
const totalWait = delayMs + sleepMs;
if (totalWait > 0) {
  const start = Date.now();
  while (Date.now() - start < totalWait) {
    // Busy wait; the test harness kills the process for cancel/timeout cases.
  }
}

process.exit(scenario.exitCode ?? 0);

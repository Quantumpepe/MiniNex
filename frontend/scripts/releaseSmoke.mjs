// Operator-only GET checks. This script cannot merge, deploy, sign or trade.
import {pathToFileURL} from 'node:url';
import {parseOtaRelease} from '../src/otaRelease.js';

const BASE = 'https://mininex-backend.onrender.com';
const SHA = /^[a-f0-9]{40}$/;

export async function checkRelease({backendCommit, otaCommit, nativeAbi, fetchImpl = fetch}) {
  if (!SHA.test(backendCommit || '') || !SHA.test(otaCommit || '') ||
      !/^[a-f0-9]{64}$/.test(nativeAbi || '')) throw new Error('Exact expected commits and native ABI required');
  const definitions = [
    ['backend_revision', '/health', async r => {
      const b = await r.json();
      return r.status === 200 && b.status === 'ok' && b.build_commit === backendCommit;
    }],
    ['ota_metadata', '/api/updates/latest', async r => {
      const candidate = parseOtaRelease(await r.json(), nativeAbi);
      return r.status === 200 && r.headers.get('x-mininex-ota-cache') === 'fresh' &&
        r.headers.get('cache-control') === 'no-store' && candidate?.sourceSha === otaCommit;
    }],
    ['live_history_auth', '/api/live/home-history', async r => r.status === 401],
    ['paper_history_auth', '/api/home/paper-trades', async r => r.status === 401],
  ];
  const checks = await Promise.all(definitions.map(async ([name, path, validate]) => {
    try {
      const response = await fetchImpl(BASE + path, {method: 'GET', credentials: 'omit',
        redirect: 'error', signal: AbortSignal.timeout(15000), headers: {Accept: 'application/json'}});
      return {name, passed: Boolean(await validate(response)), http_status: response.status};
    } catch {
      return {name, passed: false, reason: 'UNAVAILABLE_OR_INVALID_RESPONSE'};
    }
  }));
  return {status: checks.every(x => x.passed) ? 'READ_ONLY_CHECKS_PASSED' : 'CHECKS_FAILED',
    observed_at: new Date().toISOString(), backend_commit_expected: backendCommit,
    ota_commit_expected: otaCommit, checks, release_approved: false,
    device_execution_verified: false, onchain_execution_verified: false,
    zip_bytes_verified: false};
}

if (process.argv[1] && import.meta.url === pathToFileURL(process.argv[1]).href) {
  const [backendCommit, otaCommit, nativeAbi] = process.argv.slice(2);
  try {
    const result = await checkRelease({backendCommit, otaCommit, nativeAbi});
    console.log(JSON.stringify(result, null, 2));
    process.exitCode = result.status === 'READ_ONLY_CHECKS_PASSED' ? 0 : 1;
  } catch {
    console.error('Usage: node frontend/scripts/releaseSmoke.mjs <backend SHA> <OTA SHA> <native ABI>');
    process.exitCode = 2;
  }
}

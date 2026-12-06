import test from 'node:test';
import assert from 'node:assert/strict';
import {checkRelease} from '../scripts/releaseSmoke.mjs';

const backendCommit = 'a'.repeat(40), otaCommit = 'b'.repeat(40), nativeAbi = 'c'.repeat(64);
const checksum = 'd'.repeat(64), tag = 'mininex-ota-v0.8.1624';
const options = {backendCommit, otaCommit, nativeAbi};
function responses() {
  return [
    new Response(JSON.stringify({status: 'ok', build_commit: backendCommit})),
    new Response(JSON.stringify({tag_name: tag, draft: false, prerelease: false,
      target_commitish: otaCommit, published_at: '2026-12-06T10:50:11Z',
      body: `native-abi: ${nativeAbi}\nsource-commit: ${otaCommit}\nsha256: ${checksum}\n`,
      assets: [{name: 'mininex-web.zip', size: 1952385, digest: `sha256:${checksum}`,
        browser_download_url: `https://github.com/Quantumpepe/MiniNex/releases/download/${tag}/mininex-web.zip`}]}),
      {headers: {'x-mininex-ota-cache': 'fresh', 'cache-control': 'no-store'}}),
    new Response('', {status: 401}), new Response('', {status: 401}),
  ];
}
test('checks exact separate revisions and auth without credentials or mutations', async () => {
  const queue = responses(), calls = [];
  const result = await checkRelease({...options, fetchImpl: async (url, init) => {
    calls.push([url, init]); return queue.shift();
  }});
  assert.equal(result.status, 'READ_ONLY_CHECKS_PASSED');
  assert.equal(result.release_approved, false);
  assert.equal(result.onchain_execution_verified, false);
  assert.equal(result.zip_bytes_verified, false);
  assert.equal(calls.length, 4);
  for (const [url, init] of calls) {
    assert.ok(url.startsWith('https://mininex-backend.onrender.com/'));
    assert.equal(init.method, 'GET'); assert.equal(init.credentials, 'omit');
    assert.equal(init.redirect, 'error'); assert.ok(init.signal);
    assert.equal(init.headers.Authorization, undefined); assert.equal(init.body, undefined);
  }
});
for (const index of [0, 1, 2, 3]) test(`failed check ${index} prevents a passing report`, async () => {
  const queue = responses(); queue[index] = new Response('{}', {status: 200});
  const result = await checkRelease({...options, fetchImpl: async () => queue.shift()});
  assert.equal(result.status, 'CHECKS_FAILED');
  assert.equal(result.checks[index].passed, false);
});
test('provider failure is reported without leaking exception text', async () => {
  const result = await checkRelease({...options, fetchImpl: async () => { throw new Error('secret detail'); }});
  assert.equal(result.status, 'CHECKS_FAILED');
  assert.ok(!JSON.stringify(result).includes('secret detail'));
});
test('missing expectations fail before network calls', async () => {
  let calls = 0;
  await assert.rejects(checkRelease({...options, backendCommit: 'main', fetchImpl: () => calls++}));
  assert.equal(calls, 0);
});

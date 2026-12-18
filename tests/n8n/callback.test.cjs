const { test } = require('node:test');
const assert = require('node:assert/strict');
const crypto = require('node:crypto');
const { signedResult } = require('../../n8n/code/callback.cjs');

test('callback signature binds the exact serialized report and analysis ID', () => {
  const environment = { N8N_CALLBACK_SECRET: crypto.randomBytes(32).toString('hex') };
  const request = { analysis_id: crypto.randomUUID(), callback_url: 'http://api:8000/internal/n8n/callback/test' };
  const result = signedResult(request, { valid: true, report_json: { summary: 'A café' } }, [], environment, 42);
  const expected = 'sha256=' + crypto.createHmac('sha256', environment.N8N_CALLBACK_SECRET).update(result.callback_body, 'utf8').digest('hex');
  assert.equal(result.signature, expected);
  assert.equal(JSON.parse(result.callback_body).analysis_id, request.analysis_id);
  assert.equal(JSON.stringify(result).includes(environment.N8N_CALLBACK_SECRET), false);
});

test('failure payloads use safe codes and omit report/provider errors', () => {
  const environment = { N8N_CALLBACK_SECRET: crypto.randomBytes(32).toString('hex') };
  const request = { analysis_id: crypto.randomUUID(), callback_url: 'http://api:8000' };
  const result = signedResult(request, { valid: false, error_code: 'private upstream text', raw: 'private' }, [], environment, 1);
  const payload = JSON.parse(result.callback_body);
  assert.equal(payload.error_code, 'n8n_failed');
  assert.equal(payload.status, 'failed');
  assert.equal(payload.report_json, undefined);
  assert.equal(result.callback_body.includes('private'), false);
  assert.throws(() => signedResult(request, {}, [], {}, 1));
});

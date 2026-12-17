const { test } = require('node:test');
const assert = require('node:assert/strict');
const crypto = require('node:crypto');
const { publicWebsite, authenticateInput, researchDomains } = require('../../n8n/code/input.cjs');

function fixture() {
  const shared = crypto.randomBytes(32).toString('hex');
  const id = crypto.randomUUID();
  return { environment: { N8N_WEBHOOK_TOKEN: shared }, item: {
    headers: { 'x-webhook-token': shared }, body: {
      analysis_id: id, company: { name: 'A', description: 'Research tools' },
      competitors: [{ name: 'B', website: 'https://b.example.com' }, { name: 'C', website: 'https://c.example.com' }],
      priorities: ['pricing'], callback_url: `http://api:8000/internal/n8n/callback/${id}`,
      customer_id: crypto.randomUUID(), recipient_email: 'private@example.com',
    },
  }};
}

test('authentication and allowlist keep credentials and recipients out of later nodes', () => {
  const { item, environment } = fixture();
  const result = authenticateInput(item, environment);
  assert.equal(result.response_code, 202);
  assert.equal(result.accepted, true);
  assert.equal(result.customer_id, undefined);
  assert.equal(result.recipient_email, undefined);
  assert.equal(JSON.stringify(result).includes(environment.N8N_WEBHOOK_TOKEN), false);
  assert.equal(researchDomains(result).length, 2);
});

test('bad authentication and callback targets fail closed', () => {
  const { item, environment } = fixture();
  assert.equal(authenticateInput(item, {}).response_code, 401);
  assert.equal(authenticateInput({ ...item, headers: {} }, environment).response_code, 401);
  item.body.callback_url = 'https://attacker.example.com/';
  assert.equal(authenticateInput(item, environment).response_code, 400);
});

test('website syntax rejects internal hosts, IP literals, credentials and nonstandard ports', () => {
  for (const url of ['file:///etc/passwd', 'http://api', 'http://api.', 'http://127.0.0.1', 'http://[::1]', 'http://metadata.internal', 'https://user:pass@example.com', 'http://example.com:5678']) {
    assert.throws(() => publicWebsite(url));
  }
  assert.equal(publicWebsite('https://example.com/path#anchor').href, 'https://example.com/path');
});

test('invalid research shapes cannot bypass backend validation', () => {
  for (const update of [
    { analysis_id: 'bad' }, { company: { name: 'A' } }, { company: { name: '' } },
    { competitors: [] }, { competitors: [{ name: 'B' }, { name: 'C' }] },
    { priorities: ['unsupported'] }, { company: { name: 'A', description: '' } },
  ]) {
    const { item, environment } = fixture();
    Object.assign(item.body, update);
    assert.equal(authenticateInput(item, environment).response_code, 400);
  }
});

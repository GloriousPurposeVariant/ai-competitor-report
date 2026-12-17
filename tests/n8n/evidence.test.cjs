const { test } = require('node:test');
const assert = require('node:assert/strict');
const { readablePages, evidenceBundle } = require('../../n8n/code/evidence.cjs');
const request = { company: { name: 'A' }, competitors: [{ name: 'B' }, { name: 'C' }], priorities: [] };
const timestamp = '2026-12-17T12:00:00Z';

test('only successful readable pages reach HTML extraction', () => {
  const responses = [
    { statusCode: 200, headers: { 'content-type': 'text/html' }, data: '<body>public</body>' },
    { statusCode: 403, headers: { 'content-type': 'text/html' }, data: 'blocked' },
    { statusCode: 302, headers: { location: 'http://api:8000' }, data: '' },
    { statusCode: 200, headers: { 'content-type': 'application/pdf' }, data: 'binary' },
    { error: 'private internal error' },
  ];
  const planned = responses.map((_, index) => ({ slot: 0, name: 'A', url: `https://a.example.com/${index}` }));
  const result = readablePages(responses, planned, timestamp);
  assert.equal(result.pages.length, 1);
  assert.equal(result.pages[0].fetched_at, timestamp);
  assert.ok(result.limitations[0].includes('4 page(s)'));
  assert.equal(JSON.stringify(result).includes('private internal error'), false);
});

test('HTML and evidence caps bound each company separately', () => {
  const responses = Array.from({ length: 12 }, () => ({ statusCode: 200, headers: { 'content-type': 'text/html' }, data: 'x'.repeat(260000) }));
  const planned = responses.map((_, index) => ({ slot: Math.floor(index / 4), name: ['A', 'B', 'C'][Math.floor(index / 4)], url: `https://${['a', 'b', 'c'][Math.floor(index / 4)]}.example.com/${index}` }));
  const readable = readablePages(responses, planned, timestamp);
  assert.ok(readable.pages.every(page => page.html.length === 250000));
  const extracted = planned.map(() => ({ title: 'Page', text: 'e'.repeat(9000) }));
  const bundle = evidenceBundle(extracted, readable.pages, request, readable.limitations);
  assert.equal(bundle.has_evidence, true);
  assert.equal(bundle.sources.reduce((sum, source) => sum + source.snippet.length, 0), 18000);
  assert.ok(bundle.sources.every(source => source.snippet.length <= 2500));
});

test('empty and duplicate pages do not create evidence', () => {
  const pages = [0, 1, 2].map(() => ({ slot: 0, name: 'A', url: 'https://a.example.com/', fetched_at: timestamp }));
  const bundle = evidenceBundle([{ text: '' }, { text: 'public', title: 'A' }, { text: 'duplicate' }], pages, request);
  assert.equal(bundle.sources.length, 1);
  assert.ok(bundle.limitations.some(value => value.includes('B: no readable')));
  assert.equal(evidenceBundle([], [], request).has_evidence, false);
});

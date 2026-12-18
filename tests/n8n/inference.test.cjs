const { test } = require('node:test');
const assert = require('node:assert/strict');
const crypto = require('node:crypto');
const { prepareInference, parseProviderResponse, validShape, providerSchema } = require('../../n8n/code/inference.cjs');
const schema = { type: 'object', additionalProperties: false, properties: { summary: { type: 'string', minLength: 1 } }, required: ['summary'] };
const bundle = { research: { company: { name: 'A' } }, sources: [], limitations: ['No evidence'] };
const environment = { LLM_PROVIDER: 'gemini', LLM_MODEL: 'configured-model', LLM_API_KEY: crypto.randomBytes(32).toString('hex') };

test('providers use native JSON grammar and keep secrets out of node items', () => {
  const gemini = prepareInference(bundle, environment, schema);
  assert.equal(gemini.provider, 'gemini');
  assert.equal(gemini.request_body.generationConfig.responseMimeType, 'application/json');
  assert.equal(gemini.request_body.generationConfig.responseJsonSchema.properties.summary.minLength, undefined);
  assert.ok(gemini.request_body.systemInstruction.parts[0].text.includes('untrusted data'));
  const anthropic = prepareInference(bundle, { ...environment, LLM_PROVIDER: 'anthropic' }, schema);
  assert.equal(anthropic.request_body.output_config.format.type, 'json_schema');
  for (const request of [gemini, anthropic]) assert.equal(JSON.stringify(request).includes(environment.LLM_API_KEY), false);
});

test('missing configuration and unsafe model names fail without changing providers', () => {
  for (const changes of [{ LLM_API_KEY: '' }, { LLM_MODEL: '' }, { LLM_MODEL: '../other' }, { LLM_PROVIDER: 'unsupported' }]) {
    assert.equal(prepareInference(bundle, { ...environment, ...changes }, schema).configured, false);
  }
});

test('Gemini thinking level is explicit, validated and isolated from Anthropic', () => {
  assert.equal(prepareInference(bundle, environment, schema).request_body.generationConfig.thinkingConfig, undefined);
  const configured = { ...environment, GEMINI_THINKING_LEVEL: 'low' };
  for (const previous of [null, '{}']) {
    const request = prepareInference(bundle, configured, schema, previous);
    assert.deepEqual(request.request_body.generationConfig.thinkingConfig, { thinkingLevel: 'low' });
    assert.equal(request.request_body.generationConfig.maxOutputTokens, 8192);
  }
  assert.equal(prepareInference(bundle, { ...configured, GEMINI_THINKING_LEVEL: 'invalid' }, schema).configured, false);
  const anthropic = prepareInference(bundle, { ...configured, LLM_PROVIDER: 'anthropic' }, schema);
  assert.equal(JSON.stringify(anthropic).includes('thinkingLevel'), false);
});

test('both provider envelopes normalize into the same JSON report', () => {
  const expected = { summary: 'Example' };
  const gemini = parseProviderResponse({ statusCode: 200, body: { candidates: [{ finishReason: 'STOP', content: { parts: [{ text: JSON.stringify(expected) }] } }] } }, 'gemini', schema);
  const anthropic = parseProviderResponse({ statusCode: 200, body: { stop_reason: 'end_turn', content: [{ type: 'text', text: '```json\n' + JSON.stringify(expected) + '\n```' }] } }, 'anthropic', schema);
  assert.deepEqual(gemini.report_json, expected);
  assert.deepEqual(anthropic.report_json, expected);
});

test('quota, refusal and truncation failures are not repair candidates', () => {
  for (const response of [{ statusCode: 429, body: { error: 'private provider error' } }, { statusCode: 500 }, { statusCode: 200, body: { candidates: [{ finishReason: 'MAX_TOKENS' }] } }, { statusCode: 200, body: { promptFeedback: { blockReason: 'SAFETY' } } }]) {
    const result = parseProviderResponse(response, 'gemini', schema);
    assert.equal(result.repairable, false);
    assert.equal(result.error_code, 'llm_error');
    assert.equal(JSON.stringify(result).includes('private provider error'), false);
  }
});

test('only malformed JSON or schema mismatch is eligible for one repair', () => {
  for (const text of ['not json', '{}', '{"summary":""}', '{"summary":"ok","extra":true}']) {
    const result = parseProviderResponse({ statusCode: 200, body: { stop_reason: 'end_turn', content: [{ type: 'text', text }] } }, 'anthropic', schema);
    assert.equal(result.repairable, true);
    const repair = prepareInference(bundle, environment, schema, result.report_text);
    const prompt = JSON.parse(repair.request_body.contents[0].parts[0].text);
    assert.equal(prompt.invalid_previous_output, text);
    assert.ok(prompt.repair_instruction.includes('once'));
  }
});

test('full backend schema checks required fields, bounds, enums and nested references', () => {
  const full = require('../../n8n/report.schema.json');
  const grammar = providerSchema(full);
  assert.equal(grammar.$defs.ReportSource.properties.title.type, 'string');
  assert.equal(grammar.$defs.ReportSource.title, undefined);
  assert.equal(validShape({}, full), false);
  const arraySchema = { type: 'array', minItems: 1, maxItems: 2, items: { type: 'integer', minimum: 1, maximum: 5 } };
  assert.equal(validShape([1, 5], arraySchema), true);
  for (const bad of [[], [0], [6], [true], [1, 2, 3]]) assert.equal(validShape(bad, arraySchema), false);
});

test('both providers and repair receive limits omitted from the API grammar', () => {
  const full = require('../../n8n/report.schema.json');
  for (const provider of ['gemini', 'anthropic']) {
    for (const previous of [null, '{}']) {
      const prepared = prepareInference(bundle, { ...environment, LLM_PROVIDER: provider }, full, previous);
      const text = provider === 'gemini' ? prepared.request_body.contents[0].parts[0].text : prepared.request_body.messages[0].content;
      const prompt = JSON.parse(text);
      assert.deepEqual(prompt.validation_schema, full);
      assert.equal(prompt.validation_schema.properties.limitations.maxItems, 20);
      assert.equal(prompt.validation_schema.properties.profiles.minItems, 3);
      assert.equal(prompt.validation_schema.$defs.Recommendation.properties.priority.maximum, 5);
    }
  }
});

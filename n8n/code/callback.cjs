function signedResult(request, outcome, sources, environment, executionId) {
  const crypto = require('crypto');
  const key = environment.N8N_CALLBACK_SECRET;
  if (typeof key !== 'string' || key.length < 32) throw new Error('Callback signing is not configured');
  const payload = { analysis_id: request.analysis_id, n8n_execution_id: String(executionId) };
  if (outcome.valid) Object.assign(payload, { status: 'completed', report_json: outcome.report_json, sources });
  else {
    const accepted = ['llm_error', 'research_failed', 'n8n_failed', 'invalid_report'];
    Object.assign(payload, { status: 'failed', error_code: accepted.includes(outcome.error_code) ? outcome.error_code : 'n8n_failed' });
  }
  const body = JSON.stringify(payload);
  const signature = 'sha256=' + crypto.createHmac('sha256', key).update(body, 'utf8').digest('hex');
  return { callback_url: request.callback_url, callback_body: body, signature };
}

// Exports are removed when embedding these helpers into a Code node.
module.exports = { signedResult };

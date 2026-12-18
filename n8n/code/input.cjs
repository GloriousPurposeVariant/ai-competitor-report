// Pure helpers are embedded into the workflow's Code nodes by build_workflow.py.
function publicWebsite(value) {
  const { URL } = require('url');
  const url = new URL(value);
  const host = url.hostname.toLowerCase().replace(/\.$/, '');
  if (!['http:', 'https:'].includes(url.protocol) || url.username || url.password ||
      !host.includes('.') || host.includes(':') || /^[\d.]+$/.test(host) ||
      /\.(localhost|local|internal)$/.test(host) || (url.port && !['80', '443'].includes(url.port))) {
    throw new Error('Use a public HTTP(S) website with a standard port');
  }
  url.hash = '';
  return url;
}

function authenticateInput(item, environment) {
  const crypto = require('crypto');
  const supplied = item.headers?.['x-webhook-token'];
  const expected = environment.N8N_WEBHOOK_TOKEN;
  if (typeof supplied !== 'string' || typeof expected !== 'string' || expected.length < 32 ||
      Buffer.byteLength(supplied) !== Buffer.byteLength(expected) ||
      !crypto.timingSafeEqual(Buffer.from(supplied), Buffer.from(expected))) {
    return { accepted: false, response_code: 401 };
  }
  try {
    const body = item.body;
    if (!body || !/^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i.test(body.analysis_id)) {
      throw new Error('Invalid analysis ID');
    }
    const company = value => {
      if (!value || typeof value.name !== 'string' || !value.name.trim() || value.name.length > 200) {
        throw new Error('Invalid company');
      }
      const result = { name: value.name.trim(), website: null, description: null };
      if (value.website) result.website = publicWebsite(value.website).href;
      if (value.description != null) {
        if (typeof value.description !== 'string' || !value.description.trim() || value.description.length > 5000) {
          throw new Error('Invalid description');
        }
        result.description = value.description.trim();
      }
      return result;
    };
    const own = company(body.company);
    if (!own.website && !own.description) throw new Error('Missing company context');
    if (!Array.isArray(body.competitors) || body.competitors.length !== 2) throw new Error('Expected two competitors');
    const competitors = body.competitors.map(value => {
      const result = company(value);
      if (!result.website) throw new Error('Missing competitor website');
      return { name: result.name, website: result.website };
    });
    const priorities = body.priorities ?? [];
    if (!Array.isArray(priorities) || priorities.length > 4 ||
        priorities.some(value => !['pricing', 'features', 'positioning', 'target_customers'].includes(value))) {
      throw new Error('Invalid priorities');
    }
    const callback = `http://api:8000/internal/n8n/callback/${body.analysis_id}`;
    if (body.callback_url !== callback) throw new Error('Unexpected callback target');
    return { accepted: true, response_code: 202, analysis_id: body.analysis_id,
      company: own, competitors, priorities, callback_url: callback };
  } catch {
    return { accepted: false, response_code: 400 };
  }
}

function researchDomains(request) {
  return [request.company, ...request.competitors].flatMap((company, slot) => {
    if (!company.website) return [];
    const url = publicWebsite(company.website);
    return [{ slot, name: company.name, website: url.href, origin: url.origin,
      url: `${url.origin}/robots.txt` }];
  });
}

// Exports are removed when embedding these helpers into a Code node.
module.exports = { publicWebsite, authenticateInput, researchDomains };

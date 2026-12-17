function normalizedPath(value) {
  return value.replace(/[^\x00-\x7f]/gu, character => encodeURIComponent(character))
    .replace(/%[0-9a-f]{2}/gi, encoded => {
      const character = String.fromCharCode(parseInt(encoded.slice(1), 16));
      return /[a-z0-9._~-]/i.test(character) ? character : encoded.toUpperCase();
    });
}

function robotsPolicy(text, agent = 'CompetitorReportBot') {
  const groups = [];
  let group = null;
  for (const raw of text.split(/\r?\n/)) {
    const line = raw.split('#')[0].trim();
    const colon = line.indexOf(':');
    if (colon < 0) continue;
    const name = line.slice(0, colon).trim().toLowerCase();
    const value = line.slice(colon + 1).trim();
    if (name === 'user-agent') {
      if (!group || group.hasDirectives) {
        group = { agents: [], rules: [], delays: [], hasDirectives: false };
        groups.push(group);
      }
      group.agents.push(value.toLowerCase());
    } else if (group) {
      group.hasDirectives = true;
      if (['allow', 'disallow'].includes(name) && value.startsWith('/')) group.rules.push({ allow: name === 'allow', path: normalizedPath(value) });
      if (name === 'crawl-delay') {
        const seconds = Number(value);
        group.delays.push(Number.isFinite(seconds) && seconds >= 0 ? seconds : Infinity);
      }
    }
  }
  const ranked = groups.map(value => ({ ...value, rank: Math.max(-1, ...value.agents.map(name => name === '*' ? 0 : name && agent.toLowerCase().includes(name) ? name.length : -1)) }));
  const best = Math.max(-1, ...ranked.map(value => value.rank));
  const selected = ranked.filter(value => value.rank >= 0 && value.rank === best);
  return { rules: selected.flatMap(value => value.rules), delayMs: Math.max(1000, ...selected.flatMap(value => value.delays).map(seconds => Math.ceil(seconds * 1000))) };
}

function robotsAllows(policy, path) {
  const normalized = normalizedPath(path);
  let match = { length: -1, allow: true };
  for (const rule of policy.rules) {
    const end = rule.path.endsWith('$');
    const pattern = end ? rule.path.slice(0, -1) : rule.path;
    const expression = '^' + pattern.split('*').map(part => part.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')).join('.*') + (end ? '$' : '');
    if (!new RegExp(expression).test(normalized)) continue;
    const length = Buffer.byteLength(pattern.replaceAll('*', ''));
    if (length > match.length || (length === match.length && rule.allow)) match = { length, allow: rule.allow };
  }
  return match.allow;
}

function planResearch(responses, domains) {
  const { URL } = require('url');
  const pages = [], limitations = [];
  let delayMs = 1000;
  for (const [index, domain] of domains.entries()) {
    const response = responses[index] ?? {};
    const status = Number(response.statusCode);
    const body = response.data ?? response.body ?? '';
    let policy;
    if ([404, 410].includes(status)) policy = robotsPolicy('');
    else if (status >= 200 && status < 300 && typeof body === 'string' && body.length <= 64000 && !/<html[\s>]/i.test(body)) policy = robotsPolicy(body);
    else {
      limitations.push(`${domain.name}: robots.txt unavailable or blocked; website skipped.`);
      continue;
    }
    if (policy.delayMs > 5000) {
      limitations.push(`${domain.name}: requested crawl delay exceeds this bounded research run; website skipped.`);
      continue;
    }
    delayMs = Math.max(delayMs, policy.delayMs);
    const urls = [...new Set([domain.website, ...['/pricing', '/features', '/product', '/customers', '/about', '/blog'].map(path => new URL(path, domain.origin).href)])];
    for (const url of urls) {
      const target = new URL(url);
      if (robotsAllows(policy, target.pathname + target.search)) pages.push({ slot: domain.slot, name: domain.name, url });
      else limitations.push(`${domain.name}: robots.txt disallows ${target.pathname}; skipped.`);
    }
  }
  return { pages, limitations: limitations.slice(0, 18), delayMs };
}

// Exports are removed when embedding these helpers into a Code node.
module.exports = { normalizedPath, robotsPolicy, robotsAllows, planResearch };

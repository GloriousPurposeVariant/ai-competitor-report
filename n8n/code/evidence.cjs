function readablePages(responses, plannedPages, timestamp = new Date().toISOString()) {
  const pages = [], limitations = [], skipped = new Map();
  for (const [index, planned] of plannedPages.entries()) {
    const response = responses[index] ?? {};
    const status = Number(response.statusCode);
    const body = response.data ?? response.body;
    const contentType = String(response.headers?.['content-type'] ?? '').toLowerCase();
    if (!(status >= 200 && status < 300) || typeof body !== 'string' ||
        !/(text\/html|application\/xhtml\+xml|text\/plain|application\/(rss|atom)\+xml|text\/xml|application\/xml)/.test(contentType)) {
      skipped.set(planned.name, (skipped.get(planned.name) ?? 0) + 1);
      continue;
    }
    if (body.length > 250000) limitations.push(`${planned.name}: large page HTML was truncated before extraction.`);
    pages.push({ ...planned, html: body.slice(0, 250000), fetched_at: timestamp });
  }
  for (const [name, count] of skipped) limitations.push(`${name}: ${count} page(s) were unavailable, blocked, redirected or unsupported.`);
  return { pages, limitations };
}

function evidenceBundle(extracted, pages, request, previousLimitations = []) {
  const sources = [], budgets = [6000, 6000, 6000], seen = new Set();
  const limitations = [...previousLimitations];
  for (const [index, page] of pages.entries()) {
    const result = extracted[index] ?? {};
    const text = String(result.text ?? '').replace(/\s+/g, ' ').trim();
    const size = Math.min(2500, budgets[page.slot]);
    if (!text || size <= 0 || seen.has(page.url)) continue;
    const snippet = text.slice(0, size);
    budgets[page.slot] -= snippet.length;
    seen.add(page.url);
    sources.push({ url: page.url, title: String(result.title || page.name).replace(/\s+/g, ' ').trim().slice(0, 500), fetched_at: page.fetched_at, snippet });
  }
  for (const [slot, company] of [request.company, ...request.competitors].entries()) {
    if (budgets[slot] === 6000) limitations.push(`${company.name}: no readable allowed website evidence was collected.`);
  }
  limitations.push('Research uses a small set of public pages and capped excerpts; JavaScript-only content, logins, paywalls and redirects are not followed.');
  limitations.push('User descriptions are unverified context. Source URL membership does not prove that a claim is supported by its text.');
  return { has_evidence: sources.length > 0, sources,
    research: { company: request.company, competitors: request.competitors, priorities: request.priorities },
    limitations: [...new Set(limitations)].slice(-18) };
}

// Exports are removed when embedding these helpers into a Code node.
module.exports = { readablePages, evidenceBundle };

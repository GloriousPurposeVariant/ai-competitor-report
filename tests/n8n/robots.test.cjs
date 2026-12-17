const { test } = require('node:test');
const assert = require('node:assert/strict');
const { robotsPolicy, robotsAllows, planResearch } = require('../../n8n/code/robots.cjs');
const domains = [{ slot: 0, name: 'A', website: 'https://a.example.com/', origin: 'https://a.example.com' }];

test('longest matching rule wins and Allow wins a tie', () => {
  const policy = robotsPolicy('User-agent: *\nDisallow: /\nAllow: /pricing\nDisallow: /pricing/private\nAllow: /pricing/private/public');
  assert.equal(robotsAllows(policy, '/'), false);
  assert.equal(robotsAllows(policy, '/pricing'), true);
  assert.equal(robotsAllows(policy, '/pricing/private/x'), false);
  assert.equal(robotsAllows(policy, '/pricing/private/public'), true);
  assert.equal(robotsAllows(robotsPolicy('User-agent: *\nDisallow: /x\nAllow: /x'), '/x'), true);
});

test('specific agent groups merge and override wildcard groups', () => {
  const policy = robotsPolicy('User-agent: *\nDisallow: /\nUser-agent: CompetitorReportBot\nDisallow: /private\nUser-agent: competitorreportbot\nAllow: /private/public\nCrawl-delay: 2');
  assert.equal(robotsAllows(policy, '/'), true);
  assert.equal(robotsAllows(policy, '/private'), false);
  assert.equal(robotsAllows(policy, '/private/public'), true);
  assert.equal(policy.delayMs, 2000);
});

test('wildcards, end anchors and percent normalization are honored', () => {
  const policy = robotsPolicy('User-agent: *\nDisallow: /*?secret=*\nDisallow: /exact$\nDisallow: /~private');
  assert.equal(robotsAllows(policy, '/pricing?secret=x'), false);
  assert.equal(robotsAllows(policy, '/exact'), false);
  assert.equal(robotsAllows(policy, '/exact/more'), true);
  assert.equal(robotsAllows(policy, '/%7eprivate'), false);
});

test('blocked, failed, redirected and oversized robots responses skip the site', () => {
  for (const response of [{ statusCode: 403 }, { statusCode: 429 }, { statusCode: 500 }, { statusCode: 302 }, { error: 'unreachable' }, { statusCode: 200, data: '<html>blocked</html>' }, { statusCode: 200, data: 'x'.repeat(64001) }]) {
    const planned = planResearch([response], domains);
    assert.equal(planned.pages.length, 0);
    assert.ok(planned.limitations.length);
  }
});

test('missing robots allows bounded common paths and long crawl delay skips safely', () => {
  assert.equal(planResearch([{ statusCode: 404 }], domains).pages.length, 7);
  assert.equal(planResearch([{ statusCode: 200, data: 'User-agent: *\nCrawl-delay: 30' }], domains).pages.length, 0);
  const planned = planResearch([{ statusCode: 200, data: 'User-agent: *\nDisallow: /\nAllow: /pricing' }], domains);
  assert.equal(planned.pages.length, 1);
  assert.equal(planned.pages[0].url, 'https://a.example.com/pricing');
});

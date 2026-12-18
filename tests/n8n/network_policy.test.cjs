const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const { createRequire } = require('node:module');

// Exercise the installed, pinned n8n guard with our actual Compose block list.
const n8nRequire = createRequire('/usr/local/lib/node_modules/n8n/package.json');
const { SSRF_DEFAULT_BLOCKED_IP_RANGES } = n8nRequire('@n8n/config');
const { SsrfProtectionService } = n8nRequire('@n8n/backend-network');
const compose = fs.readFileSync('docker-compose.yml', 'utf8');
const configured = compose.match(/N8N_SSRF_BLOCKED_IP_RANGES: (.+)/)[1].trim();
assert.ok(configured.split(',').includes('default'));
const warnings = [];
const guard = new SsrfProtectionService({
  blockedIpRanges: configured.split(',').flatMap(value => value === 'default' ? SSRF_DEFAULT_BLOCKED_IP_RANGES : [value]),
  allowedIpRanges: [], allowedHostnames: ['api'], blockedHostnames: [],
}, { lookup: async () => [] }, { scoped: () => ({ warn: message => warnings.push(message) }) });

test('public IPv4, IPv6 and mapped public IPv4 remain reachable', () => {
  assert.deepEqual(warnings, []);
  for (const address of ['1.1.1.1', '8.8.8.8', '::ffff:1.1.1.1', '2606:4700:4700::1111']) {
    assert.equal(guard.validateIp(address).ok, true, address);
  }
});

test('private, metadata, multicast and reserved destinations stay blocked', () => {
  for (const address of ['127.0.0.1', '10.1.2.3', '172.16.1.1', '192.168.1.1',
    '169.254.169.254', '100.64.0.1', '224.0.0.1', '240.0.0.1', '::1', 'fc00::1',
    'fe80::1', 'ff02::1', '2001:db8::1', '::ffff:127.0.0.1', '::ffff:10.1.2.3',
    '::ffff:169.254.169.254']) {
    assert.equal(guard.validateIp(address).ok, false, address);
  }
});

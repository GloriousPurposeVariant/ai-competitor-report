const { test } = require('node:test');
const assert = require('node:assert/strict');
const workflow = require('../../n8n/competitive_analysis.workflow.json');
const AsyncFunction = Object.getPrototypeOf(async function () {}).constructor;

test('every exported Code node parses in the pinned Node runtime', () => {
  for (const node of workflow.nodes.filter(node => node.type === 'n8n-nodes-base.code')) {
    assert.doesNotThrow(() => new AsyncFunction('$input', '$env', '$', '$execution', node.parameters.jsCode), node.name);
  }
});

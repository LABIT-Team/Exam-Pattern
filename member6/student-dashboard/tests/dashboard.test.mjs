import assert from 'node:assert/strict';
import test from 'node:test';
import { readFileSync } from 'node:fs';
import { percent, annualRows, sourceRows } from '../src/dashboard-utils.js';

const data = JSON.parse(readFileSync(new URL('../src/analytics-result.json', import.meta.url), 'utf8'));

test('coverage and percentages', () => {
  assert.equal(percent(data.coverage.observed, data.coverage.syllabus_total), 50);
  assert.equal(percent(3, 4), 75);
  assert.equal(percent(2, 2), 100);
  assert.equal(percent(0, 0), null);
});
test('annual aggregate agrees with backend', () => {
  assert.deepEqual(annualRows(data), [
    { year: 2024, paperCount: 1, questionCount: 2 },
    { year: 2025, paperCount: 1, questionCount: 2 },
  ]);
});
test('source filters', () => {
  assert.equal(sourceRows(data).length, 4);
  assert.equal(sourceRows(data, 'T02').length, 3);
  assert.equal(sourceRows(data, 'T02', '2025').length, 2);
  assert.equal(sourceRows(data, 'T03').length, 0);
  assert.equal(sourceRows(data, 'all', '2024').length, 2);
});

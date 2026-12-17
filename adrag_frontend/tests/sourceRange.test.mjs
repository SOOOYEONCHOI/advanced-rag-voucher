import assert from 'node:assert/strict';
import { test } from 'node:test';

import { formatSourceRange } from '../src/utils/textFormat.js';

test('row ranges are shown as row labels', () => {
  assert.equal(formatSourceRange('13:13'), '13행');
  assert.equal(formatSourceRange('5:12'), '5~12행');
  assert.equal(formatSourceRange(' 12 : 5 '), '5~12행');
});

test('cell ranges and empty values are kept as they are', () => {
  assert.equal(formatSourceRange('B5:F9'), 'B5:F9');
  assert.equal(formatSourceRange('D7:H30'), 'D7:H30');
  assert.equal(formatSourceRange(null), '');
  assert.equal(formatSourceRange(undefined), '');
});

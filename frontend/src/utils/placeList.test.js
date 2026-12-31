// Run with: node --test src/utils/placeList.test.js
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { placeList } from './placeList.js';

const view = { top: 100, bottom: 500 };

test('opens downward when the list fits below', () => {
  assert.deepEqual(placeList({ top: 150, bottom: 190 }, view, 116), { up: false, maxHeight: 224 });
});

test('opens upward when only the space above holds it', () => {
  assert.deepEqual(placeList({ top: 420, bottom: 460 }, view, 116), { up: true, maxHeight: 224 });
});

test('shortens the list on the roomier side when neither side holds it', () => {
  assert.deepEqual(placeList({ top: 200, bottom: 240 }, { top: 100, bottom: 330 }, 200), { up: true, maxHeight: 94 });
});

test('never shrinks below two options', () => {
  assert.equal(placeList({ top: 110, bottom: 150 }, { top: 100, bottom: 170 }, 200).maxHeight, 76);
});

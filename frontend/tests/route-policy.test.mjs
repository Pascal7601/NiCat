import test from 'node:test';import assert from 'node:assert/strict';import {permitted,segmentPath} from '../lib/route-policy.mjs';
const id='b11442e0-7a0e-4db0-b431-102c1766dc0a';
test('allows approved read endpoint and saves',()=>{assert.equal(permitted('GET','/exams/'),true);assert.equal(permitted('PUT',`/attempts/${id}/responses/${id}/`),true)});
test('blocks unknown endpoints or dangerous methods',()=>{assert.equal(permitted('DELETE',`/attempts/${id}/`),false);assert.equal(permitted('GET','/admin/'),false);assert.equal(permitted('POST','/review/grade-items/'),false)});
test('encodes path segments instead of accepting slashes',()=>{assert.equal(segmentPath(['attempts','../../admin']),'/attempts/..%2F..%2Fadmin/')});

test('practice exposes counts and server-selected sessions only', () => {
  assert.equal(permitted('GET', '/practice/catalogue/'), true);
  assert.equal(permitted('POST', '/practice/sessions/'), true);
  assert.equal(permitted('POST', '/practice/catalogue/'), false);
  assert.equal(permitted('GET', '/practice/sessions/'), false);
  assert.equal(permitted('GET', '/practice/questions/'), false);
});

test('checking a practice answer requires POST and two UUIDs', () => {
  const path = `/attempts/${id}/responses/${id}/check/`;
  assert.equal(permitted('POST', path), true);
  for (const method of ['GET', 'PUT', 'DELETE']) assert.equal(permitted(method, path), false);
  assert.equal(permitted('POST', path.replace(id, 'all')), false);
  assert.equal(permitted('POST', path.replace('/check/', '/answer-key/')), false);
});

test('retry accepts only POST for one attempt', () => {
  const path = `/attempts/${id}/retry/`;
  assert.equal(permitted('POST', path), true);
  for (const method of ['GET', 'PUT', 'DELETE']) assert.equal(permitted(method, path), false);
  assert.equal(permitted('POST', '/attempts/all/retry/'), false);
});

test('staff exam builder exposes only unit reads and the explicit publish action', () => {
  for (const path of ['/staff/exams/units/', `/staff/exams/units/${id}/`]) {
    assert.equal(permitted('GET', path), true);
    assert.equal(permitted('POST', path), false);
  }
  assert.equal(permitted('POST', '/staff/exams/publish/'), true);
  assert.equal(permitted('GET', '/staff/exams/publish/'), false);
  assert.equal(permitted('GET', '/staff/exams/units/all/'), false);
  assert.equal(permitted('PUT', `/staff/exams/${id}/`), false);
});

test('performance is read-only and limited to the current student', () => {
  assert.equal(permitted('GET', '/me/performance/'), true);
  assert.equal(permitted('POST', '/me/performance/'), false);
  assert.equal(permitted('GET', '/me/performance/' + id + '/'), false);
});

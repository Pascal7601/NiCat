import {test} from 'node:test';
import assert from 'node:assert/strict';
import {staffReturnPath, studentReturnQuery} from '../lib/staff-login-next.mjs';

test('use the correct home page for each role and preserve valid deep links', () => {
  assert.equal(staffReturnPath('', '/staff'), '/staff');
  assert.equal(staffReturnPath('', '/review'), '/review');
  assert.equal(staffReturnPath(''), '/dashboard');
  const id = 'a02a9fdf-9c93-4a46-b414-a209edeeaa30';
  for (const path of ['/practice', '/contribute/documents', '/revision', '/review', '/staff/review-questions',
    '/exams/' + id, '/attempts/' + id, '/results/' + id]) {
    assert.equal(staffReturnPath('?next=' + encodeURIComponent(path), '/staff'), path);
  }
});

test('reject unexpected or external sign-in destinations even for staff', () => {
  for (const path of ['//example.org', '/staff/questions?url=other', '/results/invalid', '/login', '/api/auth/logout']) {
    assert.equal(staffReturnPath('?next=' + encodeURIComponent(path), '/staff'), '/dashboard');
  }
});

test('registration carries only approved student links across authentication', () => {
  assert.equal(studentReturnQuery('?next=%2Fpractice&email=discard'), '?next=%2Fpractice');
  for (const path of ['/staff', '/staff/questions', '/review', '//other.test', '/api', '/login']) {
    assert.equal(studentReturnQuery('?next=' + encodeURIComponent(path)), '');
  }
});

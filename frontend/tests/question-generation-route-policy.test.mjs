import {test} from 'node:test';
import assert from 'node:assert/strict';
import {permitted} from '../lib/route-policy.mjs';
const U='00000000-0000-4000-8000-000000000001';
test('Sprint 14 explicitly permits narrow staff generation endpoints',()=>{
  for(const path of ['/question-generation/inbox/','/question-generation/sources/','/question-generation/jobs/',`/question-generation/jobs/${U}/`]){
    assert.equal(permitted('GET',path),true,path);
  }
  assert.equal(permitted('GET','/question-generation/external-authorizations/'),true);
  assert.equal(permitted('POST','/question-generation/external-authorizations/'),true);
  for(const path of ['/question-generation/jobs/',`/question-generation/candidates/${U}/edit/`,
                     `/question-generation/candidates/${U}/action/`,'/question-generation/external-authorizations/']){
    assert.equal(permitted('POST',path),true,path);
  }
});
test('unknown routes and methods remain rejected',()=>{
  assert.equal(permitted('GET','/question-generation/candidates/'),false);
  assert.equal(permitted('PUT','/question-generation/jobs/'),false);
  assert.equal(permitted('POST',`/question-generation/jobs/${U}/`),false);
  assert.equal(permitted('GET','/question-generation/private-file/'),false);
});

test('only positive page numbers are allowed for review queue reads', () => {
  const root = '/question-generation/inbox/page/';
  assert.equal(permitted('GET', root + '2/'), true);
  assert.equal(permitted('POST', root + '2/'), false);
  for (const page of ['0', '-1', '1.5', '2/private', 'all', '1234567890']) {
    assert.equal(permitted('GET', root + page + '/'), false);
  }
});

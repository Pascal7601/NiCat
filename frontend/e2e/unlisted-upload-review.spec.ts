import { expect, test } from '@playwright/test';

const candidateId = '01234567-0123-4567-89ab-000000000101';
const documentId = '01234567-0123-4567-89ab-000000000102';
const unitId = '01234567-0123-4567-89ab-000000000103';
const topicId = '01234567-0123-4567-89ab-000000000104';

const candidate = (state: 'draft' | 'approved') => ({
  id: candidateId,
  document: 'Computer Graphics revision notes',
  unit: 'Computer Graphics',
  provider: 'openai',
  state,
  requires_import: true,
  material: 'My own original notes',
  owner: 'Uploader',
  permission: '',
  rights_basis: 'My original work',
  review_version: 'source-version-1',
  topics: [{ id: topicId, title: 'Coordinate transformations' }],
  kind: 'mcq' as const,
  prompt: 'After translating point (2,3) by vector (4,1), what point results?',
  explanation: 'Add the horizontal and vertical offsets to the original coordinates.',
  evidence_quote: 'Coordinate translation adds horizontal and vertical offsets to a point.',
  options: ['(6,4)', '(6,3)', '(2,4)', '(4,1)'],
  correct_index: 0,
  paper: null,
  rubric: [],
  validation_errors: [],
});

const inbox = (state: 'draft' | 'approved') => ({
  items: [candidate(state)],
  total: 1,
  page: 1,
  pages: 1,
  scanning: 0,
  preparing: 0,
  recent: [],
  failed_uploads: [],
  issues: [],
});

function staffOverview({
  review,
  publish,
}: {
  review: boolean;
  publish: boolean;
}) {
  return {
    current_user_id: '01234567-0123-4567-89ab-000000000105',
    permissions: {
      sources: false,
      exams: false,
      questions: false,
      review_questions: true,
      tutor: false,
      contributions: false,
      followups: false,
      marking: false,
      documents: false,
      generate: false,
      past_papers: false,
      external_authorization: false,
    },
    counts: { questions_pending: 1 },
    tools: {
      question_generation_review: review,
      question_generation_import: publish,
      tutor_enabled: false,
      followups_enabled: false,
      past_papers_enabled: false,
    },
    archive: {},
  };
}

async function mockStaffApi(
  page: import('@playwright/test').Page,
  options: { review: boolean; publish: boolean; state: 'draft' | 'approved' },
) {
  let state = options.state;
  let imported = false;
  let inboxReads = 0;
  const actions: Array<Record<string, unknown>> = [];

  await page.route('**/api/nicat/staff/overview', (route) =>
    route.fulfill({ json: staffOverview(options) }),
  );
  await page.route('**/api/nicat/question-generation/inbox', (route) => {
    inboxReads += 1;
    return route.fulfill({
      json: imported
        ? { ...inbox(state), items: [], total: 0 }
        : inbox(state),
    });
  });
  await page.route(
    `**/api/nicat/question-generation/candidates/${candidateId}/action`,
    async (route) => {
      const body = route.request().postDataJSON() as Record<string, unknown>;
      actions.push(body);
      if (body.action === 'approve') state = 'approved';
      if (body.action === 'import') {
        state = 'approved';
        imported = true;
      }
      await route.fulfill({
        status: 200,
        json: body.action === 'import'
          ? { bank_revision_id: '01234567-0123-4567-89ab-000000000106', status: 'published' }
          : { ...candidate(state), review_note: body.note ?? '' },
      });
    },
  );
  return { actions, getInboxReads: () => inboxReads };
}

test('review-only staff approves a manual candidate without claiming it is published', async ({ page }) => {
  const api = await mockStaffApi(page, { review: true, publish: false, state: 'draft' });
  await page.goto('/staff/review-questions');

  await expect(page.getByText('Computer Graphics revision notes')).toBeVisible();
  const rationale = page.getByLabel('Academic review rationale (at least 25 characters)');
  await rationale.fill('Checked the answer, explanation, evidence and publication permissions.');
  await page.getByRole('checkbox').check();

  await page.getByRole('button', { name: 'Approve for import' }).click();

  await expect(page.getByText(
    'Approved and waiting for a staff member with question-bank publishing permission to import it.',
  )).toBeVisible();
  expect(api.actions).toHaveLength(1);
  expect(api.actions[0]).toMatchObject({
    action: 'approve',
    note: 'Checked the answer, explanation, evidence and publication permissions.',
    topic_id: topicId,
    review_confirmed: true,
  });
});

test('import-only staff can publish an approved candidate without generation or review rights', async ({ page }) => {
  const api = await mockStaffApi(page, { review: false, publish: true, state: 'approved' });
  await page.goto('/staff/review-questions');

  await expect(page.getByText('Computer Graphics revision notes')).toBeVisible();
  await expect(page.getByRole('button', { name: 'Import to question bank' })).toBeVisible();
  await page.getByRole('button', { name: 'Import to question bank' }).click();

  await expect(page.getByRole('status')).toContainText('Published to the question bank.');
  expect(api.actions).toEqual([{ action: 'import' }]);
});

test('student upload history shows generation approval waiting for separate import', async ({ page }) => {
  await page.route('**/api/nicat/me', (route) =>
    route.fulfill({
      json: {
        id: '01234567-0123-4567-89ab-000000000107',
        email: 'student@example.test',
        features: { uploads: true, old_notes: false },
      },
    }),
  );
  await page.route('**/api/nicat/document-intake/programmes', (route) =>
    route.fulfill({
      json: {
        ai_provider: 'openai',
        items: [{ id: '01234567-0123-4567-89ab-000000000108', name: 'Pilot University', university: 'Pilot University' }],
      },
    }),
  );
  await page.route('**/api/nicat/document-intake', (route) =>
    route.fulfill({
      json: {
        items: [{
          id: documentId,
          title: 'Computer Graphics revision notes',
          programme_title: 'BBIT',
          unit_title: '',
          suggested_unit_title: 'Computer Graphics',
          state: 'approved_for_questions',
          question_status: 'ready_to_import',
          question_counts: { total: 2, pending: 0, approved: 1, published: 1, declined: 0 },
          scan_state: 'clean',
          extraction_state: 'done',
          possible_duplicate: false,
          created_at: '2026-12-26T10:00:00Z',
          rejection_reason: null,
        }],
      },
    }),
  );

  await page.goto('/contribute/documents');

  await expect(page.getByRole('heading', { name: 'My submissions' })).toBeVisible();
  await expect(page.getByText('Questions approved; waiting for staff publication')).toBeVisible();
  await expect(page.getByText('1 published · 1 approved · awaiting import')).toBeVisible();
});

import { expect, test, type Page } from '@playwright/test';

const userId = '00000000-0000-4000-8000-000000000201';
const paperId = '00000000-0000-4000-8000-000000000202';

const basePermissions = {
  sources: false,
  exams: false,
  questions: false,
  review_questions: false,
  tutor: false,
  contributions: false,
  followups: false,
  marking: false,
  documents: false,
  generate: false,
  past_papers: false,
  external_authorization: false,
};

const baseTools = {
  tutor_enabled: false,
  followups_enabled: false,
  past_papers_enabled: false,
  question_generation_review: false,
  question_generation_import: false,
  question_generation_external_authorization: false,
};

type OverviewOptions = {
  permissions?: Partial<typeof basePermissions>;
  tools?: Partial<typeof baseTools>;
};

async function mockOverview(page: Page, options: OverviewOptions = {}) {
  await page.route('**/api/nicat/staff/overview*', (route) =>
    route.fulfill({
      json: {
        current_user_id: userId,
        permissions: { ...basePermissions, ...options.permissions },
        counts: {},
        tools: { ...baseTools, ...options.tools },
        archive: { past_papers: true, generate: true, contributions: true },
      },
    }),
  );
}

test.describe('past-paper feature and permission messaging', () => {
  test('reports a disabled feature even when the staff member has permission', async ({ page }) => {
    let paperReads = 0;
    await mockOverview(page, {
      permissions: { past_papers: true },
      tools: { past_papers_enabled: false },
    });
    await page.route('**/api/nicat/past-papers', (route) => {
      paperReads += 1;
      return route.fulfill({ json: { items: [], topics: [], unit_ids: {}, provider: 'mock' } });
    });

    await page.goto('/staff/past-papers?archive=1');

    await expect(page.getByRole('heading', { name: 'This tool is turned off' })).toBeVisible();
    expect(paperReads).toBe(0);
  });

  test('reports a role restriction when the feature is enabled but permission is missing', async ({ page }) => {
    let paperReads = 0;
    await mockOverview(page, {
      permissions: { past_papers: false },
      tools: { past_papers_enabled: true },
    });
    await page.route('**/api/nicat/past-papers', (route) => {
      paperReads += 1;
      return route.fulfill({ json: { items: [], topics: [], unit_ids: {}, provider: 'mock' } });
    });

    await page.goto('/staff/past-papers?archive=1');

    await expect(
      page.getByRole('heading', { name: 'This page is unavailable for your role' }),
    ).toBeVisible();
    expect(paperReads).toBe(0);
  });

  test('keeps the legacy archive URL working when the feature and permission are enabled', async ({ page }) => {
    let paperReads = 0;
    await mockOverview(page, {
      permissions: { past_papers: true },
      tools: { past_papers_enabled: true },
    });
    await page.route('**/api/nicat/past-papers', (route) => {
      paperReads += 1;
      return route.fulfill({ json: { items: [], topics: [], unit_ids: {}, provider: 'mock' } });
    });

    await page.goto('/staff/past-papers?archive=1');

    await expect(page.getByRole('heading', { name: 'Earlier past papers' })).toBeVisible();
    await expect(page.getByRole('heading', { name: 'Verified past-paper intake' })).toBeVisible();
    expect(paperReads).toBeGreaterThan(0);
  });
});

test.describe('external AI rights reviewer role boundaries', () => {
  test('rights-only staff can review vendor rights but cannot open generation or its APIs', async ({ page }) => {
    let authorizationReads = 0;
    let sourceReads = 0;
    let jobReads = 0;

    await mockOverview(page, {
      permissions: { external_authorization: true, generate: false },
    });
    await page.route('**/api/nicat/question-generation/external-authorizations', (route) => {
      authorizationReads += 1;
      return route.fulfill({
        json: {
          provider: 'openai',
          items: [{
            id: paperId,
            title: 'Approved E-Commerce paper',
            programme: 'BBIT',
            unit: 'E-Commerce',
            external_authorized: false,
            can_authorize: true,
            can_revoke: false,
          }],
        },
      });
    });
    await page.route('**/api/nicat/question-generation/sources', (route) => {
      sourceReads += 1;
      return route.fulfill({ json: { items: [], topics: [], provider: 'openai' } });
    });
    await page.route('**/api/nicat/question-generation/jobs', (route) => {
      jobReads += 1;
      return route.fulfill({ json: { items: [] } });
    });

    await page.goto('/staff/external-authorizations');

    await expect(page.getByRole('heading', { name: 'External AI rights review' })).toBeVisible();
    await expect(page.getByText('Approved E-Commerce paper')).toBeVisible();

    await page.goto('/staff/generate?archive=1');

    await expect(
      page.getByRole('heading', { name: 'This page is unavailable for your role' }),
    ).toBeVisible();
    expect(authorizationReads).toBeGreaterThan(0);
    expect(sourceReads).toBe(0);
    expect(jobReads).toBe(0);
  });

  test('generation-only staff can generate but cannot open external rights authorization', async ({ page }) => {
    let authorizationReads = 0;
    let sourceReads = 0;
    let jobReads = 0;

    await mockOverview(page, {
      permissions: { external_authorization: false, generate: true },
    });
    await page.route('**/api/nicat/question-generation/external-authorizations', (route) => {
      authorizationReads += 1;
      return route.fulfill({ json: { provider: 'openai', items: [] } });
    });
    await page.route('**/api/nicat/question-generation/sources', (route) => {
      sourceReads += 1;
      return route.fulfill({ json: { items: [], topics: [], provider: 'mock' } });
    });
    await page.route('**/api/nicat/question-generation/jobs', (route) => {
      jobReads += 1;
      return route.fulfill({ json: { items: [] } });
    });

    await page.goto('/staff/external-authorizations');

    await expect(
      page.getByRole('heading', { name: 'This page is unavailable for your role' }),
    ).toBeVisible();

    await page.goto('/staff/generate?archive=1');

    await expect(page.getByRole('heading', { name: 'Earlier generation jobs' })).toBeVisible();
    await expect(page.getByRole('heading', { name: 'Generate question candidates' })).toBeVisible();
    await expect(page.getByText('No generation jobs yet.')).toBeVisible();
    expect(authorizationReads).toBe(0);
    expect(sourceReads).toBeGreaterThan(0);
    expect(jobReads).toBeGreaterThan(0);
  });

  test('combined staff role can use both independent workflows', async ({ page }) => {
    let authorizationReads = 0;
    let sourceReads = 0;
    let jobReads = 0;

    await mockOverview(page, {
      permissions: { external_authorization: true, generate: true },
    });
    await page.route('**/api/nicat/question-generation/external-authorizations', (route) => {
      authorizationReads += 1;
      return route.fulfill({ json: { provider: 'openai', items: [] } });
    });
    await page.route('**/api/nicat/question-generation/sources', (route) => {
      sourceReads += 1;
      return route.fulfill({ json: { items: [], topics: [], provider: 'mock' } });
    });
    await page.route('**/api/nicat/question-generation/jobs', (route) => {
      jobReads += 1;
      return route.fulfill({ json: { items: [] } });
    });

    await page.goto('/staff/external-authorizations');

    await expect(page.getByRole('heading', { name: 'External AI rights review' })).toBeVisible();

    await page.goto('/staff/generate?archive=1');

    await expect(page.getByRole('heading', { name: 'Generate question candidates' })).toBeVisible();
    await expect(page.getByText('No generation jobs yet.')).toBeVisible();
    expect(authorizationReads).toBeGreaterThan(0);
    expect(sourceReads).toBeGreaterThan(0);
    expect(jobReads).toBeGreaterThan(0);
  });
});

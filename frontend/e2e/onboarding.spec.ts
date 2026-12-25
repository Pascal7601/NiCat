import { randomUUID } from 'node:crypto';
import { expect, test } from '@playwright/test';

test.use({ trace: 'off', screenshot: 'off', video: 'off' });

test('a new student returns to Contribute and can select a BBIT unit', async ({ page }) => {
  test.skip(process.env.NICAT_E2E_DATABASE_ISOLATED !== 'yes' || process.env.NICAT_E2E_ONBOARDING !== 'yes',
    'Requires an isolated pilot catalogue with document intake and mock generation enabled.');
  const email = randomUUID() + '@example.test';
  const password = 'Test!' + randomUUID();
  await page.goto('/contribute/documents');
  await page.getByRole('link', { name: 'Create an account' }).click();
  await expect(page.getByRole('heading', { name: 'Create your account' })).toBeVisible();
  await page.getByLabel('Email address').fill(email);
  await page.getByLabel('Password', { exact: true }).fill(password);
  await page.getByLabel('Confirm password').fill(password);
  await page.getByRole('button', { name: 'Create account' }).click();
  await expect(page.getByText('Account created. Sign in to continue.')).toBeVisible();
  await page.getByLabel('Email address').fill(email);
  await page.getByLabel('Password').fill(password);
  await page.getByRole('button', { name: 'Sign in' }).click();
  await expect(page).toHaveURL(/\/contribute\/documents$/);
  await page.getByLabel(/Programme/).selectOption({
    label: 'Bachelor of Business Information Technology · Multimedia University of Kenya',
  });
  const unit = page.locator('#nicat-unit');
  for (const label of ['Data Structures and Algorithms', 'E-Commerce', 'Internet Application Programming']) {
    await unit.selectOption({ label });
    await expect(unit.locator('option:checked')).toHaveText(label);
  }
  const nav = page.getByRole('navigation', { name: 'Main navigation' });
  for (const [name, href] of Object.entries({
    Practice: '/practice', Exams: '/exams', Performance: '/results', Contribute: '/contribute/documents',
  })) {
    await expect(nav.getByRole('link', { name, exact: true })).toHaveAttribute('href', href);
  }
  await nav.getByRole('link', { name: 'Dashboard' }).click();
  await expect(page.getByRole('link', { name: 'Start practice', exact: true })).toHaveAttribute('href', '/practice');
  await expect(page.getByRole('link', { name: 'Browse timed exams' })).toHaveAttribute('href', '/exams');
  await page.goto('/staff/questions');
  await expect(page.getByText('Staff access required')).toBeVisible();
});

test('staff see review and bank first, with archive permissions checked separately', async ({ page, request }) => {
  await page.route('**/api/nicat/staff/overview', route => route.fulfill({
    json: { permissions: { review_questions: true, questions: true, sources: true }, tools: {}, counts: {}, archive: {} },
  }));
  await page.goto('/staff');
  const nav = page.getByRole('navigation', { name: 'Staff navigation' });
  await expect(nav.getByRole('link')).toHaveText(['Overview', 'Review questions', 'Question bank', 'Source library']);
  for (const path of ['documents', 'generate', 'past-papers', 'contributions']) {
    const url = '/staff/' + path;
    const response = await request.get(url, { maxRedirects: 0 });
    expect(response.status()).toBe(307);
    expect(response.headers().location).toBe('/staff/review-questions');
    await page.goto(url + '?archive=1');
    await expect(page.getByRole('heading', { name: 'This page is unavailable for your role' })).toBeVisible();
  }
});

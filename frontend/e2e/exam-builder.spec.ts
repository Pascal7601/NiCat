import { expect, test } from '@playwright/test';

const unit = '01234567-0123-4567-89ab-000000000001';
const items = ['Explain FIFO', 'Explain LIFO'].map((prompt, i) => ({
  id: String(i), prompt, kind: 'written', topic: 'Queues', options: [], marks: '2.00',
}));

test('staff reorder, preview and publish a timed exam on mobile', async ({ page }) => {
  await page.setViewportSize({ width: 375, height: 812 });
  await page.route('**/api/nicat/staff/overview', route => route.fulfill({
    json: { permissions: { exams: true }, tools: {}, counts: {}, archive: {} },
  }));
  await page.route('**/api/nicat/staff/exams/units', route => route.fulfill({ json: [{ id: unit, title: 'DSA' }] }));
  await page.route('**/api/nicat/staff/exams/units/' + unit, route => route.fulfill({ json: items }));
  let published = false;
  await page.route('**/api/nicat/staff/exams/publish', route => {
    expect(route.request().method()).toBe('POST');
    expect(route.request().postDataJSON()).toMatchObject({
      title: 'Mock CAT', unit_id: unit, revision_ids: ['1', '0'],
      duration_minutes: 35, show_explanations_after_submit: true,
    });
    published = true;
    return route.fulfill({ status: 201, json: { id: unit, title: 'Mock CAT' } });
  });
  await page.goto('/staff/exams');
  await page.getByLabel('Exam title').fill('Mock CAT');
  await page.getByRole('combobox').selectOption(unit);
  await page.getByLabel('Duration (minutes)').fill('35');
  await page.getByRole('checkbox').check();
  for (const q of items) await page.getByRole('button', { name: 'Add ' + q.prompt }).click();
  await page.getByLabel('Move question 2 up').click();
  await page.getByText('Review exam').click();
  await expect(page.getByRole('article').first()).toContainText('Explain LIFO');
  await expect(page.getByText('2 questions · 4 marks')).toBeVisible();
  expect(published).toBe(false);
  expect(await page.evaluate(() => document.body.scrollWidth)).toBeLessThanOrEqual(375);
  await page.getByRole('button', { name: 'Publish exam' }).click();
  await expect(page.getByText('View published exam')).toHaveAttribute('href', '/exams/' + unit);
});

test('students can reach later catalogue pages without following upstream URLs', async ({ page }) => {
  await page.route('**/api/nicat/me', route => route.fulfill({ json: { features: {} } }));
  await page.route('**/api/nicat/exams*', route => {
    const second = route.request().url().endsWith('?page=2');
    return route.fulfill({ json: {
      count: 21, previous: second ? 'previous' : null, next: second ? null : 'next',
      results: [{ id: unit, title: second ? 'Zoology' : 'Algorithms', duration_seconds: 1800 }],
    } });
  });
  await page.goto('/exams');
  await page.getByText('Next page').click();
  await expect(page.getByText('Zoology')).toBeVisible();
  await page.getByText('Previous page').click();
  await expect(page.getByText('Algorithms')).toBeVisible();
});

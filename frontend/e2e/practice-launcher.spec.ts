import { expect, test } from '@playwright/test';

const unit = '01234567-0123-4567-89ab-000000000001';
const topic = '01234567-0123-4567-89ab-000000000002';
const attempt = '01234567-0123-4567-89ab-000000000003';
const catalogue = {
  max_count: 50,
  units: [{
    id: unit, title: 'Algorithms', count: 12,
    topics: [{ id: topic, title: 'Stacks', count: 4 }],
  }],
};

test.beforeEach(async ({ page }) => {
  await page.route('**/api/nicat/me', route => route.fulfill({ json: { features: {} } }));
  await page.route('**/api/nicat/me/attempts', route => route.fulfill({ json: [] }));
});

test('topic changes cap the count and a stale pool refreshes without a second POST', async ({ page }) => {
  let remaining = catalogue;
  let posts = 0;
  await page.route('**/api/nicat/practice/catalogue', route => route.fulfill({ json: remaining }));
  await page.route('**/api/nicat/practice/sessions', async route => {
    posts++;
    expect(route.request().postDataJSON()).toEqual({ unit_id: unit, topic_id: topic, count: 3 });
    remaining = { max_count: 50, units: [] };
    await route.fulfill({ status: 409, json: { code: 'empty_pool', available: 0 } });
  });
  await page.goto('/practice');
  const size = page.getByRole('spinbutton');
  await expect(size).toHaveValue('10');
  await page.getByLabel('Topic', { exact: true }).selectOption(topic);
  await expect(size).toHaveValue('4');
  await expect(page.getByRole('button', { name: 'One more question' })).toBeDisabled();
  await page.getByRole('button', { name: 'One fewer question' }).click();
  await page.getByRole('button', { name: 'Start practice' }).click();
  await expect(page.getByRole('main').getByRole('alert')).toContainText('Availability changed');
  await expect(page.getByText('No practice questions available yet')).toBeVisible();
  expect(posts).toBe(1);
});

test('mobile resume survives a catalogue error and ignores unfinished exams', async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 });
  const saved = { status: 'in_progress', started_at: '2026-12-01T09:00:00Z' };
  await page.route('**/api/nicat/me/attempts', route => route.fulfill({ json: [
    { ...saved, mode: 'exam', id: 'exam' },
    { ...saved, mode: 'practice', id: attempt, exam_title: 'Practice · Algorithms' },
  ] }));
  await page.route('**/api/nicat/practice/catalogue', route => route.fulfill({ json: catalogue }));
  await page.route('**/api/nicat/practice/catalogue', route => route.fulfill({
    status: 503, json: { message: 'Temporarily unavailable' },
  }), { times: 1 });
  await page.goto('/practice');
  await expect(page.getByRole('link', { name: 'Resume practice' })).toHaveAttribute('href', '/attempts/' + attempt);
  await page.getByRole('button', { name: 'Try again' }).click();
  await expect(page.getByRole('button', { name: 'Start practice' })).toBeVisible();
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(390);
});

test('an uncertain start refreshes history so a saved attempt can be resumed', async ({ page }) => {
  let created = false;
  await page.route('**/api/nicat/practice/catalogue', route => route.fulfill({ json: catalogue }));
  await page.route('**/api/nicat/me/attempts', route => route.fulfill({ json: created ? [{
    mode: 'practice', id: attempt, status: 'in_progress', started_at: '2026-12-01T09:00:00Z',
  }] : [] }));
  await page.route('**/api/nicat/practice/sessions', route => {
    created = true;
    return route.abort();
  });
  await page.goto('/practice');
  await page.getByRole('button', { name: 'Start practice' }).click();
  await expect(page.getByText(/Could not confirm the start/)).toBeVisible();
  await expect(page.getByRole('link', { name: 'Resume practice' })).toHaveAttribute('href', '/attempts/' + attempt);
});

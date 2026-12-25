import { expect, test } from '@playwright/test';

const unit = '01234567-0123-4567-89ab-000000000001';
const topic = '01234567-0123-4567-89ab-000000000002';
const saved = '01234567-0123-4567-89ab-000000000003';
const graded = '01234567-0123-4567-89ab-000000000004';
const empty = { attempts: 0, percentage: null, awarded_marks: '0.00', possible_marks: '0.00', topics: [] };
const sample = {
  unit_id: unit, topic_id: topic, topic: 'Stacks', questions: 1,
  percentage: '0.00', awarded_marks: '0.00', possible_marks: '2.00',
};
const scores = {
  practice: { ...empty, attempts: 1, percentage: '0.00', possible_marks: '2.00', topics: [sample] },
  exam: { ...empty, attempts: 2, percentage: '80.00', awarded_marks: '8.00', possible_marks: '10.00',
    topics: [{ ...sample, topic_id: saved, topic: 'Trees', questions: 4, percentage: '50.00' }] },
};
const catalogue = { max_count: 50, units: [
  { id: saved, title: 'Other unit', count: 8, topics: [] },
  { id: unit, title: 'Algorithms', count: 3, topics: [{ id: topic, title: 'Stacks', count: 2 }] },
] };

test.beforeEach(async ({ page }) => {
  await page.route('**/api/nicat/me', r => r.fulfill({ json: { features: {} } }));
  await page.route('**/api/nicat/exams', r => r.fulfill({ json: { count: 0, results: [] } }));
  await page.route('**/api/nicat/me/attempts', r => r.fulfill({ json: [] }));
  await page.route('**/api/nicat/me/performance', r => r.fulfill({ json: scores }));
  await page.route('**/api/nicat/practice/catalogue', r => r.fulfill({ json: catalogue }));
});

test('a new student sees a first step without invented scores', async ({ page }) => {
  await page.route('**/api/nicat/me/performance', r => r.fulfill({ json: { practice: empty, exam: empty } }));
  await page.goto('/dashboard');
  await expect(page.getByText(/Your first final result/)).toBeVisible();
  await expect(page.getByRole('link', { name: 'Start practice' })).toHaveAttribute('href', '/practice');
  await expect(page.getByText(/Your history will appear/)).toBeVisible();
  await expect(page.getByRole('region', { name: 'Performance' })).not.toContainText('%');
});

test('mobile dashboard separates scores and opens only eligible topics for confirmation', async ({ page }) => {
  await page.setViewportSize({ width: 375, height: 812 });
  await page.goto('/dashboard');
  const panel = page.getByRole('region', { name: 'Performance' });
  await expect(panel.getByRole('article').first()).toContainText('0%');
  await expect(panel.getByRole('article').last()).toContainText('80%');
  await expect(panel.getByText(/1 scored question · Small sample/)).toBeVisible();
  await expect(panel.getByText('No practice questions available')).toBeVisible();
  await expect(panel.getByRole('link', { name: /Practice Trees/ })).toHaveCount(0);
  await expect(panel.getByRole('link', { name: /Practice Stacks/ })).toBeVisible();
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(375);
  await panel.getByRole('link', { name: /Practice Stacks/ }).click();
  await expect(page.getByLabel('Unit', { exact: true })).toHaveValue(unit);
  await expect(page.getByLabel('Topic', { exact: true })).toHaveValue(topic);
  await expect(page.getByRole('spinbutton')).toHaveValue('2');
  await page.route('**/api/nicat/practice/sessions', r => r.fulfill({ status: 409, json: {} }));
  const request = page.waitForRequest('**/api/nicat/practice/sessions');
  await page.getByRole('button', { name: 'Start practice' }).click();
  expect((await request).postDataJSON()).toEqual({ unit_id: unit, topic_id: topic, count: 2 });
});

test('a removed topic cannot silently start a different session', async ({ page }) => {
  await page.goto('/dashboard');
  const link = page.getByRole('link', { name: /Practice Stacks/ });
  await expect(link).toBeVisible();
  await page.route('**/api/nicat/practice/catalogue', r => r.fulfill({
    json: { max_count: 50, units: [catalogue.units[0]] },
  }));
  await link.click();
  await expect(page.getByText(/This selection is no longer available/)).toBeVisible();
  await expect(page.getByRole('button', { name: 'Start practice' })).toBeDisabled();
  await page.getByRole('button', { name: 'Reset selection' }).click();
  await expect(page.getByRole('button', { name: 'Start practice' })).toBeEnabled();
});

test('saved work and results stay reachable when performance fails', async ({ page }) => {
  const base = { started_at: '2026-12-01T09:00:00Z', mode: 'practice', exam_title: 'Algorithms' };
  await page.route('**/api/nicat/me/performance', r => r.fulfill({ status: 503, json: { message: 'Unavailable' } }));
  await page.route('**/api/nicat/me/attempts', r => r.fulfill({ json: [
    { ...base, id: saved, status: 'in_progress' },
    { ...base, id: graded, status: 'graded_final', final_percentage: '0.00' },
  ] }));
  await page.goto('/dashboard');
  await expect(page.getByRole('link', { name: 'Resume practice' })).toHaveAttribute('href', '/attempts/' + saved);
  await expect(page.getByRole('link', { name: 'View result' })).toHaveAttribute('href', '/results/' + graded);
  await expect(page.getByText('0% ·')).toBeVisible();
});

test('scores at the revision threshold do not trigger targeted practice', async ({ page }) => {
  const practice = { ...scores.practice, percentage: '75.00', awarded_marks: '1.50',
    topics: [{ ...sample, percentage: '75.00', awarded_marks: '1.50' }] };
  await page.route('**/api/nicat/me/performance', r => r.fulfill({ json: { practice, exam: empty } }));
  await page.goto('/dashboard');
  await expect(page.getByText('No scored topics below 75% yet.')).toBeVisible();
  await expect(page.getByText('No final results yet')).toBeVisible();
  await expect(page.getByRole('link', { name: /Practice Stacks/ })).toHaveCount(0);
});

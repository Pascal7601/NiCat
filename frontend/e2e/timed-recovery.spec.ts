import { expect, test } from '@playwright/test';

const id = '01234567-0123-4567-89ab-000000000001';
const path = '/attempts/' + id;
const api = '**/api/nicat' + path;

test.beforeEach(async ({ page }) => {
  await page.route('**/api/nicat/me', route => route.fulfill({ json: { features: {} } }));
  await page.route(api, route => route.fulfill({ json: {
    id, mode: 'exam', status: 'in_progress', deadline_at: new Date(Date.now() + 600000).toISOString(),
    questions: [
      { id: 'first', kind: 'written', prompt: 'Explain FIFO.', marks: '3', response: null },
      { id: 'second', kind: 'single_choice', prompt: 'Choose a queue.', marks: '2',
        options: [{ id: 'a', text: 'A' }, { id: 'b', text: 'B' }],
        response: { selected_option_id: 'a', text_answer: '' } },
    ],
  } }));
  await page.goto(path);
  await expect(page.locator('textarea')).toBeVisible();
});

test('a failed written save pauses until reconnect and retains the draft', async ({ page }) => {
  let saves = 0;
  let connected = false;
  await page.route(api + '/responses/first', route => {
    saves++;
    expect(route.request().postDataJSON()).toEqual({ text_answer: 'First in, first out.' });
    return connected ? route.fulfill({ json: { saved_at: new Date().toISOString() } }) : route.abort();
  });
  await page.locator('textarea').fill('First in, first out.');
  await expect.poll(() => saves).toBe(1);
  await page.waitForTimeout(1800);
  expect(saves).toBe(1);
  await expect(page.locator('textarea')).toHaveValue('First in, first out.');
  connected = true;
  await page.evaluate(() => window.dispatchEvent(new Event('online')));
  await expect(page.getByText('All changes saved')).toBeVisible();
  expect(saves).toBe(2);
});

test('a lost submission response recovers the pending result without resubmitting', async ({ page }) => {
  let submissions = 0;
  await page.route(api + '/submit', async route => {
    submissions++;
    await page.route(api, retry => retry.fulfill({ json: { id, status: 'grading_pending' } }));
    await route.abort();
  });
  await page.route(api + '/result', route => route.fulfill({ json: {
    attempt_id: id, status: 'grading_pending', final_percentage: null, items: [],
    scored_marks: '2', scored_possible_marks: '2', ungraded_possible_marks: '3',
  } }));
  page.once('dialog', dialog => dialog.accept());
  await page.getByRole('button', { name: 'Submit examination' }).click();
  await expect(page.getByText('Review in progress', { exact: true })).toBeVisible({ timeout: 4500 });
  expect(submissions).toBe(1);
});

test('a failed choice keeps the previous answer until a successful retry', async ({ page }) => {
  await page.getByRole('button', { name: /Question 2, saved/ }).click();
  let requests = 0;
  await page.route(api + '/responses/second', route => {
    expect(route.request().postDataJSON()).toEqual({ selected_option_id: 'b' });
    return ++requests === 1 ? route.abort() : route.fulfill({ json: { saved_at: new Date().toISOString() } });
  });
  await page.getByRole('radio').last().click();
  await expect(page.getByText('Unconfirmed choice: B')).toBeVisible();
  await expect(page.getByRole('radio').first()).toBeChecked();
  await expect(page.getByRole('button', { name: 'Submit examination' })).toBeDisabled();
  await page.getByText('Retry save').click();
  await expect(page.getByRole('button', { name: 'Submit examination' })).toBeEnabled();
  await expect(page.getByRole('radio').last()).toBeChecked();
  expect(requests).toBe(2);
});

test('a reconnect after expiry never sends an unconfirmed choice', async ({ page }) => {
  await page.getByRole('button', { name: /Question 2, saved/ }).click();
  let requests = 0;
  await page.route(api + '/responses/second', route => {
    requests++;
    return route.abort();
  });
  await page.getByRole('radio').last().click();
  await expect(page.getByText('Retry save')).toBeVisible();
  await page.clock.setFixedTime(new Date(Date.now() + 610000));
  await expect(page.getByRole('timer')).toContainText('00:00');
  await page.evaluate(() => window.dispatchEvent(new Event('online')));
  await expect(page.getByRole('radio').last()).toBeDisabled();
  await expect(page.getByRole('button', { name: 'Submit saved answers' })).toBeEnabled();
  await expect(page.getByText('Retry save')).toHaveCount(0);
  expect(requests).toBe(1);
});

test('an unreachable submission status blocks editing until checked again', async ({ page }) => {
  await page.route(api + '/submit', route => route.abort());
  await page.route(api, route => route.abort(), { times: 1 });
  page.once('dialog', dialog => dialog.accept());
  await page.getByRole('button', { name: 'Submit examination' }).click();
  await expect(page.getByText('Submission not confirmed')).toBeVisible();
  await expect(page.locator('textarea')).toHaveCount(0);
  await page.getByRole('button', { name: 'Check submission status' }).click();
  await expect(page.locator('textarea')).toBeEnabled();
});

test('clearing an uncertain draft explicitly saves the restored blank answer', async ({ page }) => {
  const writes: string[] = [];
  await page.route(api + '/responses/first', route => {
    writes.push(route.request().postDataJSON().text_answer);
    return writes.length === 1 ? route.abort() : route.fulfill({ json: { saved_at: new Date().toISOString() } });
  });
  const answer = page.locator('textarea');
  await answer.fill('Temporary answer');
  await page.getByRole('button', { name: 'Save answer' }).click();
  await expect(page.getByText('Save not confirmed. Retry or reconnect.')).toBeVisible();
  await answer.fill('');
  await expect(page.getByText('All changes saved')).toBeVisible();
  expect(writes).toEqual(['Temporary answer', '']);
  await expect(answer).toBeFocused();
});

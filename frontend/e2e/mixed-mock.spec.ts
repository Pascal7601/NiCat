import { randomUUID } from 'node:crypto';
import { expect, test, type Page } from '@playwright/test';

// Login details and marking notes must stay out of traces and failure captures.
test.use({ trace: 'off', screenshot: 'off', video: 'off' });

async function signIn(page: Page, email: string, password: string) {
  await page.goto('/login');
  await page.getByLabel('Email address').fill(email);
  await page.getByLabel('Password').fill(password);
  await page.getByRole('button', { name: 'Sign in' }).click();
  await expect(page).toHaveURL(/\/(dashboard|staff)\/?$/);
}

test('publish a mixed CAT, sit it as a student, mark it and reopen the final result', async ({
  page: staff, browser, baseURL,
}, info) => {
  const secret = process.env.NICAT_E2E_MOCK_PASSWORD;
  test.skip(process.env.NICAT_E2E_DATABASE_ISOLATED !== 'yes' || !secret,
    'Requires the isolated seed_mixed_mock fixture.');

  const title = 'Stacks and Queues CAT ' + randomUUID().slice(0, 8);
  const feedback = 'Correct order. Add an example such as a printer queue.';
  const privateNote = 'Two marks for order, no example supplied.';
  const answer = 'The first item added is the first one removed.';
  const student = await browser.newPage({ baseURL });
  try {
    await test.step('Lecturer builds and publishes the five-mark exam', async () => {
      await signIn(staff, 'lecturer@example.test', secret!);
      await staff.getByRole('link', { name: 'Create exam', exact: true }).click();
      await staff.getByLabel('Exam title').fill(title);
      await staff.getByRole('combobox').selectOption({ label: 'Data Structures and Algorithms' });
      await staff.getByLabel('Duration (minutes)').fill('30');
      await staff.getByLabel('Instructions (optional)').fill('Answer both questions.');
      await staff.getByRole('checkbox').check();
      await staff.getByRole('button', { name: /Add Explain FIFO/ }).click();
      await staff.getByRole('button', { name: /Add Which operation/ }).click();
      await staff.getByLabel('Move question 2 up').click();
      await staff.getByText('Review exam').click();
      await expect(staff.getByText('2 questions · 5 marks')).toBeVisible();
      await expect(staff.getByRole('article').first()).toContainText('Which operation');
      await staff.screenshot({ path: info.outputPath('exam-preview.png'), fullPage: true });
      await staff.getByRole('button', { name: 'Publish exam' }).click();
      await expect(staff.getByText('View published exam')).toBeVisible();
    });

    await test.step('A separate student finds the exam and saves both responses', async () => {
      const email = 'student-' + randomUUID() + '@example.test';
      const password = 'Student!' + randomUUID();
      await student.goto('/register');
      await student.getByLabel('Email address').fill(email);
      await student.getByLabel('Password', { exact: true }).fill(password);
      await student.getByLabel('Confirm password').fill(password);
      await student.getByRole('button', { name: 'Create account' }).click();
      await expect(student).toHaveURL(/\/login\/?(\?.*)?$/);
      await signIn(student, email, password);
      await student.goto('/exams');
      await student.getByRole('article').filter({ hasText: title }).getByRole('link').click();
      await expect(student.getByText('30 minutes')).toBeVisible();
      await student.getByText('Start examination').click();
      await expect(student.getByRole('timer')).toBeVisible();
      await expect(student.getByText('Check Your Answer')).toHaveCount(0);
      await student.getByRole('radio', { name: 'Pop', exact: true }).check();
      await student.getByRole('button', { name: /Next question/ }).click();
      await student.locator('textarea').fill(answer);
      await expect(student.getByText('2 saved', { exact: true })).toBeVisible();
      await student.reload();
      await expect(student.getByRole('radio', { name: 'Pop', exact: true })).toBeChecked();
      await student.getByRole('button', { name: /Question 2, saved/ }).click();
      await expect(student.locator('textarea')).toHaveValue(answer);
    });

    const resultResponse = () => student.waitForResponse(r => new URL(r.url()).pathname.endsWith('/result'));
    await test.step('Only the objective marks are available before review', async () => {
      const response = resultResponse();
      student.once('dialog', dialog => dialog.accept());
      await student.getByRole('button', { name: 'Submit examination' }).click();
      await expect(student.getByText('Review in progress', { exact: true })).toBeVisible();
      await expect(student.getByText(/% final/)).toHaveCount(0);
      const pending = await (await response).json();
      expect(pending).toMatchObject({
        status: 'grading_pending', scored_marks: '2.00', scored_possible_marks: '2.00',
        ungraded_possible_marks: '3.00', final_percentage: null,
      });
      expect(pending.items).toHaveLength(2);
      for (const item of pending.items) {
        expect(item).toMatchObject({ correct_answer: null, explanation: null, student_feedback: null });
      }
      await expect.soft(student.getByRole('heading', { name: title })).toHaveCount(1);
      await student.screenshot({ path: info.outputPath('pending.png'), fullPage: true });
    });

    await test.step('Lecturer applies the rubric and distinguishes public and private feedback', async () => {
      await staff.goto('/review');
      const attempt = new URL(student.url()).pathname.split('/').filter(Boolean).pop()!;
      const item = staff.getByRole('article').filter({ hasText: attempt.slice(0, 8) });
      await expect(item).toContainText(answer);
      await expect(item).toContainText('Give a suitable example');
      await item.locator('input').fill('2');
      await item.getByLabel('Student feedback').fill(feedback);
      await item.getByLabel('Private reviewer rationale').fill(privateNote);
      await item.getByRole('button', { name: 'Submit review' }).click();
      await expect(staff.getByText(/final result is now available/i)).toBeVisible();
    });

    await test.step('The student reopens the same CAT from history and sees only released feedback', async () => {
      const resultUrl = student.url();
      await student.goto('/results');
      const response = resultResponse();
      await student.getByRole('link').filter({ hasText: title }).click();
      await expect(student).toHaveURL(resultUrl);
      await expect(student.getByText('Finalized result', { exact: true })).toBeVisible();
      await expect(student.getByText('80.00% final')).toBeVisible();
      await expect(student.getByText(feedback, { exact: false })).toBeVisible();
      await expect(student.getByText('Correct: Pop')).toBeVisible();
      const final = await (await response).json();
      expect(final).toMatchObject({ status: 'graded_final', scored_marks: '4.00',
        scored_possible_marks: '5.00', final_percentage: '80.00' });
      expect(final.items[1]).toMatchObject({ student_feedback: feedback, awarded: '2.00' });
      expect(JSON.stringify(final)).not.toContain(privateNote);
      expect(JSON.stringify(final)).not.toContain('Give a suitable example');
      await expect.soft(student.getByRole('heading', { name: title })).toHaveCount(1);
      await student.screenshot({ path: info.outputPath('final.png'), fullPage: true });
    });
  } finally {
    await student.close();
  }
});

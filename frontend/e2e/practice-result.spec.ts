import { expect, test } from "@playwright/test";

const id = "01234567-0123-4567-89ab-000000000003";
const path = "/api/nicat/attempts/" + id;
const summary = { title: "Practice · Structures", correct: 0, incorrect: 1, unanswered: 1, retry_count: 1 };
const question = { question_id: "q1", prompt: "Which structure is FIFO?", selected_answer: "Stack",
    outcome: "incorrect", correct_answer: "Queue", explanation: "First in, first out.", possible: "1", awarded: "0" };

test.beforeEach(async ({ page }) => {
    await page.route("**/api/nicat/me", route => route.fulfill({ json: { features: {} } }));
});

test("review separates skips and handles a stale retry pool", async ({ page }) => {
    await page.route("**" + path + "/result", route => route.fulfill({ json: {
        attempt_id: id, status: "graded_final", scored_marks: "0", scored_possible_marks: "2",
        final_percentage: "0", practice_summary: summary, items: [question,
            { ...question, question_id: "q2", prompt: "Select a FIFO example.", selected_answer: null, outcome: "unanswered" }],
    } }));
    await page.route("**" + path + "/retry", route => {
        expect(route.request().method()).toBe("POST");
        expect(route.request().postData()).toBeNull();
        return route.fulfill({ status: 409, json: { code: "attempt_conflict" } });
    });
    await page.goto("/results/" + id);
    await expect(page.getByText(/Only 1 of 2 missed questions/)).toBeVisible();
    await expect(page.getByRole("article").first()).toContainText("Stack");
    await expect(page.getByRole("article").last()).toContainText("No answer");
    await page.getByRole("button", { name: "Retry missed questions (1)" }).click();
    await expect(page.getByText(/The available questions changed/)).toBeVisible();
    await expect(page.getByRole("article")).toHaveCount(2);
});

test("a perfect mobile result has no retry action", async ({ page }) => {
    await page.setViewportSize({ width: 360, height: 740 });
    await page.route("**" + path + "/result", route => route.fulfill({ json: {
        attempt_id: id, status: "graded_final", scored_marks: "1", scored_possible_marks: "1",
        final_percentage: "100.00",
        practice_summary: { ...summary, correct: 1, incorrect: 0, unanswered: 0, retry_count: 0 },
        items: [{ ...question, selected_answer: "Queue", outcome: "correct", awarded: "1" }],
    } }));
    await page.goto("/results/" + id);
    await expect(page.getByText("Perfect score!")).toBeVisible();
    await expect(page.getByRole("button", { name: /Retry missed/ })).toHaveCount(0);
    expect(await page.evaluate(() => document.body.scrollWidth)).toBeLessThanOrEqual(360);
});

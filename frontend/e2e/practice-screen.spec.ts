import { expect, test } from "@playwright/test";

const id = "01234567-0123-4567-89ab-000000000003";
const path = "/attempts/" + id;

test.beforeEach(async ({ page }) => {
    const questions = ["Which structure is first in, first out?", "Which structure uses push and pop?", "Select a linear structure."].map((prompt, i) => ({
        id: String(i), prompt, kind: "single_choice",
        options: [{ id: "a", text: "Queue" }, { id: "b", text: "Stack" }],
        response: null as null | { selected_option_id: string },
    }));
    await page.route("**/api/nicat/me", route => route.fulfill({ json: { features: {} } }));
    await page.route("**/api/nicat" + path, route => route.fulfill({ json: {
        id, status: "in_progress", mode: "practice", exam_title: "Practice · Data Structures", questions,
    } }));
    await page.route("**/responses/*", route => {
        const index = Number(route.request().url().split("/").pop());
        questions[index].response = route.request().postDataJSON();
        return route.fulfill({ json: { saved_at: new Date().toISOString() } });
    });
    await page.goto(path);
});

test("keyboard selection, skip and reload restore confirmed choices and position", async ({ page }) => {
    await expect(page.getByRole("radio")).toHaveCount(2);
    await page.getByRole("radio").first().focus();
    await page.keyboard.press("Space");
    await expect(page.getByText("1 of 3 saved")).toBeVisible();
    await page.keyboard.press("ArrowDown");
    await expect(page.getByLabel("Stack")).toBeChecked();
    await page.getByRole("button", { name: "Next", exact: true }).click();
    await page.getByRole("button", { name: "Skip" }).click();
    await page.reload();
    await expect(page.getByText("Question 3 of 3")).toBeVisible();
    await page.getByText("Previous").click();
    await expect(page.getByRole("radio", { checked: true })).toHaveCount(0);
    await page.getByText("All questions").click();
    await page.getByRole("button", { name: "Question 1, saved" }).click();
    await expect(page.getByRole("navigation")).toBeHidden();
    await expect(page.getByLabel("Stack")).toBeChecked();
});

test("failed change keeps the confirmed option until retry succeeds", async ({ page }) => {
    await page.getByLabel("Queue").check();
    await expect(page.getByText("1 of 3 saved")).toBeVisible();
    await page.route("**/responses/0", route => route.fulfill({ status: 503, json: {} }), { times: 1 });
    await page.getByLabel("Stack").click();
    await expect(page.getByRole("alert").filter({ hasText: "Could not confirm" })).toBeVisible();
    await expect(page.getByLabel("Queue")).toBeChecked();
    await expect(page.getByText("Submit practice")).toBeDisabled();
    await page.getByText("Retry save").click();
    await expect(page.getByText("Next", { exact: true })).toBeEnabled();
    await page.reload();
    await expect(page.getByLabel("Stack")).toBeChecked();
});

test.describe("mobile", () => {
    test.use({ viewport: { width: 360, height: 740 }, hasTouch: true, colorScheme: "dark" });
    test("tap a label and jump to an unanswered question", async ({ page }) => {
        await page.getByText("Queue", { exact: true }).tap();
        await expect(page.getByText("1 of 3 saved")).toBeVisible();
        await page.getByText("All questions").tap();
        await page.getByRole("button", { name: "Question 3, unanswered" }).tap();
        await expect(page.getByText("Question 3 of 3")).toBeVisible();
        expect(await page.evaluate(() => document.body.scrollWidth)).toBeLessThanOrEqual(360);
    });
});

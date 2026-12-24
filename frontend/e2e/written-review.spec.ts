import { randomUUID } from "node:crypto";
import { expect, test, type Page } from "@playwright/test";

async function login(page: Page, email: string, password: string) {
    await page.goto("/login");
    await page.getByLabel("Email address").fill(email);
    await page.getByLabel("Password").fill(password);
    await page.getByRole("button", { name: "Sign in" }).click();
    await expect(page).toHaveURL(/\/(dashboard|staff)\/?$/);
}

test("a reviewer grades a written answer and the student sees only public feedback", async ({
    page, browser, baseURL,
}) => {
    const { NICAT_E2E_REVIEWER_EMAIL: email, NICAT_E2E_REVIEWER_PASSWORD: password } = process.env;
    test.skip(process.env.NICAT_E2E_DATABASE_ISOLATED !== "yes" || !email || !password,
        "Requires the disposable DSA pilot and a separate test marker.");

    const id = randomUUID();
    const student = `written-${id}@example.test`;
    const secret = `Test!${randomUUID()}`;
    await page.goto("/register");
    await page.getByLabel("Email address").fill(student);
    await page.getByLabel("Password", { exact: true }).fill(secret);
    await page.getByLabel("Confirm password").fill(secret);
    await page.getByRole("button", { name: "Create account" }).click();
    await expect(page).toHaveURL(/\/login\/?(?:\?.*)?$/);
    await login(page, student, secret);
    await page.goto("/review");
    await expect(page.getByText(/cannot mark exam answers/i)).toBeVisible();
    await page.goto("/exams");
    await page.locator("article").filter({ hasText: "NiCat DSA Pilot" })
        .getByRole("link", { name: /view exam/i }).click();
    await page.getByRole("button", { name: /start examination/i }).click();
    await page.getByRole("button", { name: "Question 11", exact: true }).click();
    const saved = page.waitForResponse(r => r.request().method() === "PUT" && r.url().includes("/responses/"));
    await page.locator("textarea").fill(`Synthetic written answer ${id}`);
    expect((await saved).status()).toBe(200);
    page.once("dialog", dialog => void dialog.accept());
    await page.getByRole("button", { name: /submit examination/i }).click();
    await expect(page.getByText("Review in progress", { exact: true })).toBeVisible();
    await expect(page.getByText(/% final/)).toHaveCount(0);

    const reviewer = await browser.newPage({ baseURL });
    const feedback = "Address each step of the algorithm.";
    const rationale = `No criteria met for ${id}`;
    try {
        await login(reviewer, email!, password!);
        await reviewer.goto("/review");
        const item = reviewer.locator("article").filter({ hasText: id });
        await item.locator("input").fill("0");
        await item.getByLabel("Student feedback").fill(feedback);
        await item.getByLabel("Private reviewer rationale").fill(rationale);
        await item.getByRole("button", { name: "Submit review" }).click();
        await expect(reviewer.getByText(/final result is now available/i)).toBeVisible();
    } finally {
        await reviewer.close();
    }
    const result = page.waitForResponse(r => new URL(r.url()).pathname.endsWith("/result"));
    await page.reload();
    await expect(page.getByText("Finalized result", { exact: true })).toBeVisible();
    await expect(page.getByText(feedback, { exact: false })).toBeVisible();
    expect(await (await result).text()).not.toContain(rationale);
});

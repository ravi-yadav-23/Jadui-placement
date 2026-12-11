import { expect, test } from '@playwright/test'

// "Try the demo": one click from the landing page into a read-only account that looks like a student 8 weeks into
// their plan. Nothing can be changed and the coach (AI) is switched off.
test('the demo account: look around, nothing can change, the coach is off', async ({ page }) => {
  test.setTimeout(90_000)
  await page.goto('/demo')                                                  // the shareable link (the landing button calls the same)
  await expect(page).toHaveURL(/\/dashboard$/, { timeout: 30_000 })
  await expect(page.getByTestId('demo-banner')).toBeVisible()
  await expect(page.getByTestId('welcome')).toHaveCount(0)                  // not an empty new account
  await expect(page.getByTestId('readiness')).toBeVisible()

  // Planner: real progress, but no re-plan and no ticking.
  await page.getByRole('link', { name: 'Planner' }).first().click()
  await expect(page.getByTestId('demo-note')).toBeVisible()
  await expect(page.getByRole('button', { name: 'Re-plan' })).toHaveCount(0)
  const box = page.getByTestId('task-row').first().getByRole('checkbox')
  await expect(box).toBeDisabled()

  // Interviews and resumes from the past are there to open.
  await page.getByRole('link', { name: 'Interviews' }).first().click()
  await expect(page.getByTestId('start-interview')).toHaveCount(0)
  await expect(page.getByText('CS fundamentals').first()).toBeVisible()
  await page.getByRole('link', { name: 'Resume' }).first().click()
  await expect(page.getByTestId('upload-dropzone')).toHaveCount(0)

  // The coach explains it's off, everywhere.
  await page.getByRole('link', { name: 'Coach' }).first().click()
  await expect(page.getByTestId('coach-locked')).toBeVisible()
  await expect(page.getByTestId('coach-input')).toHaveCount(0)

  await page.getByTestId('exit-demo').click()
  await expect(page).toHaveURL(/\/$/)
  await expect(page.getByTestId('demo-banner')).toHaveCount(0)
})

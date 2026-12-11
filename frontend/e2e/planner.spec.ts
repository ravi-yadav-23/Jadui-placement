import { expect, test } from '@playwright/test'

// Memory-DB + fake-LLM backend. The questionnaire's defaults are a 3rd-year student, 2 h weekdays, 4 h weekends.
test('questionnaire -> preview -> plan -> tick a task -> today dashboard', async ({ page }) => {
  await page.goto('/dashboard/planner/setup')   // (a re-run may already have a plan; setup works either way)

  await expect(page.getByRole('heading', { name: 'About you' })).toBeVisible()
  for (let step = 0; step < 6; step++) await page.getByTestId('wizard-next').click()
  const preview = page.getByTestId('plan-preview')
  await expect(preview).toBeVisible()
  await expect(preview).toContainText('Where your time goes')
  await expect(preview).toContainText('DSA')

  await page.getByTestId('create-plan').click()
  await expect(page).toHaveURL(/\/dashboard\/planner$/)
  // The AI tailoring runs right after the plan is created; tasks can be ticked once it lands.
  await expect(page.getByTestId('tailoring-pending')).toBeHidden({ timeout: 15_000 })
  const today = page.getByTestId('today-block')
  await expect(today.getByTestId('task-row').first()).toBeVisible()

  const first = today.getByTestId('task-row').first().getByRole('checkbox')
  await first.check()
  await expect(first).toBeChecked()

  await page.getByRole('tab', { name: 'Roadmap' }).click()
  await expect(page.getByText('Week by week')).toBeVisible()
  await page.getByRole('tab', { name: 'Progress' }).click()
  await expect(page.getByText('By subject')).toBeVisible()

  await page.getByRole('link', { name: 'Today' }).click()
  await expect(page.getByTestId('readiness')).toBeVisible()
  // The checklist hides once every setup step is done (the resume and interview specs may finish first).
  const checklist = page.getByTestId('setup-checklist')
  if (await checklist.count()) await expect(checklist).toContainText('Create your study plan')

  // Coming back: the plan from the last visit shows at once (read-only, "Updating…") while the fresh one loads.
  await page.route('**/api/v2/plans/current', async (route) => {
    await new Promise((r) => setTimeout(r, 2500))
    await route.continue()
  })
  await page.goto('/dashboard/planner')
  await expect(page.getByTestId('updating')).toBeVisible()
  await expect(page.getByTestId('today-block')).toBeVisible()
  await expect(page.getByTestId('today-block').getByRole('checkbox').first()).toBeDisabled()
  await expect(page.getByTestId('updating')).toBeHidden({ timeout: 10_000 })
  await expect(page.getByTestId('today-block').getByRole('checkbox').first()).toBeEnabled()
})

test('coach answers from the plan and its action button works', async ({ page }) => {
  await page.goto('/dashboard/coach')
  await page.getByTestId('coach-input').fill('I finished my first task today.')
  await page.getByTestId('coach-input').press('Enter')
  const reply = page.getByTestId('coach-reply').last()
  await expect(reply).toContainText('Next up:')
  const done = reply.getByTestId('coach-action').filter({ hasText: 'Mark it done' })
  await done.click()
  await expect(done).toBeDisabled()
  await reply.getByTestId('coach-action').filter({ hasText: 'Open planner' }).click()
  await expect(page).toHaveURL(/\/dashboard\/planner/)
})

test('editing answers updates the same plan and keeps ticked work', async ({ page }) => {
  const runWizard = async () => {
    await page.goto('/dashboard/planner/setup')
    await expect(page.getByRole('heading', { name: 'About you' })).toBeVisible()
    for (let step = 0; step < 6; step++) await page.getByTestId('wizard-next').click()
    await expect(page.getByTestId('plan-preview')).toBeVisible()
  }
  await runWizard()                                    // make sure there is a plan (create or update)
  await page.getByTestId('create-plan').click()
  await expect(page).toHaveURL(/\/dashboard\/planner$/)
  await expect(page.getByTestId('tailoring-pending')).toBeHidden({ timeout: 15_000 })
  const firstBox = () => page.getByTestId('today-block').getByTestId('task-row').first().getByRole('checkbox')
  await firstBox().check()
  await expect(firstBox()).toBeChecked()

  await runWizard()
  await expect(page.getByTestId('plan-mode')).toContainText('keeps your progress')
  await expect(page.getByTestId('create-plan')).toHaveText(/Update my plan/)
  await page.getByTestId('create-plan').click()
  await expect(page).toHaveURL(/\/dashboard\/planner$/)
  await expect(firstBox()).toBeChecked()               // the ticked task survived the edit
})

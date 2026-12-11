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

test('after ticking a task one tap says how it went, and the coach adds time with a preview', async ({ page }) => {
  await page.goto('/dashboard/planner/setup')
  await expect(page.getByRole('heading', { name: 'About you' })).toBeVisible()
  for (let step = 0; step < 6; step++) await page.getByTestId('wizard-next').click()
  await page.getByTestId('create-plan').click()
  await expect(page).toHaveURL(/\/dashboard\/planner$/)
  await expect(page.getByTestId('tailoring-pending')).toBeHidden({ timeout: 15_000 })
  await expect(page.getByTestId('forecast-badge')).toBeVisible()

  const row = page.getByTestId('task-row')   // (earlier tests may have ticked all of today)
    .filter({ has: page.getByRole('checkbox', { checked: false }) }).first()
  const id = await row.getByRole('checkbox').getAttribute('aria-label')
  await row.getByRole('checkbox').check()
  const ticked = page.getByTestId('task-row').filter({ has: page.getByRole('checkbox', { name: id!.replace('as done', 'as not done') }) })
  const feedback = ticked.getByTestId('task-feedback')
  await expect(feedback).toBeVisible()
  const groups = feedback.getByRole('group')
  if (await groups.count() === 2) await groups.first().getByRole('button').nth(1).click()   // took as long as planned
  await groups.last().getByRole('button').nth(2).click()                                     // felt hard
  await expect(feedback).toContainText('Saved')

  await page.getByRole('tab', { name: 'Progress' }).click()
  await expect(page.getByTestId('pace-card')).toContainText('What the plan learned about you')

  await page.goto('/dashboard/coach')
  await page.getByTestId('coach-input').fill('I have more time now, can I study more?')
  await page.getByTestId('coach-input').press('Enter')
  const action = page.getByTestId('coach-reply').last().getByTestId('coach-action').filter({ hasText: 'Add 30 min a day' })
  await action.click()
  await expect(page.getByTestId('coach-action-preview')).toContainText('every study day')
  await page.getByTestId('coach-action-apply').click()
  await expect(action).toBeDisabled()
})

test('a drive date, the calendar link and the focus timer', async ({ page }) => {
  await page.goto('/dashboard/planner/setup')
  await expect(page.getByRole('heading', { name: 'About you' })).toBeVisible()
  for (let step = 0; step < 6; step++) await page.getByTestId('wizard-next').click()
  await page.getByTestId('create-plan').click()
  await expect(page).toHaveURL(/\/dashboard\/planner$/)
  await expect(page.getByTestId('tailoring-pending')).toBeHidden({ timeout: 15_000 })

  await page.getByTestId('add-drive').click()
  await page.getByLabel('Company or test').fill('TCS NQT')
  const day = new Date(Date.now() + 12 * 86_400_000 + 330 * 60_000).toISOString().slice(0, 10)
  await page.getByLabel('Date').fill(day)
  await page.getByTestId('save-drive').click()
  await expect(page.getByTestId('drives-card')).toContainText('TCS NQT')
  await expect(page.getByTestId('drives-card')).toContainText('Service-company test')

  await page.getByTestId('calendar-button').click()
  await expect(page.getByTestId('calendar-url')).toHaveValue(/\/api\/v2\/calendar\/.+\.ics$/)
  await page.getByRole('button', { name: 'Close' }).last().click()

  const row = page.getByTestId('task-row').filter({ has: page.getByRole('checkbox', { checked: false }) }).first()
  const label = await row.getByRole('checkbox').getAttribute('aria-label')
  await row.hover()
  await row.getByRole('button', { name: 'Start focus timer' }).click()
  await expect(page.getByTestId('focus-bar')).toBeVisible()
  await page.getByTestId('focus-finish').click()
  await expect(page.getByTestId('focus-bar')).toBeHidden()
  await expect(page.getByRole('checkbox', { name: label!.replace('as done', 'as not done') })).toBeChecked()
})

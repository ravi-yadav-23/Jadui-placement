import { expect, type Page } from '@playwright/test'

/** Walks the setup questionnaire to the preview. Nothing that shapes the plan is preselected, so every question
 * is answered here: a 3rd-year B.Tech student, product companies, 2 h weekdays + 4 h weekends, Python. */
export async function answerWizard(page: Page) {
  await page.goto('/dashboard/planner/setup')   // (a re-run may already have a plan; setup works either way)
  await expect(page.getByRole('heading', { name: 'About you' })).toBeVisible()
  const next = page.getByTestId('wizard-next')
  const radio = (group: string, name: string | RegExp) => page.getByRole('radiogroup', { name: group, exact: true }).getByRole('radio', { name })

  await page.getByRole('button', { name: /College student/ }).click()
  await page.getByLabel('Degree', { exact: true }).selectOption('btech')
  await radio('Year of study', '3rd year').click()
  await radio('Goal', 'Full-time placement').click()
  await next.click()

  await page.getByRole('button', { name: /SDE \(general\)/ }).click()
  if (await next.isDisabled()) await page.getByRole('button', { name: /Product \/ startups/ }).click()
  await next.click()

  await page.getByLabel('Each weekday (Mon-Fri)').fill('2')
  await page.getByLabel('Each weekend day').fill('4')
  await page.getByLabel('Rest day', { exact: true }).selectOption('none')
  await radio('Study time', /Evening/).click()
  await next.click()

  await radio('Session length', '1 hour').click()
  await page.getByRole('button', { name: /A video/ }).click()
  await next.click()

  await page.getByLabel('Language', { exact: true }).selectOption('python')
  await radio('Comfort with the language', 'Comfortable').click()
  for (const group of await page.getByTestId('ratings').getByRole('radiogroup').all()) {
    await group.getByRole('radio', { name: 'Basics' }).click()
  }
  await page.getByRole('button', { name: /Not yet/ }).click()
  await next.click()

  await radio('Problems solved', 'Under 50').click()
  await radio('Problem level', 'Mostly easy').click()
  await radio('Projects', '1').click()
  await next.click()

  await next.click()                              // what we already know (nothing to answer)
  await expect(page.getByTestId('plan-preview')).toBeVisible()
  await expect(page.getByTestId('your-answers')).toContainText('Python (comfortable)')
}

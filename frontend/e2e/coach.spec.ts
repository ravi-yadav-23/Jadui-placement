import { expect, test } from '@playwright/test'

// The coach is one click away from the dashboard's insights and opens as a panel over any page, already asked.
test('an insight opens the coach panel with its question asked', async ({ page }) => {
  await page.goto('/dashboard')
  const insights = page.getByTestId('insights')
  await expect(insights).toContainText("You haven't taken a mock interview yet")

  await insights.getByTestId('insight-ask').first().click()
  const panel = page.getByRole('dialog', { name: 'Coach' })
  await expect(panel).toBeVisible()
  await expect(panel.getByText('Which kind of mock interview should I take next, and why?')).toBeVisible()
  await expect(panel.getByTestId('coach-reply').last()).toBeVisible({ timeout: 20_000 })

  await page.keyboard.press('Escape')
  await expect(panel).toBeHidden()
})

test('the coach launcher is on every page and knows which page it is', async ({ page }) => {
  await page.goto('/dashboard/planner')
  let sentPage = ''
  await page.route('**/api/v2/coach/messages', async (route) => {
    if (route.request().method() === 'POST') sentPage = route.request().postDataJSON().page
    await route.continue()
  })
  await page.getByTestId('coach-launcher').click()
  await page.getByTestId('coach-input').fill('Is my plan realistic?')
  await page.getByTestId('coach-input').press('Enter')
  await expect(page.getByTestId('coach-reply').last()).toBeVisible({ timeout: 20_000 })
  expect(sentPage).toBe('/dashboard/planner')
})

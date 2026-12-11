import { expect, test } from '@playwright/test'

// The coach is one click away from the dashboard's insights and opens as a panel over any page, already asked.
// A brand-new user sees the welcome screen (starter questions); once anything is set up, the insights row.
test('an insight opens the coach panel with its question asked', async ({ page }) => {
  await page.goto('/dashboard')
  const welcome = page.getByTestId('welcome')
  const insights = page.getByTestId('insights')
  await expect(welcome.or(insights)).toBeVisible()

  const panel = page.getByRole('dialog', { name: 'Coach' })
  if (await welcome.isVisible()) {
    const starter = welcome.getByTestId('welcome-ask').first()
    const question = await starter.getAttribute('data-question')
    await starter.click()
    await expect(panel).toBeVisible()
    await expect(panel.getByText(question ?? '').first()).toBeVisible()
  } else {
    await expect(insights).toContainText("You haven't taken a mock interview yet")
    await insights.getByTestId('insight-ask').first().click()
    await expect(panel).toBeVisible()
    await expect(panel.getByText('Which kind of mock interview should I take next, and why?')).toBeVisible()
  }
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

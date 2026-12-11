import { expect, test } from '@playwright/test'

// The coach is one click away from the dashboard's insights and opens as a panel over any page, already asked.
// A brand-new user sees the welcome screen (starter questions); once anything is set up, the insights row.
test('an insight opens the coach panel with its question asked', async ({ page }) => {
  await page.goto('/dashboard')
  const welcome = page.getByTestId('welcome')
  const insights = page.getByTestId('insights')
  await expect(welcome.or(insights)).toBeVisible()

  const panel = page.getByRole('dialog', { name: 'Coach' })
  // Which insights show depends on what the other specs (running in parallel, same user) have done already.
  const ask = (await welcome.isVisible())
    ? welcome.getByTestId('welcome-ask').first()
    : insights.getByTestId('insight-ask').first()
  const question = await ask.getAttribute('data-question')
  expect(question).toBeTruthy()
  await ask.click()
  await expect(panel).toBeVisible()
  await expect(panel.getByText(question ?? '').first()).toBeVisible()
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

test('the coach keeps past conversations: start a new chat, then reopen the old one', async ({ page }) => {
  const id = Date.now().toString(36)                      // unique text, so reruns against one backend don't clash
  const firstQuestion = `First chat ${id}: how do I revise DBMS?`
  const secondQuestion = `Second chat ${id}: mock interview tips?`
  await page.goto('/dashboard/coach')
  const history = page.getByTestId('coach-history')
  await history.getByTestId('coach-new-chat').click()
  await page.getByTestId('coach-input').fill(firstQuestion)
  await page.getByTestId('coach-input').press('Enter')
  await expect(page.getByTestId('coach-reply').last()).toBeVisible({ timeout: 20_000 })

  await history.getByTestId('coach-new-chat').click()
  await expect(page.getByTestId('coach-starter').first()).toBeVisible()     // an empty, new conversation
  await page.getByTestId('coach-input').fill(secondQuestion)
  await page.getByTestId('coach-input').press('Enter')
  await expect(page.getByTestId('coach-reply').last()).toBeVisible({ timeout: 20_000 })

  const first = history.getByRole('button', { name: new RegExp(`^First chat ${id}`) })
  await expect(first).toBeVisible()
  await first.click()
  await expect(page.getByText(firstQuestion)).toHaveCount(2)                // in the history list and the chat
  await expect(page.getByText(secondQuestion)).toHaveCount(1)               // only in the history list
})

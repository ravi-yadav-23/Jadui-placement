import { expect, test } from '@playwright/test'

// The free backend host sleeps when idle and can be unreachable: the app must say so instead of looking broken.

test('a slow-to-wake backend shows "Starting the server", then clears', async ({ page }) => {
  await page.route('**/health', async (route) => {
    await new Promise((r) => setTimeout(r, 4000))
    await route.continue()
  })
  await page.goto('/auth/login')
  await expect(page.getByRole('status').filter({ hasText: 'Starting the server' })).toBeVisible()
  await expect(page.getByText('Starting the server')).toBeHidden({ timeout: 15_000 })
})

test('an unreachable backend shows a retry banner', async ({ page }) => {
  test.setTimeout(60_000)
  await page.route('**/health', (route) => route.abort('connectionrefused'))
  await page.goto('/auth/login')
  await expect(page.getByText("Can't reach the server.")).toBeVisible({ timeout: 40_000 })
  await page.unroute('**/health')
  await page.getByRole('button', { name: 'Try again' }).click()
  await expect(page.getByText("Can't reach the server.")).toBeHidden({ timeout: 15_000 })
})

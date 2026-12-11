import { expect, test } from '@playwright/test'

// Runs against the memory-DB + fake-LLM backend. Questions come first: a cross-question is picked from the written
// list (no AI call), and every answer is scored together at the end. A vague answer always earns a follow-up.
const VAGUE = 'I am not completely sure about this one, I would need to look it up.'

test('fundamentals interview: answer -> follow-up -> next question -> end -> report', async ({ page }) => {
  page.on('dialog', (dialog) => dialog.accept())   // "End the interview now?"
  await page.goto('/dashboard/interview')
  await expect(page.getByRole('heading', { name: 'Mock interviews' })).toBeVisible()

  await page.getByTestId('track-fundamentals').click()
  await page.getByRole('button', { name: 'Practice mode' }).click()
  await page.locator('input[type=range]').fill('3')
  await page.getByTestId('start-interview').click()

  await expect(page).toHaveURL(/\/dashboard\/interview\/[\w-]+$/)
  await expect(page.getByTestId('progress')).toHaveText('Question 1 of 3')
  await expect(page.getByTestId('speaker-toggle')).toBeVisible()

  // A vague answer misses the key points -> the interviewer asks a written follow-up, straight away.
  await page.getByTestId('answer-box').fill(VAGUE)
  await page.getByTestId('submit-answer').click()
  await expect(page.getByText('Follow-up question')).toBeVisible()
  await expect(page.getByText(VAGUE)).toBeVisible()                    // the answer stays in the conversation

  // Answering the follow-up moves on (never a second follow-up); practice mode then shows the key points.
  await page.getByTestId('answer-box').fill(VAGUE)
  await page.getByTestId('submit-answer').click()
  await expect(page.getByTestId('progress')).toHaveText('Question 2 of 3')
  await expect(page.getByTestId('key-points')).toBeVisible()

  // End early: the report covers the answered question only.
  await page.getByTestId('finish-interview').click()
  const report = page.getByTestId('interview-report')
  await expect(report).toBeVisible()
  await expect(page.getByTestId('interview-score')).toBeVisible()
  await expect(report).toContainText('A strong answer covers')
  await expect(report).toContainText('Follow-up:')

  await page.getByRole('link', { name: 'All interviews' }).click()
  await expect(page.getByText('CS fundamentals').last()).toBeVisible()
})

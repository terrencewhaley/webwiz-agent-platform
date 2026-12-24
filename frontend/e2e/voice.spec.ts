import { expect, test, type Page } from '@playwright/test'

/**
 * The microphone button in real Chrome, at phone size, with a pretend speech service (an automated
 * test can't speak). Real microphones need the manual checklist in docs/widget-ui-guide.md.
 */
test.use({ viewport: { width: 390, height: 844 }, deviceScaleFactor: 2 })

const CORS = {
  'access-control-allow-origin': 'http://localhost:5199',
  'access-control-allow-headers': 'content-type',
  'access-control-allow-methods': 'GET, POST, OPTIONS',
}

async function setup(page: Page, voiceEnabled: boolean) {
  const sent: string[] = []
  await page.route('http://localhost:8000/**', async (route) => {
    const request = route.request()
    if (request.method() === 'OPTIONS') return route.fulfill({ status: 204, headers: CORS })
    if (new URL(request.url()).pathname !== '/v1/chat') {
      return route.fulfill({ headers: CORS, json: { business_name: 'Sunny Side Bakery', welcome_message: 'Hi!', theme_color: '#b45309', voice_enabled: voiceEnabled } })
    }
    sent.push(request.postDataJSON().messages.at(-1).content)
    return route.fulfill({ headers: CORS, json: { reply: 'We open at 6am.', lead_captured: false } })
  })
  await page.addInitScript(() => {
    class Fake {
      onresult: any
      onend: any
      start() {
        setTimeout(() => this.onresult?.({ results: [[{ transcript: 'What time do you open' }]] }), 100)
      }
      stop() {
        setTimeout(() => this.onend?.(), 50)
      }
      abort() {
        ;(window as any).__micReleased = true
      }
    }
    ;(window as any).SpeechRecognition = (window as any).webkitSpeechRecognition = Fake
  })
  await page.goto('/')
  await expect(page.locator('[data-ww="launcher"]')).toBeVisible()
  return sent
}

test('a visitor asks a question by talking', async ({ page }) => {
  const sent = await setup(page, true)
  await page.getByRole('button', { name: 'Talk to Sunny Side Bakery' }).click()
  const panel = page.locator('[data-ww="panel"]')
  await expect(panel).toContainText('What time do you open')
  await expect(panel).toContainText('may use an online service')
  await page.waitForTimeout(600) // let the opening movement finish before the picture
  await page.screenshot({ path: 'e2e/screenshots/voice-listening.png' })

  await page.getByRole('button', { name: "I'm done talking" }).click()
  await expect(page.locator('[data-ww="messages"]')).toContainText('We open at 6am.')
  expect(sent).toEqual(['What time do you open'])
})

test('"Type instead" releases the microphone and sends nothing', async ({ page }) => {
  const sent = await setup(page, true)
  await page.getByRole('button', { name: 'Talk to Sunny Side Bakery' }).click()
  await expect(page.locator('[data-ww="panel"]')).toContainText('What time do you open')
  await page.getByRole('button', { name: 'Type instead' }).click()
  await expect(page.locator('[data-ww="input"]')).toBeVisible()
  expect(await page.evaluate(() => (window as any).__micReleased)).toBe(true)
  expect(sent).toEqual([])
})

test('there is no microphone button unless the client switched it on', async ({ page }) => {
  await setup(page, false)
  await expect(page.getByRole('button', { name: /^Talk/ })).toHaveCount(0)
})

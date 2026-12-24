import { expect, test } from '@playwright/test'

/**
 * A whole order placed by tapping cards, at phone size, on the page with hostile CSS.
 * The API is faked (page.route), so this needs no backend and makes no Claude calls.
 */
test.use({ viewport: { width: 390, height: 844 }, deviceScaleFactor: 2 })

const CORS = {
  'access-control-allow-origin': 'http://localhost:5199',
  'access-control-allow-headers': 'content-type',
  'access-control-allow-methods': 'GET, POST, OPTIONS',
}

const REPLIES = [
  {
    reply: 'We have sourdough and rye today. How many of each would you like?',
    lead_captured: false,
    cards: [
      { type: 'hologram' }, // from some future server: skipped
      { type: 'choices', quantity: true, options: [{ label: 'Sourdough', price: '$9' }, { label: 'Rye', price: '$8' }] },
    ],
  },
  {
    reply: 'Great choice. Would Friday or Saturday morning suit you for pickup?',
    lead_captured: false,
    cards: [{ type: 'times', times: [{ day: 'Friday', time: '8:30 AM' }, { day: 'Saturday', time: '9:00 AM' }] }],
  },
  { reply: "Thanks! I'll pass your request on to the bakery.", lead_captured: false },
]

test('a visitor orders by tapping cards', async ({ page }) => {
  const sent: { role: string; content: string }[][] = []
  await page.route('http://localhost:8000/**', async (route) => {
    const request = route.request()
    if (request.method() === 'OPTIONS') return route.fulfill({ status: 204, headers: CORS })
    if (new URL(request.url()).pathname !== '/v1/chat') {
      return route.fulfill({ headers: CORS, json: { business_name: 'Sunny Side Bakery', welcome_message: 'Hi! What can I get you?', theme_color: '#b45309' } })
    }
    sent.push(request.postDataJSON().messages)
    return route.fulfill({ headers: CORS, json: REPLIES[sent.length - 1] })
  })

  await page.goto('/')
  await page.locator('[data-ww="launcher"]').click()
  await page.locator('[data-ww="input"]').fill('I would like some bread')
  await page.locator('[data-ww="send"]').click()

  const cards = page.locator('[data-ww="cards"]')
  await expect(cards.getByRole('button', { name: 'Add an item to continue' })).toBeDisabled()
  await cards.getByRole('button', { name: 'One more Sourdough' }).click()
  await cards.getByRole('button', { name: 'One more Sourdough' }).click()
  await cards.getByRole('button', { name: 'One more Rye' }).click()
  await page.waitForTimeout(600) // let the opening movement finish before the picture
  await page.screenshot({ path: 'e2e/screenshots/cards-order.png' })
  await cards.getByRole('button', { name: 'Continue' }).click()

  await expect(cards.getByRole('button', { name: /Friday/ })).toBeVisible()
  await expect(cards).toHaveCount(1) // the answered card is gone
  await page.waitForTimeout(600)
  await page.screenshot({ path: 'e2e/screenshots/cards-times.png' })
  await cards.getByRole('button', { name: /Friday/ }).click()

  await expect(page.locator('[data-ww="messages"]')).toContainText('pass your request on')
  await expect(cards).toHaveCount(0)

  // Each tap was an ordinary chat message, and the cards themselves were never sent back.
  expect(sent.map((messages) => messages.at(-1))).toEqual([
    { role: 'user', content: 'I would like some bread' },
    { role: 'user', content: '2 Sourdough, 1 Rye' },
    { role: 'user', content: 'Friday at 8:30 AM' },
  ])
  expect(sent.flat().every((message) => Object.keys(message).join() === 'role,content')).toBe(true)
})

# Guide to the widget UI

## What is built

The chat bar is in place: a slim bar at the bottom of the page that opens into a panel.

| File | What it does |
|---|---|
| `ChatWidget.tsx` | The bar and panel: greeting, conversation, errors, listening screen |
| `AnswerCards.tsx` | The cards a reply can carry: choices, times, contact details, link |
| `cards.ts` | The card types (the contract with `/v1/chat`) and the https-only link check |
| `voice.ts` | What the widget needs from a microphone. No mic buttons appear without it |
| `palette.ts` | Turns one brand color into a full, readable color scheme |
| `motion.ts` | Scripted movement; skipped for visitors who prefer reduced motion |
| `useChat.ts`, `api.ts`, `mount.tsx`, `color.ts`, `main.ts` | As before: chat logic, server calls, Shadow DOM, color checks, entry point |

**Cards are connected.** `/v1/chat` returns them when `ENABLE_TOOLS=true`. `parseCards` in `cards.ts`
checks each one again in the browser: a bad or unknown card is dropped and the reply text still shows.

**The microphone is connected** (`useVoice.ts`), and off until a client switches it on in the admin
(Settings, "Let visitors talk instead of type"). See "The microphone" below.

Using a card always sends an ordinary chat message (`"2 Sourdough, 1 Rye"`), so cards add no new way
to write data. It also means each tap counts as one AI reply against the client's monthly limit.

**What an order costs.** Measured with real Claude on a small bakery menu (5 scripted orders: pick
quantities, request a pickup time, leave contact details): **about 4 replies counted against the
monthly limit, about 5 Claude calls and about $0.08 in Claude cost per completed order**
(roughly 14,000 tokens in, 1,200 out). A client with a big document set may see extra search calls.
A Starter plan (300 replies) therefore covers roughly 75 full orders, not 300.

**Starter questions.** The three tap-to-ask questions on the opening screen come from the client's
Settings (up to 3, one per line, 60 characters each) via `starter_prompts` in the widget config. With none
set the widget uses its own (`starters.ts`). Custom ones get a neutral icon, because we can't know their topic.

**The admin preview.** The chat-window picture on the Settings tab is drawn from the same
`buildPalette` colors as the real widget, so a client sees the colors visitors will get.

## The microphone

It uses the browser's own speech recognition, so it costs nothing extra and we never receive audio.
Some browsers (Chrome, for example) send the audio to their own online service; the listening screen says so.
The words are sent as an ordinary chat message, either when the visitor presses "I'm done talking" or
after a pause. The button is hidden in browsers that can't do this.

The client's site must use https (localhost is fine for testing) and must not block `microphone` in a
`Permissions-Policy` header.

**Check by hand** in Chrome, Safari on a Mac, and Safari on an iPhone (automated tests can't speak):

1. Press the mic. The browser asks for permission the first time.
2. Talk. Your words appear, and "I'm done talking" sends them once.
3. Talk, then pause. The words are sent by themselves.
4. Say nothing. You see "We didn't hear anything".
5. Press "Type instead", then try again and close the chat. Nothing is sent and the browser's mic indicator goes off.
6. Block the mic in the browser's settings. You get a clear message and can still type.

## Colors

Use `bg-accent` / `text-on-accent` for the exact brand color, and `surface`, `bright`, `card` and
`muted` for the shades made from it. Text on any of them stays readable for every brand color
(`palette.test.ts` checks this), so don't put other colors under text.

## Run it

```bash
# terminal 1: the API (needs DEBUG=true in .env so localhost may call it)
cd backend && uv run uvicorn app.main:app --reload

# terminal 2: the widget, on a fake client website
cd frontend && nvm use        # picks Node 24 from .nvmrc
npm install                   # first time only
npm run dev                   # open http://localhost:5173
```

The page at `/` is a fake bakery website with a **deliberately hostile stylesheet** (huge lime
Comic Sans text, buttons forced to 3px, and so on). Your widget must look right on it.
`/?hostile=0` shows a well-behaved site. Use `?tenant=your-slug` to pick a client (default
`acme-dental`, which must exist in your database; create it in the `/dev` console).

## Keep these hooks (the tests use them)

Put these attributes on the matching elements and the browser tests will keep working with your design:

| Attribute | On |
|---|---|
| `data-ww="launcher"` | the button that opens the chat |
| `data-ww="panel"` | the chat window |
| `data-ww="messages"` | the scrolling list of messages |
| `data-ww="input"` | the text box |
| `data-ww="send"` | the send button |

## Checklist for a good widget

These are the things that separate "works on my machine" from "works on a stranger's website".

- **Text only.** Show messages as plain text (`{message.content}` in React, with `whitespace-pre-wrap`).
  Never use `dangerouslySetInnerHTML`. Replies come from an AI reading documents, so treat them as untrusted.
- **Accessible.** A real `<button>` for the launcher with an `aria-label`, `role="log"` and
  `aria-live="polite"` on the message list, visible focus styles, Escape to close, focus moves to the input on open.
- **Works on a phone.** Narrow screens should get a near full-screen panel; test at 375px wide.
- **Respects reduced motion.** Use `motion-safe:` for animations.
- **Handle every `chat.status`.** Sending (disable the button, show "typing"), error (show `chat.error.message`
  and a retry button, except for `forbidden` and `limit_reached`, where retrying doesn't help).
- **No outside resources.** No web fonts, no images from other sites. Use system fonts and inline SVG.
  (Client sites may block outside requests, and each one would reveal your visitors to a third party.)
- **No global CSS.** Everything must be Tailwind classes or CSS in `widget.css`. It all lives inside the shadow root.
- **Keep keystrokes inside.** The panel already stops key events at its edge so a site's shortcuts can't
  steal typing. Keep that when you rebuild it.
- **Don't store anything** (cookies, localStorage) without asking. It's a privacy decision, not just a UX one.

## Why Tailwind 3, not 4?

Tailwind 4 uses browser features that don't work inside a Shadow DOM, which would break the styling.
Tailwind 3.4 works cleanly (and it's what thewebwiz.us uses).

## Check your work

```bash
npm run typecheck   # TypeScript
npm test            # unit tests (fast)
npm run e2e         # real Chrome: the hostile page, a full conversation, isolation checks
```

`npm run e2e` saves screenshots to `frontend/e2e/screenshots/` so you can see what Chrome rendered.
Add your own tests next to `useChat.test.tsx` if you build new behavior.

## The embed snippet (what a client pastes)

```html
<script src="https://YOUR-API/widget.js" data-tenant="their-slug" defer></script>
```

`npm run build` creates that file. The API serves it at `/widget.js`.

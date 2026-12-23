# Your guide to building the widget UI

This is the part of Milestone 4 that's yours. Everything underneath it is built and tested, so
you can stay in familiar territory: React components and Tailwind.

## What you own

- **`frontend/src/widget/ChatWidget.tsx`** replaces the plain starter with your design.
- Any new components or helper files you add next to it in `frontend/src/widget/`.

You don't need to touch the other files, but reading them is worthwhile:

| File | What it does |
|---|---|
| `useChat.ts` | All the chat logic: messages, sending, errors, retry. Your UI just draws its output. |
| `api.ts` | Talks to the server. Safe by design: no cookies, timeouts, validated responses. |
| `mount.tsx` | Builds the sealed-off Shadow DOM box the widget lives in. |
| `color.ts` | Brand-color helpers (`readableTextColor` picks white or dark text for a background). |
| `main.ts` | The entry point that reads `data-tenant` from the client's script tag. |

## The deal your component gets

```tsx
interface ChatWidgetProps {
  config: { business_name: string; welcome_message: string; theme_color: string }
  chat: {
    messages: { id: number; role: 'user' | 'assistant'; content: string }[] // starts with the greeting
    status: 'idle' | 'sending' | 'error'
    error: { kind: string; message: string; retryAfterSeconds?: number } | null // message is ready to show
    leadCaptured: boolean // the assistant saved the visitor's details
    send(text: string): Promise<void>
    retry(): Promise<void> // after an error
    reset(): void // start over
  }
}
```

Brand color: use the Tailwind classes `bg-accent`, `text-accent`, `border-accent` and `text-on-accent`
(text that is readable on the accent color). They follow each client's `theme_color` automatically.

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

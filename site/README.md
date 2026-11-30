# Marketing website

Static marketing site for our Naples, FL website business, plus six example landing pages prospects can browse.

Everything lives in this `site/` folder so it stays separate from the sales pipeline code at the repo root.

No build step: plain HTML, CSS and a little JavaScript. Open `index.html` or run `python3 -m http.server` and visit http://localhost:8000.

## What's here

| Path | What it is |
|---|---|
| `index.html` | Homepage: hero, example gallery, how it works, what's included, pricing ($500 build + hosting options), comparison, FAQ, inquiry form |
| `examples/<trade>/` | Example sites for fictional businesses: `plumber`, `salon`, `landscaping`, `auto-repair`, `bakery`, `cleaning` |
| `assets/js/config.js` | **Business name, domain, email, phone, hosting price and form endpoint live here** |
| `assets/js/site.js` | Fills in config values, mobile nav, inquiry form |
| `assets/js/demo-bar.js` | "Example site" banner on each demo page, links back with the trade pre-selected, disables demo forms |
| `assets/previews/` | Screenshots used as gallery thumbnails (regenerate with `tools/screenshots.js`) |

## Placeholders to replace

The business name is **Storefront Studio**. The domain and email haven't been chosen yet. Placeholders:

- Domain: `yourbrand.com`
- Email: `hello@yourbrand.com`
- Phone: none. The site shows no phone number until `phone` is set in `config.js` (use a business line, never a personal number)
- Web3Forms access key: empty (see below)
- Hosting & care price: `$25`/month

Change them in `assets/js/config.js` (pages update automatically), then search-and-replace the same strings in the HTML so search engines and no-JavaScript visitors see the real values.

## "Leave a message" form

Messages from the contact form are emailed to the business inbox through [Web3Forms](https://web3forms.com) (free tier, no server needed):

1. Sign up at web3forms.com with the business email address and copy the access key.
2. Paste it into `formAccessKey` in `assets/js/config.js`.

The key is safe to publish (it can only send mail to the address it was created with). A hidden `botcheck` honeypot field blocks most spam bots. Until a key is set, the form opens the visitor's email app addressed to `email` instead.

## Optional business phone line

No phone is shown by default. If you later get a business line, put it in `phone` in `config.js` and the phone links appear in the contact section and footer. Pick a service that emails voicemail transcripts so calls land in the same inbox as form messages (options are compared in PR #2).

## Example pages

Every example is a fictional business with `noindex`, a 555 phone number and "Example" addresses, and the demo bar says so. Links like "Book now" and phone buttons show a note instead of doing anything. Each page has its own fonts, colors and layout so prospects see range, not one template.

Link a prospect straight to their trade, for example `https://yourbrand.com/examples/plumber/`. The demo bar's button returns them to the homepage form with their business type pre-selected.

## Regenerating thumbnails

```bash
cd site && python3 -m http.server 8765 &
node tools/screenshots.js
```

## Hosting

Any static host works. On Cloudflare Pages or Netlify, set the publish directory to `site`. On GitHub Pages, deploy the `site` folder with the "Static HTML" Pages workflow. Add the custom domain there once it's chosen.

# Muse Playbooks design tokens, Direction A Command Center Receipt

Dec 20, 2026. Dark, white, cyan only. No orange. No face. No income promise.

## Tokens
- Night bg #070b13, surface #0f1726, line #23344d, text #edf3ff, muted #9db0c8, accent #22d3ee
- Day bg #f3f6fb, surface #ffffff, line #d3dfec, text #0d1624, muted #475a72, accent #0284c7
- Use theme vars (--bg, --surface, --line, --text, --muted, --accent) for every new element so Day and Night both pass contrast. Never hard-code light text on a themed panel.
- Dark panels that stay dark in both themes (#040912) must pin every text element light: heading #edf3ff, body #c9d8ea, small #8fb8cc, links #22d3ee.
- Radius: cards 18-24px, pills 999px. Type: Archivo display, Inter body, IBM Plex Mono kickers.

## Components
- Sticky pill nav: Guides, Money, Group, Subscribe, More for the rest. One Subscribe visible on desktop, in the menu on mobile.
- Hero: pain hook, one money job, email CTA above the fold, job board with APPROVE stamps.
- Proof strip: dated real numbers only, huge type, source lane named.
- Money top 3 cards before any dense table. One CTA per section.
- Group CTA with UTM. Starter guide stays gated behind subscribe, never link it publicly.
- Mobile sticky subscribe bar.

## Do not
- No React rebuild, no 3D, no popups, no copied brand look, no generic dark SaaS card wall.
- No personal name or stats, no event promo, no em dashes in new copy.
- QC every change rendered mobile and desktop, Day and Night, before deploy. One batched Netlify deploy per day until Jan 3, 2027.

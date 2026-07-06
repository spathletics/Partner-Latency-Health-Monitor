# Aceex website redesign

A complete redesign of [aceex.io](https://aceex.io) — the marketing site for the
Aceex ad exchange ("AdTech Built for Real Business Outcomes").

Fully static: no build step, no dependencies, no frameworks. Open
`index.html` in a browser or serve the folder with any static file server:

```bash
cd website
python -m http.server 8080
# → http://localhost:8080
```

## Pages

| Page | Purpose |
| --- | --- |
| `index.html` | Landing: hero with live network animation, audience split, formats, how-it-works, trust/compliance, testimonials, newsroom, CTA |
| `publishers.html` | Publisher solutions: benefits, monetization engine, transparency, onboarding steps, FAQ |
| `advertisers.html` | Advertiser solutions: capabilities, campaign engine, supply quality, FAQ |
| `company.html` | About: story, stats, values, milestone timeline |
| `contact.html` | Contact form (client-side validation) + contact info cards |

## Design system

- Dark premium palette: deep navy base with an indigo → violet → cyan gradient accent
- Shared styles in `assets/css/styles.css`, shared behavior in `assets/js/main.js`
- Interactions: animated hero network canvas, scroll-reveal sections, animated
  stat counters, mouse-follow card glow, infinite vertical marquee, sticky glass
  navigation with mobile menu, accordion FAQs, validated contact form, back-to-top
- Fully responsive (desktop / tablet / mobile) and respects `prefers-reduced-motion`

# The interface uses the tbo.com palette

**Date:** 2026-12-23 · **Owner:** M2 · **Asked for by:** Varad

OpsDesk was navy and teal. It is a desk for TBO, so it now uses TBO's own colours, in the app, the public pages, the README and the generated PDF specimens. The values were read from the vector colours of a PDF print of the tbo.com homepage (23 Dec 2026), not matched by eye.

| From tbo.com | Hex | Where it goes here |
|---|---|---|
| Blue | `#307FE2` | `brand-blue`: the mark, the homepage headline, artwork |
| Orange | `#F26B25` | `brand-orange`: the tick in the mark, the active menu marker, the timeline, artwork |
| Charcoal | `#1E212C` | `ink`: text |
| Greys | `#E5E8ED`, `#808285` | `line`, `line-strong`: dividers, control outlines |
| White page, blue footer | | White sidebar, header and hero. Full blue bands only on the public pages and sign-in |

## Where it differs from tbo.com, and why

| Choice | Why |
|---|---|
| Buttons, links and bands use `#1F68C9`, not `#307FE2` | White on `#307FE2` is 3.99:1. WCAG AA needs 4.5:1 for text this size, and the screen crawl fails without it. `#1F68C9` has the same hue and gives 5.41:1. |
| No white text on orange | It is 3.04:1. Orange is a marker or a tint behind dark text, never a button. |
| Secondary text is `#5F6168`, not TBO's `#707173` | `#707173` drops to 4.3:1 on the grey and blue tints. |
| "At risk" is amber, no longer burnt orange | It had the same hue as TBO's orange, so a brand accent could have read as a warning. |
| Information badges are blue, like actions | TBO's palette has one cool colour. A badge is a bordered tint and an action is solid or a link, so the shape tells them apart. |
| Red, amber and green stay for states | They carry meaning that a brand colour cannot. |

The `navy*` and `accent-on-navy` tokens are gone. Use `surface`, `ink` and `line` for structure, and `band`, `band-line`, `on-band` and `on-band-muted` on a blue area.

Screenshots under `planning/opsdesk/ui-redesign/` are records of earlier versions and keep their colours.

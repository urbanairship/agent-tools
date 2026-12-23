# Design conventions

Scenes render as native UI on iOS and Android (and as HTML on the web). They
should look like a designer made them for a phone, not like a generated
approximation. These are the defaults; anything the user specified wins.

## Layout

- **8pt grid.** Every margin and gap is 8, 16, 24, 32, 48, or 64. Off-grid
  values (10, 15, 20) read as careless.
- **Edge insets.** Text, buttons, and inputs sit at least 16pt from the screen
  edge; 24 reads more generous. Full-bleed media and background containers are
  the exception, at 0.
- **Top clearance.** On Modal and Fullscreen, keep the first text and every
  tappable item out of the top-end corner where the dismiss X sits: start the
  first text item 48–64pt down, or put a hero image there instead. Don't add
  extra `end` margin to centered text to dodge the X; it pushes the text off
  center.
- **Vertical rhythm.** 8pt between a headline and its subhead, 16–24 between
  groups, 24–32 above the call to action.
- **Primary action at the bottom.** Content in a scrollable container, buttons
  in a container after it (see *Laying out a screen* in `scene-json.md`), 16–24pt
  above the bottom edge.
- **Two or more buttons stack vertically**, full width, 8–12pt apart, with the
  secondary ("Not now", "Skip") above the primary, which sits nearest the
  thumb. Side-by-side buttons clip on narrow phones.
- **One focal point per screen.** One headline, one primary action. If
  everything is emphasized, nothing is.

## Type

| Role | Size | Weight | Alignment |
|---|---|---|---|
| Headline | 28–32 | bold | center or start |
| Subhead | 18–20 | regular | match headline |
| Body, question prompt | 15–17 | regular | start (center only for 1–2 lines under a centered headline) |
| Choices, list items | 15–16 | regular | start |
| Button label | 16–17 | bold | center |
| Caption, fine print | 12–13 | regular | match body |

Hierarchy comes from size **and** weight together: only headlines and buttons
are bold. Set every text item's size, weight, and color explicitly. Mark the
headline `heading: "1"` (one per screen) and section titles or question
prompts `"2"`.

## Color

- **Contrast**: text at least 4.5:1 against what's behind it, large text
  (24pt+, or 19pt+ bold) and button fills at least 3:1. That's WCAG 2.1 AA.
- **Use the brand when you have it.** Its primary color goes on the primary
  button. Its other colors go on accents, never on body text unless they
  pass contrast.
- **Without a brand**, use a neutral palette with one accent:

  | Role | Light background | Dark background |
  |---|---|---|
  | Background | `#FFFFFF` | `#1C1C1E` |
  | Primary text | `#1D1D1F` | `#F5F5F7` |
  | Secondary text | `#6E6E73` | `#AEAEB2` |
  | Accent / primary button | `#0A6CFF` + `#FFFFFF` label | `#0A84FF` + `#FFFFFF` label |
  | Secondary button | transparent, `#0A6CFF` label | transparent, `#0A84FF` label |
  | Hairlines, input borders | `#D1D1D6` | `#3A3A3C` |

- Keep one background color across every screen of a Scene, and one style per
  button role.
- Set `dismiss_button_color` to contrast with what's under the X (the
  background, or a hero image's top corner).

## Shape

- Pick one corner radius for buttons, cards, and inputs (8 or 12) and use it
  everywhere. Pill buttons (radius ≥ half the height) are fine if they're all
  pills.
- Buttons should look tappable: a filled primary, and a secondary that's
  either outlined in the accent or plain accent-colored text.
- Borders only where they mean something: input fields, a card that groups
  content.

## Media

- A hero image takes 30–40% of the screen height on onboarding and promos,
  15–25% on prompts and surveys. Never so tall that the headline or button
  falls below the fold.
- Logos: 20–30% of the screen width, height to match the logo's shape.
- Icons beside text: 24–48pt.
- A full-bleed photo behind the content is the screen's `background.media`,
  not a media item. Put a dark or light overlay container behind the text if
  the photo would hurt contrast.

## Scene patterns

Start from the pattern the request matches, and change it only where the
user asks.

- **Welcome / onboarding**: hero or logo, headline, one or two lines of body,
  primary CTA pinned at the bottom, optional "Skip". Multi-screen onboarding
  keeps the same layout on every screen with page indicators on.
- **Push or location permission**: a short headline naming the benefit, one
  line of why, "Allow notifications" (`push_opt_in`) as the primary, "Not now"
  (`dismiss`) as the secondary. Ask before showing the system prompt; never
  for nothing.
- **Promotion / announcement**: hero, headline, two or three benefits as a
  checklist, one CTA (`url` or deep link), fine print above it if there are
  terms.
- **Paywall / upgrade**: logo, headline, three to five benefits, the price
  or plans, one dominant CTA, "Restore" or "Not now" small and secondary.
- **Survey / NPS**: question first, minimal chrome, submit pinned at the
  bottom, then a thank-you screen. See `forms-and-surveys.md`.
- **Sign-up / lead capture**: headline with the value ("Get 10% off your first
  order"), one or two inputs, submit, a privacy line in caption size.

## Working from a reference image

If the user shares a screenshot or design comp:

- Identify which part is the Scene. A centered card over a dimmed app is a
  Modal; the dim and the app behind it aren't part of the design. Phone
  frames and status bars aren't either.
- Copy text from it **verbatim**, including casing and punctuation. If you
  can't read a string, ask for it rather than writing your own.
- Take colors from inside the Scene, and match its hierarchy, grouping, and
  order. Adapt its spacing and widths to a phone; it's a reference, not a
  pixel spec.
- Build every element it shows (every button, every logo) and nothing it
  doesn't. Its restraint is a design choice.
- The comp itself is never an asset: don't use it as an image or background.
  A logo in it needs its own image file; leave the slot out and ask.

## Self-audit

Before you finish, check every screen for these and fix any you find:

- An off-grid or under-16pt edge margin.
- A headline that isn't clearly larger and bolder than the body, or body text
  that's bold.
- A text item, button, or input without an explicit color, or one that fails
  contrast.
- A button that doesn't look tappable, or two that look equally primary.
- Mixed corner radii, mismatched alignments, or a button in the X's corner.
- A headline or primary action below the fold on a Modal.
- A media item without a height or a real URL.
- Placeholder copy (`[HEADLINE]`, "Lorem ipsum") left in a finished Scene.
- A form without exactly one `submit_feedback` button, on its last question
  screen.
- A screen named "Screen 1" instead of its role.

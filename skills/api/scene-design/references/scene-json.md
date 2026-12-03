# Scene JSON: the `scene` object, settings, screens

A Scene's content is one JSON object, the `scene` that `create_scene` and
`update_scene` take and `get_scene` returns. `assets/` has complete,
renderable examples; start from the closest one rather than from scratch.

## Spelling

Keys are spelled two ways.

- **Fields the API names are snake_case**: `content_items`, `alt_text`,
  `media_fit`, `response_required`, `responses_design`, `placeholder_draft`,
  `is_valid`, and every other item and screen field in these references.
- **Free-form objects keep the keys shown in these references**, which the
  API passes through as the dashboard stores them: `settings`, every
  `design`, `media`, `action`, `size`, an NPS item's `scale`, and
  `rating.design`. `settings`, `media`, and `action` are camelCase
  (`showDismissButton`, `draftUrl`, `tagActions`); `design` objects are
  snake_case (`font_style`, `text_color`).

The API rejects a misspelled name it defines, but doesn't check what's inside
a free-form object: a mistake there surfaces when the Scene is rendered, or
not at all. Copy those shapes exactly.

## Rules that apply everywhere

- **Inside a free-form object, omit optional keys; never send `null`.** A
  `null` there is stored as-is and the Scene fails to render. Outside them, a
  `null` is the same as leaving the field out.
- **Every `id` is a unique string you make up** (screen, item, response).
  Short slugs are fine; they're never shown to anyone. Answers to a question
  are reported by its `id`, so keep an existing Scene's ids when you edit it.
- **Colors are hex strings, `#RRGGBB`.** A hex color looks the same in light
  and dark mode, so set a color on everything that has one; a color you leave
  empty falls back to a theme default that can disappear against your
  background in dark mode.
- **Opacity is always an object, `{"lightmode": 100, "darkmode": 100}`**,
  each 0–100. Never a bare number.
- **Sizes** (`size.width`, `size.height`) are each `"auto"` or
  `{"value": <number>, "unit": "%" | "px"}`. Never a string like `"100%"`.
- **Font sizes and border radii in `design` are strings** (`"size": "16"`,
  `"border_radius": "12"`); `border_size` is a number. All are points.
- **Margins** are `{"top", "bottom", "start", "end"}` numbers in points.
  `start`/`end` follow reading direction, so never use `left`/`right`.
- **Text fields come in pairs**: `draft` is what the editor shows and `text`
  is what renders. Set both to the same string (and `preview` where the item
  has one).

## The `scene` object

```json
{
  "settings": { ... },
  "content": {"cards": [ ... ]}
}
```

That's all of it. The Scene's identifiers and version are kept by Airship:
don't send them.

## `settings`: the Scene's frame

| Field | Value |
|---|---|
| `style` | `"modal"` or `"fullscreen"` (see below). Default `"fullscreen"`. |
| `showDismissButton` | `"show"`, or `"hide"` for no X. The X in the top-end corner of Modal and Fullscreen Scenes. A Scene without an X needs a button that dismisses it. |
| `dismissButtonColor` | Hex. Must contrast with whatever sits under the X. |
| `dismissButtonSize` | Number, default `48`. |
| `borderRadius` | Number. Modal corner radius; `16`–`24` reads as a modern card. |
| `shadeColor`, `shadeOpacity` | Modal backdrop: hex + opacity object. Always set both: without them the backdrop is opaque black, hiding the app. `40` is a typical opacity. |
| `dismissOnTouchOutside` | Boolean. Modal only. |
| `respectSafeArea` | Boolean. Set it to `true`. |
| `enableSwipe` | Boolean. Lets users swipe between screens. When `false`, every screen but the last needs a `next` (or submit) button. |
| `showIndicators` | Boolean. Page dots for multi-screen Scenes. |
| `indicatorsColor` | `{"active": {"color", "opacity"}, "inactive": {"color", "opacity"}}`. Set both to contrast with the background when indicators show. |
| `autoSwipe` | `{"duration": 1–60, "finalAction": "dismiss" \| "loop" \| "nothing"}`. Story-style auto-advance, with a progress bar in place of the dots. Don't combine it with questions or NPS. |

**Formats**

- **`modal`**: a centered card at 80% width × 75% height over the dimmed
  app. Plan content to fit that height without scrolling.
- **`fullscreen`**: the whole screen, inside the device safe areas. The
  default for onboarding, paywalls, and anything with a lot of content.

`style` can also name one of the app's own view styles, and a Scene can be
embedded in an app screen. Both depend on how the app is set up, so only use
them when the user gives you the values, and otherwise use `modal` or
`fullscreen`.

## `content.cards`: the screens

Each card is one screen. A Scene has 1–20.

```json
{
  "id": "screen-welcome",
  "name": "Welcome",
  "direction": "vertical",
  "background": {"color": "#FFFFFF", "opacity": {"lightmode": 100, "darkmode": 100}},
  "options": {},
  "validation": {"is_valid": true},
  "content_items": [ ... ]
}
```

- `name` is the screen's label in the editor and in reports. Use its role
  (`"Welcome"`, `"Rating"`, `"Thank you"`), never its headline.
- `direction` is how `content_items` flow: `"vertical"` (almost always),
  `"horizontal"`, or `"stacked"` (layered on top of each other).
- `background` takes `color` and `opacity`, plus optional `media` (an image
  behind the whole screen; see *Media* in `content-items.md`). Write only
  those. A Scene made in the dashboard can carry more keys (`id`, `media_fit`,
  `cropped_position`, `background_enabled`, `video_control`, `mode`, `layers`);
  when you edit a Scene you read, send them back unchanged rather than
  dropping them.
- `content_items` is never empty: the dashboard reports a screen with no items
  and no background image as an error.

## Laying out a screen

`content_items` stack in `direction` order. Inside a vertical screen, an item
with a percentage height shares whatever space the `auto` items leave, which
gives the standard mobile layout: content that scrolls, with the main action
pinned at the bottom.

```
card (vertical)
├─ linear-container  scrollable: true, height 100%   ← headline, body, media…
└─ linear-container  scrollable: false, height auto  ← the buttons
```

Use this shape for every screen with a call to action. A screen of only
items in document order puts the button straight under the body, leaving dead
space below it on tall phones.

Containers nest: a `linear-container` holds `items`, laid out by its own
`design.direction`. Use a horizontal container for side-by-side items (an
icon beside a line of text), and give its children `"auto"` or percentage
widths that add up to no more than 100%.

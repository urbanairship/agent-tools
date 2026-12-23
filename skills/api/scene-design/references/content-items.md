# Scene JSON: content items

Every item has `id`, `category`, `margin`, and `size`. The rest depends on
`category`. Shared conventions (spelling, hex colors, opacity objects, sizes,
`draft` / `text` pairs, omitting rather than nulling) are in `scene-json.md`.

## Design objects

Most items carry one or more `design` objects. Two shapes recur.

**Text design** — on text, question prompts and responses, NPS, bullet lists:

```json
{
  "alignment": "start",
  "font_family": "sans-serif",
  "size": "16",
  "font_style": {"bold": false, "italic": false, "underlined": false},
  "text_color": "#1D1D1F",
  "opacity": {"lightmode": 100, "darkmode": 100}
}
```

All six keys are required. `alignment` is `start`, `center`, or `end`.
`font_family` is `sans-serif` or `serif` unless the user names a font the app
has set up. Optional: `heading` (`"1"`–`"6"`, the level screen readers
announce), `font_weight` (`"100"`–`"900"` in hundreds, finer than `bold`),
`line_height_multiplier`, and `kerning` (numbers).

**Button design** — on buttons, and on NPS scale tiles:

```json
{
  "background_color": "#0A84FF",
  "background_opacity": {"lightmode": 100, "darkmode": 100},
  "border_color": "#0A84FF",
  "border_opacity": {"lightmode": 100, "darkmode": 100},
  "border_radius": "12",
  "border_size": 0,
  "label_size": "17",
  "text_color": "#FFFFFF",
  "text_opacity": {"lightmode": 100, "darkmode": 100},
  "font_family": "sans-serif",
  "font_style": {"bold": true, "italic": false, "underlined": false}
}
```

Only `background_opacity` is required by the schema, but set every key shown:
a button missing colors renders as a faded grey pill.

## `text`

```json
{
  "id": "headline", "category": "text",
  "margin": {"top": 24, "bottom": 8, "start": 24, "end": 24},
  "size": {"width": {"value": 100, "unit": "%"}, "height": "auto"},
  "design": { ...text design, "heading": "1" },
  "text": "Welcome aboard", "draft": "Welcome aboard"
}
```

Optional `action` makes the text a link: a `url` or `no_action` action from
the table below, **without** `tag_actions`.

## `button`

```json
{
  "id": "cta-primary", "category": "button",
  "margin": {"top": 8, "bottom": 0, "start": 24, "end": 24},
  "size": {"width": {"value": 100, "unit": "%"}, "height": "auto"},
  "design": { ...button design },
  "text": "Get started", "draft": "Get started", "preview": "Get started",
  "alt_text": "Get started",
  "action": {"type": "next", "tag_actions": []}
}
```

`alt_text` is what screen readers announce. `action` is required.

## Actions

A button's `action` is `{"type": ..., "tag_actions": []}`, plus `data` for the
types that take it. `tag_actions` is always present, usually empty. For a type
with no `data`, leave `data` out.

| `type` | `data` | Does |
|---|---|---|
| `next` / `previous` | — | Moves between screens. Not `next` on the last screen or `previous` on the first. |
| `dismiss` | — | Closes the Scene |
| `url` | `{"draft_url": "https://…", "valid_url": "https://…"}` (same string twice) | Opens a web page or deep link |
| `share` | `{"draft_text": "…", "valid_text": "…"}` | Opens the share sheet |
| `clipboard` | `{"draft_text": "…", "valid_text": "…"}` | Copies the text, e.g. a promo code |
| `push_opt_in` | — | Asks for notification permission |
| `location_opt_in` | — | Asks for location permission |
| `app_settings` | — | Opens the app's system settings |
| `submit_feedback` | `"next-screen"` or `"dismiss-scene"` | Submits the Scene's answers, then moves on or closes. Without `data` it submits nothing. |
| `no_action` | — | Nothing; decorative |

Use `submit_feedback` on the button that ends a survey or form; see
`forms-and-surveys.md`. A Scene has at most one.

## `media`

```json
{
  "id": "hero", "category": "media",
  "margin": {"top": 0, "bottom": 0, "start": 0, "end": 0},
  "size": {"width": {"value": 100, "unit": "%"}, "height": {"value": 220, "unit": "px"}},
  "media": {"url": "https://…/hero.jpg", "draft_url": "https://…/hero.jpg", "type": "picture"},
  "media_fit": "center_crop",
  "alt_text": "A runner on a mountain trail at sunrise"
}
```

- `url` and `draft_url` are the same string, and both are required.
- `type` is `picture` (the default) or `gif`; also `video`, `youtube`, or
  `vimeo` for a video.
- `media_fit`: `center_crop` fills the box and crops, `center_inside` shows the
  whole image inside the box, `fit_crop` crops toward `cropped_position`
  (`"Top-Center"`, `"Center-Center"`, `"Bottom-Left"`, and so on).
- Give media an explicit height; `auto` sizes from the image itself, which can
  take over the screen.
- `alt_text` describes the image for screen readers; leave it out only for
  purely decorative images.
- Only use URLs you were given or found in the app's media library. An
  invented URL renders as a broken image.

The same `media` object (`url`, `draft_url`, `type`) goes in a screen's or
container's `background.media` for a full-bleed image behind the content.

## `linear-container`

```json
{
  "id": "body", "category": "linear-container",
  "margin": {"top": 0, "bottom": 0, "start": 0, "end": 0},
  "size": {"width": {"value": 100, "unit": "%"}, "height": {"value": 100, "unit": "%"}},
  "scrollable": true,
  "design": {
    "direction": "vertical",
    "background": {"color": "#FFFFFF", "opacity": {"lightmode": 0, "darkmode": 0}}
  },
  "items": [ ... ]
}
```

`design.background` is required; use opacity `0` for a container that only
groups. Optional `border_color`, `border_opacity`, `border_radius`, and
`border_size` in `design` make it a visible card.

## `bullet-list`

Each entry in `items` is `{"id", "text", "draft", "preview", "url": <media>,
"alt_text"}` where `url` is the bullet's icon image, shown at 60×60. Every
entry needs a real icon: one without shows a placeholder image, which the
dashboard reports as an error. So for check marks, dots, or arrows use a vertical container
of `text` items that start with the glyph (`"✓ Free returns"`) instead.

## Questions, NPS, and inputs

`question` (`radio`, `checkbox`, `text`), `score` (NPS), and the `short_text`,
`email`, and `sms` inputs are covered with their rules in
`forms-and-surveys.md`.

# Forms and surveys

How to build questions, NPS, and inputs, and how answers get submitted.
Shapes for text and button designs are in `content-items.md`.

## Pick the question type the user asked for

| The user wants | Build |
|---|---|
| "NPS", "Net Promoter", "how likely are you to recommend" | `score`, `type: "nps"` |
| "Rate 1–5", "5 stars", "0–10" (without NPS wording) | `question`, `type: "radio"` with one response per value |
| Yes/no, thumbs up/down | `radio` with two responses |
| "Select all that apply" | `question`, `type: "checkbox"` |
| "Tell us more", open feedback | `question`, `type: "text"` |
| A name or other short answer | `short_text` |
| An email address | `email` |
| A phone number | `sms` (see *Inputs*) |

**NPS is only for real NPS.** Its answers are reported as promoters, passives,
and detractors, a Scene can hold only one, and it rules out story-style
auto-advance. A rating that merely runs 0–10 is a `radio`.

## Radio and checkbox

```json
{
  "id": "q-rating", "category": "question", "type": "radio",
  "margin": {"top": 16, "bottom": 16, "start": 24, "end": 24},
  "size": {"width": {"value": 100, "unit": "%"}, "height": "auto"},
  "text": "How was your delivery?", "draft": "How was your delivery?",
  "design": { ...text design for the prompt, "heading": "2" },
  "responses_design": { ...text design for the choices },
  "response_required": true,
  "responses": [
    {"label": "1 – Poor", "value": "1", "draft": "1 – Poor"},
    {"label": "2 – Fair", "value": "2", "draft": "2 – Fair"}
  ]
}
```

- The prompt goes in the question's own `text`, never in a separate `text`
  item above it. That's what screen readers associate with the choices.
- **Label every choice of a scale**, number and meaning in one `label`
  (`"4 – Great"`), not just the ends, and not as a separate legend. Use the
  user's words when they gave them; otherwise a gentle ramp like Poor / Fair /
  Good / Great / Excellent.
- `value` is what's reported; keep it short and stable (`"1"`, `"yes"`).
- A radio question needs at least two choices with labels, a checkbox at
  least one.
- `responses_design` is required for radio and checkbox. Choices are body
  text: regular weight, 15–16pt.

## Open text

A `question` with `type: "text"` plus `response_required`, `placeholder` /
`placeholder_draft` (the hint inside the box) and, optionally, `input_design`
(a text design plus `border_color`, `border_size`, `border_radius`,
`placeholder_color`, and `input_color` for the box's fill). Give it a height
of 120–160px for a multi-line comment.

## NPS

```json
{
  "id": "q-nps", "category": "score", "type": "nps",
  "margin": {"top": 16, "bottom": 16, "start": 24, "end": 24},
  "size": {"width": {"value": 100, "unit": "%"}, "height": "auto"},
  "text": "How likely are you to recommend us to a friend?",
  "draft": "How likely are you to recommend us to a friend?",
  "preview": "How likely are you to recommend us to a friend?",
  "design": { ...text design for the prompt },
  "required": true,
  "rating": {"low": "Not likely", "high": "Very likely", "design": { ...small text design }},
  "scale": {"selected": { ...button design }, "unselected": { ...button design }}
}
```

The 0–10 tiles come from `scale`; the anchors come from `rating.low` /
`rating.high`. Don't add separate anchor text items. A Scene has at most one
NPS item.

## Inputs: `short_text`, `email`, `sms`

`category` and `type` are the same value. Each needs `design` (the input
design: a text design plus the box's `border_*`, `placeholder_color`, and
`input_color` keys, as in `input_design` above), `preview`, `placeholder` /
`placeholder_draft`, `description` / `description_draft` (the field's
accessible label), `reporting_label` / `reporting_label_draft` (the column
name in results; never blank), and `required`.

Set `"description_type": "contentDescription"` so screen readers announce
`description`; without it the field has no accessible label, which the
dashboard reports as an error. Write a real label, "Email address" rather than "Input", and
put a visible label in a `text` item above the field when the placeholder
alone wouldn't say what it's for.

An `sms` input also needs a `locale` that depends on the app's SMS setup.
Leave phone number fields to the dashboard unless the user gives you that.

## Submitting

- Any screen flow that collects answers needs a submit button: a `button`
  whose action is `{"type": "submit_feedback", "data": ..., "tag_actions": []}`.
  `next` only navigates and loses the answers.
- A Scene has **one** submit button, on the last screen that has a question
  or input: a screen before that would submit before the later answers. Put
  it after that screen's questions, where people look for it.
- `data` is `"next-screen"` when a thank-you screen follows, `"dismiss-scene"`
  when submitting closes the Scene. Never `"next-screen"` on the last screen.
- Every earlier question screen needs a `next` button so the user can move on.
- A thank-you screen ends with a `dismiss` button ("Done", "Close").

## Writing survey copy

Keep prompts to one plain question. Say how long it'll take on the first
screen if there's more than one ("Two quick questions"). Thank people
specifically on the last screen ("Thanks — this goes straight to our delivery
team.") rather than with a bare "Thank you!".

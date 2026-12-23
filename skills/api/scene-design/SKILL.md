---
name: scene-design
metadata:
  category: api
description: Design, create, and edit an Airship Scene (an in-app experience of one or more screens) so it looks polished on a phone, and save it with the Scenes API. Use when the user wants a Scene created, drafted, redesigned, or restyled, such as a welcome flow, promotion, permission prompt, survey, or paywall, or wants one to use as message center or landing page content.
---

# Skill: Scene Design

## Overview

A **Scene** is an in-app experience of one or more screens, rendered as native
UI on iOS and Android and as HTML on the web. Its content (the screens, what's
on them, and how they look) is one JSON object, the `scene` of a Scene. This
skill is how to write that object so the Scene reads as designed: clear
hierarchy, consistent spacing, real copy, and colors that work.

A Scene is content that messages show: a message sends it as message center or
landing page content by its `id`. Saving a Scene doesn't send anything, but a
message that uses it sends the Scene as it is when the message goes out, so an
edit changes what that message shows.

This is a **pilot API**. Its MCP tools are only available when the server runs
with `AIRSHIP_PILOT_APIS=true`; if they're missing, tell the user to set it and
restart the MCP client.

## MCP Tools

| Tool | What it does |
|---|---|
| `list_scenes` | Lists the app's Scenes, a page at a time; filter by `name` |
| `get_scene(scene_id)` | Reads one Scene, with its `etag` and `dashboard_url` |
| `create_scene(name, description, scene, title?, push_api_access?)` | Creates a Scene |
| `update_scene(scene_id, If-Match, …)` | Replaces the fields you include, keeping the rest |
| `delete_scene(scene_id)` | Deletes a Scene |

The tools' schemas describe each field. `scene` itself is shown there as a
plain object; its shape is in this skill's references.

- `name` and `description` are how the Scene is listed in the dashboard. Both
  are required to create one.
- `title` is what a message center message shows for the Scene. It defaults to
  `name`.
- `push_api_access` makes the Scene usable by `id` in the push API. Once on it
  can't be turned off (`40911`), so only set it when the user asks for it.

## Files

Load these as you need them; don't guess at shapes they cover.

| File | Load when |
|---|---|
| `references/scene-json.md` | Always, before writing JSON: the `scene` object, settings, screens, layout |
| `references/content-items.md` | Always, before writing JSON: text, buttons, media, containers, actions |
| `references/design-conventions.md` | Always: spacing, type, color, patterns, the self-audit |
| `references/forms-and-surveys.md` | The Scene asks a question, rates something, or collects input |
| `assets/promo-modal.json` | A single-screen Modal: promotion, announcement, permission prompt |
| `assets/feedback-survey.json` | A multi-screen or survey Scene |

Both assets are complete `scene` objects that render as-is. Start from the
closer one and change it, rather than writing a Scene from nothing. Their copy
is illustrative: replace every claim in it (a deadline, a delivery time) with
the user's, or leave it out.

## Workflow

1. **Work out the brief.** What's the Scene for and what should the user do
   after seeing it? Which format (Modal for a short interruption, Fullscreen
   for onboarding, paywalls, and anything long)? How many screens? What copy,
   images, links, and brand did the user give you?

   Ask only about what you can't sensibly choose yourself: where a button
   links to, a real price, discount, or date, or which image to use. Choose
   the rest and say what you chose.

2. **Plan each screen** from the matching pattern in *Scene patterns*
   (`design-conventions.md`): its role, its items in order, and its one
   primary action.

3. **Write the copy.**
   - Text the user gave you, or that's in an image they shared, goes in
     **verbatim**, including casing and punctuation.
   - Otherwise write it as a marketer would: headlines of 3–8 words that lead
     with the benefit, one or two sentences of body, buttons of 1–3 words that
     start with a verb ("Start saving", "Not now"). A bare "Welcome!" over a
     button reads like a wireframe.
   - Never invent facts: prices, discounts, deadlines, legal terms, product
     claims. Ask, or leave them out.
   - Follow the brand's voice and guidelines when you have them.

4. **Choose colors and type.** In this order: what the user specified, then
   the brand's colors, then the neutral palette in `design-conventions.md`.
   Check contrast.

5. **Write the JSON**, starting from the closer asset. Give every text item,
   button, and input an explicit size, weight, and color.

6. **Audit it.** Walk the *Self-audit* list in `design-conventions.md` across
   every screen and fix what you find. For a form, check *Submitting* in
   `forms-and-surveys.md`.

7. **Confirm, then save.** Summarize the Scene for the user and confirm before
   calling `create_scene`, or `update_scene` for an existing one.

8. **Report** in a few sentences: what each screen does, the choices you made
   that the user didn't specify, anything they still need to provide (an
   image, a link), and the Scene's `dashboard_url`. Use the dashboard's terms
   (screens, buttons, Modal), never JSON field names.

To send the Scene, use its `id` as message center or landing page content
in a message; see get_skill("messages").

## Principles

- **What the user specified wins**, in copy, colors, layout, and order.
  Brand styles and these conventions fill in what they didn't say. If you
  have to deviate (their color fails contrast, say), do the closest thing that
  works and tell them.
- **Finished, not a wireframe.** No `[HEADLINE]` placeholders, grey default
  buttons, or unstyled text in a Scene you hand back. If a slot genuinely
  needs something only the user has, leave the slot out and say so.
- **One Scene, one system.** The same background, type scale, button styles,
  corner radius, and margins on every screen.
- **Images must be real.** Use URLs the user gave you or from the app's media
  library. Without one, design the screen without the image (a strong
  headline on a colored background works) and offer to add one.

## Editing an existing Scene

- **Read it first** with `get_scene`, and pass its `etag` as `If-Match`. The
  update is refused with `41210` if someone changed it since; read it again,
  reapply the change, and retry.
- **Send only the fields you're changing.** A field you leave out keeps what the
  Scene has. A new `title` alone doesn't touch the screens.
- **Send `scene` whole**: both `content` and `settings`, as you read them
  with your change applied. A `scene` without `settings` resets them to the
  defaults, turning a Modal into a Fullscreen Scene.
- Start from its current content and change only what was asked. Keep every
  `id`, and everything you weren't asked to touch, exactly as it was.
- A Scene-wide change ("make it dark", "use our brand colors") touches every
  colored surface on **every screen**: screen backgrounds, container
  backgrounds and borders, every text item, every button (fill, border,
  label), question prompts **and** `responses_design`, NPS `rating.design` and
  `scale`, input `design` / `input_design`, `dismiss_button_color`, and
  `indicators_color`. Missing one leaves, say, dark text on a now-dark
  background.
- A request about one element ("make the button bigger") is about that
  element; don't restyle its neighbors.
- A Scene that reads as `api_support: "unsupported"` has content the API can't
  express, so it comes back without `scene`. Send the user to the dashboard to
  change it.

## When saving fails

Errors come back with `status: "error"`, the API's `error_code` and `message`,
a `suggestion`, and the `operation_id` to give Airship support.

A rejected `scene` names the field's path in `details.path`, such as
`scene.content.cards.0.content_items.2.design`, and what's wrong with it in
`details.error`. Fix that field, then save again. The usual causes:

- a camelCase name where the API takes snake_case (`content_items`, not
  `contentItems`); see *Spelling* in `scene-json.md`
- a key the item doesn't take, or one missing from a `design`
- a size written as `"100%"` instead of `{"value": 100, "unit": "%"}`
- an opacity written as a number instead of `{"lightmode", "darkmode"}`

After three failed attempts, tell the user what's failing rather than
retrying.

| `error_code` | Meaning | What to do |
|---|---|---|
| 40000 | The request body doesn't match the schema | Fix the field named in `details.path` |
| 40010 | `scene` matches the schema but can't be rendered | Fix the field named in `details.path`, as `details.error` says |
| 40101 | The token was refused, e.g. `Missing required scope` | See [Authentication](#authentication) |
| 40310 | The app can't use Scenes | Tell the user; their Airship account manager can turn them on |
| 40401 | No such Scene in this app | Check the `id` |
| 40601 | `Accept` isn't the pilot media type | Ask the user to opt in to pilot APIs |
| 40910 | The Scene is being changed elsewhere | Read it again and retry |
| 40911 | The update turns push API access off | Leave `push_api_access` out; it can't be turned off |
| 41210 | The Scene changed since `If-Match`'s version | Read it again, reapply the change, and retry |
| 50000 | Unexpected server error | Retry later, or contact Airship support with the `operation_id` |
| 50210 | The Scene couldn't be rendered | Retry; if it keeps failing, contact Airship support |
| 50211 | The Scene couldn't be saved for the push API | Retry; if it keeps failing, contact Airship support |

## Authentication

| Method | Endpoint | Scope |
|---|---|---|
| OAuth | `api.asnapius.com` / `api.asnapieu.com` | `tpl` (**Content** in the dashboard) |

This API accepts OAuth tokens only. Reading needs read access to `tpl`;
creating, updating, and deleting need write access.

If calls return 401 with `Missing required scope`, enable the scope on the credential (project dropdown → **Settings** → **OAuth** → edit the credential), then **restart the MCP client** so the cached token is replaced. If the scope isn't listed, the user should contact their Airship account manager.

See [Authentication Guide](../../../AUTHENTICATION.md) for token request details.

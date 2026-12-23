---
name: messages
metadata:
  category: api
description: Draft, edit, and check one-off, scheduled, and recurring messages in the Airship dashboard's composer. Use when the user wants a message written or changed as a draft for them to review and send from the dashboard, or wants to know what stops a draft being sent.
---

# Skill: Messages

## Overview

This skill reads and writes **draft messages** in the dashboard's message composer: one-off, scheduled, and recurring messages to any of the app's channels. It never sends anything. A draft written here is reviewed and sent by the user in the dashboard, from the `dashboard_url` every tool returns.

Automations, journeys, A/B tests, and localized messages aren't covered; the API doesn't list them.

This is a **pilot API**. Its MCP tools are only available when the server runs with `AIRSHIP_PILOT_APIS=true`; if they're missing, tell the user to set it and restart the MCP client. Requests made directly must send `Accept: application/vnd.urbanairship+json; version=3; stage=pilot`, or they're refused with `40601`. Sending it agrees to use a pilot API, so only send it once the user has opted in; `call_airship_api` refuses it otherwise.

## MCP Tools

| Tool | What it does |
|---|---|
| `list_messages` | Lists the app's messages, a page at a time, with filters |
| `get_message(message_key)` | Reads one message |
| `create_message` | Creates a draft |
| `update_message(message_key, If-Match, …)` | Replaces the sections of a draft that you include |
| `validate_new_message(message)` | Lists what would stop a new message being sent, without saving it |
| `validate_message(message_key, changes)` | Lists what stops a draft being sent, optionally with changes applied, without saving them |

`create_message` and `update_message` carry the API's full input schema: its field descriptions give what each field means and the limits sending enforces. Read them rather than guessing a shape. The validate tools take the same body as one object (`message` as `create_message` takes it, `changes` as `update_message` takes them), so build it from the write tools' schema.

## Workflow

1. **Work out what the user wants**: who it goes to (`audience`), what it says on each channel (`content`), and when it goes (`delivery`). Ask about anything that changes who receives it or when.
2. **Check it** with `validate_new_message` (or `validate_message` for an existing draft). Fix the `error` issues you can; tell the user about the rest. A draft doesn't need to be valid to be saved, so it's fine to save one the user will finish in the dashboard.
3. **Confirm** with the user before writing, summarizing the audience, the channels, and the schedule.
4. **Write** it with `create_message` or `update_message`.
5. **Report** the message's name and `dashboard_url`, and any validation issues still outstanding. Remind the user that it's sent from the dashboard.

## Updating a Draft

- **Read it first** with `get_message`, and pass its `etag` as `If-Match`. The update is refused with `41210` if someone changed it since; read it again, reapply the change, and retry.
- **Send only the sections you're changing.** A section you leave out keeps what the message has. `audience`, `delivery`, and `content` can't be `null`.
- Within `content`, a channel you leave out keeps its content, and a channel written as `null` has its content removed. `content.open` replaces every open channel's content at once.
- Changing `audience` removes content for channels the new audience doesn't send to, as the dashboard does.

## What the API Can't Read

- A message with `api_support: "unsupported"` uses settings the API can't express. Only its name, status and dates are given; it can't be updated (`40911`). Send the user to the dashboard.
- A section or channel that reads as `{"type": "unsupported"}` holds settings the API can't express. **Leave it out of any update**: writing it back is refused, and leaving it out keeps it as it is.
- A message that uses external data feeds can't have its `delivery` written (`40913`); its other sections can be.

## Errors

Errors come back with `status: "error"`, the API's `error_code` and `message`, a `suggestion`, and the `operation_id` to give Airship support.

| `error_code` | Meaning | What to do |
|---|---|---|
| 40000 | The request body doesn't match the schema | Fix the field named in `details.path` |
| 400xx | The app can't use something the request names: a platform, segment, template, button category, option… | `message` and `details.path` say what; change or drop it |
| 40101 | The token was refused, e.g. `Missing required scope` | See [Authentication](#authentication) |
| 40401 | No such message in this app | Check the key |
| 40601 | `Accept` isn't the pilot media type | If the user has opted in to pilot APIs, send `application/vnd.urbanairship+json; version=3; stage=pilot`; otherwise ask them to |
| 40910 | Not a draft | Sent and scheduled messages are managed in the dashboard |
| 40911 | The API can't read the message's settings | Change it in the dashboard |
| 40912 | The app's account restricts messages to user groups | Create it in the dashboard |
| 40913 | The update replaces `delivery` on a message that uses external data feeds | Leave `delivery` out, or change it in the dashboard |
| 40914 | The app's account restricts messages to user groups | Change it in the dashboard |
| 41210 | The message changed since `If-Match`'s version | Read it again and retry |
| 50000 | Unexpected server error | Retry later, or contact Airship support with the `operation_id` |

## Authentication

| Method | Endpoint | Scope |
|---|---|---|
| OAuth | `api.asnapius.com` / `api.asnapieu.com` | `msg` (**Messages** in the dashboard) |

This API accepts OAuth tokens only. Reading and validating need read access to `msg`; creating and updating need write access.

If calls return 401 with `Missing required scope`, enable the scope on the credential (project dropdown → **Settings** → **OAuth** → edit the credential), then **restart the MCP client** so the cached token is replaced. If the scope isn't listed, the user should contact their Airship account manager.

See [Authentication Guide](../../../AUTHENTICATION.md) for token request details.

---
name: in-app-automations
metadata:
  category: api
description: Pause, resume, or publish an in-app automation or scene, exactly as the Airship dashboard does. Use when the user wants to stop an in-app message or scene from showing, restart one that was stopped (optionally until a date), or make a draft live.
---

# Skill: In-App Automations

## Overview

This skill pauses, resumes, and publishes (starts) **in-app automations** and **scenes**. It does exactly what the dashboard's own actions do, and nothing more:

| Action | Allowed when the automation is | Result |
|---|---|---|
| **Pause** | `active` or `pending` | `stopped`. It stops showing to users. |
| **Resume** | `stopped` | `active` or `pending`, running until the `end` you give, or indefinitely |
| **Start** | `draft` | Published: `active` or `pending` |

Every action changes what users see in the app. **Always confirm with the user before calling one.**

Automations that are part of a **journey** (linked to a sequence, delay, or another in-app automation on a journey map) can't be changed here. Their lifecycle belongs to the journey, so the API refuses them with `error_code` `40910`. Send the user to the journey map in the dashboard instead.

This is a **pilot API**. Its MCP tools are only available when the server runs with `AIRSHIP_PILOT_APIS=true`; if they're missing, tell the user to set it and restart the MCP client.

## MCP Tools

| Tool | Endpoint |
|---|---|
| `pause_in_app_automation(automation)` | `POST /api/in-app-automations/{ref}/pause` |
| `resume_in_app_automation(automation, end)` | `POST /api/in-app-automations/{ref}/resume` |
| `start_in_app_automation(automation)` | `POST /api/in-app-automations/{ref}/start` |

`automation` accepts any of:

- the 22-character composer key, e.g. `Ab3dEf6hIj9kLm2nOp5qRs`
- a reference, `composer:Ab3dEf6hIj9kLm2nOp5qRs`
- the automation's dashboard URL, e.g. `https://go.airship.com/apps/<app_key>/composer/in-app-automation/<key>/` or `…/composer/scene/<key>/`

Prefer these tools over `call_airship_api`. They accept every form above and return actionable errors.

## Finding the Automation

There's no API to list or search in-app automations. If the user hasn't given a key or dashboard URL:

1. Ask them to open the automation or scene in the Airship dashboard and paste its URL. The composer URL contains the key.
2. Never guess a key, and never act on an automation whose identity the user hasn't confirmed.

## Workflow

1. **Identify** the automation (see above).
2. **Confirm** the action with the user, naming the automation and what will change, e.g. "Pause scene `composer:Ab3d…`? It will stop showing to users."
3. **For resume, ask when it should stop.** Offer "run indefinitely" as one choice, but don't assume it. Send the answer in the user's timezone with its UTC offset, e.g. `2026-12-31T23:59:59-08:00`. If you don't know their timezone, ask.
4. **Call** the tool.
5. **Report** the new `status` and `end` from the response, and include `dashboard_url` so the user can check the automation in the dashboard.
6. On error, relay `message` and `suggestion`, and include `operation_id` if they need to contact Airship support.

## API Reference

**Base URL** (OAuth): `https://api.asnapius.com` (US), `https://api.asnapieu.com` (EU)

**Headers**:
```
Authorization: Bearer <oauth_token>
Accept: application/vnd.urbanairship+json; version=3; stage=pilot
Content-Type: application/json
```

`Accept` must be exactly the pilot media type above; any other value, `application/json` and `*/*` included, is refused with `40601`. Sending it agrees to use a pilot API, so only send it once the user has opted in; `call_airship_api` refuses it otherwise.

### Pause

```
POST /api/in-app-automations/composer:<key>/pause
```
No request body.

### Resume

```
POST /api/in-app-automations/composer:<key>/resume
```
```json
{"end": "2026-12-31T23:59:59-08:00"}
```

- **`end`** (string or null, **required**): When the automation should stop, as an ISO 8601 timestamp with a UTC offset, e.g. `2026-12-31T23:59:59-08:00` or `2027-01-01T07:59:59Z`. It must be in the future. `null` runs it indefinitely. Airship stores it in UTC, and a timestamp without an offset is read as UTC.

### Start

```
POST /api/in-app-automations/composer:<key>/start
```
No request body.

### Success Response (200 OK)

All three actions return the automation's state after the change:

```json
{
  "ok": true,
  "operation_id": "6f1c2b3a-6a0e-4c43-9f8e-2b6d3c1a9e10",
  "in_app_automation": {
    "id": "composer:Ab3dEf6hIj9kLm2nOp5qRs",
    "type": "scene",
    "status": "stopped",
    "end": "2026-10-16T14:02:11"
  }
}
```

- **`id`**: The reference used in the path
- **`type`**: `in_app_automation` or `scene`
- **`status`**: `draft`, `pending`, `active`, `stopped`, or `completed`
- **`end`**: When it stops or stopped, in UTC without an offset, or `null` if it runs indefinitely

Response headers:

- **`Link`**: `<dashboard URL>; rel="alternate"; type="text/html"`, where the automation can be viewed in the dashboard. The MCP tools return it as `dashboard_url`.
- **`Data-Attribute`**: `in_app_automation`, the key holding the record.

### Error Response

```json
{
  "ok": false,
  "operation_id": "6f1c2b3a-6a0e-4c43-9f8e-2b6d3c1a9e10",
  "error": "The automation is part of a journey; change it from the journey map.",
  "error_code": 40910
}
```

`error_code` is the HTTP status followed by a two-digit code. A request body that can't be parsed or fails validation gets `error_code` `40000`, the error "Could not parse request body.", and `details` naming the problem, e.g. `{"error": "The end must be in the future.", "path": "end"}`.

## Error Codes

| `error_code` | Meaning | What to do |
|---|---|---|
| 40000 | Invalid request body, e.g. `end` in the past or unparseable | Fix the field named in `details.path` |
| 40101 | The OAuth token was refused. `error` gives the reason when there is one, e.g. `Unauthorized: Missing required scope` | For a missing scope, see [Authentication](#authentication); otherwise check the credential configuration. Then restart the MCP client. |
| 40401 | Not found | Check the key and that it's an in-app automation or scene in this app |
| 40601 | `Accept` isn't the pilot media type | If the user has opted in to pilot APIs, use `application/vnd.urbanairship+json; version=3; stage=pilot`; otherwise ask them to |
| 40910 | Part of a journey | Change it from the journey map in the dashboard |
| 40911 | Pause: not `active` or `pending` | Check the current status; it may already be stopped |
| 40912 | Resume: not `stopped` | Check the current status; drafts are started, not resumed |
| 40913 | Resume: archived | Unarchive it in the dashboard first |
| 40914 | Resume: the app is at its limit of active in-app automations | Pause another automation first |
| 40915 | Start: not a `draft` | To restart a stopped automation, resume it instead |
| 40916 | Start: archived | Unarchive it in the dashboard first |
| 40917 | Start: the app is at its limit of active in-app automations | Pause another automation first |
| 50000 | Unexpected server error | Retry later, or contact Airship support with the `operation_id` |

## Authentication

| Method | Endpoint | Scope |
|---|---|---|
| OAuth | `api.asnapius.com` | `iaa` (**In-App Automations** in the dashboard) |

This API accepts OAuth tokens only. Dashboard bearer tokens and Basic auth aren't supported.

If calls return 401 with `Unauthorized: Missing required scope`, the credential lacks the scope:

1. Open the Airship dashboard.
2. Project dropdown → **Settings** → **OAuth**.
3. Edit the credential and enable the **In-App Automations** scope.
4. **Restart the MCP client** so the cached OAuth token is replaced.

The scope must be enabled for the Airship account. If **In-App Automations** isn't listed on the OAuth page, the user should contact their Airship account manager.

See [Authentication Guide](../../../AUTHENTICATION.md) for token request details.

## Examples

### Pause a scene from its dashboard URL

```
pause_in_app_automation(
  automation="https://go.airship.com/apps/<app_key>/composer/scene/Ab3dEf6hIj9kLm2nOp5qRs/"
)
```

### Resume until the end of the year, US Pacific time

```
resume_in_app_automation(automation="Ab3dEf6hIj9kLm2nOp5qRs", end="2026-12-31T23:59:59-08:00")
```

### Resume indefinitely

```
resume_in_app_automation(automation="Ab3dEf6hIj9kLm2nOp5qRs", end=None)
```

### Publish a draft

```
start_in_app_automation(automation="composer:Ab3dEf6hIj9kLm2nOp5qRs")
```

See `examples/` for full request and response bodies.

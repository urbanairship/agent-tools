---
name: sequence-entry
metadata:
  category: api
description: Enter users into a Sequence through its API Entrance trigger, or exit them through an API Exit event. Use when the user wants to start a Sequence (journey) for specific users, named users, channels, tags, or segments, run concurrent entries for the same user, or remove users from an in-flight Sequence.
---

# Skill: Enter Users into a Sequence

## Overview

This skill enters an audience into a **Sequence** using the Sequence's **API Entrance trigger**. The same endpoint also exits users when given the ID of an **API Exit event**. The API calls Sequences "journeys".

| Action | Endpoint | Needs audience |
|---|---|---|
| **Enter** (or exit a specific audience) | `POST /api/journeys/trigger` | Yes |
| **Exit** everyone matching an entrance | `POST /api/journeys/exit` | No |

Entering users starts sending them messages. **Always confirm the audience and Sequence with the user before calling.**

## Prerequisites

The Sequence must already have one of these configured in the dashboard:

- An **API Entrance** trigger, to enter users. See [API Entrance](https://www.airship.com/docs/guides/messaging/messages/sequences/triggers/#api-entrance).
- An **API Exit** event, to exit users. See [API Exit](https://www.airship.com/docs/guides/messaging/messages/sequences/create/outcomes/#api-exit).

Each one has a `triggering_id`. There's no API to look it up. Ask the user for it, and never guess one.

`triggering_id` isn't unique per Sequence. If several Sequences share it, one call enters or exits users in all of them. Warn the user if they're unsure whether the ID is shared.

## Workflow

1. **Get the `triggering_id`** from the user (see above).
2. **Build the audience.** Prefer `named_user` or a channel ID. See [Audience](#audience).
3. **Decide on `entrance_id`.** Ask whether the user should be able to enter again while an earlier entry is still running. If so, send a distinct `entrance_id` per call, such as an order ID. See [Entrance IDs](#entrance-ids).
4. **Add `global_attributes`** if the Sequence's messages use them for personalization.
5. **Confirm** with the user, naming the `triggering_id`, the audience, and any `entrance_id`.
6. **Call** `call_airship_api` with `method="POST"` and `path="/api/journeys/trigger"`.
7. **Report** the result, including `operation_id`. A `200` means Airship accepted the request, not that a Sequence received it or that any user entered. If nothing happens, check that the `triggering_id` matches a Sequence's API Entrance trigger and that the Sequence is started.

## Authentication

| Method | Endpoint | Scope |
|---|---|---|
| OAuth (recommended) | `api.asnapius.com` / `api.asnapieu.com` | `jny` |
| Bearer token | `go.urbanairship.com` / `go.airship.eu` | — |

See [Authentication Guide](../../../AUTHENTICATION.md). `X-UA-Appkey` is not required. `call_airship_api` adds the headers for you.

```
Authorization: Bearer <token>
Content-Type: application/json
Accept: application/vnd.urbanairship+json; version=3
```

## Request Schema: `POST /api/journeys/trigger`

| Field | Type | Required | Notes |
|---|---|---|---|
| `audience` | object | Yes | Audience selector, up to 1000 items |
| `triggering_id` | string or array | Yes | 1–256 chars. An array holds 1–10 IDs. |
| `entrance_id` | string | No | 1–64 chars |
| `global_attributes` | object | No | Any keys and values, including nested objects and arrays. Top-level keys can't start with `ua_`. |

### Audience

Uses the standard push audience selector:

```json
{ "named_user": "user-123" }
{ "android_channel": "9c36e8c7-5a73-47c0-9716-99fd3d4197d5" }
{ "tag": "vip", "group": "loyalty" }
{ "segment": "<segment_id>" }
{ "or": [{ "named_user": "user-123" }, { "named_user": "user-456" }] }
```

Never send `"audience": "all"` unless the user has explicitly asked to enter every user and confirmed it. `call_airship_api` does not block broadcast audiences on this endpoint.

### Entrance IDs

| `entrance_id` on enter | Result |
|---|---|
| Omitted | Re-entering the same user overwrites their earlier entry |
| Distinct value per call | Each call is a concurrent, independent entry |

When exiting, `entrance_id` picks which entries leave:

| `entrance_id` on exit | Users who exit |
|---|---|
| Given | Only users who entered with that `entrance_id` |
| Omitted | Only users who entered without an `entrance_id`. Users with one stay in. |

## Exiting Users

**Exit a specific audience:** call `/api/journeys/trigger` with the `triggering_id` of the Sequence's API Exit event and an audience that selects just those users.

**Exit by entrance, without an audience:** call `POST /api/journeys/exit`. It takes only `triggering_id` (required) and `entrance_id` (optional, same rules as above). It runs asynchronously and can take a while to finish.

## Response

**200 OK:**
```json
{
  "ok": true,
  "operation_id": "90d3caf4-c986-435c-8371-e39c04114006"
}
```

`operation_id` identifies the request. Include it if the user needs to contact Airship support.

| Status | Meaning |
|---|---|
| 400 | Invalid body, such as a missing `audience` or `triggering_id`, a `ua_` key in `global_attributes`, or a value out of range |
| 401 | Bad or missing auth, or the OAuth token lacks the `jny` scope |
| 403 | The credential isn't allowed to use this endpoint |
| 429 | Rate limited. Back off and retry. |

## Examples

See `examples/` for full request bodies:

- `enter-named-user.json`: enter one named user with personalization data
- `enter-concurrent.json`: enter the same user again with a new `entrance_id`
- `exit-named-user.json`: exit one user through an API Exit event
- `exit-by-entrance.json`: exit everyone who entered with a given `entrance_id`

## Related Documentation

- [Enter or exit users from Sequence API reference](https://www.airship.com/docs/developer/rest-api/ua/operations/journeys/#triggerjourneyssegment)
- [Exit users from Sequence API reference](https://www.airship.com/docs/developer/rest-api/ua/operations/journeys/#exitjourneys)
- [Sequence triggers](https://www.airship.com/docs/guides/messaging/messages/sequences/triggers/)
- [Custom Events skill](../custom-events/SKILL.md): an alternative for Sequences that use a Custom Event trigger

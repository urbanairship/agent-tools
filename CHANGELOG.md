# Airship Agent Tools Changelog

[All Releases](https://github.com/urbanairship/agent-tools/releases)

## Version 1.3.0 - December 22, 2026
Minor release that adds pilot tools for Scenes, messages, and in-app automations. Pilot tools are hidden unless you opt in with `AIRSHIP_PILOT_APIS=true`, and need the Content, Messages, and In-App Automations OAuth scopes.

### Changes
- Added pilot tools to create, get, list, update, and delete Scenes, and the `scene-design` skill.
- Added pilot tools to create, get, list, update, and validate draft messages, and the `messages` skill.
- Added pilot tools to pause, resume, and start in-app automations and Scenes by dashboard URL or key, and the `in-app-automations` skill.
- Added the `AIRSHIP_PILOT_APIS` setting, shown as **Enable Pilot APIs** in the Claude Desktop extension.
- Added a skill for entering users into a Sequence.
- Attached the Claude Desktop extension (`airship-mcp.mcpb`) to each GitHub release.
- Changed the Claude Code install instructions to install directly from this repository, since Anthropic's community marketplace is deprecated.
- Documented the `create_segment` criteria format.
- Fixed the server failing to start when OAuth authentication fails with FastMCP 3.4 and later.

## Version 1.2.0 - June 17, 2026
Minor release that adds reporting skills and workflow skills for push performance analysis, and improves documentation.

### Changes
- Added the `reports` skill with support for activity reports, per-push statistics, device opt-in/opt-out data, sends data, and experiment overviews.
- Added `app-activity-summary` and `push-performance-analysis` workflow skills for end-to-end push performance analysis.
- Fixed broken cross-skill links, stale script references, and step labeling errors across several skills.
- Updated OAuth scope documentation in `AUTHENTICATION.md` and the README.
- Added community marketplace installation instructions to the README.

## Version 1.1.1 - May 26, 2026
Plugin loader fix and release-tooling cleanup. No MCP server behavior changes.

### Changes
- Fixed the `skills` array in `.claude-plugin/plugin.json` to point at the 31 individual skill directories instead of the five category directories, so all skills are now reachable via `claude plugin install airship`.
- Aligned `.claude-plugin/plugin.json` and `.claude-plugin/marketplace.json` to the shared repo version and extended `scripts/update-version.sh` to bump them alongside `manifest.json` and `pyproject.toml`.
- Dropped the `${VAR:-default}` syntax from the MCP env block in `plugin.json` in favor of bare `${VAR}`, which is the form documented by Claude Code.
- Removed the stale top-level `MCP_CONFIG.json` example; the README already includes an up-to-date inline example.

## Version 1.1.0 - May 21, 2026
Security and process improvements from the Anthropic MCP Directory review, plus versioning and release tooling.

### Changes
- Added a `privacy_policies` declaration in the MCPB manifest.
- Marked the OAuth `client_id` as `sensitive` so Claude Desktop stores it in the system keychain.
- Constrained `project_path` arguments on `install_skills` and `verify_build` to the user's home directory, overridable with `AIRSHIP_MCP_PROJECT_ROOTS`.
- Reduced HTTP error logging in the migration fetcher to status code and repo path instead of full exception strings.
- Fixed the broadcast audience guard in `send_custom_push` and `call_airship_api` to walk `or`, `and`, and `not` composers so structurally valid bypasses can no longer reach the push endpoint.
- Added `CHANGELOG.md`, `DEV_README.md`, and `scripts/update-version.sh` to formalize the release process.

## Version 1.0.0 - April 16, 2026
Initial public release of the Airship Agent Tools MCP server and skill bundle.

### Changes
- Added the `airship-mcp` MCP server with tools for push notifications, channel and segment management, build verification, SDK migration, and skill discovery.
- Added the `call_airship_api` tool for executing arbitrary authenticated Airship API requests as the runtime for skill-driven workflows.
- Added Claude Code plugin packaging via `.claude-plugin/` so all skills are available as `/airship:<skill-name>` slash commands.
- Added MCPB manifest for one-click installation in Claude Desktop, including `user_config` for OAuth credentials.
- Added skill content for the Push API, Message Center, RTDS, Wallet, and end-to-end workflows.

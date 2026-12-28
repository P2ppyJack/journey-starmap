# Changelog

## 1.0.2

Plugin page UI fixes.

- **Close button (X) added** to the top-right corner of the star map page. The plugin page doesn't use Hermes's Panel wrapper (which provides a close button in the native view), so the plugin now renders its own.
- **Button positioning fixed** for the search (🔍), filter (⚙️), and profile selector controls. They were previously positioned to stack below a Panel close button that doesn't exist in standalone plugin pages; now they're positioned at the top corners of the page where they're visible.
- **Agent selector always shown.** It read profiles through `host.profiles.list()`, which the SDK does not provide, so it never had more than one row and hid itself. It now lists this gateway's agents through `host.request('profiles.list')` and the Desktop's union roster through `host.agents()`. Agents on other machines are listed disabled, with the reason: the map reads agent files on this machine only. A failed or stalled roster read keeps the active agent listed.
- **Wording:** "bots" are now "agents" in the UI and documentation.
- README updated with integrated screenshots and explanatory text for each feature.

## 1.0.1

Hermes v1.0.x support.

- **"Add to a session" works on Hermes v1.0.0 and later.** Hermes v1.0.0 made the request a required argument of its session-list handler, so the plugin's `/sessions/recent` route answered 500 and the menu's session list stayed empty. The route now passes the request where Hermes takes one and returns Hermes's answer unchanged.
- The recall draft imports Hermes's threat detector from its current module (`approval.threat_patterns` since v0.23.6) and falls back to the earlier one. A Hermes with neither is logged once; before, the scan was skipped without a trace wherever the old module name did not resolve.
- Copying a memory into another profile answers "not available on this Hermes build" where Hermes does not provide the two functions the route calls, instead of an error with a traceback. See Known limits in the README.
- New test `tests/test_host_contract.py`: every Hermes name the backend imports and every call it makes is read against the Hermes checkout under test (`tests/host_calls.py`, source only). A moved module, a new required argument, a dropped keyword or a FastAPI default left unset now fails the suite. The earlier tests stubbed those calls and passed on v1.0.x.
- CI validates, tests and installs on stock Hermes v1.0.2 as well as v0.23.3 and v0.23.4.

## 1.0.0

First release as a Hermes plugin. The feature from 0.4.0, packaged so that nothing in Hermes is patched.

- Installs with `hermes plugins install https://github.com/P2ppyJack/journey-starmap --enable`. It ships two halves: an agent half (backend router) and a prebuilt desktop half (`desktop/plugin.js`).
- Runs on stock Hermes v0.23.3 and v0.23.4 (`requires_hermes: ">=0.23.3"`, manifest v2).
- The Honcho scopes come from the user's own Honcho config: the peer, the AI peer and the runtime ids aliased to the user by `userPeerAliases`. New settings `card_scopes`, `extra_scopes` and `exclude_peers` can replace or extend them, editable in the Desktop app's **Settings → Plugins**, with `hermes plugins config` (v0.23.4 and later) or with `hermes config set`.
- The provider report now carries `scope_source` and `settings_warnings`, and a settings change bypasses the five-minute card cache.
- The injection-hardened recall helpers are part of the plugin, so no core recall helpers are needed.
- No runtime dependencies. The build tooling's `package.json` lives in `tools/`, so Hermes's installer does not offer to install build tools into the plugin.
- CI validates the plugin and runs its tests against stock Hermes v0.23.3 and v0.23.4. It also checks that `desktop/plugin.js` rebuilds byte-for-byte from `src/` and runs the desktop register, smoke and bundle checks.

## 0.4.0

- Restores multi-profile mode: a profile selector merges several profiles' graphs on one map, with a profile badge per node.
- Restores cross-profile insert: a memory node can be copied into another profile's `MEMORY.md` through the memory tool's locked, threat-scanned, size-capped add.
- In the merged view, recall drafts are scoped to the node's own profile.
- Screenshots 12 and 13 now document included features.

## 0.3.0

- Adds read-only provider memory nodes to the desktop Journey map.
- Adds **Where this came from** provenance, source-session inspection, and provider-session recreation.
- Adds full-text search and filters for node type, source, and date.
- Adds `/recall` and reviewed composer drafts for the current chat or another existing session.
- Adds provider-aware map share codes while preserving version 3 decoding.
- Keeps local memory mutation behavior and provider read-only boundaries explicit.

# LEDMatrix Plugins Monorepo — Agent Harness

## What this project is

This repo is the **official plugin registry + plugin source** for
[LEDMatrix](https://github.com/ChuckBuilds/LEDMatrix). It does **not** contain
the display core. The core lives in a separate repo (`ChuckBuilds/LEDMatrix`);
this repo ships:

- `plugins/<plugin-id>/` — self-contained Python plugins the core loads, one
  per directory
- `plugins.json` — registry the in-app Plugin Store consumes (**auto-generated;
  never hand-edit**)
- tooling/CI that keeps versions, collisions, and render safety honest

**Goal for agent work here:** ship plugins that install from the store, load
cleanly beside other plugins, fetch safely, and render correctly on real LED
panels — without breaking the version → store update pipeline.

Human deep-dive: `docs/plugin-development/`. This file is the dense, LLM-facing
harness. Prefer pointing at docs over restating them.

---

## Non-negotiables (project-specific)

These are not general Python advice — they exist because of how *this* stack works.

1. **Bump `manifest.json` `version` on every plugin change** (semver). Add the
   new entry at the **top** of the `versions` array; keep `version` in sync with
   that top entry. The store compares manifest version to `plugins.json`
   `latest_version`. Forget the bump → users never get the update. CI
   (`scripts/check_version_bump.py`) fails the PR unless `version` is greater
   than base, equals `versions[0].version`, and `versions[0]` is a new entry.
   Even README-only edits under `plugins/<id>/` count (not `test/` or root
   `test_*.py`).
2. **Never hand-edit `plugins.json`.** Commit with the pre-commit hook
   (`cp scripts/pre-commit .git/hooks/pre-commit`) or run
   `python update_registry.py`. CI also regenerates on push to `main`.
   Exception: a **new** plugin's entry (and review fields like `verified`) is
   added by hand — the script only updates existing entries, and `--check`
   fails without one (docs topic 07).
3. **Fetch in `update()`, draw in `display()`.** Never hit the network from
   `display()`. Cache network data via `self.cache_manager`, keys namespaced by
   plugin id.
4. **Deferred/subpackage modules need plugin-unique names** (e.g.
   `election_data_model.py`, not `data_model.py`). The core loads top-level
   `*.py` as bare names, then isolates; late imports can bind another plugin's
   module. Relative imports do not work (no package context). Enforce with
   `python scripts/check_module_collisions.py`.
5. **Render must survive the safety harness** — no crash, nothing drawn past
   the panel edge. Default matrix sizes are eight (see
   `docs/plugin-development/07-testing-ci-and-registry.md`); design for the
   classic four first (64×32, 128×32, 128×64, 256×32). Harness lives in the
   **core** repo: `LEDMatrix/scripts/check_plugin.py`.
   **Animation is sampled at 1 FPS unless you ask for more:** the core's
   `display_controller` runs its 125 FPS loop only for a plugin that declares
   `needs_high_fps` (a property is fine — it is read once per mode entry) or
   sets `enable_scrolling`; everything else gets one `display()` call per
   second, so a sub-second flash or an on/off toggle aliases into a colour
   that changes at random. Use continuous ramps, make every frame a finished
   screen, and declare `needs_high_fps` when it genuinely needs motion.
6. **Guard optional core imports** (`VegasDisplayMode`, `src.adaptive_layout`,
   `src.element_style`, …) with `try/except ImportError` and a classic
   fallback — older cores stay loadable. A module every core at or above the
   plugin's floor ships (`src.base_odds_manager`, `src.logo_downloader`) is
   imported plainly; a fallback behind it can never run.
7. **Shared sports modules are copied, not shared.** Scoreboards ship divergent
   copies of `sports.py` / `scroll_display.py` / etc. A fix in one lineage must
   be ported to siblings in the **same PR**. What core already ships is not
   copied: all nine scoreboards (floor 3.9.0) import
   `src.common.espn_dates` and `src.common.sports_font_path`, and inherit
   `src.common.sports_helpers`' `SportsHelpersMixin`,
   `src.common.sports_shared`'s mixins, `src.common.sports_fetch`'s
   `SportsFetchMixin`, `src.common.sports_display_rules`' mixins and (in
   `manager.py`) `src.common.sports_plugin_host`'s `SportsPluginHostMixin`
   plainly, and resolve timezones through `src.common.sports_timezone` (as
   does f1); all but ufc use `src.common.favorite_team_check`, rebuild the
   live scroll strip with `src.common.sports_live_scroll` and draw their game
   cards' `sports_card` delegations from `src.common.sports_card_wrappers`;
   afl, football, hockey, nrl and soccer draw celebrations with
   `src.common.sports_celebration` (when to celebrate stays per plugin) — fix
   those in core. See
   `docs/plugin-development/08-shared-sports-code.md` before touching those files.
8. **Secrets never in git.** Real tokens live on the Pi / LEDMatrix runtime
   (`config_secrets.json`), not in this monorepo. Keep only
   `config_secrets.template.json` in git; mark secret schema fields `x-secret`.
   OAuth artifacts (`credentials.json`, `token.pickle`) are gitignored at the
   repo root.

Starter template: `.claude/skills/ledmatrix-plugin/template/`, created with that
skill's `scripts/new_plugin.py`; the `ledmatrix-plugin` skill covers the whole
workflow. `scripts/test_plugin_template.py` keeps it passing our checks: when a
convention changes, change the template too. Best feature references: sports
scoreboards (`hockey-scoreboard`, `football-scoreboard`, …).

---

## Layout (quick)

```text
plugins/<id>/   manifest.json, manager.py (or entry_point), config_schema.json,
                requirements.txt, README, assets/, optional test/
plugins.json    store registry (generated)
update_registry.py
scripts/        collision check, team pickers, pre-commit, …
docs/plugin-development/   human guide
```

Plugin class: subclass `BasePlugin` from the core
(`src.plugin_system.base_plugin.BasePlugin`). Constructor args:
`plugin_id, config, display_manager, cache_manager, plugin_manager`.

Required manifest fields (core `schema/manifest_schema.json`, validated in CI):
`id` (matches directory), `name`, `version`, `author`, `entry_point`,
`class_name`, `compatible_versions` — plus `display_modes`, which every plugin
needs to be shown. Full field list / schema conventions →
`docs/plugin-development/06-manifest-and-config-schema.md`.

Config schemas are JSON Schema Draft-07 with UI `x-*` extensions
(`x-advanced`, `x-widget`, `x-secret`, …). Mirror schema `default`s in
`config.get(key, default)`. Details → docs topic 4 and 6.

Advanced opt-ins (cache, live priority, dynamic duration, Vegas, adaptive
`layout_mode`, high-FPS scroll) → `docs/plugin-development/03-advanced-features.md`
and topic 5. Do not reinvent the API catalog here.

---

## Version bumps

| Bump | When |
|------|------|
| **PATCH** | Bug fix, perf, docs-only in plugin tree |
| **MINOR** | New feature or backward-compatible config keys / modes |
| **MAJOR** | Breaking schema/config, removed options, rewrite |

After code change: bump manifest → commit (hook syncs registry) → PR. CI
(`.github/workflows/test-plugins.yml`) enforces bump + harness + schema;
`module-collisions.yml` runs across all plugins.

---

## Local setup (bus-factor)

Cold-start facts that are easy to rediscover the hard way:

- **This tree must be a git clone to contribute.** A zip extract under
  `Downloads/` has no `.git`, so hooks, PRs, and version-bump CI context are
  unavailable. Prefer:
  `git clone https://github.com/ChuckBuilds/ledmatrix-plugins.git`
- **You need a sibling LEDMatrix core checkout** for the harness, emulator, and
  `BasePlugin` imports:
  ```bash
  git clone https://github.com/ChuckBuilds/LEDMatrix.git
  git clone https://github.com/ChuckBuilds/ledmatrix-plugins.git
  cd LEDMatrix
  ln -s "$(realpath ../ledmatrix-plugins/plugins/<plugin-id>)" plugin-repos/<plugin-id>
  # or: scripts/dev/dev_plugin_setup.sh, which links into plugins/ (then set
  # plugin_system.plugins_directory to "plugins")
  python3 scripts/dev_server.py          # http://localhost:5001
  EMULATOR=true python3 run.py
  ```
- **Harness before PR:**
  ```bash
  # from LEDMatrix core checkout
  python scripts/check_plugin.py --plugin <id> \
    --plugin-dir /path/to/ledmatrix-plugins/plugins --out-dir /tmp/preview
  ```
- **Install the pre-commit hook** in the plugins repo:
  `cp scripts/pre-commit .git/hooks/pre-commit`
- **Secrets:** core/runtime `config_secrets.json` (not this repo); plugin-local
  `plugins/**/config_secrets.json` is gitignored. Never commit real tokens.
- **Registry:** `update_registry.py` syncs `latest_version`, store metadata and
  the core-facing `ledmatrix_min_version` / `aliases` / `commit` from local
  manifests (and git history) for monorepo plugins; third-party entries keep
  their own `repo` URL, with `plugin_path` empty or a folder in that repo. Details → docs topic 07.

More: [CONTRIBUTING.md](./CONTRIBUTING.md), [SUBMISSION.md](./SUBMISSION.md),
[VERIFICATION.md](./VERIFICATION.md).

---

## What “working” means

A change is **correct** only if all of the following hold for touched plugins:

| Signal | How we know it’s broken | Automatic check |
|--------|-------------------------|-----------------|
| Store can ship the update | Version not bumped / mismatches `versions[0]` / `plugins.json` stale | CI version gate + pre-commit `update_registry.py` |
| Plugin loads beside others | Deferred import binds another plugin’s module | `scripts/check_module_collisions.py` + CI |
| Manifest valid | Missing required fields / schema drift | CI vs core `schema/manifest_schema.json` |
| Renders on panels | Crash, draw past edge, or golden drift | Core `check_plugin.py` + CI harness |
| Config UI ↔ runtime | A drawn setting nothing reads; schema default ≠ `config.get` default; README tables lie | `scripts/test_schema_settings_are_read.py` (a setting nothing names) + `test_inert_settings_are_hidden.py` (scoreboard settings read then lost); defaults and READMEs manual. An inert key is hidden (`x-display: hidden` + `HIDDEN:` reason), never deleted |
| No secret leak | Key/token committed | `.gitignore` + PR template / [VERIFICATION.md](./VERIFICATION.md) |

Optional but strong: commit `plugins/<id>/test/harness.json` + golden PNGs so
visual drift fails CI instead of showing up on a Pi.

**Do not treat as “works”:** “looks fine on one size in the emulator once.”

---

## Session memory (compounding)

Harness knowledge dies when it only lives in a chat transcript or a one-off fix.

For the maintainers' own sessions. In a contribution, propose such a change in the
pull request instead of editing this file.

**Capture → promote → decay**

1. **Capture** — When the maintainer corrects the same fact twice, or a cold-start
   rediscovery costs real time (setup path, sports lineage, harness sizes,
   secret location), write it into **this file** under the right section in the
   same session. Do not leave it only in chat.
2. **Promote** — Standing decisions belong here as imperative rules (the
   Non-negotiables list). Long tutorials belong in `docs/plugin-development/`;
   link them. Duplicate the same rule in `.cursorrules` / `AGENTS.md` only as a
   short pointer — one source of truth.
3. **Decay** — Remove or fix instructions that contradict the docs (e.g. stale
   “four sizes only” when the harness matrix grew), leftover **core-repo** edit
   checklists that don’t apply to this plugins monorepo, and API laundry lists
   that a model already knows once pointed at a reference plugin.
4. **Do not accumulate** — No changelog of every session. Prefer fewer, sharper
   rules. If a section grows past “skim in 30 seconds,” move detail to docs and
   keep the rule + link.

**Resurface each session:** read `AGENTS.md` (entry) + this file’s
Non-negotiables before editing a plugin. For sports shared-file edits, open
topic 08 first.

---

## Standing decisions (so we don’t re-argue)

- Prefer editing an existing plugin’s patterns over inventing new architecture.
- New plugins start from the `ledmatrix-plugin` skill's template, not by copying
  a full scoreboard. `hello-world` stays as the smallest working plugin.
- Mark fine-tuning config keys `x-advanced: true`.
- `layout_mode` (not `layout_engine`) for adaptive opt-in; default `classic`.
- When both a fix and an exploratory rewrite are possible, ship the smallest
  fix that restores harness green + correct store versioning.
- Commit only when the user asks; don’t push unless asked.
- Don’t edit `plugins.json` by hand to “help.”

---

## Scripts cheat sheet

```bash
python update_registry.py                 # sync plugins.json from manifests
python update_registry.py --dry-run
python update_registry.py --external      # + third-party versions from their repos (CI runs daily)
python update_registry.py --check         # fails on any version/metadata drift or missing entry
python scripts/check_version_bump.py --all
python scripts/check_module_collisions.py
python scripts/check_team_pickers.py      # --apply regenerates ESPN enums
```

CI: `test-plugins.yml` (bump + schema + harness + registry check + every
`scripts/test_*.py`), `module-collisions.yml` ("Plugin Structure"),
`sports-drift.yml` (lineage drift), `update-registry.yml` (push to `main`).
Details → `docs/plugin-development/07-testing-ci-and-registry.md`.

---

## Out of scope here

- Changing LEDMatrix **core** APIs, web UI templates, or `BasePlugin` — that’s
  the other repo. If a plugin needs a newer core API, raise
  `versions[0].ledmatrix_min_version` (or the top-level `min_ledmatrix_version`,
  if the manifest has one — it wins) and `compatible_versions`, and document it;
  don’t pretend core
  files live in this tree.

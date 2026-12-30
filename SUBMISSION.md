# Plugin Submission Guidelines

Want to add your plugin to the official registry? Follow these steps!

## Requirements

Before submitting, ensure your plugin:

- ✅ Has a complete `manifest.json` with all required fields
  (`id`, `name`, `version`, `author`, `entry_point`, `class_name`,
  `compatible_versions` — the core manifest schema requires these — plus
  `display_modes`)
- ✅ Follows the [plugin development guide](docs/plugin-development/)
- ✅ Has comprehensive README documentation
- ✅ Includes example configuration
- ✅ Has been tested on a real panel, or in the emulator (say which in the pull request)
- ✅ Follows coding standards (PEP 8)
- ✅ Has proper error handling
- ✅ Uses logging appropriately
- ✅ Has no hardcoded API keys or secrets

## Submission Options

### Option A: Add to the Monorepo (Preferred)

Submit a PR to add your plugin directly to this repository:

1. **Fork This Repo**
   Fork [ledmatrix-plugins](https://github.com/ChuckBuilds/ledmatrix-plugins)

2. **Add Your Plugin Directory**
   ```
   plugins/your-plugin-id/
     manifest.json
     manager.py
     config_schema.json
     requirements.txt
     README.md
   ```

3. **Add a `plugins.json` entry**
   `update_registry.py` only updates entries that already exist, so a new
   plugin's entry is the one thing added by hand: copy a neighbour's shape with
   `plugin_path: "plugins/your-plugin-id"`. CI (`update_registry.py --check`)
   fails a PR that adds a plugin directory without one. See
   [the registry](docs/plugin-development/07-testing-ci-and-registry.md#the-registry-pluginsjson).

4. **Submit Pull Request**
   Create PR with title: "Add plugin: your-plugin-name"

After approval and merge, your plugin is available in the Plugin Store.

### Option B: Keep Your Own Repository (3rd-Party)

If you prefer to maintain your own repo:

1. **Test Your Plugin**
   ```bash
   # Install via URL on your Pi
   curl -X POST http://your-pi:5000/api/v3/plugins/install-from-url \
     -H "Content-Type: application/json" \
     -d '{"repo_url": "https://github.com/you/ledmatrix-your-plugin"}'
   ```

2. **Open an Issue**
   Open an issue on this repository with your repo URL, description, and screenshots.

3. **After Review**
   We'll add a registry entry in `plugins.json` pointing to your repo.

### Option C: Made in the Plugin Composer

Click **Submit** in the Composer. It downloads a ZIP and opens a filled-in issue
here; attach the ZIP and post it. After review, a maintainer adds the plugin to
this repository.

Maintainers: unpack the ZIP into `plugins/`, add a `LICENSE` and the
`plugins.json` entry, and open a pull request, so CI runs as in Option A. The
ZIP is someone else's code: read `manager.py`, or open the ZIP in the Composer
and submit it again to get code generated on your own device.

## Review Process

For monorepo submissions (Option A), CI runs automatically on your PR:

1. **Automated CI gates**:
   - **Version bump** enforced on any changed plugin code
   - **Manifest schema validation** against the core `manifest_schema.json`
   - **Safety harness** — renders every screen across the harness size matrix
     (design for 64×32, 128×32, 128×64, 256×32; CI may include additional sizes —
     see `docs/plugin-development/07-testing-ci-and-registry.md`), failing on
     crashes or content past the edge
   - **Module-collision check** across all plugins
2. **Code Review**: Manual review of plugin code
3. **Testing**: Installation and basic functionality
4. **Approval**: If accepted, merged and marked as `verified: true`

## After Approval

- Plugin appears in official store
- `verified: true` badge shown
- Included in plugin count
- Featured in README

## Updating Your Plugin

### Monorepo Plugins (Option A)
1. Submit a PR with your code changes
2. Bump `version` in your plugin's `manifest.json`
3. The pre-commit hook will automatically update `plugins.json`

### 3rd-Party Plugins (Option B)
1. Bump `version` in your plugin's `manifest.json` (keep `id` the same)
2. Push to the branch your registry entry names (usually `main`)

A daily job reads that manifest and raises `latest_version` in `plugins.json`,
which is what shows users an update. Changes to the store's name, description
or tags still need a PR or issue here.

## Questions?

Open an issue in this repo or the main [LEDMatrix repo](https://github.com/ChuckBuilds/LEDMatrix).

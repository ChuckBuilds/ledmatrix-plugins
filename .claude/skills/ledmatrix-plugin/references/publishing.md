# Sharing a plugin

Pushing, opening a pull request and installing on a Pi all affect something
outside the project. Ask first.

## Try it on a Pi

1. Put the plugin in its own public GitHub repository, with `manifest.json` at the
   top level. The usual name is `ledmatrix-<plugin-id>`.
2. In the LEDMatrix web UI (`http://<pi>:5000`), open the plugin manager and
   install from that URL.
3. Turn the plugin on, change a setting, and check that the panel follows without
   a restart. Watch the logs through one update.

## Put it in the store

**In the official repository (preferred).** Fork `ChuckBuilds/ledmatrix-plugins`
and add `plugins/<id>/`. A new plugin also needs:

- an entry in `plugins.json`, added by hand from a neighbour's shape with
  `"plugin_path": "plugins/<id>"` (every other edit to that file is generated)
- a row in the root `README.md` table, and the category's count raised by one
- a placeholder in `config_secrets.template.json` for each `x-secret` setting

Then run, from the repository root with the core's Python:

```bash
python update_registry.py
python update_registry.py --check
python scripts/check_module_collisions.py
python scripts/check_secrets_template.py
python scripts/test_readme_lists_every_plugin.py
python scripts/run_plugin_tests.py <id> --core CORE
```

**In their own repository.** Open an issue on `ChuckBuilds/ledmatrix-plugins` with
the URL, a description and screenshots. A maintainer adds the entry.

`SUBMISSION.md` in that repository has the current requirements. They include a
test on real Raspberry Pi hardware.

## Release an update

The store offers an update only when the version goes up.

1. Raise `version` in `manifest.json`: patch for a fix, minor for a feature or a
   new setting, major when saved settings stop working.
2. Add an entry with the same version at the **top** of `versions`, with
   `released`, `ledmatrix_min_version` and `notes`. Update `last_updated`.
3. Using a newer core feature? Raise `ledmatrix_min_version` and
   `compatible_versions` together, and keep them raised in later releases.
4. In the official repository, run `python update_registry.py`.
5. Run the checks again and look at the contact sheet.

## Lock the look in (optional)

`check.py PLUGIN --core CORE --update-golden` saves the renders under
`test/golden/`. Later checks fail if a pixel changes. Commit them once the design
has settled, and refresh them only for a change you meant to make.

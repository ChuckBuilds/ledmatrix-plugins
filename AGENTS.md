# LEDMatrix plugins: instructions for coding assistants

This repository holds the official plugins for
[LEDMatrix](https://github.com/ChuckBuilds/LEDMatrix) and the registry the in-app
Plugin Store reads. The display software itself is in that other repository.

## Making a new plugin

Read [`.claude/skills/ledmatrix-plugin/SKILL.md`](./.claude/skills/ledmatrix-plugin/SKILL.md)
and follow it. It is plain Markdown and works for any assistant: what to ask, a
tested template, the rules, and how to check the result. In short:

```bash
python .claude/skills/ledmatrix-plugin/scripts/new_plugin.py surf-report \
  --name "Surf Report" --author "Name" --description "Wave height" --dest PARENT
python .claude/skills/ledmatrix-plugin/scripts/check.py PARENT/surf-report --core CORE
```

`CORE` is a checkout of LEDMatrix; use the Python that has its requirements. Open the
picture the check prints. If you can't run commands,
[`docs/LLM_PLUGIN_GUIDE.md`](./docs/LLM_PLUGIN_GUIDE.md) has everything in one file.

## Changing a plugin in this repository

Read [`CLAUDE.md`](./CLAUDE.md) first; it is the one full set of rules. The ones
that break things for users when forgotten:

- Raise `version` in `plugins/<id>/manifest.json` and add a matching entry at the top
  of `versions` for any change except tests. Then run `python update_registry.py`.
  Don't edit `plugins.json` by hand, except to add a new plugin.
- Fetch in `update()`, draw in `display()`.
- Give extra Python files names no other plugin uses, and run
  `python scripts/check_module_collisions.py`.
- Scoreboards share copied code. Read
  [`08-shared-sports-code.md`](./docs/plugin-development/08-shared-sports-code.md)
  before changing it.
- Never commit a key or password.

It is done when the core's `scripts/check_plugin.py` passes at every size, you have
looked at the pictures, and the collision check passes. Say what you did not test.

## Where things are

| Need | Where |
|---|---|
| Plugin development guide | [docs/plugin-development/](./docs/plugin-development/) |
| Contributing and local setup | [CONTRIBUTING.md](./CONTRIBUTING.md) |
| Submitting a plugin | [SUBMISSION.md](./SUBMISSION.md) |
| Every method a plugin can use | [PLUGIN_API_REFERENCE.md](https://github.com/ChuckBuilds/LEDMatrix/blob/main/docs/PLUGIN_API_REFERENCE.md) |

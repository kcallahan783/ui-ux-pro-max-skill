# About this fork

A fork of [nextlevelbuilder/ui-ux-pro-max-skill](https://github.com/nextlevelbuilder/ui-ux-pro-max-skill).
The design-intelligence skill (`ui-ux-pro-max`) and its data are unchanged. What differs:

## Image and icon generation: ChatGPT and Claude, not tied to one AI

- The logo, CIP mockup and icon generators (`.claude/skills/design/scripts/`) use the
  OpenAI API (`--provider openai`) or, with no key, write a prompt to paste into the
  ChatGPT app (`--provider chatgpt`). Icons can also be drawn by Claude in the session
  and finished with `--svg-file`. `--provider auto` (the default) picks the API only when
  `OPENAI_API_KEY` is set.
- Removed: Gemini, Atlas Cloud, MuAPI and UberLLM. No `google-genai` or `pillow` install.
- Shared provider code lives in one file, `design/scripts/ai_providers.py`, so another
  provider can be added in one place. Details: `design/references/ai-providers.md`.

## Safety changes

- Keys are read from the environment only. The old scripts loaded every line of
  `~/.claude/.env`, `~/.claude/skills/.env` and a skill-folder `.env` into their
  environment; nothing reads `.env` files now.
- The OpenAI key goes only to `api.openai.com` and redirects are refused.
- Generated SVG is refused if it contains scripts, event handlers, `<foreignObject>` or
  links to other sites; `--color` must be a plain colour value.
- `design/SKILL.md` no longer tells the assistant to edit the skill's scripts when one
  fails; it reports the error instead.
- The CLI's unzip and copy fallbacks (`cli/src/utils/extract.ts`) pass paths as
  arguments rather than building a shell command string.

## Installing from this fork

The npm CLI (`uipro`) still downloads from the upstream project. To install from this
checkout instead:

```powershell
pwsh scripts/install-skills.ps1            # ui-ux-pro-max, design, brand, design-system
pwsh scripts/install-skills.ps1 -List      # what is available
```

Run it again after pulling to update. Skills not installed by default: `ui-styling`
(React + shadcn/ui + Tailwind), `slides` and `banner-design` (both also covered inside
`design`).

## Pulling upstream changes

```bash
git remote add upstream https://github.com/nextlevelbuilder/ui-ux-pro-max-skill.git
git fetch upstream && git merge upstream/main
```

Expect conflicts only in the `design` generator scripts and their docs.

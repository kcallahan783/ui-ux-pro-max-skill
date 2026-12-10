# AI Providers and Keys

The logo, CIP mockup and icon scripts are not tied to one AI. Each takes `--provider`:

| Provider | Key needed | What happens | Used by |
|----------|-----------|--------------|---------|
| `auto` (default) | - | `openai` when `OPENAI_API_KEY` is set, otherwise the key-free mode below | all |
| `chatgpt` | none | Writes the finished prompt to `<output>.prompt.txt` and prints it. Paste it into the ChatGPT app (attach the logo first for CIP mockups). Nothing is sent anywhere. | logo, CIP, icon |
| `openai` | `OPENAI_API_KEY` | Calls the OpenAI API directly and saves the result | logo, CIP, icon |
| `claude` | none | Prints the icon brief for the assistant running this skill to write the SVG itself | icon (key-free default) |

A ChatGPT subscription does not include the OpenAI API: the API is set up and billed
separately at platform.openai.com. Without it, `chatgpt` mode gives the same prompts to
use in the ChatGPT app.

## Icons are text, so the assistant can draw them

SVG is plain text. When no key is set, the icon script prints a brief; the assistant
writes the SVG, saves it, and finishes it with:

```bash
python3 scripts/icon/generate.py --svg-file icon.svg --name gear --color "#6366F1" --sizes "16,24,32"
```

`--svg-file` also accepts a saved ChatGPT reply (it finds the ```svg block). It refuses an
SVG that contains scripts, event handlers, `<foreignObject>` or links to other sites.

## Models

| Variable | Default | Used for |
|----------|---------|----------|
| `OPENAI_IMAGE_MODEL` | `gpt-image-2` | logo and CIP images |
| `OPENAI_TEXT_MODEL` | `gpt-6.2-sol` | SVG icons |

`--model` on any script overrides these for one run. OpenAI may ask you to verify your
organization before its image models can be used.

## Keys

- Keys are read from the environment only. No `.env` file is opened, so a key saved for
  another tool is never picked up.
- The key is sent only to `https://api.openai.com`, and redirects are refused.
- On Windows, set it once as a user environment variable without it appearing in your
  shell history:

  ```powershell
  $k = Read-Host 'OpenAI API key' -AsSecureString
  [Environment]::SetEnvironmentVariable('OPENAI_API_KEY', [Net.NetworkCredential]::new('', $k).Password, 'User')
  ```

  Open a new terminal (and restart the app running the assistant) to pick it up. To
  remove it: `[Environment]::SetEnvironmentVariable('OPENAI_API_KEY', $null, 'User')`.
- On macOS/Linux, put `export OPENAI_API_KEY=...` in your shell profile.
- Give the key a monthly spending limit in the OpenAI dashboard.

No extra Python packages are needed: the scripts use the standard library only.

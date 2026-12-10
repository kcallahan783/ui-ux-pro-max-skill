#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
SVG icon generator. SVG is text, so any capable AI can write it.

Providers (--provider):
- auto (default): openai when OPENAI_API_KEY is set, otherwise claude.
- claude: no key. Prints the icon brief for the assistant running this skill
  (Claude Code, for example) to write the SVG itself, then finish it with --svg-file.
- chatgpt: no key. Writes the brief to <output>.prompt.txt for pasting into the
  ChatGPT app; save its reply to a file and finish it with --svg-file.
- openai: asks the OpenAI Responses API for the SVG (model: OPENAI_TEXT_MODEL or
  --model, default gpt-6.2-sol).

--svg-file takes SVG written anywhere (a file, or a pasted chat reply with ```svg
blocks), checks it is safe, applies --color and --sizes, and saves it.

Usage:
    python generate.py --prompt "settings gear icon" --style outlined
    python generate.py --prompt "shopping cart" --style filled --color "#6366F1" --provider openai
    python generate.py --name "dashboard" --category navigation --style duotone --provider chatgpt
    python generate.py --svg-file reply.txt --name dashboard --color "#6366F1" --sizes "16,24,32,48"
    python generate.py --prompt "cloud upload" --batch 4 --output-dir ./icons
"""

import argparse
import os
import re
import sys
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import ai_providers  # noqa: E402

for _stream in (sys.stdout, sys.stderr):
    _encoding = getattr(_stream, "encoding", None)
    if _encoding and _encoding.lower().replace("-", "") != "utf8" and hasattr(_stream, "reconfigure"):
        _stream.reconfigure(encoding="utf-8", errors=_stream.errors)


# Icon styles with SVG-specific instructions
ICON_STYLES = {
    "outlined": "outlined stroke icons, 2px stroke width, no fill, clean open paths",
    "filled": "solid filled icons, no stroke, flat color fills, bold shapes",
    "duotone": "duotone style with primary color at full opacity and secondary color at 30% opacity, layered shapes",
    "thin": "thin line icons, 1px or 1.5px stroke width, delicate minimalist lines",
    "bold": "bold thick line icons, 3px stroke width, heavy weight, impactful",
    "rounded": "rounded icons with round line caps and joins, soft corners, friendly feel",
    "sharp": "sharp angular icons, square line caps and mitered joins, precise edges",
    "flat": "flat design icons, solid fills, no gradients or shadows, geometric simplicity",
    "gradient": "linear or radial gradient fills, modern vibrant color transitions",
    "glassmorphism": "glassmorphism style with semi-transparent fills, blur backdrop effect simulation, frosted glass",
    "pixel": "pixel art style icons on a grid, retro 8-bit aesthetic, crisp edges",
    "hand-drawn": "hand-drawn sketch style, slightly irregular strokes, organic feel, imperfect lines",
    "isometric": "isometric 3D projection, 30-degree angles, dimensional depth",
    "glyph": "simple glyph style, single solid shape, minimal detail, pictogram",
    "animated-ready": "animated-ready SVG with named groups and IDs for CSS/JS animation targets",
}

ICON_CATEGORIES = {
    "navigation": "arrows, menus, hamburger, chevrons, home, back, forward, breadcrumb",
    "action": "edit, delete, save, download, upload, share, copy, paste, print, search",
    "communication": "email, chat, phone, video call, notification, bell, message bubble",
    "media": "play, pause, stop, skip, volume, microphone, camera, image, gallery",
    "file": "document, folder, archive, attachment, cloud, database, storage",
    "user": "person, group, avatar, profile, settings, lock, key, shield",
    "commerce": "cart, bag, wallet, credit card, receipt, tag, gift, store",
    "data": "chart, graph, analytics, dashboard, table, filter, sort, calendar",
    "development": "code, terminal, bug, git, API, server, database, deploy",
    "social": "heart, star, thumbs up, bookmark, flag, trophy, badge, crown",
    "weather": "sun, moon, cloud, rain, snow, wind, thunder, temperature",
    "map": "pin, location, compass, globe, route, directions, map marker",
}

# SVG generation prompt template
SVG_PROMPT_TEMPLATE = """Generate a clean, production-ready SVG icon.

Requirements:
- Output ONLY valid SVG code, nothing else
- ViewBox: "0 0 {viewbox} {viewbox}"
- Use currentColor for strokes/fills (inherits CSS color)
- No embedded fonts or text elements unless specifically requested
- No raster images or external references
- Optimized paths with minimal nodes
- Accessible: include <title> element with icon description
{style_instructions}
{color_instructions}
{size_instructions}

Icon to generate: {prompt}

Output the SVG code only, wrapped in ```svg``` code block."""

SVG_BATCH_PROMPT_TEMPLATE = """Generate {count} distinct SVG icon variations for: {prompt}

Requirements for EACH icon:
- Output ONLY valid SVG code
- ViewBox: "0 0 {viewbox} {viewbox}"
- Use currentColor for strokes/fills (inherits CSS color)
- No embedded fonts, raster images, or external references
- Optimized paths with minimal nodes
- Include <title> element with icon description
{style_instructions}
{color_instructions}

Generate {count} different visual interpretations. Output each SVG in a separate ```svg``` code block.
Label each variation (e.g., "Variation 1: [brief description]")."""


def extract_svgs(text):
    """Extract SVG code blocks from model response"""
    svgs = []

    # Try ```svg code blocks first
    pattern = r'```svg\s*\n(.*?)```'
    matches = re.findall(pattern, text, re.DOTALL)
    if matches:
        svgs.extend(matches)

    # Fallback: try ```xml code blocks
    if not svgs:
        pattern = r'```xml\s*\n(.*?)```'
        matches = re.findall(pattern, text, re.DOTALL)
        svgs.extend(matches)

    # Fallback: try bare <svg> tags
    if not svgs:
        pattern = r'(<svg[^>]*>.*?</svg>)'
        matches = re.findall(pattern, text, re.DOTALL)
        svgs.extend(matches)

    # Clean up extracted SVGs
    cleaned = []
    for svg in svgs:
        svg = svg.strip()
        if not svg.startswith('<svg'):
            # Try to find <svg> within the extracted text
            match = re.search(r'(<svg[^>]*>.*?</svg>)', svg, re.DOTALL)
            if match:
                svg = match.group(1)
            else:
                continue
        cleaned.append(svg)

    return cleaned


def apply_color(svg_code, color):
    """Replace currentColor with specific color if provided"""
    if color:
        # Replace currentColor with the specified color
        svg_code = svg_code.replace('currentColor', color)
        # If no currentColor was present, add fill/stroke color
        if color not in svg_code:
            svg_code = svg_code.replace('<svg', f'<svg color="{color}"', 1)
    return svg_code


# Root <svg ...> opening tag; quoted attribute values may contain ">".
_SVG_ROOT_TAG = re.compile(r"""<svg\b(?:[^>"']|"[^"]*"|'[^']*')*>""")


# One token of an opening tag: name[=value], or a stray quoted string.
# Quoted values are consumed whole, so text inside them is never a name.
_TAG_ATTR = re.compile(
    r"""([^\s=/>"']+)(?:\s*=\s*(?:"[^"]*"|'[^']*'|[^\s>"']+))?|"[^"]*"|'[^']*'""")


def _set_root_attr(tag, attr, value):
    """Set attr on a single <svg ...> opening tag, whatever quote style it uses."""
    for m in _TAG_ATTR.finditer(tag, len('<svg')):
        if m.group(1) == attr:
            return tag[:m.start()] + f'{attr}="{value}"' + tag[m.end():]
    return tag.replace('<svg', f'<svg {attr}="{value}"', 1)


def apply_viewbox_size(svg_code, size):
    """Set width/height on the root <svg> tag only, leaving the viewBox alone"""
    if size:
        match = _SVG_ROOT_TAG.search(svg_code)
        if match:
            tag = _set_root_attr(match.group(0), 'width', size)
            tag = _set_root_attr(tag, 'height', size)
            svg_code = svg_code[:match.start()] + tag + svg_code[match.end():]
    return svg_code




# Anything that can run code or load something from elsewhere when the SVG is
# opened in a browser or inlined into a page.
_UNSAFE_SVG = [
    (re.compile(r"<\s*script\b", re.I), "a <script> element"),
    (re.compile(r"<\s*foreignObject\b", re.I), "a <foreignObject> element"),
    (re.compile(r"""\son[a-z]+\s*=""", re.I), "an event-handler attribute (on...=)"),
    (re.compile(r"""(?:href|src)\s*=\s*["']\s*(?:javascript|data|https?):""", re.I), "a link to code or another site"),
    (re.compile(r"""url\(\s*["']?\s*(?:https?|javascript|data):""", re.I), "a url() pointing outside the file"),
    (re.compile(r"<!ENTITY|<!DOCTYPE", re.I), "a DOCTYPE or entity declaration"),
]


def unsafe_svg_reason(svg_code):
    """Return why an SVG is unsafe to use, or None when it is fine."""
    for pattern, what in _UNSAFE_SVG:
        if pattern.search(svg_code):
            return f"it contains {what}"
    return None


def _slug(text):
    return re.sub(r"[^a-zA-Z0-9_-]", "_", (text or "icon").split()[0].lower()) if text else "icon"


def build_icon_prompt(prompt, style=None, category=None, name=None, color=None, size=24, viewbox=24):
    style_instructions = f"- Style: {ICON_STYLES[style]}" if style in ICON_STYLES else ""
    color_instructions = "- Use currentColor for all strokes and fills"
    if color:
        color_instructions = f"- Use color: {color} for primary elements, currentColor for secondary"
    size_instructions = f"- Design for {size}px display size, optimize detail level accordingly"
    icon_prompt = prompt
    if category in ICON_CATEGORIES:
        icon_prompt = f"{prompt} (category: {ICON_CATEGORIES[category]})"
    if name:
        icon_prompt = f"'{name}' icon: {icon_prompt}"
    return SVG_PROMPT_TEMPLATE.format(
        prompt=icon_prompt, viewbox=viewbox, style_instructions=style_instructions,
        color_instructions=color_instructions, size_instructions=size_instructions,
    )


def build_batch_prompt(prompt, count, style=None, color=None, viewbox=24):
    style_instructions = f"- Style: {ICON_STYLES[style]}" if style in ICON_STYLES else ""
    color_instructions = f"- Use color: {color} for primary elements" if color \
        else "- Use currentColor for all strokes and fills"
    return SVG_BATCH_PROMPT_TEMPLATE.format(
        prompt=prompt, count=count, viewbox=viewbox,
        style_instructions=style_instructions, color_instructions=color_instructions,
    )


def save_svgs(svgs, output_path=None, output_dir=None, name=None, style=None, color=None,
              size=None, sizes=None, limit=None):
    """Check, colour, size and save SVGs. Returns the paths written."""
    slug = _slug(name)
    style_suffix = f"_{style}" if style else ""
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    svgs = svgs[:limit] if limit else svgs
    many = len(svgs) > 1
    written = []

    for index, svg_code in enumerate(svgs, start=1):
        reason = unsafe_svg_reason(svg_code)
        if reason:
            print(f"  ✗ Skipped SVG {index}: {reason}.")
            continue
        svg_code = apply_color(svg_code, color)
        variant = f"_{index:02d}" if many else ""

        targets = []
        if sizes:
            for px in sizes:
                targets.append((px, f"{slug}{style_suffix}{variant}_{px}px.svg"))
        elif output_path and not many:
            targets.append((size, None))
        else:
            name_part = f"{slug}{style_suffix}{variant}" if many else f"{slug}{style_suffix}_{timestamp}"
            targets.append((size, f"{name_part}.svg"))

        for px, filename in targets:
            if filename is None:
                path = Path(output_path)
            else:
                path = Path(output_dir or ".") / filename
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(apply_viewbox_size(svg_code, px), encoding="utf-8")
            written.append(str(path))
            print(f"  Saved: {path}")
    return written


def _next_step(name, color, sizes, output):
    parts = [f'python "{Path(__file__).resolve()}" --svg-file <saved-file>']
    if name:
        parts.append(f'--name "{name}"')
    if color:
        parts.append(f'--color "{color}"')
    if sizes:
        parts.append(f'--sizes "{",".join(map(str, sizes))}"')
    if output:
        parts.append(f'--output "{output}"')
    return " ".join(parts)


def generate_icon(prompt, style=None, category=None, name=None, color=None, size=24,
                  output_path=None, viewbox=24, provider="openai", model=None, sizes=None, output_dir=None):
    """Generate one icon with OpenAI. Returns the paths written ([] when none)."""
    full_prompt = build_icon_prompt(prompt, style, category, name, color, size, viewbox)
    model = model or ai_providers.text_model()
    print(f"Generating icon with OpenAI ({model})...")
    print(f"Prompt: {prompt}")
    if style:
        print(f"Style: {style}")
    try:
        text = ai_providers.openai_generate_text(full_prompt, model=model)
    except ai_providers.ProviderError as exc:
        print(f"Error generating icon: {exc}")
        return []
    svgs = extract_svgs(text)
    if not svgs:
        print("No valid SVG came back. Answer began:")
        print(text[:500])
        return []
    return save_svgs(svgs[:1], output_path=output_path, output_dir=output_dir, name=name or prompt,
                     style=style, color=color, size=size, sizes=sizes)


def generate_batch(prompt, count, output_dir, style=None, color=None, viewbox=24, name=None,
                   model=None):
    """Generate several icon variations with OpenAI. Returns the paths written."""
    model = model or ai_providers.text_model()
    print(f"\n{'=' * 60}")
    print("  BATCH ICON GENERATION")
    print(f"  Model: OpenAI {model}")
    print(f"  Prompt: {prompt}")
    print(f"  Variants: {count}")
    print(f"  Output: {output_dir}")
    print(f"{'=' * 60}\n")
    try:
        text = ai_providers.openai_generate_text(build_batch_prompt(prompt, count, style, color, viewbox),
                                                 model=model)
    except ai_providers.ProviderError as exc:
        print(f"Error generating icons: {exc}")
        return []
    svgs = extract_svgs(text)
    if not svgs:
        print("No valid SVGs came back. Answer began:")
        print(text[:500])
        return []
    results = save_svgs(svgs, output_dir=output_dir, name=name or prompt, style=style, color=color,
                        size=None, limit=count)
    if len(svgs) < count:
        print(f"Warning: asked for {count} icons and {len(svgs)} came back.")
    print(f"\n  BATCH COMPLETE: {len(results)}/{count} icons saved\n")
    return results


def main():
    parser = argparse.ArgumentParser(
        description="Generate SVG icons with Claude, ChatGPT or the OpenAI API"
    )
    parser.add_argument("--prompt", "-p", type=str, help="Icon description")
    parser.add_argument("--name", "-n", type=str, help="Icon name (for filename)")
    parser.add_argument("--style", "-s", choices=list(ICON_STYLES.keys()), help="Icon style")
    parser.add_argument("--category", "-c", choices=list(ICON_CATEGORIES.keys()),
                        help="Icon category for context")
    parser.add_argument("--color", type=str, help="Primary color (hex, e.g. #6366F1). Default: currentColor")
    parser.add_argument("--size", type=int, default=24, help="Icon size in px (default: 24)")
    parser.add_argument("--viewbox", type=int, default=24, help="SVG viewBox size (default: 24)")
    parser.add_argument("--output", "-o", type=str, help="Output file path")
    parser.add_argument("--output-dir", type=str, help="Output directory for batch or sizes")
    parser.add_argument("--batch", type=int, help="Number of icon variants to generate")
    parser.add_argument("--sizes", type=str, help="Comma-separated sizes (e.g. '16,24,32,48')")
    parser.add_argument("--svg-file", type=str,
                        help="Finish SVG written elsewhere (a file, or a saved chat reply)")
    parser.add_argument("--provider", choices=ai_providers.TEXT_PROVIDERS, default="auto",
                        help="auto (default): openai if OPENAI_API_KEY is set, else claude")
    parser.add_argument("--model", help="OpenAI text model (default: OPENAI_TEXT_MODEL or "
                                        f"{ai_providers.DEFAULT_TEXT_MODEL})")
    parser.add_argument("--list-styles", action="store_true", help="List available icon styles")
    parser.add_argument("--list-categories", action="store_true", help="List available icon categories")

    args = parser.parse_args()

    if args.list_styles:
        print("Available icon styles:")
        for style, desc in ICON_STYLES.items():
            print(f"  {style}: {desc[:70]}...")
        return

    if args.list_categories:
        print("Available icon categories:")
        for cat, desc in ICON_CATEGORIES.items():
            print(f"  {cat}: {desc}")
        return

    # The colour is written into the SVG, so it must be a plain colour value.
    if args.color and not re.fullmatch(r"#[0-9A-Fa-f]{3,8}|[A-Za-z]{3,20}", args.color):
        parser.error("--color takes a hex colour (#6366F1) or a colour name (teal)")

    try:
        sizes = [int(s.strip()) for s in args.sizes.split(",")] if args.sizes else None
    except ValueError:
        parser.error("--sizes takes whole numbers, e.g. 16,24,32")
    output_dir = args.output_dir or ("./icons" if (args.batch or sizes) else None)

    # Finish SVG that was written by Claude, ChatGPT or by hand.
    if args.svg_file:
        source = Path(args.svg_file)
        if not source.is_file():
            parser.error(f"--svg-file not found: {source}")
        text = source.read_text(encoding="utf-8", errors="replace")
        svgs = extract_svgs(text)
        if not svgs:
            print(f"No <svg> found in {source}")
            sys.exit(1)
        written = save_svgs(svgs, output_path=args.output, output_dir=output_dir,
                            name=args.name or args.prompt or source.stem, style=args.style,
                            color=args.color, size=args.size, sizes=sizes, limit=args.batch)
        sys.exit(0 if written else 1)

    if not args.prompt and not args.name:
        parser.error("Either --prompt or --name is required")
    prompt = args.prompt or args.name
    provider = ai_providers.resolve_provider(args.provider, keyless="claude")

    if provider in ("claude", "chatgpt"):
        brief = (build_batch_prompt(prompt, args.batch, args.style, args.color, args.viewbox) if args.batch
                 else build_icon_prompt(prompt, args.style, args.category, args.name, args.color,
                                        args.size, args.viewbox))
        next_step = _next_step(args.name or prompt, args.color, sizes, args.output)
        if provider == "chatgpt":
            target = args.output or f"{_slug(args.name or prompt)}.svg"
            ai_providers.write_chatgpt_prompt(brief, target, what="icon",
                                              save_as="a text file (the whole reply is fine)")
        else:
            print("ICON BRIEF (for the assistant running this skill to draw the SVG itself):\n")
            print(brief)
        print("\nThen finish it (safety check, colour, sizes):")
        print(f"  {next_step}")
        return

    if args.batch:
        generated = generate_batch(prompt, args.batch, output_dir, style=args.style, color=args.color,
                                   viewbox=args.viewbox, name=args.name, model=args.model)
    else:
        generated = generate_icon(prompt, style=args.style, category=args.category, name=args.name,
                                  color=args.color, size=args.size, output_path=args.output,
                                  viewbox=args.viewbox, model=args.model, sizes=sizes,
                                  output_dir=output_dir)

    # Exit 1 when nothing was generated; a partly generated batch exits 0
    if not generated:
        sys.exit(1)


if __name__ == "__main__":
    main()

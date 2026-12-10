#!/usr/bin/env python3
"""Logo generation with ChatGPT (OpenAI), or a ready-to-paste ChatGPT prompt.

Providers (``--provider``):
- ``auto`` (default): ``openai`` when OPENAI_API_KEY is set, otherwise ``chatgpt``.
- ``chatgpt``: no key needed. Writes the finished prompt to ``<output>.prompt.txt``
  and prints it, for pasting into the ChatGPT app. Nothing is sent anywhere.
- ``openai``: generates the image through the OpenAI Images API (billed separately
  from a ChatGPT subscription). Model: OPENAI_IMAGE_MODEL or ``--model``
  (default gpt-image-2).

The image is saved with the extension of the type that comes back, so
``--output logo.png`` can be written as ``logo.jpg``; the path written is printed.

Exit status is 1 when nothing was produced: a failed single request, or a batch
where every variant failed. A batch where some variants succeed exits 0.

Usage:
    python generate.py --prompt "tech startup logo minimalist blue"
    python generate.py --prompt "coffee shop vintage badge" --style vintage --output logo.png
    python generate.py --brand "TechFlow" --industry tech --style minimalist
    python generate.py --brand "TechFlow" --provider chatgpt     # prompt to paste into ChatGPT
    python generate.py --brand "TechFlow" --provider openai --quality high

Batch mode (multiple variants):
    python generate.py --brand "Unikorn" --batch 9 --output-dir ./logos
"""

import argparse
import os
import sys
import time
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import ai_providers  # noqa: E402

# Batch mode prints ✓/✗, which raises UnicodeEncodeError when stdout/stderr is
# a cp1252 pipe or file (Windows without PYTHONUTF8).
for _stream in (sys.stdout, sys.stderr):
    _encoding = getattr(_stream, "encoding", None)
    if _encoding and _encoding.lower().replace("-", "") != "utf8" and hasattr(_stream, "reconfigure"):
        _stream.reconfigure(encoding="utf-8", errors=_stream.errors)


# Supported aspect ratios
ASPECT_RATIOS = ["1:1", "16:9", "9:16", "4:3", "3:4"]
DEFAULT_ASPECT_RATIO = "1:1"  # Square is ideal for logos

# Logo-specific prompt templates
LOGO_PROMPT_TEMPLATE = """Generate a professional logo image: {prompt}

Style requirements:
- Clean vector-style illustration suitable for a logo
- Simple, scalable design that works at any size
- Clear silhouette and recognizable shape
- Professional quality suitable for business use
- Centered composition on a plain white background
- No text unless specifically requested
- High contrast and clear edges
- Square format, perfectly centered
- Output as a clean, high-quality logo image
"""

STYLE_MODIFIERS = {
    "minimalist": "minimalist, simple geometric shapes, clean lines, lots of white space, single color or limited palette",
    "vintage": "vintage, retro, badge style, distressed texture, heritage feel, warm earth tones",
    "modern": "modern, sleek, gradient colors, tech-forward, innovative feel",
    "luxury": "luxury, elegant, gold accents, refined, premium feel, serif typography",
    "playful": "playful, fun, colorful, friendly, approachable, rounded shapes",
    "corporate": "corporate, professional, trustworthy, stable, conservative colors",
    "organic": "organic, natural, flowing lines, earth tones, sustainable feel",
    "geometric": "geometric, abstract, mathematical precision, symmetrical",
    "hand-drawn": "hand-drawn, artisan, sketch-like, authentic, imperfect lines",
    "3d": "3D, dimensional, depth, shadows, isometric perspective",
    "abstract": "abstract mark, conceptual, symbolic, non-literal representation, artistic interpretation",
    "lettermark": "lettermark, single letter or initials, typographic, monogram style, distinctive character",
    "wordmark": "wordmark, logotype, custom typography, brand name as logo, distinctive lettering",
    "emblem": "emblem, badge, crest style, enclosed design, traditional, authoritative feel",
    "mascot": "mascot, character, friendly face, personified, memorable figure",
    "gradient": "gradient, color transition, vibrant, modern digital feel, smooth color flow",
    "lineart": "line art, single stroke, continuous line, elegant simplicity, wire-frame style",
    "negative-space": "negative space, clever use of white space, hidden meaning, dual imagery, optical illusion",
}

INDUSTRY_PROMPTS = {
    "tech": "technology company, digital, innovative, modern, circuit-like elements",
    "healthcare": "healthcare, medical, caring, trust, cross or heart symbol",
    "finance": "financial services, stable, trustworthy, growth, upward elements",
    "food": "food and beverage, appetizing, warm colors, welcoming",
    "fashion": "fashion brand, elegant, stylish, refined, artistic",
    "fitness": "fitness and sports, dynamic, energetic, powerful, movement",
    "eco": "eco-friendly, sustainable, natural, green, leaf or earth elements",
    "education": "education, knowledge, growth, learning, book or cap symbol",
    "real-estate": "real estate, property, home, roof or building silhouette",
    "creative": "creative agency, artistic, unique, expressive, colorful",
}


def enhance_prompt(base_prompt, style=None, industry=None, brand_name=None):
    """Enhance the logo prompt with style and industry modifiers"""
    prompt_parts = [base_prompt]

    if style and style in STYLE_MODIFIERS:
        prompt_parts.append(STYLE_MODIFIERS[style])

    if industry and industry in INDUSTRY_PROMPTS:
        prompt_parts.append(INDUSTRY_PROMPTS[industry])

    if brand_name:
        prompt_parts.insert(0, f"Logo for '{brand_name}':")

    combined = ", ".join(prompt_parts)
    return LOGO_PROMPT_TEMPLATE.format(prompt=combined)



def _default_output_path(brand_name):
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")  # noqa: DTZ005
    brand_slug = brand_name.lower().replace(" ", "_") if brand_name else "logo"
    return f"{brand_slug}_{timestamp}.png"


def generate_logo(
    prompt,
    style=None,
    industry=None,
    brand_name=None,
    output_path=None,
    aspect_ratio=None,
    provider="auto",
    model=None,
    quality="auto",
):
    """Generate a logo, or write a ChatGPT prompt for it.

    Returns the path written (the image, or the ``.prompt.txt`` in chatgpt mode),
    or None when nothing was produced.
    """
    full_prompt = enhance_prompt(prompt, style, industry, brand_name)
    ratio = aspect_ratio if aspect_ratio in ASPECT_RATIOS else DEFAULT_ASPECT_RATIO
    output_path = output_path or _default_output_path(brand_name)
    provider = ai_providers.resolve_provider(provider)

    if provider == "chatgpt":
        return ai_providers.write_chatgpt_prompt(
            full_prompt, output_path, what="logo", aspect_ratio=ratio
        )

    model = model or ai_providers.image_model()
    print(f"Generating logo with OpenAI ({model})...")
    print(f"Aspect ratio: {ratio}")
    print(f"Prompt: {full_prompt[:150]}...")
    print()
    try:
        # Logos always come back on a solid (white) background.
        saved = ai_providers.openai_generate_image(
            full_prompt, output_path, aspect_ratio=ratio, model=model,
            quality=quality, background="opaque",
        )
    except ai_providers.ProviderError as exc:
        print(f"Error generating logo: {exc}")
        return None
    print(f"Logo saved to: {saved}")
    return saved


BATCH_STYLES = [
    ("minimalist", "Clean, simple geometric shape with minimal details"),
    ("modern", "Sleek gradient with tech-forward aesthetic"),
    ("geometric", "Abstract geometric patterns, mathematical precision"),
    ("gradient", "Vibrant color transitions, modern digital feel"),
    ("abstract", "Conceptual symbolic representation"),
    ("lettermark", "Stylized first letter of the brand as a monogram"),
    ("negative-space", "Clever use of negative space, hidden meaning"),
    ("lineart", "Single stroke continuous line design"),
    ("3d", "Dimensional design with depth and shadows"),
]


def generate_batch(
    prompt,
    brand_name,
    count,
    output_dir,
    brand_context=None,
    aspect_ratio=None,
    provider="auto",
    model=None,
    quality="auto",
    industry=None,
):
    """Generate multiple logo variants with different styles"""
    os.makedirs(output_dir, exist_ok=True)
    provider = ai_providers.resolve_provider(provider)
    ratio = aspect_ratio if aspect_ratio in ASPECT_RATIOS else DEFAULT_ASPECT_RATIO
    label = "ChatGPT prompts (paste into the ChatGPT app)" if provider == "chatgpt" \
        else f"OpenAI ({model or ai_providers.image_model()})"

    print(f"\n{'=' * 60}")
    print(f"  BATCH LOGO GENERATION: {brand_name}")
    print(f"  Provider: {label}")
    print(f"  Aspect Ratio: {ratio}")
    print(f"  Variants: {count}")
    print(f"  Output: {output_dir}")
    print(f"{'=' * 60}\n")

    results = []
    total = min(count, len(BATCH_STYLES))
    for i in range(total):
        style_key, style_desc = BATCH_STYLES[i]
        enhanced_prompt = f"{prompt}, {style_desc}"
        if brand_context:
            enhanced_prompt = f"{brand_context}, {enhanced_prompt}"

        filename = f"{brand_name.lower().replace(' ', '_')}_{style_key}_{i + 1:02d}.png"
        output_path = os.path.join(output_dir, filename)
        print(f"[{i + 1}/{total}] {style_key} variant...")

        result = generate_logo(
            prompt=enhanced_prompt,
            style=style_key,
            industry=industry,
            brand_name=brand_name,
            output_path=output_path,
            aspect_ratio=aspect_ratio,
            provider=provider,
            model=model,
            quality=quality,
        )
        if result:
            results.append(result)
            print(f"  ✓ Saved: {os.path.basename(result)}\n")
        else:
            print(f"  ✗ Failed: {style_key}\n")

        # Pause between paid API requests
        if provider == "openai" and i < total - 1:
            time.sleep(2)

    print(f"\n{'=' * 60}")
    print(f"  BATCH COMPLETE: {len(results)}/{total} produced")
    print(f"{'=' * 60}\n")
    return results


def main():
    parser = argparse.ArgumentParser(
        description="Generate logos with ChatGPT (OpenAI), or write a prompt to paste into ChatGPT"
    )
    parser.add_argument("--prompt", "-p", type=str, help="Logo description prompt")
    parser.add_argument("--brand", "-b", type=str, help="Brand name")
    parser.add_argument("--style", "-s", choices=list(STYLE_MODIFIERS.keys()), help="Logo style")
    parser.add_argument("--industry", "-i", choices=list(INDUSTRY_PROMPTS.keys()), help="Industry type")
    parser.add_argument("--output", "-o", type=str, help="Output file path")
    parser.add_argument("--output-dir", type=str, help="Output directory for batch generation")
    parser.add_argument("--batch", type=int, help="Number of logo variants to generate (batch mode)")
    parser.add_argument("--brand-context", type=str, help="Additional brand context for prompts")
    parser.add_argument(
        "--provider",
        choices=ai_providers.IMAGE_PROVIDERS,
        default="auto",
        help="auto (default): openai if OPENAI_API_KEY is set, else chatgpt; "
             "chatgpt: write a prompt to paste into the ChatGPT app; openai: call the API",
    )
    parser.add_argument("--model", help="OpenAI image model (default: OPENAI_IMAGE_MODEL or "
                                        f"{ai_providers.DEFAULT_IMAGE_MODEL})")
    parser.add_argument("--quality", choices=ai_providers.QUALITIES, default="auto",
                        help="OpenAI image quality (default: auto)")
    parser.add_argument(
        "--aspect-ratio",
        "-r",
        choices=ASPECT_RATIOS,
        default=DEFAULT_ASPECT_RATIO,
        help=f"Image aspect ratio (default: {DEFAULT_ASPECT_RATIO} for logos)",
    )
    parser.add_argument("--list-styles", action="store_true", help="List available styles")
    parser.add_argument("--list-industries", action="store_true", help="List available industries")

    args = parser.parse_args()

    if args.list_styles:
        print("Available styles:")
        for style, desc in STYLE_MODIFIERS.items():
            print(f"  {style}: {desc[:60]}...")
        return

    if args.list_industries:
        print("Available industries:")
        for industry, desc in INDUSTRY_PROMPTS.items():
            print(f"  {industry}: {desc[:60]}...")
        return

    if not args.prompt and not args.brand:
        parser.error("Either --prompt or --brand is required")

    prompt = args.prompt or "professional logo"

    if args.batch:
        brand = args.brand or "Logo"
        output_dir = args.output_dir or f"./{brand.lower().replace(' ', '_')}_logos"
        results = generate_batch(
            prompt=prompt,
            brand_name=brand,
            count=args.batch,
            output_dir=output_dir,
            brand_context=args.brand_context,
            aspect_ratio=args.aspect_ratio,
            provider=args.provider,
            model=args.model,
            quality=args.quality,
            industry=args.industry,
        )
        if not results:
            sys.exit(1)
    else:
        saved_path = generate_logo(
            prompt=prompt,
            style=args.style,
            industry=args.industry,
            brand_name=args.brand,
            output_path=args.output,
            aspect_ratio=args.aspect_ratio,
            provider=args.provider,
            model=args.model,
            quality=args.quality,
        )
        if saved_path is None:
            sys.exit(1)


if __name__ == "__main__":
    main()

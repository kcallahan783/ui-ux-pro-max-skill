#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
CIP Design Generator - corporate identity mockups with ChatGPT (OpenAI)

Providers (--provider):
- auto (default): openai when OPENAI_API_KEY is set, otherwise chatgpt.
- chatgpt: no key needed. Writes each mockup's prompt to <name>.prompt.txt and
  prints it, for pasting into the ChatGPT app (attach the logo first when one is
  given). Nothing is sent anywhere.
- openai: generates through the OpenAI Images API (billed separately from a
  ChatGPT subscription). Model: OPENAI_IMAGE_MODEL or --model (default gpt-image-2).

With --logo, the actual logo image is sent to OpenAI as a reference image, so it
is placed on the mockup instead of being invented.

Each mockup is saved with the extension of the returned image type. Exit status
is 1 when nothing was produced: a failed single deliverable, or a set where every
deliverable failed. A set where some deliverables succeed exits 0.
"""

import argparse
import json
import sys
from datetime import datetime
from pathlib import Path

# Add this directory (core) and the parent (ai_providers) for imports
sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(1, str(Path(__file__).resolve().parent.parent))
from core import search, get_cip_brief  # noqa: E402
import ai_providers  # noqa: E402

# These scripts print emoji, which raises UnicodeEncodeError when stdout/stderr is
# a cp1252 pipe or file (Windows without PYTHONUTF8).
for _stream in (sys.stdout, sys.stderr):
    _encoding = getattr(_stream, "encoding", None)
    if _encoding and _encoding.lower().replace("-", "") != "utf8" and hasattr(_stream, "reconfigure"):
        _stream.reconfigure(encoding="utf-8", errors=_stream.errors)

DEFAULT_DELIVERABLES = ["business card", "letterhead", "office signage", "vehicle", "polo shirt"]


def build_cip_prompt(deliverable, brand_name, style=None, industry=None, mockup=None, use_logo_image=False):
    """Build an optimized prompt for CIP mockup generation

    Args:
        deliverable: Type of deliverable (business card, letterhead, etc.)
        brand_name: Name of the brand
        style: Design style preference
        industry: Industry for style recommendations
        mockup: Mockup context override
        use_logo_image: If True, prompt is optimized for image editing with logo
    """

    # Get deliverable details
    deliverable_info = search(deliverable, "deliverable", 1)
    deliverable_data = deliverable_info.get("results", [{}])[0] if deliverable_info.get("results") else {}

    # Get style details
    style_info = search(style or "corporate minimal", "style", 1) if style else {}
    style_data = style_info.get("results", [{}])[0] if style_info.get("results") else {}

    # Get industry details
    industry_info = search(industry or "technology", "industry", 1) if industry else {}
    industry_data = industry_info.get("results", [{}])[0] if industry_info.get("results") else {}

    # Get mockup context
    mockup_context = deliverable_data.get("Mockup Context", "clean professional")
    if mockup:
        mockup_info = search(mockup, "mockup", 1)
        if mockup_info.get("results"):
            mockup_data = mockup_info["results"][0]
            mockup_context = mockup_data.get("Scene Description", mockup_context)

    # Build prompt components
    deliverable_name = deliverable_data.get("Deliverable", deliverable)
    description = deliverable_data.get("Description", "")
    dimensions = deliverable_data.get("Dimensions", "")
    logo_placement = deliverable_data.get("Logo Placement", "center")

    style_name = style_data.get("Style Name", style or "corporate")
    primary_colors = style_data.get("Primary Colors", industry_data.get("Primary Colors", "#0F172A #FFFFFF"))
    typography = style_data.get("Typography", industry_data.get("Typography", "clean sans-serif"))
    materials = style_data.get("Materials", "premium quality")
    finishes = style_data.get("Finishes", "professional")

    mood = style_data.get("Mood", industry_data.get("Mood", "professional"))

    # Construct the prompt - different for image editing vs pure generation
    if use_logo_image:
        # Image editing prompt: instructs to USE the provided logo image
        prompt_parts = [
            f"Create a professional corporate identity mockup photograph of a {deliverable_name}",
            f"Use the EXACT logo from the provided image - do NOT modify or recreate the logo",
            f"The logo MUST appear exactly as shown in the input image",
            f"Place the logo on the {deliverable_name} at: {logo_placement}",
            f"Brand name: '{brand_name}'",
            f"{description}" if description else "",
            f"Design style: {style_name}",
            f"Color scheme matching the logo colors",
            f"Materials: {materials} with {finishes} finish",
            f"Setting: {mockup_context}",
            f"Mood: {mood}",
            "Photorealistic product photography",
            "Soft natural lighting, professional studio quality",
            "8K resolution, sharp details"
        ]
    else:
        # Pure text-to-image prompt
        prompt_parts = [
            f"Professional corporate identity mockup photograph",
            f"showing {deliverable_name} for brand '{brand_name}'",
            f"{description}" if description else "",
            f"{style_name} design style",
            f"using colors {primary_colors}",
            f"{typography} typography",
            f"logo placement: {logo_placement}",
            f"{materials} materials with {finishes} finish",
            f"{mockup_context} setting",
            f"{mood} mood",
            "photorealistic product photography",
            "soft natural lighting",
            "high quality professional shot",
            "8k resolution detailed"
        ]

    prompt = ", ".join([p for p in prompt_parts if p])

    return {
        "prompt": prompt,
        "deliverable": deliverable_name,
        "style": style_name,
        "brand": brand_name,
        "colors": primary_colors,
        "mockup_context": mockup_context,
        "logo_placement": logo_placement
    }



def check_logo_required(brand_name, skip_prompt=False):
    """Check if logo is required and suggest logo-design skill if not provided

    Returns:
        str: 'continue' to proceed without logo, 'generate' to use logo-design skill, 'exit' to abort
    """
    if skip_prompt:
        return 'continue'

    print(f"\n⚠️  No logo image provided for '{brand_name}'")
    print("   Without a logo, AI will generate its own interpretation of the brand logo.")
    print("")
    print("   Options:")
    print("   1. Continue without logo (AI-generated logo interpretation)")
    print("   2. Generate a logo first using 'logo-design' skill")
    print("   3. Exit and provide a logo path with --logo")
    print("")

    try:
        choice = input("   Enter choice [1/2/3] (default: 1): ").strip()
        if choice == '2':
            return 'generate'
        elif choice == '3':
            return 'exit'
        return 'continue'
    except (EOFError, KeyboardInterrupt):
        return 'continue'



def _output_path(prompt_data, output_dir):
    output_dir = Path(output_dir or Path.cwd())
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    brand_slug = prompt_data["brand"].lower().replace(" ", "-")
    deliverable_slug = prompt_data["deliverable"].lower().replace(" ", "-")
    return output_dir / f"{brand_slug}-{deliverable_slug}-{timestamp}.png"


def generate_mockup(prompt_data, output_dir=None, aspect_ratio="1:1", logo_path=None,
                    provider="auto", model=None, quality="auto"):
    """Generate one CIP mockup, or write its ChatGPT prompt.

    Returns the path written (image, or .prompt.txt in chatgpt mode), or None.
    """
    provider = ai_providers.resolve_provider(provider)
    output_path = _output_path(prompt_data, output_dir)

    if provider == "chatgpt":
        return ai_providers.write_chatgpt_prompt(
            prompt_data["prompt"], output_path,
            what=f"{prompt_data['deliverable']} mockup",
            attach=str(Path(logo_path).resolve()) if logo_path else None,
            aspect_ratio=aspect_ratio,
        )

    model = model or ai_providers.image_model()
    print(f"\n🎨 Generating CIP mockup...")
    print(f"   Mode: {'logo reference' if logo_path else 'text-to-image'}")
    print(f"   Deliverable: {prompt_data['deliverable']}")
    print(f"   Brand: {prompt_data['brand']}")
    print(f"   Style: {prompt_data['style']}")
    print(f"   Model: OpenAI {model}")
    print(f"   Context: {prompt_data['mockup_context']}")
    if logo_path:
        print(f"   Logo: {logo_path}")

    try:
        if logo_path:
            saved = ai_providers.openai_edit_image(
                prompt_data["prompt"], [logo_path], output_path,
                aspect_ratio=aspect_ratio, model=model, quality=quality,
            )
        else:
            saved = ai_providers.openai_generate_image(
                prompt_data["prompt"], output_path,
                aspect_ratio=aspect_ratio, model=model, quality=quality,
            )
    except ai_providers.ProviderError as exc:
        print(f"Error generating image: {exc}")
        return None
    print(f"\n✅ Generated: {saved}")
    return saved


def generate_cip_set(brand_name, industry, style=None, deliverables=None, output_dir=None,
                     logo_path=None, aspect_ratio="1:1", provider="auto", model=None, quality="auto"):
    """Generate (or write prompts for) a set of CIP deliverables."""
    brief = get_cip_brief(brand_name, industry, style)
    results = []
    for deliverable in deliverables or DEFAULT_DELIVERABLES:
        prompt_data = build_cip_prompt(
            deliverable=deliverable,
            brand_name=brand_name,
            style=style or brief.get("style", {}).get("Style Name"),
            industry=industry,
            use_logo_image=logo_path is not None,
        )
        filepath = generate_mockup(
            prompt_data, output_dir, aspect_ratio=aspect_ratio, logo_path=logo_path,
            provider=provider, model=model, quality=quality,
        )
        if filepath:
            results.append({"deliverable": deliverable, "filepath": filepath, "prompt": prompt_data["prompt"]})
    return results


def main():
    parser = argparse.ArgumentParser(
        description="Generate CIP mockups with ChatGPT (OpenAI), or write prompts to paste into ChatGPT",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Examples:
  # With the brand logo (RECOMMENDED)
  python generate.py --brand "TopGroup" --logo /path/to/logo.png --deliverable "business card"

  # Full CIP set with logo
  python generate.py --brand "TopGroup" --logo /path/to/logo.png --industry "consulting" --set

  # Prompts to paste into the ChatGPT app (no API key)
  python generate.py --brand "TopGroup" --logo logo.png --set --provider chatgpt

  # Without a logo (the AI interprets the brand)
  python generate.py --brand "TechFlow" --deliverable "business card" --no-logo-prompt

  # Output directory and aspect ratio
  python generate.py --brand "MyBrand" --logo logo.png --deliverable "vehicle" --output ./mockups --ratio 16:9

Providers:
  auto (default)  openai when OPENAI_API_KEY is set, else chatgpt
  chatgpt         prompt file to paste into the ChatGPT app; no key, nothing sent
  openai          OpenAI Images API (model: OPENAI_IMAGE_MODEL or --model)
        """
    )

    parser.add_argument("--brand", "-b", required=True, help="Brand name")
    parser.add_argument("--logo", "-l", help="Path to brand logo image (.png, .jpg or .webp)")
    parser.add_argument("--deliverable", "-d", help="Single deliverable to generate")
    parser.add_argument("--deliverables", help="Comma-separated list of deliverables")
    parser.add_argument("--industry", "-i", default="technology", help="Industry type")
    parser.add_argument("--style", "-s", help="Design style")
    parser.add_argument("--mockup", "-m", help="Mockup context")
    parser.add_argument("--set", action="store_true", help="Generate full CIP set")
    parser.add_argument("--output", "-o", help="Output directory")
    parser.add_argument("--provider", choices=ai_providers.IMAGE_PROVIDERS, default="auto",
                        help="auto (default), chatgpt (paste-ready prompt) or openai (API)")
    parser.add_argument("--model", help="OpenAI image model (default: OPENAI_IMAGE_MODEL or "
                                        f"{ai_providers.DEFAULT_IMAGE_MODEL})")
    parser.add_argument("--quality", choices=ai_providers.QUALITIES, default="auto",
                        help="OpenAI image quality (default: auto)")
    parser.add_argument("--ratio", default="1:1",
                        help="Aspect ratio: " + ", ".join(ai_providers.ASPECT_TO_SIZE))
    parser.add_argument("--prompt-only", action="store_true", help="Only show prompt, don't generate")
    parser.add_argument("--json", "-j", action="store_true", help="Output as JSON")
    parser.add_argument("--no-logo-prompt", action="store_true", help="Skip logo prompt, proceed without logo")

    args = parser.parse_args()

    if args.logo:
        try:
            ai_providers.check_reference_image(args.logo)
        except ai_providers.ProviderError as exc:
            print(f"Error: {exc}")
            sys.exit(1)
    elif not args.prompt_only:
        action = check_logo_required(args.brand, skip_prompt=args.no_logo_prompt)
        if action == 'generate':
            print("\n💡 To generate a logo, use the logo generator:")
            # Resolved from this file so the hint is correct from any cwd and in
            # every install layout (plugin cache, project or --global install).
            logo_script = Path(__file__).resolve().parents[1] / "logo" / "generate.py"
            print(f"   python \"{logo_script}\" --brand \"{args.brand}\"")
            print("\n   Then re-run this command with --logo <generated_logo.png>")
            sys.exit(0)
        elif action == 'exit':
            print("\n   Provide logo with: --logo /path/to/your/logo.png")
            sys.exit(0)

    use_logo = args.logo is not None
    options = dict(provider=args.provider, model=args.model, quality=args.quality)

    if args.set or args.deliverables:
        deliverables = [d.strip() for d in args.deliverables.split(",")] if args.deliverables else None

        if args.prompt_only:
            results = [
                build_cip_prompt(d, args.brand, args.style, args.industry, args.mockup, use_logo_image=use_logo)
                for d in deliverables or DEFAULT_DELIVERABLES
            ]
            if args.json:
                print(json.dumps(results, indent=2))
            else:
                for r in results:
                    print(f"\n{r['deliverable']}:\n{r['prompt']}\n")
        else:
            results = generate_cip_set(
                args.brand, args.industry, args.style, deliverables, args.output,
                logo_path=args.logo, aspect_ratio=args.ratio, **options,
            )
            if args.json:
                print(json.dumps(results, indent=2))
            else:
                print(f"\n✅ Produced {len(results)} CIP mockups")
            if not results:
                sys.exit(1)
    else:
        deliverable = args.deliverable or "business card"
        prompt_data = build_cip_prompt(deliverable, args.brand, args.style, args.industry, args.mockup,
                                       use_logo_image=use_logo)

        if args.prompt_only:
            if args.json:
                print(json.dumps(prompt_data, indent=2))
            else:
                print(f"\nPrompt:\n{prompt_data['prompt']}")
        else:
            filepath = generate_mockup(prompt_data, args.output, aspect_ratio=args.ratio,
                                       logo_path=args.logo, **options)
            if args.json:
                print(json.dumps({"filepath": filepath, **prompt_data}, indent=2))
            if filepath is None:
                sys.exit(1)


if __name__ == "__main__":
    main()

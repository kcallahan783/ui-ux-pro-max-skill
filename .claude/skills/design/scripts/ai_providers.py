#!/usr/bin/env python3
"""Image and text providers shared by the logo, CIP and icon generators.

No provider is required. Every generator works in one of these modes:

- ``chatgpt`` (no key): writes the finished prompt to a ``.prompt.txt`` file and
  prints it, for pasting into the ChatGPT app. Nothing leaves this computer.
- ``openai`` (needs ``OPENAI_API_KEY``): calls the OpenAI API directly. The API is
  billed separately from a ChatGPT subscription.
- ``claude`` (icons only, no key): prints the SVG brief for the AI assistant that
  is running the skill (Claude Code, for example) to write the SVG itself.
- ``auto`` (the default): ``openai`` when ``OPENAI_API_KEY`` is set, otherwise the
  key-free mode.

Keys are read from the process environment only. No ``.env`` file is opened, so a
key stored for another tool is never picked up. The key is sent only to
``https://api.openai.com``; redirects are refused so it cannot follow one
anywhere else.

Model ids can be changed without editing code: ``OPENAI_IMAGE_MODEL`` and
``OPENAI_TEXT_MODEL``, or ``--model`` on each script.

Standard library only: no SDK to install.
"""

from __future__ import annotations

import base64
import binascii
import json
import mimetypes
import os
import uuid
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.request import HTTPRedirectHandler, Request, build_opener

OPENAI_API_BASE = "https://api.openai.com/v1"
DEFAULT_IMAGE_MODEL = "gpt-image-2"
DEFAULT_TEXT_MODEL = "gpt-6.2-sol"
HTTP_USER_AGENT = "ui-ux-pro-max-design/1.0"
REQUEST_TIMEOUT = 300  # image generation can take a minute or two

IMAGE_PROVIDERS = ("auto", "chatgpt", "openai")
TEXT_PROVIDERS = ("auto", "claude", "chatgpt", "openai")

# Aspect ratio -> a size every current GPT Image model accepts.
ASPECT_TO_SIZE = {
    "1:1": "1024x1024",
    "16:9": "1536x1024",
    "4:3": "1536x1024",
    "3:2": "1536x1024",
    "9:16": "1024x1536",
    "3:4": "1024x1536",
    "2:3": "1024x1536",
}
QUALITIES = ("auto", "low", "medium", "high")
IMAGE_EXTENSIONS = {"image/png": ".png", "image/jpeg": ".jpg", "image/webp": ".webp"}
# Inputs the edits endpoint accepts for a reference image such as a logo.
EDIT_INPUT_TYPES = {".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".webp": "image/webp"}
MAX_EDIT_INPUT_BYTES = 50 * 1024 * 1024


class ProviderError(RuntimeError):
    """A provider call failed; the message is safe to print (never holds the key)."""


def image_model() -> str:
    return os.environ.get("OPENAI_IMAGE_MODEL") or DEFAULT_IMAGE_MODEL


def text_model() -> str:
    return os.environ.get("OPENAI_TEXT_MODEL") or DEFAULT_TEXT_MODEL


def openai_key() -> str | None:
    """The OpenAI key from the environment, or None. Never read from a file."""
    key = (os.environ.get("OPENAI_API_KEY") or "").strip()
    return key or None


def resolve_provider(requested: str, keyless: str = "chatgpt") -> str:
    """Turn ``auto`` into a concrete provider; other values pass through."""
    if requested == "auto":
        return "openai" if openai_key() else keyless
    return requested


def size_for(aspect_ratio: str | None) -> str:
    return ASPECT_TO_SIZE.get(aspect_ratio or "1:1", "auto")


# ---------------------------------------------------------------- key-free mode

def prompt_file_for(output_path: str | os.PathLike) -> Path:
    """``logo.png`` -> ``logo.prompt.txt``, next to where the image would go."""
    path = Path(output_path)
    return path.with_name(path.stem + ".prompt.txt")


def write_chatgpt_prompt(prompt: str, output_path, *, what: str, attach=None,
                         aspect_ratio: str | None = None, save_as=None) -> str:
    """Write a paste-ready prompt for the ChatGPT app and print it.

    Returns the path of the prompt file.
    """
    lines = [f"# Paste into ChatGPT to generate the {what}."]
    if attach:
        lines.append(f"# First attach this image to the chat: {attach}")
    if aspect_ratio:
        lines.append(f"# Aspect ratio: {aspect_ratio}")
    lines.append(f"# Save ChatGPT's result as: {save_as or output_path}")
    lines.append("")
    lines.append(prompt.strip())
    lines.append("")
    text = "\n".join(lines)

    prompt_path = prompt_file_for(output_path)
    prompt_path.parent.mkdir(parents=True, exist_ok=True)
    prompt_path.write_text(text, encoding="utf-8")
    print(text)
    print(f"Prompt saved to: {prompt_path}")
    return str(prompt_path)


# ------------------------------------------------------------------ OpenAI HTTP

class _RefuseRedirects(HTTPRedirectHandler):
    """The OpenAI API never redirects; refusing keeps the key from following one."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):  # noqa: D401
        raise ProviderError(f"OpenAI answered with an unexpected redirect ({code}); nothing was sent onward")


def _open(request: Request):
    return build_opener(_RefuseRedirects()).open(request, timeout=REQUEST_TIMEOUT)


def _send(path: str, body: bytes, content_type: str) -> dict:
    key = openai_key()
    if not key:
        raise ProviderError(
            "OPENAI_API_KEY is not set. Set it as a user environment variable, or use "
            "--provider chatgpt to get a prompt to paste into the ChatGPT app instead."
        )
    request = Request(
        f"{OPENAI_API_BASE}/{path}",
        data=body,
        method="POST",
        headers={
            "Authorization": f"Bearer {key}",
            "Content-Type": content_type,
            "Accept": "application/json",
            "User-Agent": HTTP_USER_AGENT,
        },
    )
    try:
        with _open(request) as response:
            return json.loads(response.read().decode("utf-8"))
    except HTTPError as exc:
        detail = exc.read().decode("utf-8", errors="replace")
        try:
            detail = json.loads(detail)["error"]["message"]
        except (ValueError, KeyError, TypeError):
            pass
        raise ProviderError(f"OpenAI request failed ({exc.code}): {str(detail)[:300]}") from None
    except (URLError, TimeoutError, OSError) as exc:
        raise ProviderError(f"OpenAI request failed: {exc}") from None
    except json.JSONDecodeError:
        raise ProviderError("OpenAI returned something that is not JSON") from None


def _post_json(path: str, payload: dict) -> dict:
    return _send(path, json.dumps(payload).encode("utf-8"), "application/json")


def _post_multipart(path: str, fields: dict, files: list[tuple[str, Path]]) -> dict:
    boundary = f"----uupm{uuid.uuid4().hex}"
    parts: list[bytes] = []
    for name, value in fields.items():
        parts.append(
            f'--{boundary}\r\nContent-Disposition: form-data; name="{name}"\r\n\r\n{value}\r\n'.encode("utf-8")
        )
    for name, file_path in files:
        mime = EDIT_INPUT_TYPES.get(file_path.suffix.lower()) or mimetypes.guess_type(file_path.name)[0]
        parts.append(
            (f'--{boundary}\r\nContent-Disposition: form-data; name="{name}"; '
             f'filename="{file_path.name}"\r\nContent-Type: {mime}\r\n\r\n').encode("utf-8")
            + file_path.read_bytes()
            + b"\r\n"
        )
    parts.append(f"--{boundary}--\r\n".encode("utf-8"))
    return _send(path, b"".join(parts), f"multipart/form-data; boundary={boundary}")


# ----------------------------------------------------------------- image output

def image_type_from_bytes(data: bytes) -> str | None:
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        return "image/png"
    if data.startswith(b"\xff\xd8\xff"):
        return "image/jpeg"
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "image/webp"
    return None


def path_for_image_type(output_path, mime_type: str) -> str:
    """Return output_path with the extension of the returned type (unknown keeps it)."""
    extension = IMAGE_EXTENSIONS.get(mime_type.split(";")[0].strip().lower())
    path = Path(output_path)
    suffix = path.suffix.lower()
    if extension is None or suffix == extension or (suffix, extension) == (".jpeg", ".jpg"):
        return str(output_path)
    return str(path.with_suffix(extension))


def _save_first_image(response: dict, output_path) -> str:
    items = response.get("data") if isinstance(response, dict) else None
    encoded = items[0].get("b64_json") if isinstance(items, list) and items and isinstance(items[0], dict) else None
    if not isinstance(encoded, str) or not encoded:
        raise ProviderError("OpenAI did not return an image")
    try:
        data = base64.b64decode(encoded, validate=True)
    except (binascii.Error, ValueError):
        raise ProviderError("OpenAI returned image data that is not valid base64") from None
    mime_type = image_type_from_bytes(data)
    if mime_type is None:
        raise ProviderError("OpenAI returned data that is not a PNG, JPEG or WebP image")
    saved = path_for_image_type(output_path, mime_type)
    if saved != str(output_path):
        print(f"OpenAI returned {mime_type}, so saving as {saved} instead of {output_path}")
    Path(saved).parent.mkdir(parents=True, exist_ok=True)
    Path(saved).write_bytes(data)
    return saved


def openai_generate_image(prompt: str, output_path, *, aspect_ratio: str = "1:1", model: str | None = None,
                          quality: str = "auto", background: str = "opaque") -> str:
    """Generate one image from text; returns the path written."""
    payload = {
        "model": model or image_model(),
        "prompt": prompt,
        "size": size_for(aspect_ratio),
        "quality": quality,
        "background": background,
        "n": 1,
    }
    return _save_first_image(_post_json("images/generations", payload), output_path)


def check_reference_image(path) -> Path:
    """Validate an input image (a logo) before it is uploaded; returns its Path."""
    file_path = Path(path)
    if file_path.suffix.lower() not in EDIT_INPUT_TYPES:
        raise ProviderError("Reference image must be a .png, .jpg or .webp file")
    if not file_path.is_file():
        raise ProviderError(f"Reference image not found: {file_path}")
    if file_path.stat().st_size > MAX_EDIT_INPUT_BYTES:
        raise ProviderError("Reference image is larger than 50 MB")
    if image_type_from_bytes(file_path.read_bytes()[:16]) is None:
        raise ProviderError(f"{file_path.name} is not a PNG, JPEG or WebP image")
    return file_path


def openai_edit_image(prompt: str, reference_images, output_path, *, aspect_ratio: str = "1:1",
                      model: str | None = None, quality: str = "auto") -> str:
    """Generate an image that uses the given reference images (for example a logo)."""
    files = [("image[]", check_reference_image(p)) for p in reference_images]
    fields = {
        "model": model or image_model(),
        "prompt": prompt,
        "size": size_for(aspect_ratio),
        "quality": quality,
        "n": "1",
    }
    return _save_first_image(_post_multipart("images/edits", fields, files), output_path)


# ------------------------------------------------------------------ text output

def openai_generate_text(prompt: str, *, model: str | None = None, max_output_tokens: int = 16384) -> str:
    """Return the text of a Responses API answer. Raises ProviderError if cut off or empty."""
    response = _post_json("responses", {
        "model": model or text_model(),
        "input": prompt,
        "max_output_tokens": max_output_tokens,
    })
    chunks = []
    for item in response.get("output") or []:
        if isinstance(item, dict) and item.get("type") == "message":
            for content in item.get("content") or []:
                if isinstance(content, dict) and content.get("type") == "output_text":
                    chunks.append(content.get("text") or "")
    text = "".join(chunks)
    if response.get("status") == "incomplete":
        reason = (response.get("incomplete_details") or {}).get("reason", "unknown")
        if not text.strip():
            raise ProviderError(f"OpenAI stopped before answering (reason: {reason}). Try a simpler prompt.")
        print(f"Warning: OpenAI's answer was cut short (reason: {reason}).")
    if not text.strip():
        raise ProviderError("OpenAI returned an empty answer")
    return text

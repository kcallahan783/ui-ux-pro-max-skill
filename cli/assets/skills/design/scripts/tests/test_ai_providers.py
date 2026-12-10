"""Offline tests for ai_providers.py: key handling, request shape, answer parsing."""

import base64
import io
import json
import sys
from pathlib import Path
from unittest import mock
from urllib.error import HTTPError

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import ai_providers  # noqa: E402

PNG = b"\x89PNG\r\n\x1a\n" + b"png-bytes"
JPEG = b"\xff\xd8\xff\xe0jpeg-bytes"


class _Response(io.BytesIO):
    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


@pytest.fixture
def opened(monkeypatch):
    """Capture every request ai_providers sends; answer with .answer."""
    class Calls(list):
        pass

    calls = Calls()

    class Opener:
        answer = {}

        def open(self, request, timeout=None):
            calls.append(request)
            return _Response(json.dumps(Opener.answer).encode())

    monkeypatch.setattr(ai_providers, "build_opener", lambda *handlers: Opener())
    monkeypatch.setenv("OPENAI_API_KEY", "sk-test")
    calls.opener = Opener
    return calls


def _image_answer(data):
    return {"data": [{"b64_json": base64.b64encode(data).decode()}]}


def test_key_comes_only_from_the_environment(monkeypatch, tmp_path):
    # A .env file in any of the places the old scripts looked is never read.
    for folder in (tmp_path / ".claude", tmp_path / ".claude" / "skills"):
        folder.mkdir(parents=True, exist_ok=True)
        (folder / ".env").write_text("OPENAI_API_KEY=sk-from-file\n", encoding="utf-8")
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("USERPROFILE", str(tmp_path))
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    assert ai_providers.openai_key() is None
    monkeypatch.setenv("OPENAI_API_KEY", "  sk-env  ")
    assert ai_providers.openai_key() == "sk-env"


def test_auto_picks_openai_only_with_a_key(monkeypatch):
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    assert ai_providers.resolve_provider("auto") == "chatgpt"
    assert ai_providers.resolve_provider("auto", keyless="claude") == "claude"
    monkeypatch.setenv("OPENAI_API_KEY", "sk-test")
    assert ai_providers.resolve_provider("auto") == "openai"
    assert ai_providers.resolve_provider("chatgpt") == "chatgpt"


def test_missing_key_fails_before_any_request(monkeypatch, tmp_path):
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    with mock.patch.object(ai_providers, "build_opener") as build_opener:
        with pytest.raises(ai_providers.ProviderError, match="OPENAI_API_KEY is not set"):
            ai_providers.openai_generate_image("a logo", tmp_path / "x.png")
    build_opener.assert_not_called()


def test_generate_image_posts_to_openai_and_saves(opened, tmp_path):
    opened.opener.answer = _image_answer(PNG)
    saved = ai_providers.openai_generate_image("a logo", tmp_path / "logo.png", aspect_ratio="16:9",
                                               model="m1", quality="high")
    assert Path(saved).read_bytes() == PNG
    (request,) = opened
    assert request.full_url == "https://api.openai.com/v1/images/generations"
    assert request.get_header("Authorization") == "Bearer sk-test"
    body = json.loads(request.data)
    assert body == {"model": "m1", "prompt": "a logo", "size": "1536x1024", "quality": "high",
                    "background": "opaque", "n": 1}


def test_image_model_can_be_set_from_the_environment(opened, monkeypatch, tmp_path):
    monkeypatch.setenv("OPENAI_IMAGE_MODEL", "my-image-model")
    opened.opener.answer = _image_answer(PNG)
    ai_providers.openai_generate_image("a logo", tmp_path / "logo.png")
    assert json.loads(opened[0].data)["model"] == "my-image-model"


def test_saved_extension_follows_returned_type(opened, tmp_path):
    opened.opener.answer = _image_answer(JPEG)
    saved = ai_providers.openai_generate_image("a logo", tmp_path / "logo.png")
    assert saved.endswith("logo.jpg")
    assert Path(saved).read_bytes() == JPEG


@pytest.mark.parametrize("answer", [{}, {"data": []}, {"data": [{"b64_json": "!!"}]},
                                    {"data": [{"b64_json": base64.b64encode(b"text").decode()}]}])
def test_bad_image_answers_are_refused(opened, tmp_path, answer):
    opened.opener.answer = answer
    with pytest.raises(ai_providers.ProviderError):
        ai_providers.openai_generate_image("a logo", tmp_path / "logo.png")
    assert not list(tmp_path.iterdir())


def test_edit_sends_the_logo_as_multipart(opened, tmp_path):
    logo = tmp_path / "logo.png"
    logo.write_bytes(PNG)
    opened.opener.answer = _image_answer(PNG)
    ai_providers.openai_edit_image("put it on a card", [logo], tmp_path / "card.png", model="m1")
    (request,) = opened
    assert request.full_url == "https://api.openai.com/v1/images/edits"
    assert request.get_header("Content-type").startswith("multipart/form-data; boundary=")
    assert b'name="image[]"; filename="logo.png"' in request.data
    assert PNG in request.data
    assert b'name="prompt"\r\n\r\nput it on a card' in request.data


def test_reference_image_is_checked_before_upload(tmp_path):
    fake = tmp_path / "logo.png"
    fake.write_text("not an image", encoding="utf-8")
    with pytest.raises(ai_providers.ProviderError, match="not a PNG"):
        ai_providers.check_reference_image(fake)
    with pytest.raises(ai_providers.ProviderError, match="must be a .png"):
        ai_providers.check_reference_image(tmp_path / "logo.gif")


def test_redirects_are_refused():
    handler = ai_providers._RefuseRedirects()
    with pytest.raises(ai_providers.ProviderError, match="redirect"):
        handler.redirect_request(None, None, 302, "Found", {}, "https://elsewhere.example/")


def test_http_errors_report_openai_message_without_the_key(monkeypatch, tmp_path):
    monkeypatch.setenv("OPENAI_API_KEY", "sk-secret-value")

    class Opener:
        def open(self, request, timeout=None):
            body = io.BytesIO(json.dumps({"error": {"message": "Billing hard limit reached"}}).encode())
            raise HTTPError(request.full_url, 400, "Bad Request", {}, body)

    monkeypatch.setattr(ai_providers, "build_opener", lambda *h: Opener())
    with pytest.raises(ai_providers.ProviderError) as info:
        ai_providers.openai_generate_image("a logo", tmp_path / "logo.png")
    assert "Billing hard limit reached" in str(info.value)
    assert "sk-secret-value" not in str(info.value)


def test_text_is_read_from_output_messages(opened):
    opened.opener.answer = {"status": "completed", "output": [
        {"type": "reasoning", "summary": []},
        {"type": "message", "content": [{"type": "output_text", "text": "<svg/>"}]},
    ]}
    assert ai_providers.openai_generate_text("draw", model="t1") == "<svg/>"
    body = json.loads(opened[0].data)
    assert opened[0].full_url == "https://api.openai.com/v1/responses"
    assert body["model"] == "t1" and body["input"] == "draw"


def test_text_cut_off_before_any_answer_is_an_error(opened):
    opened.opener.answer = {"status": "incomplete", "incomplete_details": {"reason": "max_output_tokens"},
                            "output": []}
    with pytest.raises(ai_providers.ProviderError, match="max_output_tokens"):
        ai_providers.openai_generate_text("draw")


def test_chatgpt_prompt_file_is_written_next_to_the_output(tmp_path, capsys):
    path = ai_providers.write_chatgpt_prompt("Draw a fox", tmp_path / "out" / "fox.png", what="logo",
                                             attach="C:/logo.png", aspect_ratio="1:1")
    assert path.endswith("fox.prompt.txt")
    text = Path(path).read_text(encoding="utf-8")
    assert "Draw a fox" in text and "attach this image" in text and "C:/logo.png" in text
    assert "Draw a fox" in capsys.readouterr().out

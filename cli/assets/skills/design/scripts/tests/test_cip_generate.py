"""Offline regression tests for cip/generate.py (no network: ai_providers is mocked)."""

import importlib.util
import sys
from pathlib import Path
from unittest import mock

import pytest

SCRIPT = Path(__file__).resolve().parent.parent / "cip" / "generate.py"

PNG = b"\x89PNG\r\n\x1a\npng-bytes"

PROMPT_DATA = {
    "prompt": "business card mockup",
    "deliverable": "Business Card",
    "brand": "Demo",
    "style": "Corporate Minimal",
    "mockup_context": "desk",
}


@pytest.fixture
def cip(monkeypatch):
    """A fresh cip/generate.py.

    cip/generate.py imports its own `core` module, which shares a name with the
    ui-ux-pro-max search core, so sys.modules and sys.path are restored afterwards.
    """
    monkeypatch.setattr(sys, "path", list(sys.path))
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    with mock.patch.dict(sys.modules):
        sys.modules.pop("core", None)
        spec = importlib.util.spec_from_file_location("cip_generate_under_test", SCRIPT)
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        yield mod


def _run_main(cip, monkeypatch, *args):
    monkeypatch.setattr(sys, "argv", ["generate.py", "--brand", "Demo", *args])
    cip.main()


def test_chatgpt_mode_writes_prompt_naming_the_logo_to_attach(cip, tmp_path):
    logo = tmp_path / "logo.png"
    logo.write_bytes(PNG)
    with mock.patch.object(cip.ai_providers, "build_opener") as build_opener:
        saved = cip.generate_mockup(PROMPT_DATA, tmp_path, logo_path=str(logo), provider="chatgpt")
    build_opener.assert_not_called()
    text = Path(saved).read_text(encoding="utf-8")
    assert saved.endswith(".prompt.txt")
    assert "business card mockup" in text
    assert str(logo.resolve()) in text


def test_openai_with_logo_uses_the_edit_endpoint(cip, tmp_path):
    with mock.patch.object(cip.ai_providers, "openai_edit_image", return_value="card.png") as edit, \
            mock.patch.object(cip.ai_providers, "openai_generate_image") as generate:
        assert cip.generate_mockup(PROMPT_DATA, tmp_path, logo_path="logo.png", provider="openai") == "card.png"
    generate.assert_not_called()
    assert edit.call_args.args[1] == ["logo.png"]


def test_openai_without_logo_generates_from_text(cip, tmp_path):
    with mock.patch.object(cip.ai_providers, "openai_generate_image", return_value="card.png") as generate:
        cip.generate_mockup(PROMPT_DATA, tmp_path, provider="openai", aspect_ratio="16:9", model="m1")
    assert generate.call_args.kwargs == {"aspect_ratio": "16:9", "model": "m1", "quality": "auto"}


def test_provider_error_returns_none(cip, tmp_path, capsys):
    with mock.patch.object(cip.ai_providers, "openai_generate_image",
                           side_effect=cip.ai_providers.ProviderError("quota")):
        assert cip.generate_mockup(PROMPT_DATA, tmp_path, provider="openai") is None
    assert "quota" in capsys.readouterr().out


def test_main_rejects_a_logo_that_is_not_an_image(cip, monkeypatch, tmp_path):
    bad = tmp_path / "logo.png"
    bad.write_text("nope", encoding="utf-8")
    with pytest.raises(SystemExit) as exc:
        _run_main(cip, monkeypatch, "--logo", str(bad))
    assert exc.value.code == 1


def test_main_exits_1_when_single_deliverable_fails(cip, monkeypatch, tmp_path):
    monkeypatch.setattr(cip, "generate_mockup", lambda *a, **k: None)
    with pytest.raises(SystemExit) as exc:
        _run_main(cip, monkeypatch, "--no-logo-prompt", "--output", str(tmp_path))
    assert exc.value.code == 1


def test_main_exits_1_when_every_deliverable_in_a_set_fails(cip, monkeypatch, tmp_path):
    monkeypatch.setattr(cip, "generate_mockup", lambda *a, **k: None)
    with pytest.raises(SystemExit) as exc:
        _run_main(cip, monkeypatch, "--no-logo-prompt", "--set", "--output", str(tmp_path))
    assert exc.value.code == 1


def test_main_exits_0_when_part_of_a_set_is_generated(cip, monkeypatch, tmp_path):
    outcomes = iter(["a.png", None, None, None, None])
    monkeypatch.setattr(cip, "generate_mockup", lambda *a, **k: next(outcomes))
    _run_main(cip, monkeypatch, "--no-logo-prompt", "--set", "--output", str(tmp_path))


def test_main_default_without_key_writes_prompt_files(cip, monkeypatch, tmp_path):
    _run_main(cip, monkeypatch, "--no-logo-prompt", "--deliverables", "business card, letterhead",
              "--output", str(tmp_path))
    assert len(list(tmp_path.glob("*.prompt.txt"))) == 2


def test_main_prompt_only_exits_0(cip, monkeypatch, capsys):
    _run_main(cip, monkeypatch, "--prompt-only")
    assert "Prompt:" in capsys.readouterr().out

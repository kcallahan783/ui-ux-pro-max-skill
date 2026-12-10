"""Offline regression tests for icon/generate.py (no network: ai_providers is mocked)."""

import importlib.util
import sys
import xml.etree.ElementTree as ET
from pathlib import Path
from unittest import mock

import pytest

SCRIPT = Path(__file__).resolve().parent.parent / "icon" / "generate.py"
GOOD = '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24"><title>gear</title><path d="M0 0h24"/></svg>'


@pytest.fixture
def gen(monkeypatch):
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    spec = importlib.util.spec_from_file_location("icon_generate_under_test", SCRIPT)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _main(gen, monkeypatch, *args):
    monkeypatch.setattr(sys, "argv", ["generate.py", *args])
    gen.main()


def test_viewbox_size_only_touches_root_tag(gen):
    src = '<svg viewBox="0 0 24 24" stroke-width="2"><rect width="10" height="8"/></svg>'
    out = gen.apply_viewbox_size(src, 48)
    assert 'stroke-width="2"' in out
    assert '<rect width="10" height="8"/>' in out
    assert 'viewBox="0 0 24 24"' in out
    root = out[: out.index(">") + 1]
    assert 'width="48"' in root and 'height="48"' in root


def test_viewbox_size_handles_width_and_height_independently(gen):
    out = gen.apply_viewbox_size("<svg width='10' viewBox='0 0 24 24'><path d='M0 0'/></svg>", 32)
    root = out[: out.index(">") + 1]
    assert "width=\"32\"" in root and "height=\"32\"" in root
    assert "width='10'" not in root


@pytest.mark.parametrize("src, kept", [
    ('<svg aria-label="height=\'2\'" viewBox="0 0 24 24"><path/></svg>',
     {"aria-label": "height='2'"}),
    ("<svg aria-label='width=\"2\" height=\"3\"' viewBox='0 0 24 24'><path/></svg>",
     {"aria-label": 'width="2" height="3"'}),
    ('<svg data-note="a > b width=\'1\'" height="5" viewBox="0 0 24 24"><path/></svg>',
     {"data-note": "a > b width='1'"}),
    ("<svg data-note='x>y height=\"2\"' width='7'><rect width='1' height='1'/></svg>",
     {"data-note": 'x>y height="2"'}),
])
def test_viewbox_size_ignores_attribute_text_inside_quoted_values(gen, src, kept):
    out = gen.apply_viewbox_size(src, 24)
    root = ET.fromstring(out)
    assert root.get("width") == "24" and root.get("height") == "24"
    for name, value in kept.items():
        assert root.get(name) == value
    for child in root:
        assert child.get("width") in (None, "1")


def test_generate_icon_saves_the_first_svg(gen, tmp_path):
    answer = f"Here you go:\n```svg\n{GOOD}\n```"
    with mock.patch.object(gen.ai_providers, "openai_generate_text", return_value=answer) as ask:
        written = gen.generate_icon("gear", output_path=str(tmp_path / "gear.svg"), size=32, model="t1")
    assert written == [str(tmp_path / "gear.svg")]
    root = ET.fromstring((tmp_path / "gear.svg").read_text(encoding="utf-8"))
    assert root.get("width") == "32"
    assert ask.call_args.kwargs == {"model": "t1"}


def test_generate_icon_reports_provider_errors(gen, capsys):
    with mock.patch.object(gen.ai_providers, "openai_generate_text",
                           side_effect=gen.ai_providers.ProviderError("cut off")):
        assert gen.generate_icon("gear") == []
    assert "cut off" in capsys.readouterr().out


def test_generate_icon_reports_answer_without_svg(gen, capsys):
    with mock.patch.object(gen.ai_providers, "openai_generate_text", return_value="Sorry, no."):
        assert gen.generate_icon("gear") == []
    assert "No valid SVG" in capsys.readouterr().out


def test_generate_batch_warns_when_fewer_icons_come_back(gen, tmp_path, capsys):
    answer = f"```svg\n{GOOD}\n```\n```svg\n{GOOD}\n```"
    with mock.patch.object(gen.ai_providers, "openai_generate_text", return_value=answer):
        written = gen.generate_batch("gear", 3, str(tmp_path))
    assert len(written) == 2
    assert "asked for 3 icons and 2 came back" in capsys.readouterr().out


@pytest.mark.parametrize("bad", [
    '<svg><script>alert(1)</script></svg>',
    '<svg onload="alert(1)"><path/></svg>',
    '<svg><image href="https://example.com/x.png"/></svg>',
    '<svg><a xlink:href="javascript:alert(1)"><path/></a></svg>',
    '<svg><foreignObject><div/></foreignObject></svg>',
    '<svg style="fill:url(https://example.com/x)"><path/></svg>',
])
def test_unsafe_svg_is_not_saved(gen, tmp_path, bad):
    assert gen.unsafe_svg_reason(bad)
    assert gen.save_svgs([bad], output_dir=str(tmp_path)) == []
    assert not list(tmp_path.iterdir())


def test_internal_references_are_fine(gen):
    assert gen.unsafe_svg_reason('<svg><use href="#a"/><path fill="url(#g)"/></svg>') is None


def test_svg_file_finishes_a_pasted_chat_reply_at_each_size(gen, monkeypatch, tmp_path):
    reply = tmp_path / "reply.txt"
    reply.write_text(f"Sure! Here is the icon:\n```svg\n{GOOD}\n```\nEnjoy.", encoding="utf-8")
    with pytest.raises(SystemExit) as exc:
        _main(gen, monkeypatch, "--svg-file", str(reply), "--name", "gear", "--color", "#6366F1",
              "--sizes", "16,32", "--output-dir", str(tmp_path / "out"))
    assert exc.value.code == 0
    names = sorted(p.name for p in (tmp_path / "out").iterdir())
    assert names == ["gear_16px.svg", "gear_32px.svg"]
    assert ET.fromstring((tmp_path / "out" / "gear_16px.svg").read_text(encoding="utf-8")).get("width") == "16"


def test_svg_file_with_no_svg_exits_1(gen, monkeypatch, tmp_path):
    reply = tmp_path / "reply.txt"
    reply.write_text("no icon here", encoding="utf-8")
    with pytest.raises(SystemExit) as exc:
        _main(gen, monkeypatch, "--svg-file", str(reply))
    assert exc.value.code == 1


def test_color_must_be_a_plain_colour(gen, monkeypatch, capsys):
    with pytest.raises(SystemExit) as exc:
        _main(gen, monkeypatch, "--prompt", "gear", "--color", '#fff" onload="x')
    assert exc.value.code == 2


def test_without_a_key_the_default_prints_a_brief_for_claude(gen, monkeypatch, capsys):
    with mock.patch.object(gen.ai_providers, "build_opener") as build_opener:
        _main(gen, monkeypatch, "--prompt", "gear", "--style", "outlined")
    build_opener.assert_not_called()
    out = capsys.readouterr().out
    assert "ICON BRIEF" in out and "gear" in out and "--svg-file" in out


def test_chatgpt_provider_writes_a_prompt_file(gen, monkeypatch, tmp_path, capsys):
    _main(gen, monkeypatch, "--prompt", "gear", "--provider", "chatgpt", "--output", str(tmp_path / "gear.svg"))
    assert (tmp_path / "gear.prompt.txt").is_file()


def test_main_exits_1_when_icon_request_fails(gen, monkeypatch):
    monkeypatch.setattr(gen, "generate_icon", lambda *a, **k: [])
    with pytest.raises(SystemExit) as exc:
        _main(gen, monkeypatch, "--prompt", "gear", "--provider", "openai")
    assert exc.value.code == 1


def test_main_exits_0_when_icon_is_saved(gen, monkeypatch):
    monkeypatch.setattr(gen, "generate_icon", lambda *a, **k: ["gear.svg"])
    _main(gen, monkeypatch, "--prompt", "gear", "--provider", "openai")


def test_main_list_styles_exits_0(gen, monkeypatch):
    _main(gen, monkeypatch, "--list-styles")

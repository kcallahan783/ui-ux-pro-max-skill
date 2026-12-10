"""Offline tests for logo/generate.py (no network: ai_providers is mocked)."""

import importlib.util
import io
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch

MODULE_PATH = Path(__file__).parents[1] / "generate.py"


def _load_module():
    spec = importlib.util.spec_from_file_location("logo_generate", MODULE_PATH)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


logo_generate = _load_module()
ai_providers = logo_generate.ai_providers


class ChatgptModeTests(unittest.TestCase):
    def test_writes_a_prompt_file_and_sends_nothing(self):
        with tempfile.TemporaryDirectory() as tmp, \
                patch.object(ai_providers, "build_opener") as build_opener, \
                redirect_stdout(io.StringIO()) as out:
            saved = logo_generate.generate_logo(
                "coffee badge", style="vintage", brand_name="Cafe",
                output_path=str(Path(tmp) / "cafe.png"), provider="chatgpt",
            )
            text = Path(saved).read_text(encoding="utf-8")
        build_opener.assert_not_called()
        self.assertTrue(saved.endswith("cafe.prompt.txt"))
        self.assertIn("Logo for 'Cafe'", text)
        self.assertIn("vintage, retro", text)
        self.assertIn("Paste into ChatGPT", out.getvalue())

    def test_auto_uses_chatgpt_without_a_key(self):
        with tempfile.TemporaryDirectory() as tmp, \
                patch.dict("os.environ", {"OPENAI_API_KEY": ""}), \
                redirect_stdout(io.StringIO()):
            saved = logo_generate.generate_logo("logo", output_path=str(Path(tmp) / "x.png"))
        self.assertTrue(saved.endswith("x.prompt.txt"))


class OpenaiModeTests(unittest.TestCase):
    def test_requests_a_white_background_logo_and_returns_the_saved_path(self):
        with patch.object(ai_providers, "openai_generate_image", return_value="out.jpg") as generate, \
                redirect_stdout(io.StringIO()) as out:
            saved = logo_generate.generate_logo(
                "tech", brand_name="TechFlow", output_path="out.png", provider="openai",
                model="m1", quality="high", aspect_ratio="16:9",
            )
        self.assertEqual(saved, "out.jpg")
        self.assertIn("Logo saved to: out.jpg", out.getvalue())
        _, kwargs = generate.call_args
        self.assertEqual(kwargs, {"aspect_ratio": "16:9", "model": "m1", "quality": "high",
                                  "background": "opaque"})
        self.assertIn("plain white background", generate.call_args.args[0])

    def test_unknown_aspect_ratio_falls_back_to_square(self):
        with patch.object(ai_providers, "openai_generate_image", return_value="x.png") as generate, \
                redirect_stdout(io.StringIO()):
            logo_generate.generate_logo("x", output_path="x.png", provider="openai", aspect_ratio="7:5")
        self.assertEqual(generate.call_args.kwargs["aspect_ratio"], "1:1")

    def test_provider_error_returns_none(self):
        with patch.object(ai_providers, "openai_generate_image",
                          side_effect=ai_providers.ProviderError("no key")), \
                redirect_stdout(io.StringIO()) as out:
            self.assertIsNone(logo_generate.generate_logo("x", output_path="x.png", provider="openai"))
        self.assertIn("Error generating logo: no key", out.getvalue())


class BatchTests(unittest.TestCase):
    def test_lettermark_uses_the_brand_not_a_fixed_letter(self):
        styles = dict(logo_generate.BATCH_STYLES)
        self.assertNotIn("'U'", styles["lettermark"])

    @patch.object(logo_generate.time, "sleep")
    def test_batch_passes_industry_through(self, sleep):
        with patch.object(logo_generate, "generate_logo", return_value="a.png") as generate, \
                tempfile.TemporaryDirectory() as tmp, redirect_stdout(io.StringIO()):
            results = logo_generate.generate_batch("p", "Cafe", 2, tmp, provider="chatgpt", industry="food")
        self.assertEqual(len(results), 2)
        self.assertEqual({c.kwargs["industry"] for c in generate.call_args_list}, {"food"})
        sleep.assert_not_called()  # no pause between free prompt files


class ExitStatusTests(unittest.TestCase):
    def _main(self, *args):
        with patch.object(sys, "argv", ["generate.py", *args]), redirect_stdout(io.StringIO()):
            logo_generate.main()

    def test_failed_single_request_exits_1(self):
        with patch.object(logo_generate, "generate_logo", return_value=None):
            with self.assertRaises(SystemExit) as ctx:
                self._main("--brand", "X", "--provider", "openai")
        self.assertEqual(ctx.exception.code, 1)

    @patch.object(logo_generate.time, "sleep")
    def test_batch_with_no_logos_exits_1(self, sleep):
        with patch.object(logo_generate, "generate_logo", return_value=None), \
                tempfile.TemporaryDirectory() as tmp:
            with self.assertRaises(SystemExit) as ctx:
                self._main("--brand", "X", "--batch", "2", "--output-dir", tmp, "--provider", "openai")
        self.assertEqual(ctx.exception.code, 1)

    @patch.object(logo_generate.time, "sleep")
    def test_partial_batch_exits_0(self, sleep):
        with patch.object(logo_generate, "generate_logo", side_effect=["a.png", None]), \
                tempfile.TemporaryDirectory() as tmp:
            self._main("--brand", "X", "--batch", "2", "--output-dir", tmp, "--provider", "openai")

    def test_old_gemini_flags_are_gone(self):
        for flag in (["--pro"], ["--provider", "gemini"], ["--provider", "muapi"]):
            with self.assertRaises(SystemExit) as ctx, redirect_stdout(io.StringIO()), \
                    patch.object(sys, "stderr", io.StringIO()):
                self._main("--brand", "X", *flag)
            self.assertEqual(ctx.exception.code, 2)

    def test_list_styles_exits_0(self):
        self._main("--list-styles")


if __name__ == "__main__":
    unittest.main()

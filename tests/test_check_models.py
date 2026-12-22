#!/usr/bin/env python3
"""bin/agy-check-models with a mocked `agy models`. No real agy is called."""

from __future__ import annotations

import importlib.machinery
import importlib.util
import io
import json
import os
import subprocess
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
P = ROOT / "bin" / "agy-check-models"
_loader = importlib.machinery.SourceFileLoader("agy_check_models", str(P))
_spec = importlib.util.spec_from_loader("agy_check_models", _loader)
acm = importlib.util.module_from_spec(_spec)
_loader.exec_module(acm)

LISTING = ("Fetching available models...\n"
           "gemini-4-neon-high\tGemini Neon (High)\n"
           "gemini-helium-low\tGemini Helium (Low)\n")


class CheckModelsTests(unittest.TestCase):
    def test_listed_ids_parses_agy_models(self) -> None:
        self.assertEqual(acm.listed_ids(LISTING), {"gemini-4-neon-high", "gemini-helium-low"})

    def test_routing_ids_nested(self) -> None:
        data = {"a": {"model_id": "x"}, "b": [{"model_id": "y"}, {"model_id": ""}]}
        self.assertEqual(acm.routing_ids(data), {"x", "y"})

    def test_compare_stale_and_new(self) -> None:
        stale, new = acm.compare({"gemini-4-neon-high", "gemini-3-old-low"},
                                 {"gemini-4-neon-high", "gemini-4-neon-low", "gemini-5-neon-high"})
        self.assertEqual(stale, ["gemini-3-old-low"])
        self.assertEqual(new, ["gemini-5-neon"])

    def test_shipped_routing_has_known_unused_list(self) -> None:
        routing = json.loads((ROOT / "hooks" / "routing.json").read_text())
        self.assertEqual(routing["models_known_unused"],
                         ["gemini-pro-orchestrator", "gemini-pro-orchestrator-neon"])
        lookup = next(r for r in routing["agy_workers"] if r["role"] == "lookup")
        self.assertEqual((lookup["model_id"], lookup["agent_tier"]), ("gemini-helium-low", "flash_lite"))

    def run_main(self, listing: str | None, routing: dict) -> tuple[int, str]:
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "routing.json"
            path.write_text(json.dumps(routing))
            if listing is None:
                fake = mock.patch.object(acm.subprocess, "run", side_effect=FileNotFoundError("agy"))
            else:
                done = subprocess.CompletedProcess(["agy", "models"], 0, stdout=listing, stderr="")
                fake = mock.patch.object(acm.subprocess, "run", return_value=done)
            buf = io.StringIO()
            with fake, mock.patch.dict(os.environ, {"AGY_HARNESS_CONFIG": str(path)}), redirect_stdout(buf):
                rc = acm.main()
        return rc, buf.getvalue()

    def test_main_current(self) -> None:
        rc, out = self.run_main(LISTING, {"workflow": [{"model_id": "gemini-4-neon-high"},
                                                       {"model_id": "gemini-helium-low"}]})
        self.assertEqual(rc, 0)
        self.assertIn("current", out)

    def test_main_stale_new_and_known_unused(self) -> None:
        listing = LISTING + "gemini-pro-orchestrator\tOrchestrator\n"
        rc, out = self.run_main(listing, {"workflow": [{"model_id": "gemini-4-old-low"}],
                                          "models_known_unused": ["gemini-pro-orchestrator"]})
        self.assertEqual(rc, 1)
        self.assertIn("STALE gemini-4-old-low", out)
        self.assertIn("NEW gemini-helium", out)
        self.assertNotIn("orchestrator", out)

    def test_main_without_agy(self) -> None:
        self.assertEqual(self.run_main(None, {})[0], 2)
        self.assertEqual(self.run_main("", {})[0], 2)


if __name__ == "__main__":
    unittest.main()

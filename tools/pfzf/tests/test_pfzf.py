"""Exercise pfzf with fake pass and fzf binaries."""

import json
import os
from pathlib import Path
import subprocess
import tempfile
import unittest


TOOL_DIR = Path(__file__).resolve().parents[1]
PFZF = TOOL_DIR / "pfzf"


class PfzfTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        self.store = self.root / "store"
        self.store.mkdir()
        self.fake_bin = self.root / "bin"
        self.fake_bin.mkdir()
        self.pass_log = self.root / "pass.jsonl"
        self.fzf_log = self.root / "fzf.jsonl"

        self.write_tool(
            "pass",
            """#!/usr/bin/env python3
import json, os, sys
with open(os.environ["PASS_LOG"], "a") as log:
    log.write(json.dumps(sys.argv[1:]) + "\\n")
""",
        )
        self.write_tool(
            "fzf",
            """#!/usr/bin/env python3
import json, os, sys
items = [item for item in sys.stdin.buffer.read().split(b"\\0") if item]
with open(os.environ["FZF_LOG"], "a") as log:
    log.write(json.dumps({
        "args": sys.argv[1:],
        "items": [item.decode() for item in items],
    }) + "\\n")
if os.environ.get("FZF_CANCEL"):
    sys.exit(130)
pick = os.environ.get("FZF_PICK")
chosen = pick.encode() if pick is not None else sorted(items)[0]
sys.stdout.buffer.write(chosen + b"\\0")
""",
        )

        # Strip real pass/fzf dirs so missing-dependency tests are deterministic.
        clean_path = [str(self.fake_bin)]
        for entry in os.environ.get("PATH", "").split(os.pathsep):
            if not entry:
                continue
            directory = Path(entry)
            if (directory / "pass").is_file() or (directory / "fzf").is_file():
                continue
            clean_path.append(entry)

        self.env = {
            **os.environ,
            "PATH": os.pathsep.join(clean_path),
            "PASSWORD_STORE_DIR": str(self.store),
            "PASS_LOG": str(self.pass_log),
            "FZF_LOG": str(self.fzf_log),
        }

    def write_tool(self, name, content):
        path = self.fake_bin / name
        path.write_text(content)
        path.chmod(0o755)
        return path

    def run_pfzf(self, *args, **extra_env):
        return subprocess.run(
            [str(PFZF), *args],
            env={**self.env, **extra_env},
            text=True,
            capture_output=True,
        )

    def test_copies_selected_entry_and_preserves_spaces_and_leading_hyphens(self):
        (self.store / "work").mkdir()
        (self.store / "work" / "email account.gpg").write_bytes(b"encrypted")
        (self.store / "-weird.gpg").write_bytes(b"encrypted")
        (self.store / "notes.txt").write_text("ignored")

        result = self.run_pfzf("work", FZF_PICK="work/email account")
        self.assertEqual(result.returncode, 0, result.stderr)

        fzf_calls = [json.loads(line) for line in self.fzf_log.read_text().splitlines()]
        self.assertEqual(len(fzf_calls), 1)
        self.assertEqual(sorted(fzf_calls[0]["items"]), ["-weird", "work/email account"])
        self.assertIn("--query=work", fzf_calls[0]["args"])

        pass_calls = [json.loads(line) for line in self.pass_log.read_text().splitlines()]
        self.assertEqual(pass_calls, [["show", "--clip", "./work/email account"]])

        # Leading-hyphen entry is also protected by the ./ prefix.
        result2 = self.run_pfzf(FZF_PICK="-weird")
        self.assertEqual(result2.returncode, 0, result2.stderr)
        pass_calls = [json.loads(line) for line in self.pass_log.read_text().splitlines()]
        self.assertEqual(pass_calls[-1], ["show", "--clip", "./-weird"])

    def test_cancel_exits_zero_without_calling_pass(self):
        (self.store / "github.gpg").write_bytes(b"encrypted")
        result = self.run_pfzf(FZF_CANCEL="1")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertFalse(self.pass_log.exists())

    def test_missing_store_exits_nonzero(self):
        result = self.run_pfzf(PASSWORD_STORE_DIR=str(self.root / "missing"))
        self.assertEqual(result.returncode, 1)
        self.assertIn("Password store not found", result.stderr)


if __name__ == "__main__":
    unittest.main()

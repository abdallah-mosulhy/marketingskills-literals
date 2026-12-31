"""Regression tests for the independent Claude Code packaging target."""

import hashlib
import importlib.util
import json
import subprocess
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "scripts/package_skills.py"
SPEC = importlib.util.spec_from_file_location("packager", SCRIPT)
pkg = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(pkg)


def skill(body):
    return ('---\nname: sample\ndescription: "Discount $1"\n---\n' + body).encode(
        "utf-8"
    )


def policy(data, *choices):
    draft = pkg.literal_report(data)["draft"]
    decisions = draft["sample"]["decisions"]
    assert len(decisions) == len(choices)
    for location, action in zip(decisions, choices):
        decisions[location] = action
    return draft


class LiteralTests(unittest.TestCase):
    def test_mixed_intent(self):
        original = skill("From $0 to $5.00. Use $0 and $ARGUMENTS[1] to adapt.")
        decisions = policy(original, "literal", "literal", "argument")
        built, reviewed = pkg.protect_literals(original, decisions)
        self.assertEqual(
            built, skill(r"From \$0 to \$5.00. Use $0 and $ARGUMENTS[1] to adapt.")
        )
        self.assertEqual(
            [r["action"] for r in reviewed], ["literal", "literal", "argument"]
        )

    def test_positions_crlf_unicode(self):
        original = skill("💡 $1 – $25\nالميزانية $0\n")
        decisions = policy(original, "literal", "argument", "literal")
        self.assertEqual(list(decisions["sample"]["decisions"]), ["5:3", "5:8", "6:11"])
        windows = original.replace(b"\n", b"\r\n")
        output, _ = pkg.protect_literals(windows, decisions)
        self.assertEqual(
            output, skill("💡 \\$1 – $25\nالميزانية \\$0\n").replace(b"\n", b"\r\n")
        )

    def test_double_escape_blocks_unsafe_rewrite(self):
        data = skill(r"\$0 \\$1 \\\$2")
        items = pkg.literal_report(data)["occurrences"]
        self.assertEqual([i["preceding_backslashes"] for i in items], [1, 2, 3])
        self.assertEqual(
            [i["interpretation"] for i in items],
            ["escaped", "positional", "positional"],
        )
        with self.assertRaisesRegex(ValueError, "consecutive"):
            pkg.protect_literals(data, policy(data, "literal", "argument"))

    def test_already_escaped_and_non_numeric(self):
        data = skill(
            r"\$0.00, ${CLAUDE_SKILL_DIR}, $name, $ARGUMENTS and $ARGUMENTS[1]"
        )
        self.assertEqual(pkg.protect_literals(data, {}), (data, []))

    def test_arity_is_zero_based(self):
        data = skill("$0 $1 $5 $10,000 $2.50 $5K")
        expected = [
            "argument-0",
            "argument-1",
            "argument-5",
            "out-of-range",
            "argument-2",
            "argument-5",
        ]
        self.assertEqual(
            [
                item["with_supplied_arity"]
                for item in pkg.literal_report(data, 6)["occurrences"]
            ],
            expected,
        )
        self.assertTrue(
            all(
                item["with_supplied_arity"] == "out-of-range"
                for item in pkg.literal_report(data, 0)["occurrences"]
            )
        )

    def test_no_blanket_approval(self):
        data = skill("$0 $1")
        for draft in (
            {},
            policy(data, "literal", "review"),
            policy(data, "skip", "argument"),
        ):
            with self.assertRaises(ValueError):
                pkg.protect_literals(data, draft)

    def test_incomplete_or_extra_decision(self):
        data = skill("$0")
        for decisions in ({}, {"5:1": "argument", "5:2": "literal"}):
            draft = policy(data, "literal")
            draft["sample"]["decisions"] = decisions
            with self.assertRaisesRegex(ValueError, "exactly once"):
                pkg.protect_literals(data, draft)

    def test_same_offsets_but_new_context_invalidates_policy(self):
        data = skill("Cost $1")
        with self.assertRaisesRegex(ValueError, "stale"):
            pkg.protect_literals(skill("Type $1"), policy(data, "literal"))

    def test_duplicate_json_keys(self):
        for blob in [
            b'{"x": {}, "x": {}}',
            b'{"x":{"decisions":{"1:1":"literal","1:1":"argument"}}}',
            b"[]",
        ]:
            with self.assertRaises(ValueError):
                pkg.load_literal_map(blob)

    def test_limits(self):
        for n in [-1, True, 1_000_001]:
            with self.assertRaises(ValueError):
                pkg.literal_report(skill("$0"), n)
        for data in [
            b"invalid",
            skill("$0 " * 10001),
            skill("$" + "1" * 33),
            skill("a\rb"),
            b"a" * 4_000_001,
        ]:
            with self.assertRaises(ValueError):
                pkg.literal_report(data)

    def test_no_skill_body_in_output(self):
        data = skill(
            "Private customer note\n$ARGUMENTS[0]\n"
            + chr(96) * 3
            + "\n$1\n"
            + chr(96) * 3
        )
        info = pkg.literal_report(data)
        self.assertEqual(len(info["occurrences"]), 1)
        self.assertNotIn("Private customer", json.dumps(info))

    def test_cli_review_draft(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "SKILL.md"
            data = skill("$9 and $0")
            path.write_bytes(data)
            stdout = subprocess.check_output(
                [
                    sys.executable,
                    "-I",
                    str(SCRIPT),
                    "--inspect-literals",
                    str(path),
                    "--arity",
                    "2",
                ]
            )
            self.assertEqual(json.loads(stdout), pkg.literal_report(data, 2))
            self.assertEqual(path.read_bytes(), data)

    def test_snapshot_policy(self):
        decisions = pkg.load_literal_map((ROOT / pkg.LITERAL_MAP).read_bytes())
        touched = {}
        for path in (ROOT / "skills").glob("*/SKILL.md"):
            data = path.read_bytes()
            output, notes = pkg.protect_literals(data, decisions)
            if output != data:
                touched[path.parent.name] = len(notes)
                self.assertEqual(output.replace(b"\\$", b"$"), data)
                self.assertEqual(pkg.metadata(output), pkg.metadata(data))
                self.assertFalse(
                    any(
                        x["interpretation"] != "escaped"
                        for x in pkg.literal_report(output)["occurrences"]
                    )
                )
        self.assertEqual(set(touched), set(decisions))
        self.assertEqual((len(touched), sum(touched.values())), (22, 123))

    def test_archive_integration_and_determinism(self):
        name = "reverse-engineer-marketing"
        original = subprocess.check_output(
            ["git", "show", "HEAD:skills/" + name + "/SKILL.md"], cwd=ROOT
        )
        with tempfile.TemporaryDirectory() as folder:
            out = Path(folder)

            def package(target):
                kwargs = (
                    {"literal_map": ROOT / pkg.LITERAL_MAP}
                    if target == "claude-code"
                    else {}
                )
                info = pkg.build(ROOT, out, target=target, skills=[name], **kwargs)
                artifact = out / info["bundles"][0]["archive"]
                self.assertEqual(
                    hashlib.sha256(artifact.read_bytes()).hexdigest(),
                    info["bundles"][0]["sha256"],
                )
                with zipfile.ZipFile(artifact) as z:
                    return info, {k: z.read(k) for k in z.namelist()}

            info, files = package("claude-code")
            self.assertEqual(info["escaped_count"], 3)
            self.assertEqual((info, files), package("claude-code"))
            raw, source = package("source")
            self.assertNotIn("literal_map_sha256", raw)
            key = name + "/SKILL.md"
            self.assertEqual(source.pop(key), original)
            self.assertEqual(
                files.pop(key), original.replace(b"$5", b"\\$5").replace(b"$0", b"\\$0")
            )
            self.assertEqual(source, files)
            self.assertIn(name + "/LICENSE", files)

    def test_no_archive_when_review_missing(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "empty.json"
            path.write_text("{}", encoding="utf8")
            out = Path(folder) / "release"
            with self.assertRaisesRegex(ValueError, "Missing or stale"):
                pkg.build(
                    ROOT,
                    out,
                    target="claude-code",
                    skills=["ab-testing", "analytics"],
                    literal_map=path,
                )
            self.assertFalse(out.exists())

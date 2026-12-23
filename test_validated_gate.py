"""validated_gate 的规则测试。全部在临时目录里造 fixture，不依赖仓库内容。"""

import datetime as dt
import json
import os
import tempfile
import unittest

import validated_gate as vg

TODAY = dt.date(2026, 12, 10)


def make_skill(root, name="demo-skill", meta=None, body="正文\n"):
    """造一个 skill 目录，并放一份可当证据的 proof.txt。"""
    d = os.path.join(root, name)
    os.makedirs(d, exist_ok=True)
    with open(os.path.join(d, "proof.txt"), "w", encoding="utf-8") as fh:
        fh.write("ok\n")
    if meta is not None:
        fm = "---\n" + "".join(f"{k}: {v}\n" for k, v in meta.items()) + "---\n"
        with open(os.path.join(d, "SKILL.md"), "w", encoding="utf-8") as fh:
            fh.write(fm + body)
    return d


class FrontmatterTest(unittest.TestCase):
    def test_parses_scalars_and_lists(self):
        text = "---\nname: x\nevidence:\n  - a.txt\n  - b.txt\nvalidated: true\n---\nbody\n"
        meta, body = vg.parse_frontmatter(text)
        self.assertEqual(meta["name"], "x")
        self.assertEqual(meta["evidence"], ["a.txt", "b.txt"])
        self.assertEqual(meta["validated"], "true")
        self.assertEqual(body.strip(), "body")

    def test_inline_list_form(self):
        meta, _ = vg.parse_frontmatter("---\nevidence: [a.txt, b.txt]\n---\n")
        self.assertEqual(meta["evidence"], ["a.txt", "b.txt"])

    def test_no_fence_returns_none(self):
        meta, body = vg.parse_frontmatter("name: x\n")
        self.assertIsNone(meta)
        self.assertEqual(body, "name: x\n")

    def test_strips_matching_quotes_only(self):
        meta, _ = vg.parse_frontmatter('---\nname: "q"\n---\n')
        self.assertEqual(meta["name"], "q")


class RuleTest(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.root = self._tmp.name

    def tearDown(self):
        self._tmp.cleanup()

    def run_meta(self, meta, run_evidence=False, max_age=180):
        d = make_skill(self.root, name="demo-skill", meta=meta)
        return vg.inspect(
            d, today=TODAY, max_age_days=max_age, run_evidence=run_evidence
        )

    def codes(self, report):
        return [i["code"] for i in report["issues"]]

    def test_clean_skill_passes(self):
        r = self.run_meta(
            {
                "name": "demo-skill",
                "validated": "true",
                "validated_at": "2026-12-01",
                "evidence": "proof.txt",
            }
        )
        self.assertEqual(r["verdict"], vg.V_PASS, r["issues"])

    def test_missing_frontmatter_blocks(self):
        d = make_skill(self.root, name="bare")
        with open(os.path.join(d, "SKILL.md"), "w", encoding="utf-8") as fh:
            fh.write("no fence here\n")
        r = vg.inspect(d, today=TODAY)
        self.assertEqual(r["verdict"], vg.V_BLOCK)
        self.assertIn("V001", self.codes(r))

    def test_missing_skill_md_blocks(self):
        d = os.path.join(self.root, "empty")
        os.makedirs(d)
        r = vg.inspect(d, today=TODAY)
        self.assertEqual(r["verdict"], vg.V_BLOCK)
        self.assertIn("V000", self.codes(r))

    def test_no_validated_key_is_draft(self):
        r = self.run_meta({"name": "demo-skill"})
        self.assertEqual(r["verdict"], vg.V_DRAFT)
        self.assertIn("V002", self.codes(r))

    def test_true_without_evidence_is_draft(self):
        r = self.run_meta(
            {"name": "demo-skill", "validated": "true", "validated_at": "2026-12-01"}
        )
        self.assertEqual(r["verdict"], vg.V_DRAFT)
        self.assertIn("V003", self.codes(r))

    def test_missing_evidence_file_blocks(self):
        r = self.run_meta(
            {
                "name": "demo-skill",
                "validated": "true",
                "validated_at": "2026-12-01",
                "evidence": "ghost.txt",
            }
        )
        self.assertEqual(r["verdict"], vg.V_BLOCK)
        self.assertIn("V004", self.codes(r))

    def test_stale_evidence_is_draft(self):
        r = self.run_meta(
            {
                "name": "demo-skill",
                "validated": "true",
                "validated_at": "2026-01-01",
                "evidence": "proof.txt",
            },
            max_age=30,
        )
        self.assertEqual(r["verdict"], vg.V_DRAFT)
        self.assertIn("V005", self.codes(r))

    def test_max_age_override_can_pass_old_evidence(self):
        r = self.run_meta(
            {
                "name": "demo-skill",
                "validated": "true",
                "validated_at": "2026-01-01",
                "evidence": "proof.txt",
            },
            max_age=9999,
        )
        self.assertEqual(r["verdict"], vg.V_PASS, r["issues"])

    def test_unknown_status_blocks(self):
        r = self.run_meta({"name": "demo-skill", "validated": "maybe"})
        self.assertEqual(r["verdict"], vg.V_BLOCK)
        self.assertIn("V006", self.codes(r))

    def test_future_date_blocks(self):
        r = self.run_meta(
            {
                "name": "demo-skill",
                "validated": "true",
                "validated_at": "2027-01-01",
                "evidence": "proof.txt",
            }
        )
        self.assertEqual(r["verdict"], vg.V_BLOCK)
        self.assertIn("V007", self.codes(r))

    def test_unparsable_date_blocks(self):
        r = self.run_meta(
            {
                "name": "demo-skill",
                "validated": "true",
                "validated_at": "2026/12/01",
                "evidence": "proof.txt",
            }
        )
        self.assertEqual(r["verdict"], vg.V_BLOCK)
        self.assertIn("V007", self.codes(r))

    def test_name_mismatch_warns_but_stays_pass(self):
        r = self.run_meta(
            {
                "name": "other-name",
                "validated": "true",
                "validated_at": "2026-12-01",
                "evidence": "proof.txt",
            }
        )
        self.assertEqual(r["verdict"], vg.V_PASS)
        self.assertIn("W001", self.codes(r))

    def test_explicit_false_passes_without_evidence(self):
        r = self.run_meta({"name": "demo-skill", "validated": "false"})
        self.assertEqual(r["verdict"], vg.V_PASS, r["issues"])

    def test_evidence_cmd_success_kept(self):
        r = self.run_meta(
            {
                "name": "demo-skill",
                "validated": "true",
                "validated_at": "2026-12-01",
                "evidence_cmd": "echo hi",
            },
            run_evidence=True,
        )
        self.assertEqual(r["verdict"], vg.V_PASS, r["issues"])

    def test_evidence_cmd_failure_blocks(self):
        r = self.run_meta(
            {
                "name": "demo-skill",
                "validated": "true",
                "validated_at": "2026-12-01",
                "evidence_cmd": "exit 3",
            },
            run_evidence=True,
        )
        self.assertEqual(r["verdict"], vg.V_BLOCK)
        self.assertIn("V008", self.codes(r))


class CliTest(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.root = self._tmp.name

    def tearDown(self):
        self._tmp.cleanup()

    def test_scan_exit_zero_when_clean(self):
        make_skill(
            self.root,
            "a-skill",
            {
                "name": "a-skill",
                "validated": "true",
                "validated_at": "2026-12-01",
                "evidence": "proof.txt",
            },
        )
        self.assertEqual(vg.main(["scan", self.root]), 0)

    def test_scan_exit_one_on_draft(self):
        make_skill(self.root, "b-skill", {"name": "b-skill"})
        self.assertEqual(vg.main(["scan", self.root]), 1)

    def test_scan_exit_two_on_block(self):
        make_skill(
            self.root,
            "c-skill",
            {
                "name": "c-skill",
                "validated": "true",
                "validated_at": "2026-12-01",
                "evidence": "ghost.txt",
            },
        )
        self.assertEqual(vg.main(["scan", self.root]), 2)

    def test_json_report_is_parsable(self):
        make_skill(self.root, "d-skill", {"name": "d-skill"})
        import contextlib
        import io

        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            vg.main(["scan", self.root, "--json"])
        payload = json.loads(buf.getvalue())
        self.assertEqual(payload["summary"]["draft"], 1)
        self.assertEqual(payload["results"][0]["verdict"], "draft")

    def test_empty_tree_exits_one(self):
        empty = os.path.join(self.root, "nothing")
        os.makedirs(empty)
        self.assertEqual(vg.main(["scan", empty]), 1)


class ExampleTreeTest(unittest.TestCase):
    def test_bundled_examples_do_not_pass_clean(self):
        """自带示例里刻意留了一条自封的，扫描必须报出来。"""
        here = os.path.dirname(os.path.abspath(__file__))
        code = vg.main(["scan", os.path.join(here, "examples")])
        self.assertIn(code, (1, 2))


if __name__ == "__main__":
    unittest.main()

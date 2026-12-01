import tempfile
import unittest
from pathlib import Path
from skills.audit.engine import c_report
from .acceptance import acceptance
class ReportTests(unittest.TestCase):
 @acceptance("T-REPORT-2",targets=2)
 def test_paths_and_renderer(self):
  with tempfile.TemporaryDirectory() as root:
   for template in ("docs/logs/doc_audit_<YYYY-MM-DD>[_NN].md","reports/audit/run_<YYYY-MM-DD>.md"):
    first=c_report.plan_publication(root,template,"20260101T000000Z-x"); c_report.publish(root,first,"first")
    second=c_report.plan_publication(root,template,"20260101T000000Z-y"); self.assertTrue(second.endswith("_02.md")); self.assertEqual((Path(root)/first).read_text(),"first")
    text=c_report.render({"runId":"20260101T000000Z-x","profileName":"p","verdict":"CONSISTENT","mode":"full"})
    self.assertEqual([x for x in text.splitlines() if x.startswith("#")],list(c_report.REPORT_SECTIONS)); self.assertTrue(all(key+":" in text for key in ("title","description","category","created","updated","version","docaudit"))); self.assertFalse(any(x in text for x in ("/"+"Users/","/"+"ho"+"me/","/"+"private/","~"+"/")))

 def test_publish_and_render_rejections(self):
  with tempfile.TemporaryDirectory() as root:
   c_report.publish(root,"reports/a.md","x")
   with self.assertRaisesRegex(c_report.ReportPublishFailed,"exists"): c_report.publish(root,"reports/a.md","x")
  with self.assertRaisesRegex(ValueError,"report-unsafe"): c_report.render({"runId":"20260101T000000Z-x","profileName":"p","verdict":"CONSISTENT","headCommit":"/"+"Users/x"})
  with self.assertRaises(ValueError): c_report._date("bad")
 def test_refused_and_undecided_reasons(self):
  base={"runId":"20260101T000000Z-x","profileName":"p","mode":"full"}
  refused=c_report.render(base|{"verdict":"REFUSED","reason":"seal-drift","refusedChecks":["manifestHash","planFileHash"]})
  section=refused.split("## 判定\n",1)[1].split("\n## Anchor",1)[0]
  self.assertIn("- REFUSED",section); self.assertIn("- reason: seal-drift",section); self.assertIn("- refusedChecks: manifestHash, planFileHash",section)
  undecided=c_report.render(base|{"outcome":"undecided","reason":"backend-unavailable"})
  section=undecided.split("## 判定\n",1)[1].split("\n## Anchor",1)[0]
  self.assertIn("- 判定できず",section); self.assertIn("- reason: backend-unavailable",section)
 def test_accept_baseline_anchor_messages_are_safe(self):
  base={"runId":"20260101T000000Z-x","profileName":"p","mode":"full","verdict":"NEEDS_FIX","acceptBaseline":True}
  self.assertIn("--accept-baseline による受理",c_report.render(base|{"anchorEligible":True}))
  self.assertIn("文書判定以外",c_report.render(base|{"anchorEligible":False}))
 def test_nested_gate_result_is_rendered(self):
  text=c_report.render({"runId":"20260101T000000Z-x","profileName":"p","verdict":{"verdict":"REFUSED","reason":"config-drift","refusedChecks":["configHash"]}})
  self.assertIn("- reason: config-drift",text); self.assertIn("- refusedChecks: configHash",text)
 def test_profile_selection_follows_profile_and_is_absent_without_plan_value(self):
  facts = {"runId": "20260101T000000Z-x", "profileName": "p", "verdict": "CONSISTENT"}
  baseline = c_report.render(facts)
  self.assertNotIn("profileSelection:", baseline)
  for source in ("explicit", "classifier", "classifier-demoted"):
   with self.subTest(source=source):
    text = c_report.render(facts | {"profileSelectionSource": source})
    self.assertIn(f"- profile: p\n- profileSelection: {source}\n- resolvedBackendModel:", text)
    self.assertEqual(text.split("## Run", 1)[0], baseline.split("## Run", 1)[0])
 def test_document_and_other_finding_counts_in_verdict_section(self):
  text = c_report.render({
   "runId": "20260101T000000Z-x",
   "profileName": "p",
   "verdict": "REFUSED",
   "reason": "seal-drift",
   "refusedChecks": ["manifestHash"],
   "findings": [
    {"path": "docs/a.md", "verdict": "PASS", "summary": "matches"},
    {"path": "docs/b.md", "verdict": "PASS", "summary": "matches"},
    {"path": "docs/c.md", "verdict": "WARN", "summary": "unclear"},
    {"path": "docs/d.md", "verdict": "FAIL", "summary": "mismatch"},
    {"path": "docs/e.md", "verdict": None, "summary": None},
    {"id": "other-check", "severity": "WARN", "summary": "check warning"},
   ],
  })
  section = text.split("## 判定\n", 1)[1].split("\n## Anchor", 1)[0]
  self.assertEqual(section.strip().splitlines(), [
   "- REFUSED",
   "- reason: seal-drift",
   "- refusedChecks: manifestHash",
   "- 文書の判定の数: PASS 2、WARN 1、FAIL 1、判定なし 1",
   "- 文書以外の所見の数: 1",
  ])
 def test_zero_finding_counts_in_verdict_section(self):
  text = c_report.render({
   "runId": "20260101T000000Z-x",
   "profileName": "p",
   "verdict": "CONSISTENT",
   "findings": [],
  })
  section = text.split("## 判定\n", 1)[1].split("\n## Anchor", 1)[0]
  self.assertEqual(section.strip().splitlines(), [
   "- CONSISTENT",
   "- 文書の判定の数: PASS 0、WARN 0、FAIL 0、判定なし 0",
   "- 文書以外の所見の数: 0",
  ])
 def test_final_7_oserror_publish(self):
  import errno
  from unittest import mock
  with tempfile.TemporaryDirectory() as root:
   with mock.patch("skills.audit.engine.c_io.publish_exclusive",side_effect=OSError(errno.ENOSPC,"x")):
    with self.assertRaisesRegex(c_report.ReportPublishFailed,"ENOSPC"): c_report.publish(root,"a.md","x")
 def test_followup_5_braces_template(self):
  with tempfile.TemporaryDirectory() as root:
   t="reports/{team}_<YYYY-MM-DD>.md"; a=c_report.plan_publication(root,t,"20260101T000000Z-x"); c_report.publish(root,a,"x"); self.assertEqual(c_report.plan_publication(root,t,"20260101T000000Z-y"),"reports/{team}_2026-01-01_02.md")
 def test_followup_6_repeated_date_template(self):
  with tempfile.TemporaryDirectory() as root:
   t="reports/a_2026-01-01_<YYYY-MM-DD>.md"; a=c_report.plan_publication(root,t,"20260101T000000Z-x"); c_report.publish(root,a,"x"); b=c_report.plan_publication(root,t,"20260101T000000Z-y"); self.assertEqual(b,"reports/a_2026-01-01_2026-01-01_02.md")
 def test_claim_state_is_appended_to_finding_summary(self):
  text=c_report.render({"runId":"20260101T000000Z-x","profileName":"p","verdict":"NEEDS_FIX","findings":[{"path":"docs/a.md","severity":"FAIL","summary":"mismatch","claim":{"findingId":"adv:a","state":"confirmed"}}]})
  self.assertIn("mismatch [claim: confirmed]",text)
 def test_redact_finding_text_only(self):
  path="/"+"Users/"+"synthetic"; mail="person"+"@"+"example.invalid"
  value,count=c_report.redact("("+path+") "+mail)
  self.assertEqual((value,count),("`<path>` `<email>`",2))
  self.assertEqual(c_report.redact(value),(value,0))
  text=c_report.render({"runId":"20260101T000000Z-x","profileName":"p","verdict":"CONSISTENT","findings":[{"id":"x","severity":"WARN","summary":path+" "+mail}]})
  self.assertIn("- redacted: 2",text); self.assertIn("`<path>` `<email>`",text)
  self.assertFalse(any(x in text for x in c_report.FORBIDDEN_FRAGMENTS)); self.assertIsNone(c_report.EMAIL_RE.search(text))

 def test_previous_judgement_follows_the_entire_document_summary(self):
  prior = {
   "runId": "20251231T000000Z-x", "ts": "2025-12-30T23:00:00Z",
   "data": {"verdict": "WARN", "backendModel": "fixture:model",
            "contentHash": "first-content", "changeSetHash": "first-changes"},
  }
  text = c_report.render({
   "runId": "20260101T000000Z-x", "profileName": "p", "verdict": "CONSISTENT",
   "changeSetHash": "current-changes",
   "findings": [
    {"path": "docs/a.md", "verdict": "PASS", "summary": "first\nsecond", "contentHash": "first-content"},
    {"path": "docs/b.md", "verdict": "PASS", "summary": "matches", "contentHash": "current-content"},
    {"path": "docs/c.md", "verdict": None, "summary": None},
    {"id": "other-check", "severity": "WARN", "summary": "check warning"},
   ],
   "previousJudgements": {"docs/a.md": prior, "docs/b.md": prior},
  })
  section = text.split("## 所見\n", 1)[1].split("\n## 判定", 1)[0]
  self.assertEqual(section.strip().splitlines(), [
   "- docs/a.md: PASS first",
   "second",
   "  - 前回 20251231T000000Z-x（2025-12-30）の判定は WARN。判定役 fixture:model。中身は同じ、変更一覧は違う。",
   "- docs/b.md: PASS matches",
   "  - 前回 20251231T000000Z-x（2025-12-30）の判定は WARN。判定役 fixture:model。中身は違う、変更一覧は違う。",
   "- docs/c.md:  None",
   "  - 前回なし",
   "- other-check: WARN check warning",
  ])

 def test_previous_judgement_reports_unknown_hashes_and_model(self):
  text = c_report.render({
   "runId": "20260101T000000Z-x", "profileName": "p", "changeSetHash": "current",
   "findings": [{"path": "docs/a.md", "verdict": "PASS", "contentHash": None}],
   "previousJudgements": {"docs/a.md": {
    "runId": "20251231T000000Z-x", "ts": "2025-12-31T00:00:00Z",
    "data": {"verdict": "PASS", "backendModel": 3, "contentHash": None, "changeSetHash": 4},
   }},
  })
  self.assertIn("判定役 不明。中身は不明、変更一覧は不明。", text)

 def test_previous_judgement_redaction_and_current_verdict_search(self):
  path = "/" + "Users/" + "synthetic"
  email = "person" + "@" + "example.invalid"
  markers = (": PASS ", ": WARN ", ": FAIL ", ":  None")
  text = c_report.render({
   "runId": "20260101T000000Z-x", "profileName": "p", "changeSetHash": "same",
   "findings": [{"path": "docs/a.md", "verdict": "PASS", "summary": email, "contentHash": "same"}],
   "previousJudgements": {"docs/a.md": {
    "runId": "20251231T000000Z-x", "ts": "2025-12-31T00:00:00Z",
    "data": {"verdict": "FAIL", "contentHash": "same", "changeSetHash": "same",
             "backendModel": path + "\n" + email + "\n" + "x".join(markers)},
   }},
  })
  lines = text.split("## 所見\n", 1)[1].split("\n## 判定", 1)[0].splitlines()
  previous = [line for line in lines if line.startswith("  - 前回")]
  self.assertEqual(len(previous), 1)
  self.assertIn("`<path>` `<email>`", previous[0])
  self.assertIn("中身は同じ、変更一覧は同じ。", previous[0])
  self.assertEqual([line for line in lines if any(marker in line for marker in markers)],
                   ["- docs/a.md: PASS `<email>`"])
  self.assertIn("- redacted: 3", lines)

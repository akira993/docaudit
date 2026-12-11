"""Pure report rendering and exclusive publication."""
from __future__ import annotations
import datetime
import hashlib
import os
import re
import json
import errno
from . import c_io
from .contract import CONTRACT_VERSION

REPORT_SCHEMA = "report/1.0"
REPORT_SECTIONS = ("# docaudit 監査レポート", "## Run", "## 対象", "## 所見", "## 判定", "## Anchor", "## 計測", "## 証跡")
FORBIDDEN_FRAGMENTS=("/"+"Users/","/"+"ho"+"me/","/"+"private/","~"+"/")
EMAIL_RE=re.compile(r"\b[\w.+-]+@[\w.-]+\b")
class ReportPublishFailed(Exception):
    def __init__(self, reason): self.reason=reason; super().__init__(reason)
def _date(run_id):
    stamp=run_id[:8]
    try: return datetime.datetime.strptime(stamp,"%Y%m%d").date().isoformat()
    except ValueError as exc: raise ValueError("invalid-run-id") from exc
def plan_publication(repo,template,run_id):
    day=_date(run_id); token="<YYYY-MM-DD>"; token_at=template.index(token); expanded=template[:token_at]+day+template[token_at+len(token):]
    candidate=expanded.replace("[_NN]","")
    def free(path):
        try: c_io.stat_regular(repo,path); return False
        except FileNotFoundError: return True
    if free(candidate): return candidate
    marker="[_NN]"; position=template.find(marker)
    if position >= 0:
        marker_at=expanded.index(marker); base=expanded[:marker_at],expanded[marker_at+len(marker):]
    else:
        at=token_at+len(day); base=expanded[:at],expanded[at:]
    for number in range(2,1001):
        trial=base[0]+"_"+str(number).zfill(2)+base[1]
        if free(trial): return trial
    raise ReportPublishFailed("path-exhausted")
def check_directory_access(repo, report_path):
    directory = os.path.dirname(os.path.join(repo.path, report_path))
    while not os.path.lexists(directory):
        directory = os.path.dirname(directory)
    if not os.access(directory, os.W_OK | os.X_OK):
        raise ReportPublishFailed("report-unwritable")
def _safe(text):
    if any(item in text for item in FORBIDDEN_FRAGMENTS) or EMAIL_RE.search(text): raise ValueError("report-unsafe")
def _safe_judgement_path(path):
    try: _safe(path)
    except (TypeError, ValueError): return False
    return isinstance(path,str)
def redact(text):
    values=[]; count=0
    for token in re.split(r"(\s+)",text):
        if token and not token.isspace() and any(item in token for item in FORBIDDEN_FRAGMENTS):
            values.append("`<path>`"); count+=1
        else: values.append(token)
    value="".join(values)
    value, emails=EMAIL_RE.subn("`<email>`",value)
    return value,count+emails
def _decision(facts):
    value=facts.get("verdict")
    if isinstance(value,dict):
        return value.get("verdict") or value.get("outcome"),value.get("reason"),value.get("refusedChecks",[])
    return value or facts.get("outcome"),facts.get("reason"),facts.get("refusedChecks",[])
def _display(value):
    if isinstance(value,str): return value
    return json.dumps(value,sort_keys=True,separators=(",",":"),ensure_ascii=False)
def _finding_summary(value):
    summary=value.get("summary","")
    claim=value.get("claim")
    if isinstance(claim,dict) and isinstance(claim.get("state"),str): summary += " [claim: "+claim["state"]+"]"
    return summary


def _compare_hashes(current, previous):
    if not isinstance(current, str) or not isinstance(previous, str):
        return "不明"
    return "同じ" if current == previous else "違う"


def _previous_line(finding, previous, change_set_hash):
    if previous is None:
        return "  - 前回: 履歴を読めず"
    path = finding.get("path")
    row = previous.get(path) if isinstance(path, str) else None
    if row is None:
        return "  - 前回なし"
    data = row["data"]
    verdict = data.get("verdict")
    if verdict not in ("PASS", "WARN", "FAIL"):
        return "  - 前回: 履歴を読めず"
    model = data.get("backendModel")
    if not isinstance(model, str):
        model = "不明"
    content = _compare_hashes(finding.get("contentHash"), data.get("contentHash"))
    changes = _compare_hashes(change_set_hash, data.get("changeSetHash"))
    line = (
        f"前回 {row['runId']}（{row['ts'][:10]}）の判定は {verdict}。"
        f"判定役 {model}。中身は{content}、変更一覧は{changes}。"
    )
    # Keep history text on one line and out of the current-verdict search in present.md.
    line = " ".join(line.splitlines())
    return "  - " + re.sub(r": (?=(?:PASS|WARN|FAIL) | None)", "： ", line)


def _escape_finding_markers(line):
    line = re.sub(r": (PASS|WARN|FAIL) ", r": \1&#32;", line)
    return line.replace(":  None", ": &#32;None")


def render(facts):
    date=_date(facts["runId"]); verdict,reason,refused_checks=_decision(facts)
    docaudit={"schema":REPORT_SCHEMA,"runId":facts["runId"],"profileName":facts["profileName"],"verdict":verdict}
    front=["---",f'title: "docaudit {date}"',f'description: "docaudit audit report"','category: "logs"',f"created: {date}",f"updated: {date}",'version: "report/1.0"',"docaudit: "+json.dumps(docaudit,sort_keys=True,separators=(",",":")),"---",""]
    changed=facts.get("changed",[]); impacted=facts.get("impacted",[])
    findings=facts.get("findings",[])
    lines=list(front)+[REPORT_SECTIONS[0],"",REPORT_SECTIONS[1],f"- runId: {facts['runId']}",f"- mode: {facts.get('mode','')}",f"- profile: {facts['profileName']}"]
    if facts.get("profileSelectionSource") is not None:
        lines.append(f"- profileSelection: {facts['profileSelectionSource']}")
    lines += [f"- resolvedBackendModel: {facts.get('resolvedBackendModel','')}",f"- enabledLayers: {', '.join(facts.get('enabledLayers',[]))}",f"- contractVersion: {facts.get('contractVersion',CONTRACT_VERSION)}",f"- HEAD: {facts.get('headCommit')}",f"- anchor: {facts.get('anchor')}"]
    if "baseline" in facts:
        baseline=facts["baseline"]
        if baseline is None:
            lines.append("- baseline: なし")
        elif isinstance(baseline,dict):
            model=baseline.get("resolvedBackendModel")
            version=baseline.get("engineVersion")
            lines.append(f"- baseline: {baseline.get('runId')}（判定役 {model if isinstance(model,str) else '不明'}、engine {version if isinstance(version,str) else '不明'}）")
            parts=[]
            current_model=facts.get("resolvedBackendModel")
            current_version=facts.get("engineVersion")
            if isinstance(model,str) and isinstance(current_model,str) and model != current_model:
                parts.append(f"判定役 {model} → {current_model}")
            if isinstance(version,str) and isinstance(current_version,str) and version != current_version:
                parts.append(f"engine {version} → {current_version}")
            if parts: lines.append(f"- 基準との違い: {'、'.join(parts)}。内容が同じ文書でも、判定が同じになるとは限りません。")
    lines += ["",REPORT_SECTIONS[2],f"- corpus: {len(facts.get('corpus',[]))}",f"- changed: {len(changed)}",f"- impacted: {len(impacted)}"]
    for x in impacted:
        name = str(x.get("path", str(x)))
        line = "- " + " ".join(name.splitlines())
        line = re.sub(r"^- skipped: ", "- skipped:&#32;", line)
        lines.append(_escape_finding_markers(line))
    redacted=0
    for warning in facts.get("warnings", []):
        if warning.startswith("corpus-skipped:"):
            _, skip_reason, path = warning.split(":", 2)
            path, count = redact(path)
            path = " ".join(path.splitlines())
            # Keep skipped rows out of the finding search in present.md.
            lines.append(_escape_finding_markers(f"- skipped: {path} ({skip_reason})"))
            redacted += count
    finding_lines=[]
    document_counts = {"PASS": 0, "WARN": 0, "FAIL": 0, None: 0}
    other_count = 0
    previous = facts.get("previousJudgements", {})
    for x in findings:
        tail, count=redact(f"{x.get('verdict') or x.get('severity','')} {_finding_summary(x)}")
        finding_lines.append(f"- {x.get('path') or x.get('id','')}: {tail}"); redacted+=count
        if "verdict" in x:
            document_verdict = x["verdict"]
            if document_verdict not in ("PASS", "WARN", "FAIL"):
                document_verdict = None
            document_counts[document_verdict] += 1
            line, count = redact(_previous_line(x, previous, facts.get("changeSetHash")))
            finding_lines.append(line)
            redacted += count
        else:
            other_count += 1
    lines += ["",REPORT_SECTIONS[3]] + finding_lines
    if redacted: lines.append(f"- redacted: {redacted}")
    decision="判定できず" if verdict in {None,"undecided"} else str(verdict)
    lines += ["",REPORT_SECTIONS[4],"- "+decision]
    if reason: lines.append("- reason: "+_display(reason))
    if decision=="REFUSED": lines.append("- refusedChecks: "+", ".join(_display(x) for x in refused_checks))
    lines.append(
        f"- 文書の判定の数: PASS {document_counts['PASS']}、WARN {document_counts['WARN']}、"
        f"FAIL {document_counts['FAIL']}、判定なし {document_counts[None]}"
    )
    lines.append(f"- 文書以外の所見の数: {other_count}")
    tolerated=facts.get("toleratedWorktreeChanges",[])
    if tolerated:
        lines.append(f"- 大目に見た作業木の変化: {len(tolerated)} 件")
        visible=[path for path in sorted(tolerated) if _safe_judgement_path(path)][:5]
        if visible: lines.append(f"- 大目に見た path（先頭 {len(visible)} 件）: {', '.join(visible)}")
    if facts.get("worktreeDiffIgnoredOnly") is True:
        lines.append("- 案内: 変化した path はすべて Git が無視する場所にありました。その場所を設定の worktree.tolerateChangesIn に書くか、書き出し先を作業木の外へ移すと、この拒否を避けられます。`/docaudit:preflight` で、許容する場所を選んで設定できます。")
    anchor = "前進条件を満たす" if facts.get("anchorEligible") else "前進条件を満たさない"
    if facts.get("anchorEligible") and facts.get("acceptBaseline") is True and facts.get("verdict")=="NEEDS_FIX":
        anchor = "前進条件を満たす（--accept-baseline による受理）"
    elif facts.get("acceptBaseline") is True and facts.get("verdict")=="NEEDS_FIX":
        anchor = "前進条件を満たさない（--accept-baseline は文書判定以外の blocking を受理しない）"
    metrics=facts.get("metrics",{})
    wall_ms=metrics.get("duration",{}).get("wallMs")
    model_calls=metrics.get("modelCalls",{}).get("total")
    duration=f"{wall_ms} ms" if wall_ms is not None else "未計測"
    model_calls=str(model_calls) if model_calls is not None else "未計測"
    lines += ["",REPORT_SECTIONS[5],"- "+anchor,"",REPORT_SECTIONS[6],f"- duration: {duration}",f"- modelCalls: {model_calls}","",REPORT_SECTIONS[7],f"- manifest hash: {facts.get('manifestHash','')}",f"- evidence hash: {facts.get('evidenceHash','')}",""]
    text="\n".join(lines); _safe(text); return text
def publish(repo,rel_path,text,published_at=None):
    try: c_io.publish_exclusive(repo,rel_path,text)
    except c_io.IoRejected as exc: raise ReportPublishFailed(exc.reason) from exc
    except OSError as exc: raise ReportPublishFailed(errno.errorcode.get(exc.errno,"EIO")) from exc
    stamp=published_at or datetime.datetime.now(datetime.timezone.utc).replace(microsecond=0).isoformat().replace("+00:00","Z")
    return {"path":rel_path,"sha256":hashlib.sha256(text.encode()).hexdigest(),"publishedAt":stamp}

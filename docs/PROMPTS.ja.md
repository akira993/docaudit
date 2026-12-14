# docaudit プロンプト例

English: [PROMPTS.md](PROMPTS.md)

Claude Code の中で docaudit を動かすための、コピーして使えるプロンプト集です。各例には期待される結果を添えているので、正常な結果と問題を見分けられます。`/docaudit:audit` のオプションは `--full`、`--accept-baseline`（`--full` と併用する場合だけ）、`--profile focused|standard|extended`、`--backend agy|codex|claude`、`--fast`（`--backend codex` と併用する場合だけ）、`--no-precheck`（run を開く前の組み込み検査だけを飛ばす）です。監査は報告専用です。監査前に `/docaudit:preflight` を実行すると、組み込み検査の所見が表示され、会話モデルが文書の修正案を作ります。`ignoredNotTolerated` の一覧から許容する場所も選べます。Git が場所の中身だけを無視し、場所そのものは無視していないときは、リポジトリ直下の `.gitignore` に足す規則と組で選びます。承認した変更だけを適用し、検査を再実行します。`--deep` を加えると、修正の承認前に監査の判定基準でも影響対象の文書を読みます。

skill は位置引数の profile も受け付けます。`/docaudit:audit standard` は `/docaudit:audit --profile standard` と同じで、`focused`・`extended` も同様です。両方を指定するときは同じ値にする必要があり、異なると解析は終了値 2 で失敗します。どちらも指定しなければ profile は自動選択されます。

以下の engine コマンドは skills-dir の path `~/.claude/skills/docaudit/skills/audit/engine` を使います。marketplace 経由で install した場合は README の install 節にある engine path に読み替えてください。

## 1. リポジトリの最初の監査

設定 file ができてから使います（[ADOPTION.ja.md](ADOPTION.ja.md) 第 4 節）。

```
このリポジトリで /docaudit:audit --full を実行して。終わったら公開された report を開き、失敗と判定された文書を要約と一緒に列挙して。その後、それぞれについて .claude/state/docaudit/runs/<runId>/ の証拠台帳にある judgement の証拠文字列を見せて（Claude Code の agent で検証した run では requests/<seq>/judgements/ にもある）。文書は編集しないで。
```

期待: `NEEDS_FIX` または `CONSISTENT`。corpus の最初の run では `NEEDS_FIX` が普通です。証拠台帳は原文のまま、履歴の judgement は伏字です。2.2.0 から、入口の点検で `backend-unavailable` が返ると、`audit` は run を開く前に終了値 3 で止まります。条件と確認順は[設定リファレンスの終了値の節](CONFIG-1.0.0.md#cli-result-and-exit-status)を参照してください。最初の点検の後や再開した run の中で使えないと分かったときは、引き続き `undecided backend-unavailable` で終わります。検証の開始前に `undecided` で終わった run は report を公開しません。たとえば `undecided backend-unavailable` で終わった run には、開く report がありません。文書判定だけで `NEEDS_FIX` のままなら、`/docaudit:audit --full --accept-baseline` がその run から anchor を書けます。その他の blocking finding は先に直してください。

## 2. 最初の監査の指摘を直して、もう一度

公開済みの監査報告をもとに修正を依頼するプロンプトです。監査を始める前に文書を点検し、修正案を承認する場合は `/docaudit:preflight --full` を実行します。監査の判定基準でも文書を確かめるには `--deep` を加えます。点検が終わったら、監査は別に実行してください。

```
最新の docaudit report は、監査の JSON 結果行の `reportPath`（このリポジトリの設定の `report.path` に従う）にある。失敗した文書ごとに、食い違いとそれが矛盾しているコードを見せて、文書を正しくする最小の編集を提案して。私が承認した編集だけを適用して、それ以外は触らないで。その後 /docaudit:audit --full をもう一度実行して。
```

期待: すべての文書が合格し、blocking な所見が残っていなければ `CONSISTENT`。組み込みの点検が切れたローカルリンクを見つけると、`audit` は run を開く前に終了値 3、reason `precheck-blocking` で止まります。`/docaudit:audit` は `checks` を示し、リンクを直すか `--no-precheck` で続けるかを尋ねます。`--no-precheck` で続けて監査が完了したときや project check が失敗したときは、run は `NEEDS_FIX` になります。`CONSISTENT` の run が profile の anchor を書き、以後の run は incremental にできます。

## 3. 変更後の通常の incremental な監査

```
直前の commit で file を変更した。/docaudit:audit を実行して、影響を受けた文書・verdict・report の path を教えて。
```

期待: 文書がまだ一致していれば `CONSISTENT`、そうでなければ失敗した文書付きの `NEEDS_FIX`。終了値 3・`anchor-missing` は監査が run を開く前に止まったことを示します。条件と確認順は[設定リファレンスの終了値の節](CONFIG-1.0.0.md#cli-result-and-exit-status)を参照してください。run の中で anchor が見つからなければ `undecided anchor-missing` で終わります。どちらの場合も、先に例 1 を `--full`（または `--full --accept-baseline`）で、その run が profile を指定していた場合は位置引数または `--profile` で同じ profile を指定して実行してください。`undecided impact-limit` は変更された文書と `impact.map`・`impact.ssotSources`・`impact.heuristics`・`changes.regressionRecheck` で追加された文書の合計が `impact.maxImpactedDocs` を超えたという意味で、`--full` で実行するか、`impact.maxImpactedDocs` を上げるか、文書を追加する経路（`impact.map`・`impact.ssotSources`・`impact.heuristics`・`changes.regressionRecheck`）を絞ります。変更された文書自身も、削除されたものを除き、常に数えられます。

## 4. focused profile での素早い確認

```
/docaudit:audit --profile focused --full を実行して、文書検証の結果だけを要約して。プロジェクトチェックは今は省いて。
```

期待: `focused` profile は scope と文書検証だけを走らせます。独自の anchor を持つので、最初の run はやはり `--full` が必要です。

## 5. extended profile でのリリース前総点検

Codex CLI が利用可能性検査に合格し、`enabledLayers` が 7 層すべてを列挙していることが必要です。

```
/docaudit:audit --profile extended --full を実行して。verdict を報告した後、adversarial と security の所見を重大度順に列挙し、confirmed な claim ごとに証拠 file と行を示して。
```

期待: `CONSISTENT`、または confirmed な claim が blocking として示された `NEEDS_FIX`。判定の段で最初に見つかる未完了の理由が `backend-failed` なら、run は `undecided backend-failed` で終わります。この理由は、Codex・agy で検証した文書がすべての試行に失敗したとき、または `L-ADVERSARIAL`・`L-SECURITY`・`L-CLAIM` の Codex 評価がすべての試行に失敗したか、最初の試行前に私用の一時ディレクトリを作れなかったときに記録されます。Claude Code の agent で検証した文書が 3 回目の request の後も未解決なら、代わりに `undecided external-incomplete` で終わります。engine が `capability-missing:<layer>` で拒否したら、不足する層が名前順で 1 つずつ示されるため、選んだ profile に必要な層をすべて `enabledLayers` に追加します（`extended` には 7 層すべてが必要です）。位置引数と `--profile` のどちらも省くと run を開く前に既定の `standard` の層が必要です。`L-PROJECT` を外した場合は `--profile focused` を指定します。run が `undecided codex-unavailable` または `undecided workflow-adapter-unavailable` で終わったら、Codex CLI が利用可能性検査に合格しなかったということで、`L-SECURITY`・`L-ADVERSARIAL`・`L-CLAIM` の 3 層は Codex でしか動きません（文書の検証が Claude Code の agent 経由なら `workflow-adapter-unavailable`、agy 経由なら `codex-unavailable`）。

## 6. 旧設定の移行

```
このリポジトリには legacy な .claude/doc-audit.json がある。docaudit の migrate サブコマンドを --dry-run 付きで実行して（python3 -B ~/.claude/skills/docaudit/skills/audit/engine migrate --dry-run --repo-root .）、変換後の設定・counts・破棄されるキーを見せて、そこで止まって。まだ何も書かないで。
```

確認後に:

```
同じ migrate コマンドを --dry-run なしで実行して、できあがった .claude/docaudit.json を見せて。その後 /docaudit:audit --full を実行して。
```

期待: dry run は何も書かず、対象が無いか変換結果とバイト列が同じなら `convertible`、同じ legacy 入力の移行完了が記録済みなら `unchanged` で終了値 0。終了値 1 は `not-convertible` で、結果の `reason` に理由が出ます（バイト列が異なる既存対象を含む）。本番の移行は完了を記録し、`.claude/docaudit.json` は対象が無いときだけ書きます（バイト列が同じ既存対象はそのまま残します）。移行完了後に同じ legacy 入力で実行すると、run が開いていても `unchanged` を報告して何も書きません。それ以外では、run が開いている間（`migration-run-open`）、既存対象のバイト列が変換結果と異なる場合（`migration-target-exists`）、legacy 入力が移行完了時と異なるか、事前確認から本番の state mutex 内での読み直しまでに変わった場合（`migration-input-changed`）に拒否します。

## 7. undecided や REFUSED の結果を理解する

```
直前の /docaudit:audit が outcome <null|undecided|REFUSED>、reason <reason> で終わった。plugin ディレクトリの docs/CONFIG-1.0.0.md を使って、インストール済みの docaudit でこの理由が何を意味するか説明し、anchor が動いたかどうかと、次に何を実行すべきかを教えて。file は変更しないで。
```

期待: 説明と次の一手。2.2.0 から、入口の点検で `anchor-missing` か `worktree-too-large` が返ると、`audit` は run を開く前に終了値 3 で止まります。条件と確認順は[設定リファレンスの終了値の節](CONFIG-1.0.0.md#cli-result-and-exit-status)を参照してください。run の中で同じ条件に当たったときは引き続き `undecided` です。`precheck-blocking` なら `checks` を示し、指摘を直すか `--no-precheck` で続けるかを尋ねます。`report-unwritable` なら、権限を直すか書き込める場所に設定を変える手順を伝えます。`ignoredNotTolerated` があれば、Git が無視しており `worktree.tolerateChangesIn` に含まれない場所の一覧を示し、`/docaudit:preflight` で許容する場所を選んで設定できると伝えます。よくある場合: `anchor-missing`（その run が profile を指定していた場合は位置引数または `--profile` で同じ profile を指定し、`--full` で実行）、`worktree-modified`（`worktreeDiff` を確認する。書込み元を止めて再実行するか、report に `worktreeDiffIgnoredOnly` の案内があれば、`/docaudit:preflight` で許容する場所を選んで設定するか、書き出し先を作業木の外へ移す）、`worktree-too-large`（Git が無視する項目も含めて作業木の項目数を減らす。容量の上限に達した場合は、中身からハッシュ値を計算するファイルの容量を減らす。その後、再実行する）、`config-drift`（run 中に設定が変わった。再実行）、`run-awaiting-external` または `run-interrupted-resume-required`（前の run が開いたまま。例 8 を参照）。

## 8. 開いたままの run を再開または放棄する

skill は前の session から残った run を回復しないので、明示的に行います。

```
前の run が開いたままで docaudit が開始を拒否した。結果行の reason は <run-in-progress|run-awaiting-external|run-interrupted-resume-required> だった。.claude/state/docaudit/run-open.json を読んで run ID を教えて。判断はその file の state ではなく reason で行って: reason が run-in-progress なら、別の process が run を保持しているので待つように言って。run-awaiting-external か run-interrupted-resume-required なら、次のコマンドで再開して: python3 -B ~/.claude/skills/docaudit/skills/audit/engine resume <runId> --repo-root . 結果が nextAction invoke-workflow なら、その request に対して docaudit の検証 workflow を実行してもう一度再開して。再開が `resume-in-progress` で拒否されたら別の process が終わるのを待って再度再開して。`run-not-found` または `run-closed` ならその ID の開いている run がないので止めて伝えて。それ以外の理由（`history-corrupt` を含む）で再開が失敗し続けるなら、履歴は自分で修復せず、同じコマンドに --abandon を付けて 1 回試し、成功・失敗のいずれでも止めて、再開と放棄の両方の結果を伝えて。
```

期待: run が `closed` に到達し、次の監査を始められます。放棄が成功すると、結果が記録済みでも結果行には常に `undecided abandoned` が表示されます。`history.jsonl` では、結果が未記録なら、放棄は verdict なしで run を closed として記録します（`undecided abandoned`）。中断前に結果が記録済みなら、その結果を保ち、放棄の結果は追加しません。放棄では anchor は動きません。`history.jsonl` 自体が壊れていると、放棄も `history-corrupt`（終了値 4）で失敗し、run は開いたままです。先に履歴を直してください。OS のエラーでも終了値 4 で失敗します。例は `PermissionError` と `OSError` です。`history-corrupt` を含むこれらの履歴の読み取りの失敗では、結果行の `runId` は null です。修復方法は [ADOPTION.ja.md](ADOPTION.ja.md) 第 11 節の `history-corrupt` の項を参照してください。anchor file だけが壊れている場合は放棄できます。

## 9. 定期実行・非対話での実行

Claude Code の外では engine に Codex backend か、設定済みの agy が必要です（[ADOPTION.ja.md](ADOPTION.ja.md) の第 7 節）。何が install されているかに選択が左右されないよう backend を明示します。`--backend` を付けないと、engine は Codex と agy のうち最初に使えるものを取ります。shell やスケジューラから:

```sh
python3 -B ~/.claude/skills/docaudit/skills/audit/engine audit --profile standard --backend codex --repo-root /path/to/repo
```

engine の `audit` コマンドも位置引数の profile（例: `audit standard --backend codex --repo-root /path/to/repo`）を受け付け、併記時の値の一致と自動選択の規則は skill と同じです。

engine の結果では出力の最終行を JSON として読み、`outcome` を確認します。`reportPath` があるのは report が公開された場合だけです（例: `undecided backend-unavailable` には report も `reportPath` もありません）。終了値 0 のときは、`outcome` で `CONSISTENT`・`NEEDS_FIX`・`undecided`・`REFUSED` を見分けます。終了値 2 はコマンド行の解析で未知の option・command 名・profile 名、曖昧な省略形の option（例: `--f`）、option の値の欠落、必須の位置引数（例: `resume` の run ID）の欠落、余分な引数、位置引数の profile と `--profile` の値の不一致、または command のない呼び出し（`--version` 指定時を除く）が拒否されたことを示し、JSON の結果行の代わりに `usage:` で始まる使い方が標準エラーに表示されます。終了値 3 は engine が run を開くことを拒否したことで、`reason` に理由が出ます。無効な `--backend` 値は engine が `backend-invalid` として扱い、終了値 3 になります。`fcntl.F_GETPATH` が無い場合の `io-unsupported-platform` は `runId: null` で、`audit`・`resume`（`--abandon` なし）は終了値 3、書込みに進む `migrate` は 4 です（macOS 上で模擬、Linux 実機では未実行）。 `audit --ask-backend` は `--backend` なしで利用可能な backend が 2 つ以上なら、最初の点検を通った後に終了値 0 で `choose-backend` の質問を返します。2.2.0 からは入口の点検で次の理由のどれかに当たると `audit` は run を開く前に終了値 3 で止まります。`anchor-missing`、`backend-unavailable`、`history-corrupt`、`not-directory`、`not-regular`、`OSError`、`outside-repo`、`path-exhausted`、`PermissionError`、`precheck-blocking`、`report-unwritable`、`snapshot-too-large`、`symlink-component`、`too-large`、`worktree-too-large` が該当します。条件と確認順は[設定リファレンスの終了値の節](CONFIG-1.0.0.md#cli-result-and-exit-status)を参照してください。`reason` に理由が出ます。履歴と報告書は残りません。`impact-limit` では、`audit` は終了値 3 で止まりません。結果は[設定リファレンスの終了値の節](CONFIG-1.0.0.md#cli-result-and-exit-status)にあります。

skill 自体を非対話で動かすには、リポジトリで Claude Code を print mode で使います。

```sh
claude -p '/docaudit:audit --backend codex' --permission-mode acceptEdits --allowedTools 'Bash,Read,Grep,Glob,Write,Workflow,Skill,Agent'
```

期待: 対話実行と同じ outcome。session が workflow とその agent を実行できる必要があり、上のツール一覧がそれを許可します。print mode でも `--backend codex`（または別の backend の指名）を残してください。そこでは backend の質問に答える人がおらず、質問の終わり方によって skill は engine の既定の順か先頭の選択肢を取り、先頭は Codex が使えるときは Codex になります。

## 10. 監査範囲の下見

```text
python3 -B ~/.claude/skills/docaudit/skills/audit/engine scope --repo-root . を実行して、JSON の changed と impacted の文書と、文書ごとの provenance（self・regression を含む）を見せて。下見だけで止めて。
```

`scope` は `--full`・`--profile focused|standard|extended`・`--repo-root` を受け付け、既定値と設定・anchor・履歴・profile の選択は `audit` と同じです。`scope` の profile 指定は `--profile` だけで、位置引数は受け付けません。`scope.json` と同じ形の JSON 1 つを出力します。run を開かず、lease・mutex を取らず、リポジトリ・state・report の file やディレクトリを作成・変更せず、モデルや外部の backend CLI を呼ばず、作業木の整合性を照合しません。計算できれば終了値 0、拒否するときは run 開始前と同じ `reason` 付きの拒否 JSON と終了値 3 を返します。run の記録や report は作りません。

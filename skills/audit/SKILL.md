---
name: audit
description: Run the documentation audit engine with a selected profile.
argument-hint: "[focused|standard|extended] [--full] [--accept-baseline] [--profile focused|standard|extended] [--backend agy|codex|claude] [--fast] [--no-precheck]"
---
`python3 -B "${CLAUDE_SKILL_DIR}/engine" audit --ask-backend $ARGUMENTS` を実行する。
stdout の最終行にある `nextAction` JSON だけを次の制御に使う。起動し直した場合も同じ。`ignoredNotTolerated` が返ったら `${CLAUDE_SKILL_DIR}/present.md` に従って示す。
`choose-backend` なら、質問用の道具で `choices` をそのまま選択肢に出す（先頭を推奨とする）。
答えがあれば `python3 -B "${CLAUDE_SKILL_DIR}/engine" audit --backend <backend> $ARGUMENTS` を実行する（`fast` が true なら `--fast` も付ける）。組み込み検査を飛ばすと決めた後は `python3 -B "${CLAUDE_SKILL_DIR}/engine" audit --backend <backend> --no-precheck $ARGUMENTS` を使う（`fast` の扱いは同じ）。
答えずに閉じられたら、`choices` の先頭の `backend` で同じコマンドを実行する。組み込み検査を飛ばすと決めた後は、ここでも `--no-precheck` 付きのコマンドを使う。
質問用の道具が使えない、または拒否されたら、`python3 -B "${CLAUDE_SKILL_DIR}/engine" audit $ARGUMENTS` を実行する。組み込み検査を飛ばすと決めた後は `python3 -B "${CLAUDE_SKILL_DIR}/engine" audit --no-precheck $ARGUMENTS` を使う。
`invoke-workflow` の間は `Workflow({name: "docaudit:docaudit-verify", args: {runId, requestPath}})`、続けて `python3 -B "${CLAUDE_SKILL_DIR}/engine" resume <runId>` を実行する。
この組を最大 3 回繰り返し、超えたら `python3 -B "${CLAUDE_SKILL_DIR}/engine" resume <runId> --abandon` を実行する。
`abort` の理由が `precheck-blocking` なら、`${CLAUDE_SKILL_DIR}/present.md` に従って `checks` をそのまま示し、直すか `--no-precheck` で続けるか尋ねる。続けると答えたら `python3 -B "${CLAUDE_SKILL_DIR}/engine" audit --ask-backend --no-precheck $ARGUMENTS` を実行して最終行から手順を続け、以降のすべての `audit` に `--no-precheck` を付ける。修正を選んだときや回答がないときは、この手順を終える。それ以外の `done` または `abort` なら、`${CLAUDE_SKILL_DIR}/present.md` の決まりに従って outcome、reason、reportPath を利用者に分かりやすく伝え、終了する。
この skill の手順では、本文に列挙したコマンド以外を実行しない。`done`／`abort`（`undecided`・`REFUSED` を含む）の要約を表示したら、追加の調査コマンド（例: `git status`）を実行せず skill の手順を終える。この決まりは skill の手順だけに当てはまり、その後に利用者が頼んだ作業には当てはまらない。

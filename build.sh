#!/usr/bin/env bash
# 重建所有教學:檢查 callout 格式 → 匯出 HTML → 跳脫行內程式碼 → 套用主題 → 產生首頁
# 需要 claat(go install github.com/googlecodelabs/tools/claat@latest)
set -euo pipefail
cd "$(dirname "$0")"
CLAAT=${CLAAT:-$(command -v claat || echo "$HOME/go/bin/claat")}
python3 lint_callouts.py tutorials/*.md
mkdir -p generated
cp -r claat-public generated/
# -prefix ..:讓頁面載入 generated/claat-public(含自訂主題),而不是 storage.googleapis.com 的原版
for f in tutorials/*.md; do "$CLAAT" export -prefix .. -o generated "$f" | tail -1; done
python3 fix_inline_code.py
python3 apply_devsite_theme.py > /dev/null
python3 build_index.py

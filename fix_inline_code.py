#!/usr/bin/env python3
"""跳脫 generated/ 裡行內程式碼的 <、> 與 &。

claat 只會跳脫程式碼區塊(<pre>),行內程式碼則原樣輸出。`kubectl describe pod <pod>` 的 <pod>
因此被瀏覽器當成 HTML 標籤而消失。已經跳脫過的內容不受影響,可以重複執行。
"""
import glob
import re


def escape(match):
    text = re.sub(r"&(?!#?\w+;)", "&amp;", match.group(1))
    return "<code>" + text.replace("<", "&lt;").replace(">", "&gt;") + "</code>"


total = 0
for path in sorted(glob.glob("generated/*/index.html")):
    page = open(path, encoding="utf-8").read()
    # 奇數段是 <pre>…</pre>,保持原樣
    parts = re.split(r"(<pre>.*?</pre>)", page, flags=re.S)
    for i in range(0, len(parts), 2):
        parts[i] = re.sub(r"<code>(.*?)</code>", escape, parts[i], flags=re.S)
    fixed = "".join(parts)
    if fixed != page:
        total += sum(a != b for a, b in zip(page.split("\n"), fixed.split("\n")))
        open(path, "w", encoding="utf-8").write(fixed)
print(f"inline code: {total} line(s) escaped")

#!/usr/bin/env python3
"""把 generated/ 的教學匯出成 PDF(pdf/),並合併成一本合輯。

用法:
    ./build_pdf.py            # 全部課程 + 合輯
    ./build_pdf.py 07 10      # 只重做第 7、10 課,再重新合併合輯

需要:Chrome 131 以上(可用環境變數 CHROME 指定路徑)、poppler-utils(pdfunite、pdftoppm)。
請先執行 build.sh,這裡讀的是 generated/ 的 HTML,不是 tutorials/ 的 Markdown。
"""
import functools
import html
import http.server
import os
import re
import shutil
import subprocess
import sys
import tempfile
import threading
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parent
GENERATED = ROOT / "generated"
OUT = ROOT / "pdf"
FULL = "OpenChoreo-Full-Tutorials.pdf"
HEADER = "OpenChoreo Codelabs 實戰手冊"
FOOTER = "OpenChoreo 社群繁體中文實戰指南"
# 行距由寬到窄。內容剛好排滿時,最後一兩行或外框底邊會被擠到下一頁,這時改用較窄的行距重排
LINE_HEIGHTS = (1.8, 1.75, 1.7, 1.65)
LONG_CODE_LINES = 32  # 超過這個行數的程式碼允許跨頁

CSS = """
@page{size:A4;margin:18mm 15mm;
 @top-left{content:"%(header)s";width:50%%;font:10px sans-serif;color:#334155;vertical-align:middle;border-bottom:1px solid #e2e8f0;margin:3mm 0 4mm}
 @top-right{content:"%(title)s";width:50%%;font:10px sans-serif;color:#334155;vertical-align:middle;border-bottom:1px solid #e2e8f0;margin:3mm 0 4mm}
 @bottom-left{content:"%(footer)s";width:50%%;font:10px sans-serif;color:#334155;vertical-align:middle;border-top:1px solid #e2e8f0;margin:4mm 0 3mm}
 @bottom-right{content:"第 " counter(page) " 頁 / 共 " counter(pages) " 頁";width:50%%;font:10px sans-serif;color:#334155;vertical-align:middle;border-top:1px solid #e2e8f0;margin:4mm 0 3mm}}
*{-webkit-print-color-adjust:exact;print-color-adjust:exact}
/* 攤平 codelab 的單步驟介面:顯示所有步驟,隱藏導覽 */
html,body{background:#fff!important;height:auto!important;overflow:visible!important;margin:0!important}
google-codelab{display:block!important;height:auto!important;padding:0!important;overflow:visible!important}
#codelab-title,#drawer,#fabs,#controls,#done,google-codelab-about,.codelab-code-actions{display:none!important}
google-codelab #main,google-codelab #steps{display:block!important;position:static!important;height:auto!important;overflow:visible!important;padding:0!important;margin:0!important;max-width:none!important;background:#fff!important}
google-codelab-step{display:block!important;position:static!important;opacity:1!important;visibility:visible!important;transform:none!important;animation:none!important;transition:none!important;height:auto!important;overflow:visible!important;padding:0!important;margin:0!important;max-width:none!important;break-before:page}
google-codelab-step.print-first{break-before:auto}
#print-title{color:#1a73e8;font:700 28px/1.4 Roboto,sans-serif;border-bottom:2px solid #1e3a8a55;padding:0 0 12px;margin:0 0 20px}
.instructions{height:auto!important;overflow:visible!important;max-width:none!important;width:auto!important;margin:0!important;padding:24px 24px 6px!important;box-sizing:border-box;border:1px solid #e2e8f0;box-shadow:0 1px 3px rgba(0,0,0,.2);color:#0f172a}
.instructions .inner{padding:0!important;margin:0!important;height:auto!important;max-width:none!important;overflow:visible!important}
.instructions .inner>*:last-child,.instructions li:last-child{margin-bottom:0!important}
.instructions h2,.instructions h3,.instructions h4{break-after:avoid}
.instructions p,.instructions li,.instructions td{font-size:14px!important;line-height:%(lh)s!important}
.instructions table{width:100%%!important;margin:12px 0!important;border-collapse:collapse}
.instructions td{border:1px solid #cbd5e1!important;padding:8px 12px!important}
.instructions td p{margin:0!important}
.instructions tr,.instructions img{break-inside:avoid}
.instructions img{max-width:100%%!important;height:auto!important;box-shadow:none!important}
.image-container{margin:12px 0!important}
.instructions code{background:#e2e8f0;color:#0f172a;font-family:"Liberation Mono","Roboto Mono",monospace!important;font-size:12px!important;padding:2px 6px;border-radius:4px}
.codelab-code-wrapper{border:0!important;border-radius:6px!important;margin:12px 0!important;box-shadow:none!important;overflow:hidden!important;break-inside:avoid}
.codelab-code-wrapper.long{break-inside:auto}
.codelab-code-wrapper .codelab-code-header{padding:4px 16px!important}
.instructions pre{margin:0!important;padding:12px 16px!important;border-radius:0!important;overflow:visible!important}
.instructions pre code{background:none!important;color:inherit;padding:0!important;white-space:pre-wrap!important;word-break:break-all!important;line-height:1.5!important;display:block}
.codelab-callout{break-inside:avoid;margin:14px 0!important;box-shadow:none!important}
.codelab-callout .callout-body{font-size:14px!important;line-height:1.7!important}
a{color:#1a73e8!important;text-decoration:underline}
"""

# 等 codelab 元件與主題都套用後,再整理成可列印的版面
JS = """
(function prepare(){
  const steps=[...document.querySelectorAll('google-codelab-step')];
  const ready=steps.length&&steps.every(s=>s.querySelector('.instructions'))
    &&(!document.querySelector('pre')||document.querySelector('.codelab-code-wrapper'));
  if(!ready){setTimeout(prepare,100);return}
  steps[0].classList.add('print-first');
  const title=document.createElement('div');title.id='print-title';title.textContent=document.title;
  steps[0].parentNode.insertBefore(title,steps[0]);
  document.querySelectorAll('.codelab-code-wrapper').forEach(w=>{
    if(w.querySelector('pre').textContent.split('\\n').length>%d)w.classList.add('long')});
})();
""" % LONG_CODE_LINES


class Handler(http.server.SimpleHTTPRequestHandler):
    """提供 generated/ 的檔案;網址帶 ?lh=<行距> 的頁面會注入列印用的樣式。原始檔不會被修改。"""

    def do_GET(self):
        path, _, query = self.path.partition("?")
        m = re.fullmatch(r"lh=([\d.]+)", query)
        if not m:
            return super().do_GET()
        page = Path(self.translate_path(path)).read_text(encoding="utf-8")
        title = html.unescape(re.search(r"<title>(.*?)</title>", page, re.S).group(1)).strip()
        css = CSS % {
            "header": HEADER,
            "footer": FOOTER,
            "title": title.replace("\\", "\\\\").replace('"', '\\"').replace("<", "\\3c "),
            "lh": m.group(1),
        }
        body = page.replace("</body>", f"<style>{css}</style><script>{JS}</script></body>").encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args):
        pass


def find_chrome():
    names = [os.environ.get("CHROME"), "google-chrome", "google-chrome-stable", "chromium", "chromium-browser"]
    for name in filter(None, names):
        if shutil.which(name):
            return shutil.which(name)
    sys.exit("找不到 Chrome,請安裝或用環境變數 CHROME 指定路徑")


def blank_pages(pdf):
    """回傳幾乎沒有內容(空白或只剩一兩行)的頁碼,不計頁首、頁尾與外框。"""
    data = subprocess.run(["pdftoppm", "-r", "36", "-gray", str(pdf)], check=True, capture_output=True).stdout
    blanks, pos, page = [], 0, 0
    while pos < len(data):
        head = re.compile(rb"P5\s+(\d+)\s+(\d+)\s+255\s").match(data, pos)
        w, h = int(head.group(1)), int(head.group(2))
        pix = data[head.end():head.end() + w * h]
        pos, page = head.end() + w * h, page + 1
        x0, x1 = int(w * .1), int(w * .9)
        rows = range(int(h * .085), int(h * .92))
        ink = sum(p < 200 for y in rows for p in pix[y * w + x0:y * w + x1])
        if ink < 0.005 * len(rows) * (x1 - x0):
            blanks.append(page)
    return blanks


def render(chrome, port, lesson, dest):
    for lh in LINE_HEIGHTS:
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as profile:
            subprocess.run(
                [chrome, "--headless", "--disable-gpu", "--no-first-run", f"--user-data-dir={profile}",
                 "--host-resolver-rules=MAP *.google-analytics.com ~NOTFOUND,MAP *.googletagmanager.com ~NOTFOUND,"
                 "MAP support.google.com ~NOTFOUND",
                 "--virtual-time-budget=15000", "--no-pdf-header-footer", f"--print-to-pdf={dest}",
                 f"http://127.0.0.1:{port}/{lesson}/index.html?lh={lh}"],
                check=True, capture_output=True, timeout=90)
        blanks = blank_pages(dest)
        if not blanks:
            break
    note = f"  ⚠️ 仍有近乎空白的頁:{blanks}" if blanks else ("" if lh == LINE_HEIGHTS[0] else f"  (行距 {lh})")
    print(f"ok\t{dest.name}{note}", flush=True)


def main():
    lessons = {p.name.split("-")[1]: p.name for p in sorted(GENERATED.glob("openchoreo-[0-9][0-9]-*"))}
    wanted = [a.zfill(2) for a in sys.argv[1:]] or list(lessons)
    unknown = [n for n in wanted if n not in lessons]
    if unknown:
        sys.exit(f"沒有這些課程:{', '.join(unknown)}(可用:{', '.join(lessons)})")
    for tool in ("pdfunite", "pdftoppm"):
        if not shutil.which(tool):
            sys.exit(f"找不到 {tool},請安裝 poppler-utils")
    chrome = find_chrome()
    OUT.mkdir(exist_ok=True)

    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), functools.partial(Handler, directory=str(GENERATED)))
    threading.Thread(target=server.serve_forever, daemon=True).start()
    with tempfile.TemporaryDirectory() as tmp, ThreadPoolExecutor(4) as pool:
        # 先輸出到暫存目錄,全部成功才放進 pdf/
        jobs = [(lessons[n], Path(tmp) / f"{n}-{lessons[n]}.pdf") for n in wanted]
        list(pool.map(lambda j: render(chrome, server.server_port, *j), jobs))
        for _, pdf in jobs:
            shutil.copyfile(pdf, OUT / pdf.name)
    server.shutdown()

    parts = [OUT / f"{n}-{name}.pdf" for n, name in lessons.items()]
    missing = [p.name for p in parts if not p.exists()]
    if missing:
        print(f"略過合輯,缺少:{', '.join(missing)}")
        return
    subprocess.run(["pdfunite", *map(str, parts), str(OUT / FULL)], check=True)
    print(f"ok\t{FULL}")


if __name__ == "__main__":
    main()

"""경매장 화면에서 뽑은 판매 완료 행을 받아 jsonl 파일에 붙인다(127.0.0.1 전용, 경매장 페이지에서 온 요청만).

    python tools/auction_sold_receiver.py <받을 파일.jsonl>
"""
import json
import pathlib
import sys
from http.server import BaseHTTPRequestHandler, HTTPServer
OUT = sys.argv[1]
ORIGIN = "https://auction.maplestory.nexon.com"
SELF = "http://127.0.0.1:8765"
PAGE = """<!doctype html><meta charset="utf-8"><title>auction sold receiver</title><body>받는 중 <span id="n">0</span>줄<script>
let total = 0;
addEventListener("message", async (e) => {
  if (e.origin !== "%s") return;
  const r = await fetch("/", { method: "POST", headers: { "content-type": "application/json" }, body: JSON.stringify(e.data) });
  total += +(await r.text()); document.getElementById("n").textContent = total;
  e.source.postMessage({ ack: e.data.id, total }, e.origin);
});
if (opener) fetch("/collector.js").then(r => r.text()).then(code => opener.postMessage({ ready: true, code }, "%s"));
</script>""" % (ORIGIN, ORIGIN)
class H(BaseHTTPRequestHandler):
    def _cors(self):
        self.send_header("Access-Control-Allow-Origin", ORIGIN)
        self.send_header("Access-Control-Allow-Methods", "POST, OPTIONS")
        self.send_header("Access-Control-Allow-Headers", "content-type")
        self.send_header("Access-Control-Allow-Private-Network", "true")
    def do_OPTIONS(self):
        self.send_response(204); self._cors(); self.end_headers()
    def do_GET(self):
        if self.path == "/collector.js":  # 수집기 코드를 경매장 탭에 넘겨 주려고(붙여 넣지 않아도 되게)
            body = (pathlib.Path(__file__).parent / "auction_sold_collector.js").read_bytes()
            self.send_response(200); self.send_header("Content-Type", "text/javascript; charset=utf-8")
            self.send_header("Content-Length", str(len(body))); self.end_headers(); self.wfile.write(body); return
        # 경매장 페이지는 127.0.0.1로 직접 보낼 수 없다(브라우저가 막는다) — 이 쪽을 새 창으로 열어 postMessage로 받는다
        body = PAGE.encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_POST(self):
        if self.headers.get("Origin") not in (ORIGIN, SELF):
            self.send_response(403); self.end_headers(); return
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        with open(OUT, "a", encoding="utf-8") as f:
            for r in body["rows"]:
                f.write(json.dumps({**r, "q": body.get("q")}, ensure_ascii=False) + "\n")
        self.send_response(200); self._cors(); self.end_headers(); self.wfile.write(str(len(body["rows"])).encode())
    def log_message(self, *a): pass
HTTPServer(("127.0.0.1", 8765), H).serve_forever()

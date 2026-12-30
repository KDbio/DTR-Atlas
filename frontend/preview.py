"""Independent, read-only React preview with exact GET fixtures and a five-minute lifetime."""
import json,mimetypes,time
from http.server import BaseHTTPRequestHandler,HTTPServer
from urllib.parse import urlsplit
from build import build,OUT,HERE

class Preview(BaseHTTPRequestHandler):
    timeout=2
    def do_GET(self):
        path=urlsplit(self.path).path
        if self.headers.get("Host")!=self.server.address:
            return self.send_error(403)
        code=200
        if path.startswith("/api/"):
            item=self.server.examples.get("GET "+self.path)
            if not item or "/admin/" in path:
                code=404
                data={"error":"静态预览仅提供示例请求。完整功能请运行 bash start.sh"}
            else:
                data=item["response"]
            mime="application/json"
            raw=json.dumps(data,ensure_ascii=False).encode()
        elif path in ("/web/app.js","/web/style.css"):
            raw=(OUT/path[5:]).read_bytes()
            mime=mimetypes.guess_type(path)[0]
        elif path.startswith("/web/"):
            return self.send_error(404)
        else:
            raw=(OUT/"index.html").read_bytes().replace(b"<body>",'<body><div style="padding:10px;text-align:center;background:#fff1bf">离线示例 · 仅供界面预览 · 完整查询请运行 bash start.sh</div>'.encode())
            mime="text/html"
        self.send_response(code)
        self.send_header("Content-Type",mime+"; charset=utf-8")
        self.send_header("Content-Length",str(len(raw)))
        self.send_header("Cache-Control","no-store")
        self.end_headers()
        self.wfile.write(raw)

if __name__=="__main__":
    build()
    with HTTPServer(("127.0.0.1",0),Preview) as srv:
        srv.examples=json.loads((HERE.parent/"docs/api-examples.json").read_text())
        srv.address="127.0.0.1:"+str(srv.server_port)
        srv.timeout=.3
        print("http://"+srv.address+"  静态示例，5 分钟自动关闭",flush=True)
        end=time.monotonic()+300
        try:
            while time.monotonic()<end:srv.handle_request()
        except KeyboardInterrupt:pass

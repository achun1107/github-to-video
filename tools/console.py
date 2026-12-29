# -*- coding: utf-8 -*-
"""github-to-video 操作台：本地网页界面，点按钮出片。

  python tools/console.py            # 起服务，浏览器开 http://127.0.0.1:8787
  python tools/console.py --port 9000 --root D:\\DSH\\achun

做的事：
  - 列出已有工程（按时间倒序），显示每条是否已出片
  - 点「出片」→ 后台跑 make-video.mjs，日志实时推到页面
  - 出片后自动抽 4 帧给页面预览
  - 提供 mp4 在线播放与下载
"""
import json
import os
import re
import subprocess
import sys
import threading
import time
import uuid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

SRC = Path(__file__).resolve().parent.parent
WORK = Path.home() / "gtv-jobs"

JOBS = {}          # id -> {status, log, ...}
LOCK = threading.Lock()


def opt(name, default):
    return sys.argv[sys.argv.index(name) + 1] if name in sys.argv else default


ROOT = Path(opt("--root", str(SRC.parent))).resolve()
PORT = int(opt("--port", 8787))


# ---------------------------------------------------------------- 任务
class Job:
    def __init__(self, repo, out, jobs):
        self.id = uuid.uuid4().hex[:12]
        self.repo = repo
        self.out = out
        self.jobs = jobs
        self.status = "queued"
        self.log = []
        self.started = time.time()
        self.ended = None
        self.final = None
        self.frames = []
        self.error = None

    def run(self):
        self.status = "running"
        try:
            self._exec()
        except Exception as e:
            self.status = "failed"
            self.error = str(e)
            self._say(f"[错误] {e}")
        finally:
            self.ended = time.time()
            if self.status == "running":
                self.status = "failed"
                self.error = self.error or "未知失败"

    def _say(self, line):
        self.log.append(line.rstrip())
        if len(self.log) > 4000:
            self.log = self.log[-3000:]

    def _exec(self):
        out = Path(self.out)
        out.mkdir(parents=True, exist_ok=True)
        cmd = ["node", str(SRC / "tools/make-video.mjs"),
               "--repo", self.repo, "--out", str(out), "--jobs", self.jobs]
        self._say("$ " + " ".join(cmd))
        env = dict(os.environ, PYTHONIOENCODING="utf-8")
        p = subprocess.Popen(cmd, cwd=str(SRC), env=env,
                             stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                             text=True, encoding="utf-8", errors="replace",
                             bufsize=1)
        for line in p.stdout:
            self._say(line)
        p.wait()
        if p.returncode != 0:
            # make-video 退出码 3 = 拉仓库失败（网络/代理/私有仓库），日志里已有人话归因。
            # 这里只保留归因行，别把整屏 node 栈顶到页面上，用户看不懂也不需要。
            if p.returncode == 3:
                why = [l.strip() for l in self.log if l.startswith("  原因：")]
                raise RuntimeError((why[0][3:].strip() if why else "拉取仓库失败，详见日志"))
            raise RuntimeError(f"make-video 退出码 {p.returncode}")

        final = out / "renders/final.mp4"
        if not final.exists():
            raise RuntimeError("渲染完成但没找到 renders/final.mp4")
        self.final = str(final)
        self._probe(final)
        self._grab_frames(final, out)
        self.status = "done"
        self._say(f"[完成] {final}")

    def _probe(self, final):
        try:
            r = subprocess.run(
                ["ffprobe", "-v", "error", "-show_entries",
                 "format=duration,size:stream=codec_type,codec_name,width,height,r_frame_rate,sample_rate,channels",
                 "-of", "json", str(final)],
                capture_output=True, text=True, encoding="utf-8", errors="replace")
            self.probe = json.loads(r.stdout or "{}")
        except Exception:
            self.probe = {}

    def _grab_frames(self, final, out):
        """抽 4 帧给页面预览：开场 / 数字卡 / clone 卡 / 结论卡。"""
        shot_dir = out / "review"
        shot_dir.mkdir(exist_ok=True)
        self.frames = []
        for t in (3.38, 5.62, 10.0, 13.5):
            p = shot_dir / f"web_{t}.png"
            try:
                subprocess.run(
                    ["ffmpeg", "-v", "error", "-y", "-ss", str(t),
                     "-i", str(final), "-frames:v", "1", str(p)],
                    capture_output=True, timeout=60)
                if p.exists():
                    self.frames.append(str(p))
            except Exception:
                pass

    def to_dict(self, full=False):
        d = {
            "id": self.id, "repo": self.repo, "out": self.out,
            "status": self.status, "error": self.error,
            "final": self.final, "frames": self.frames,
            "started": self.started, "ended": self.ended,
            "probe": getattr(self, "probe", {}),
        }
        if full:
            d["log"] = self.log
        else:
            d["log"] = self.log[-40:]
        return d


def find_projects():
    """扫 ROOT 下的工程：有 content.json 的目录。"""
    items = []
    def safe_mtime(p):
        try:
            return p.stat().st_mtime
        except OSError:
            return 0

    for d in sorted(ROOT.glob("*"), key=safe_mtime, reverse=True):
        if not d.is_dir():
            continue
        try:
            if not (d / "content.json").exists():
                continue
        except OSError:
            # 断掉的 junction / 无权限目录，跳过
            continue
        final = d / "renders/final.mp4"
        mtime = safe_mtime(final) if final.exists() else safe_mtime(d)
        frames = []
        rv = d / "review"
        if rv.is_dir():
            frames = sorted(str(p) for p in rv.glob("web_*.png"))
        items.append({
            "name": d.name,
            "path": str(d),
            "done": final.exists(),
            "final": str(final) if final.exists() else None,
            "mtime": mtime,
            "frames": frames,
        })
    return items


def _sys_proxy():
    """读 Windows 系统代理（和 make-video.mjs 的 gitProxyArgs 同口径）。"""
    for k in ("GIT_PROXY", "https_proxy", "HTTPS_PROXY", "http_proxy", "HTTP_PROXY"):
        if os.environ.get(k):
            return os.environ[k]
    if os.name != "nt":
        return ""
    try:
        r = subprocess.run(
            ["reg", "query", r"HKCU\Software\Microsoft\Windows\CurrentVersion\Internet Settings",
             "/v", "ProxyServer"],
            capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=10)
        m = re.search(r"ProxyServer\s+REG_SZ\s+(\S+)", r.stdout or "")
        if not m:
            return ""
        v = m.group(1)
        hp = [s for s in v.split(";") if s.startswith("https=")]
        if hp:
            v = hp[0][6:]
        return v if re.match(r"^\w+://", v) else "http://" + v
    except Exception:
        return ""


def net_check():
    """网络自检：分段定位「拉不下来」卡在哪一段。
    返回每步 {ok, ms, note}，前端直接逐条展示，用户自己就能判断是代理、DNS 还是 GitHub 的问题。"""
    proxy = _sys_proxy()
    steps = []

    def timed(name, fn):
        t0 = time.time()
        try:
            ok, note = fn()
        except Exception as e:
            ok, note = False, f"{type(e).__name__}: {e}"
        steps.append({"name": name, "ok": bool(ok), "ms": int((time.time() - t0) * 1000), "note": note})
        return ok

    timed("系统代理", lambda: ((True, proxy) if proxy else (True, "未配置，走直连")))

    def _dns():
        import socket
        ip = socket.gethostbyname("github.com")
        return True, f"github.com → {ip}"
    timed("DNS 解析", _dns)

    def _tcp():
        import socket
        s = socket.create_connection(("github.com", 443), timeout=8)
        s.close()
        return True, "github.com:443 可连"
    timed("TCP 直连 github.com:443", _tcp)

    def _git_ls():
        args = ["git"]
        if proxy:
            args += ["-c", f"http.proxy={proxy}", "-c", f"https.proxy={proxy}"]
        args += ["-c", "credential.helper=", "ls-remote", "--heads",
                 "https://github.com/achun1107/github-to-video"]
        r = subprocess.run(args, capture_output=True, text=True, encoding="utf-8",
                           errors="replace", timeout=40,
                           env=dict(os.environ, GIT_TERMINAL_PROMPT="0"))
        if r.returncode == 0 and "refs/heads" in (r.stdout or ""):
            return True, "git 可拉取（经代理）" if proxy else "git 可拉取（直连）"
        err = (r.stderr or r.stdout or "").strip().splitlines()
        return False, err[-1] if err else f"exit {r.returncode}"
    timed("git ls-remote", _git_ls)

    def _api():
        args = ["curl.exe", "-sS", "--ssl-no-revoke", "--max-time", "20",
                "-H", "User-Agent: github-to-video",
                "https://api.github.com/repos/achun1107/github-to-video"]
        if proxy:
            args[1:1] = ["-x", proxy]
        else:
            args[1:1] = ["--noproxy", "*"]
        r = subprocess.run(args, capture_output=True, text=True, encoding="utf-8",
                           errors="replace", timeout=30)
        if r.returncode == 0 and '"stargazers_count"' in (r.stdout or ""):
            return True, "GitHub API 可达"
        return False, (r.stderr or "").strip().splitlines()[-1] if (r.stderr or "").strip() else f"exit {r.returncode}"
    timed("GitHub API", _api)

    return {"proxy": proxy, "steps": steps,
            "ok": all(s["ok"] for s in steps if s["name"] != "TCP 直连 github.com:443")}


# ---------------------------------------------------------------- HTTP
class Handler(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def _json(self, obj, code=200):
        b = json.dumps(obj, ensure_ascii=False).encode("utf-8")
        try:
            self.send_response(code)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(b)))
            self.end_headers()
            self.wfile.write(b)
        except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError):
            pass

    def _file(self, path, ctype):
        try:
            b = Path(path).read_bytes()
        except Exception:
            self.send_response(404)
            self.end_headers()
            return
        self.send_response(200)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(b)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(b)

    def _video(self, path, download=False):
        """带 Range 的视频响应。浏览器 <video> 靠 Range 请求做拖动和预加载，
        只给 200 全量响应时 Chrome 会先缓冲整段才显示首帧（表现为黑屏）。"""
        fp = Path(path)
        try:
            size = fp.stat().st_size
        except OSError:
            self.send_response(404)
            self.end_headers()
            return

        if download:
            # <a download> 在带查询参数的同源 URL 上会被 Chrome 忽略 download 属性，
            # 必须由服务端用 Content-Disposition 给文件名，否则存成 video.txt。
            try:
                b = fp.read_bytes()
            except OSError:
                self.send_response(404)
                self.end_headers()
                return
            fname = fp.parent.parent.name + ".mp4"   # <工程>/renders/final.mp4 → 工程名
            from urllib.parse import quote
            self.send_response(200)
            self.send_header("Content-Type", "application/octet-stream")
            self.send_header("Content-Length", str(len(b)))
            self.send_header("Content-Disposition",
                             f"attachment; filename=\"{fname}\"; filename*=UTF-8''{quote(fname)}")
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            try:
                self.wfile.write(b)
            except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError):
                pass
            return

        rng = self.headers.get("Range")
        start, end = 0, size - 1
        status = 200
        if rng and rng.startswith("bytes="):
            spec = rng[6:].split("-")[0]
            if spec:
                start = int(spec)
                status = 206
        length = end - start + 1

        self.send_response(status)
        self.send_header("Content-Type", "video/mp4")
        self.send_header("Content-Length", str(length))
        self.send_header("Accept-Ranges", "bytes")
        self.send_header("Cache-Control", "no-store")
        if status == 206:
            self.send_header("Content-Range", f"bytes {start}-{end}/{size}")
        self.end_headers()

        try:
            with open(fp, "rb") as f:
                f.seek(start)
                remain = length
                while remain > 0:
                    chunk = f.read(min(1 << 20, remain))
                    if not chunk:
                        break
                    try:
                        self.wfile.write(chunk)
                    except (BrokenPipeError, ConnectionResetError):
                        return
                    remain -= len(chunk)
        except OSError:
            return

    def do_GET(self):
        u = urlparse(self.path)
        q = parse_qs(u.query)
        p = u.path

        try:
            return self._route_get(p, q)
        except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError):
            # 前端 1.2s 轮询，页面切换/刷新时客户端会主动断开，属正常情况
            return
        except Exception as e:
            # 不能让异常变成静默 404，否则排查时毫无线索
            import traceback
            traceback.print_exc()
            return self._json({"error": f"{type(e).__name__}: {e}"}, 500)

    def _route_get(self, p, q):
        if p == "/" or p == "/index.html":
            return self._file(SRC / "tools/console.html", "text/html; charset=utf-8")

        if p == "/api/projects":
            return self._json({"projects": find_projects(), "root": str(ROOT)})

        if p == "/api/netcheck":
            return self._json(net_check())

        if p == "/api/jobs":
            full = q.get("full", ["0"])[0] == "1"
            with LOCK:
                return self._json([j.to_dict(full) for j in JOBS.values()])

        if p == "/api/frame":
            f = q.get("p", [""])[0]
            fp = Path(f).resolve()
            if not str(fp).startswith(str(ROOT)) and not str(fp).startswith(str(WORK)):
                return self._json({"error": "路径不在允许范围内"}, 403)
            return self._file(fp, "image/png")

        if p == "/api/video":
            f = q.get("p", [""])[0]
            fp = Path(f).resolve()
            if not str(fp).startswith(str(ROOT)) and not str(fp).startswith(str(WORK)):
                return self._json({"error": "路径不在允许范围内"}, 403)
            return self._video(fp, download=q.get("dl", ["0"])[0] == "1")

        self.send_response(404)
        self.end_headers()

    def do_POST(self):
        u = urlparse(self.path)
        if u.path == "/api/netcheck":
            n = int(self.headers.get("Content-Length", 0))
            self.rfile.read(n)
            return self._json(net_check())

        if u.path != "/api/run":
            self.send_response(404)
            self.end_headers()
            return
        n = int(self.headers.get("Content-Length", 0))
        try:
            body = json.loads(self.rfile.read(n) or b"{}")
        except Exception:
            return self._json({"error": "请求体不是合法 JSON"}, 400)

        repo = (body.get("repo") or "").strip()
        jobs = str(body.get("jobs", "4"))
        name = (body.get("name") or "").strip()
        if not repo:
            return self._json({"error": "仓库地址不能为空"}, 400)
        if not name:
            name = repo.rstrip("/").split("/")[-1].replace(".git", "")
        name = "".join(c for c in name if c.isalnum() or c in "-_.")
        if not name:
            return self._json({"error": "工程名不合法"}, 400)

        out = ROOT / name
        job = Job(repo, str(out), jobs)
        with LOCK:
            JOBS[job.id] = job
        threading.Thread(target=job.run, daemon=True).start()
        return self._json(job.to_dict(), 201)


def main():
    WORK.mkdir(parents=True, exist_ok=True)
    if not ROOT.exists():
        ROOT.mkdir(parents=True, exist_ok=True)
    try:
        srv = ThreadingHTTPServer(("127.0.0.1", PORT), Handler)
    except OSError as e:
        # 端口被占时必须明确报错，不能静默退出（否则会以为起成功了）
        sys.exit(f"端口 {PORT} 被占用：{e}\n换一个：python tools/console.py --port 8899")
    print(f"操作台已启动：http://127.0.0.1:{PORT}")
    print(f"工程目录：{ROOT}")
    print("Ctrl+C 结束")
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()

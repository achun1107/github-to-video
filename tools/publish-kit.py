# -*- coding: utf-8 -*-
"""生成单条工程发布包：设计好的钩子帧封面 + 平台粘贴用三行文案。

  python tools/publish-kit.py --proj D:/DSH/achun/gtv-ops3
  python tools/publish-kit.py --proj D:/DSH/achun/gtv-high --cover-at 0.5

输出 <proj>/publish/cover.jpg 和 <proj>/publish/copy.txt。
封面 1080×1920，默认从 final.mp4 的 0.5 秒钩子卡抽帧，不再二次叠字；
文案刻意保持三行，便于平台逐框粘贴。
"""
import argparse
import json
import re
import subprocess
import sys
from datetime import date
from pathlib import Path

SRC = Path(__file__).resolve().parent.parent
FONT = SRC / "engine/fonts/NotoSansSC-VF.ttf"
NOW = date.today()


def first_sentence(text):
    return re.split(r"[。.!！?？\n]", str(text or ""), maxsplit=1)[0].strip()


def run(args, cwd=None):
    return subprocess.run(args, capture_output=True, text=True, encoding="utf-8",
                          errors="replace", cwd=cwd)


def duration(path):
    result = run(["ffprobe", "-v", "error", "-show_entries", "format=duration",
                  "-of", "default=nw=1:nk=1", str(path)])
    try:
        return float(result.stdout.strip())
    except ValueError:
        return 0.0


def visual_width(text):
    return sum(1 if re.match(r"[\u2e80-\u9fff\uf900-\ufaff\uff00-\uffef]", ch) else 0.56
               for ch in text)


def human_count(value):
    number = int(value or 0)
    if number >= 10000:
        return f"{number / 10000:.1f} 万"
    if number >= 1000:
        return f"{number / 1000:.1f} 千"
    return str(number)


def fit(text, limit=24):
    """标题限宽：中文按 1，拉丁/数字按 0.56，避免 ffmpeg 只按字符数截断。"""
    words = text.split()
    fitted = []
    width = 0
    for word in words:
        need = visual_width(word) if width == 0 else visual_width(word) + 1
        if width + need > limit:
            break
        fitted.append(word)
        width += need
    return " ".join(fitted) if fitted else text[:limit]


def pick_hook(meta):
    """与 make-video.mjs 的 pickHook 同口径的兜底实现；meta.hook 优先。"""
    stored = meta.get("hook")
    if isinstance(stored, (list, tuple)) and stored:
        return str(stored[0] or "开源项目值得看"), str(stored[1] if len(stored) > 1 else "GitHub 可直接看")
    if isinstance(stored, str) and stored.strip():
        return stored.strip(), "GitHub 可直接看"

    stars = int(meta.get("stars") or 0)
    topics = " ".join(meta.get("topics") or []).lower()
    language = str(meta.get("lang") or "")
    nouns = {"Python": "脚本", "TypeScript": "前端", "JavaScript": "前端", "Rust": "系统",
             "C": "底层", "C++": "底层", "Swift": "iOS", "Kotlin": "安卓", "Go": "后端"}
    kind = nouns.get(language, "开源")
    if stars < 100:
        first = first_sentence(meta.get("desc"))
        if 6 <= len(first) <= 16:
            return first, "刚上线，值得关注"
        topic_map = [["short-video", "短视频工具"], ["video", "视频工具"], ["game", "游戏"],
                     ["cli", "命令行工具"], ["automation", "自动化工具"], ["ai-agent", "AI 工具"],
                     ["agent", "AI 工具"], ["llm", "大模型工具"], ["ai", "AI 工具"]]
        used = topics.split()
        hit = next((label for key, label in topic_map if key in used), None)
        return hit or f"{kind}圈新出的一个小工具", "刚上线，值得关注"
    if stars < 1000:
        if re.search(r"ai|llm|agent|gpt", topics):
            return "小众但好用的 AI 项目", "被低估的宝藏仓库"
        if re.search(r"cli|tool|terminal", topics):
            return "被低估的命令行神器", "用过的都说省事"
        return f"{kind}圈被低估的宝藏项目", "小众但好用"
    if stars < 10000:
        return f"{kind}圈这个项目不简单", "现在看正是时候"
    return f"{kind}界最狠的那一个来了", "现在看正是时候"


def age_line(created):
    try:
        value = date.fromisoformat(str(created)[:10])
        days = max(0, (NOW - value).days)
    except ValueError:
        return ""
    if days <= 35:
        return f"上线 {days} 天"
    if days < 365:
        return f"上线 {max(1, days // 30)} 个月"
    return f"上线 {max(1, days // 365)} 年"


def describe(meta, hook, sub):
    name = str(meta.get("name") or "repo")
    language = str(meta.get("lang") or "").strip()
    desc = first_sentence(meta.get("desc"))
    what = desc if desc and desc != name else "开源项目"
    if len(what) > 42:
        what = what[:39].rstrip() + "…"

    # 标题固定保留话题标签和完整仓库名：平台搜索能命中仓库，钩子则由封面承担。
    topic_words = " ".join(meta.get("topics") or []).lower().split()
    topic_map = [["short-video", "短视频工具"], ["video", "视频工具"], ["game", "游戏"],
                 ["cli", "命令行工具"], ["automation", "自动化工具"], ["ai-agent", "AI 工具"],
                 ["agent", "AI 工具"], ["llm", "大模型工具"], ["ai", "AI 工具"],
                 ["editor", "编辑器"], ["frontend", "前端"], ["ui", "界面"]]
    topic_label = next((label for key, label in topic_map if key in topic_words),
                       language or "开源")
    title = fit(f"#{topic_label.replace(' ', '')} {name}", 24)

    age = age_line(meta.get("created"))
    if "前面这个数" in sub:
        stars = human_count(meta.get("stars"))
        reason = f"{age}，GitHub 上 {stars} Star" if age else f"GitHub 上 {stars} Star"
    elif not age:
        reason = sub
    elif "上线" in sub and age[3:] in sub:
        reason = sub
    elif "上线" in sub:
        reason = f"{sub}（{age}）"
    else:
        reason = f"{sub}，{age}"
    subject = f"它是开源的 {language} 项目" if language else "它是一个开源项目"
    # 「核心是」后接英文要空格、接中文不要：中文之间塞空格读起来是断句错误。
    gap = "" if what[:1] and re.match(r"[\u2e80-\u9fff]", what[0]) else " "
    body = (f"{subject}，核心是{gap}{what}。"
            f"{reason}，现在打开 GitHub 就能读源码、clone 上手。")
    topics = [f"#{t.replace('-', '')}" for t in (meta.get("topics") or [])[:2] if t]
    tags = " ".join(["#开源", "#GitHub", f"#{language or '开源'}"] + topics[:2])
    return "\n".join([title, body, tags])


def make_cover(final, out, at):
    """封面 = 成片里信息量最大的那一帧，原样抽出来，不叠字不裁切。

    为什么是数字卡（默认 6.0s）而不是钩子卡（0.5s）：
    钩子卡只有一句大标题 + 一颗装饰星，当封面是空的——没仓名、没数字、没截图，
    观众刷到也不知道这是什么项目。数字卡那一帧是设计好的成品版式：
    仓库名 + Star/Fork/上线日期 + 一句话功能 + 仓库页截图，一屏说清「这是啥、多火」，
    本身就是最好的封面。成片里的字幕条在画面安全区内，直接保留即可（和正片一致）。

    不做 crop/scale：之前试过「裁掉底部字幕再 scale 回 1080×1920」，会把整帧
    纵向拉伸变形、右侧/底部留黑边，而且字幕条还裁不干净。原样抽帧最稳。

    左下角的时间码 00:06.000 是播放器元素，出现在封面上很业余。
    用「同一帧上另一块干净背景」盖上去，而不是画纯色块——背景有十字网格纹理，
    纯色块会留下一个肉眼可见的色差矩形（试过 drawbox，很明显）。
    """
    # 时间码在左下 (x 48..270, y 1836..1896)。用 delogo：它从边框外围插值填充，
    # 不是克隆一块贴上去，所以不会留下色差方块。试过 drawbox 纯色块（色差明显）、
    # 从别处裁背景贴上来（十字纹理对不齐、会撞卡片），都不如 delogo 干净。
    filters = (
        "delogo=x=44:y=1832:w=232:h=72"
    )
    result = run(["ffmpeg", "-hide_banner", "-loglevel", "error", "-y",
                  "-ss", f"{max(0, min(float(at), max(0, duration(final) - 0.05))):.3f}",
                  "-i", str(final), "-frames:v", "1", "-vf", filters, "-q:v", "2", str(out)],
                 cwd=out.parent)
    if result.returncode:
        raise RuntimeError(result.stderr.strip()[-600:] or "ffmpeg 生成封面失败")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--proj", required=True)
    parser.add_argument("--cover-at", type=float, default=6.0,
                        help="抽帧时间点（秒）。默认 6.0 = 数字卡，信息量最大的一帧")
    args = parser.parse_args()
    proj = Path(args.proj).expanduser().resolve()
    final = proj / "renders/final.mp4"
    if not final.exists():
        sys.exit(f"没有 {final}")
    try:
        meta = json.loads((proj / "meta.json").read_text(encoding="utf-8"))
    except FileNotFoundError as exc:
        sys.exit(f"缺少 meta.json：{exc}")

    hook, sub = pick_hook(meta)
    copy = describe(meta, hook, sub)
    publish = proj / "publish"
    publish.mkdir(exist_ok=True)
    make_cover(final, publish / "cover.jpg", args.cover_at)
    screenshot = proj / "assets/repo.png"
    content_file = proj / "content.json"
    if (screenshot.exists() and content_file.exists()
            and screenshot.stat().st_mtime < content_file.stat().st_mtime):
        print("警告：assets/repo.png 可能是旧素材（mtime 早于 content.json）；封面已避开截图帧。")
    (publish / "copy.txt").write_text(copy + "\n", encoding="utf-8")
    print(f"done {publish / 'cover.jpg'}")
    print(f"done {publish / 'copy.txt'}")


if __name__ == "__main__":
    main()

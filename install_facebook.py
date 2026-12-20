#!/usr/bin/env python3
"""
把 Facebook 功能接到现有的爆款雷达。用法:
    python3 install_facebook.py <爆款雷达项目文件夹> <Facebook 链接> [更多链接...] [--keep-all] [--ig-top N]

预设用课程原本的爆款公式,Instagram 那一步完全不动。下面两个是特别要求才用:
--keep-all:Facebook 抓到的全部入库,不筛选,并往回看三年。
--ig-top N:每个 IG 账号至少留 N 篇,并往回看三年。

先检查全部要改的地方,全部找得到才动手;有一个找不到就什么都不改。
可以重复跑。只改电脑上的文件,不会 commit 或 push。
"""

import os
import re
import shutil
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
TEAM = re.compile(r'^([ \t]*)<a class="btn" href="team\.html"', re.M)
NAV = '<a class="btn" href="facebook.html" target="_top" title="Facebook 竞争对手">Facebook</a>'
FETCH = re.compile(r"^([ \t]*)rows = fetch_posts\(.*\)[ \t]*$", re.M)
FILTER = 'rows = [r for r in rows if r.get("tracker") != "FB"]  # Facebook 帖子在 facebook.html'

SYNC_STEP = """- name: Sync Facebook pages
  continue-on-error: true
  env:
    DAYS_BACK: "365"
    APIFY_TOKEN: ${{ secrets.APIFY_TOKEN }}
    SUPABASE_URL: ${{ secrets.SUPABASE_URL }}
    SUPABASE_SERVICE_ROLE_KEY: ${{ secrets.SUPABASE_SERVICE_ROLE_KEY }}
  run: python sync_facebook.py"""


def stop(msg):
    sys.exit(f"停止,什么都没有改:{msg}")


def read(path):
    with open(path, encoding="utf-8", newline="") as f:
        return f.read()


def add_step(text, script, new_step, name):
    """在执行 script 的那一步后面插入新的一步,回传新内容。"""
    nl = "\r\n" if "\r\n" in text else "\n"
    lines = text.split(nl)
    hits = [i for i, l in enumerate(lines)
            if re.search(r"^\s*(- )?run: python3? " + re.escape(script) + r"\s*$", l)]
    if len(hits) != 1:
        stop(f"{name} 里「{script}」的步骤有 {len(hits)} 个,应该刚好 1 个。")
    start = hits[0]
    while start >= 0 and not re.match(r"^\s*- ", lines[start]):
        start -= 1
    if start < 0:
        stop(f"看不懂 {name} 的格式。")
    pad = re.match(r"^\s*", lines[start]).group()
    end = hits[0] + 1
    while end < len(lines) and lines[end].strip() and \
            len(lines[end]) - len(lines[end].lstrip()) > len(pad):
        end += 1
    body = new_step(lines[start:end], pad)
    return nl.join(lines[:end] + body + lines[end:])


def more_ig(text, top, name):
    """IG 那一步加几个设定(课程程序本来就支援),让帖子少的账号也留够数量。"""
    nl = "\r\n" if "\r\n" in text else "\n"
    lines = text.split(nl)
    run = [i for i, l in enumerate(lines) if re.search(r"run: python3? sync_content\.py\s*$", l)][0]
    env = next((i for i in range(run, -1, -1) if re.match(r"^\s*(- )?env:\s*$", lines[i])
                or (i < run and re.match(r"^\s*- ", lines[i]))), -1)
    if env < 0 or not re.match(r"^\s*(- )?env:\s*$", lines[env]):
        print(f"注意:{name} 的 IG 步骤没有 env,IG 设定没有改。")
        return text
    pad = re.match(r"^\s*", lines[env + 1]).group()
    step = nl.join(lines[env:run])
    add = [f'{pad}{k}: "{v}"' for k, v in (
        ("DAYS_BACK", 1095), ("RESULTS_LIMIT", 30), ("TOP_N_PER_COMP", top),
        ("MAX_PER_COMP", max(15, top))) if not re.search(rf"^\s*{k}:", step, re.M)]
    return nl.join(lines[:env + 1] + add + lines[env + 1:])


def build_step(step, pad):
    """复制产生 dashboard 那一步的 env,两页用一样的设定。"""
    env, inside, depth = [], False, 0
    for l in step:
        ind = len(l) - len(l.lstrip())
        if re.match(r"^\s*(- )?env:\s*$", l):
            inside, depth = True, ind + (2 if l.lstrip().startswith("- ") else 0)
            env.append(pad + "  env:")
        elif inside and ind > depth:
            env.append(l)
        else:
            inside = False
    return [pad + "- name: Build Facebook page", pad + "  continue-on-error: true", *env,
            pad + "  run: python generate_facebook_page.py"]


def main():
    if len(sys.argv) < 3:
        sys.exit(__doc__)
    repo, links = os.path.abspath(sys.argv[1]), sys.argv[2:]
    keep_all = "--keep-all" in links
    links = [l for l in links if l != "--keep-all"]
    ig_top = 0
    if "--ig-top" in links:
        i = links.index("--ig-top")
        ig_top = int(links[i + 1])
        del links[i:i + 2]
    flows = os.path.join(repo, ".github", "workflows")
    for f in ("sync_content.py", "generate_dashboard.py"):
        if not os.path.exists(os.path.join(repo, f)):
            stop(f"这个文件夹里没有 {f},不是爆款雷达项目。")
    if not os.path.isdir(flows):
        stop("找不到 .github/workflows。")

    sync_src = read(os.path.join(repo, "sync_content.py"))
    for need in ("def sb(path, method=", "def run_actor(token, actor_id, actor_input, label)",
                 "def to_rows(posts, followers_map, today)", "def parse_date(", "SUPABASE_URL =",
                 "RESULTS_LIMIT", "DAYS_BACK"):
        if need not in sync_src:
            stop(f"sync_content.py 版本不一样,没有「{need}」。")

    changes = {}

    path = os.path.join(repo, "generate_dashboard.py")
    dash = read(path)
    for need in ("OUT_PATH = ", "def main():", "def normalize(", "const byRec = {};",
                 "'https://www.instagram.com/p/' + pid + '/embed/'",
                 "https://www.instagram.com/${d.competitor}/"):
        if need not in dash:
            stop(f"generate_dashboard.py 版本不一样,没有「{need}」。")
    nl = "\r\n" if "\r\n" in dash else "\n"
    if NAV not in dash:
        if len(TEAM.findall(dash)) != 1:
            stop("generate_dashboard.py 里找不到顶部「工作台」按钮。")
        dash = TEAM.sub(lambda m: m.group(1) + NAV + nl + m.group(), dash)
    if FILTER not in dash:
        if len(FETCH.findall(dash)) != 1:
            stop("generate_dashboard.py 里找不到读取帖子的那一行。")
        dash = FETCH.sub(lambda m: m.group().rstrip() + nl + m.group(1) + FILTER, dash)
    changes[path] = dash

    ymls = {os.path.join(flows, n): read(os.path.join(flows, n))
            for n in sorted(os.listdir(flows)) if n.endswith((".yml", ".yaml"))}
    for script, mine, step, label in (
            ("sync_content.py", "sync_facebook.py",
             lambda s, pad: [pad + l for l in SYNC_STEP.split("\n")], "抓 Instagram"),
            ("generate_dashboard.py", "generate_facebook_page.py", build_step, "产生 dashboard")):
        hits = [p for p, t in ymls.items() if re.search(r"run: python3? " + re.escape(script), t)]
        if len(hits) != 1:
            stop(f"「{label}」的 workflow 有 {len(hits)} 个,应该刚好 1 个。")
        p = hits[0]
        if mine not in ymls[p]:
            ymls[p] = add_step(ymls[p], script, step, os.path.basename(p))
        if label == "产生 dashboard" and not re.search(r"git add (docs/?|\.|-A)\s*$", ymls[p], re.M):
            stop(f"{os.path.basename(p)} 不是用「git add docs/」发布,facebook.html 不会跟着上线。")
        if label == "抓 Instagram" and keep_all and "FB_KEEP_ALL" not in ymls[p]:
            at = ymls[p].index("- name: Sync Facebook pages")
            ymls[p] = ymls[p][:at] + re.sub(
                r'^([ \t]*)DAYS_BACK: "\d+"', r'\1DAYS_BACK: "1095"' + "\n" + r'\1FB_KEEP_ALL: "1"',
                ymls[p][at:], count=1, flags=re.M)
        if label == "抓 Instagram" and ig_top:
            ymls[p] = more_ig(ymls[p], ig_top, os.path.basename(p))
        changes[p] = ymls[p]

    # 认链接:跟 sync_facebook.py 用同一个判断
    ns = {"__name__": "kit"}
    src = read(os.path.join(HERE, "sync_facebook.py"))
    exec("import re, urllib.parse\n" + src[src.index("NOT_PAGES ="):src.index("def read_list")], ns)
    list_path = os.path.join(repo, "facebook_competitors.txt")
    old = read(list_path).splitlines() if os.path.exists(list_path) else [
        "# Facebook 竞争对手名单:一行一个。最多抓前 2 个(Apify 免费额度)"]
    names = [l.strip() for l in old if l.strip() and not l.startswith("#")]
    for link in links:
        s = ns["slug_of"](link)
        if not s:
            stop(f"认不出这个专页链接:{link}(分享链接要先打开,换成专页真正的网址)")
        if s not in names:
            names.append(s)
            old.append(s)
    changes[list_path] = "\n".join(old) + "\n"

    for p, text in changes.items():
        with open(p, "w", encoding="utf-8", newline="") as f:
            f.write(text)
    for f in ("sync_facebook.py", "generate_facebook_page.py", "undo_facebook.py"):
        shutil.copy(os.path.join(HERE, f), os.path.join(repo, f))
    shutil.copy(os.path.join(HERE, "undo_facebook.yml"), os.path.join(flows, "undo_facebook.yml"))
    print("安装成功。改了:" + ", ".join(os.path.relpath(p, repo) for p in changes))
    print("Facebook 名单:" + ", ".join(names))
    if len(names) > 2:
        print(f"注意:有 {len(names)} 个专页,只会抓前 2 个。")


if __name__ == "__main__":
    main()

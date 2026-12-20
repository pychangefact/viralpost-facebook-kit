#!/usr/bin/env python3
"""
爆款雷达加 Facebook:一个指令做完全部。

    python3 -X utf8 setup.py <Facebook 专页链接> [更多链接...]     安装,或加新的竞争对手
    python3 -X utf8 setup.py <新链接> --remove <旧链接>           换掉一个竞争对手
    python3 -X utf8 setup.py undo                                 还原成 Chalette 原版

可加 --repo 账号/项目名(自己有好几个爆款雷达时才需要)。
预设用课程原本的爆款公式。加 --keep-all 才会不筛选,尽量补到每个平台约 30 篇。
会做:登入检查 → 找项目 → 三层备份 → 安装 → 抓一次 → 等网页更新 → 检查。可以重复跑。
不会读取或印出任何 key;只用免费额度。
"""

import glob
import json
import os
import platform
import re
import shutil
import subprocess
import sys
import time
import zipfile

HERE = os.path.dirname(os.path.abspath(__file__))
HOME = os.path.expanduser("~")
WORK = os.path.join(HOME, ".viralpost-facebook")
DESK = os.path.join(HOME, "Desktop") if os.path.isdir(os.path.join(HOME, "Desktop")) else HOME
TAG, BACKUP = "chalette-original", "chalette-original-backup"
KIT_FILES = ["sync_facebook.py", "generate_facebook_page.py", "undo_facebook.py",
             "facebook_competitors.txt", ".github/workflows/undo_facebook.yml", "docs/facebook.html"]
TARGET = 30
MAX_PAGES = 2  # Apify 免费额度有限
GH = "gh"
LOG = []


class Stop(Exception):
    pass


def clean(text):
    text = re.sub(r"token=[^&\s]+", "token=***", str(text))
    return re.sub(r"(apify_api_|sb_secret_|gh[opsu]_|github_pat_|AIza|eyJ)[\w.\-]+", r"\1***", text)


def say(text):
    text = clean(text)
    LOG.append(text)
    print(text, flush=True)


def run(*cmd, cwd=None, ok=False):
    p = subprocess.run(cmd, cwd=cwd, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                       stderr=subprocess.PIPE, text=True, encoding="utf-8", errors="replace",
                       env={**os.environ, "GIT_TERMINAL_PROMPT": "0", "GH_PAGER": ""})
    if p.returncode and not ok:
        raise Stop(f"指令失败:{' '.join(cmd[:4])}\n{(p.stderr or p.stdout).strip()[-1500:]}")
    return p.stdout.strip() if not p.returncode else ""


def gh(*args, ok=False):
    return run(GH, *args, ok=ok)


def gh_json(*args):
    # 网络偶尔断一下不要紧,自己再试
    for wait in (5, 15, 30, 60):
        try:
            return json.loads(gh(*args) or "[]")
        except (Stop, ValueError):
            time.sleep(wait)
    return json.loads(gh(*args) or "[]")


# ---------- 1. 工具和登入 ----------

def get_gh():
    global GH
    found = shutil.which("gh") or next((p for p in (
        "/opt/homebrew/bin/gh", "/usr/local/bin/gh", os.path.join(WORK, "gh"),
        r"C:\Program Files\GitHub CLI\gh.exe") if os.path.exists(p)), None)
    if not found:
        if platform.system() != "Darwin":
            raise Stop("这台电脑没有 GitHub CLI。Windows 请先跑:winget install --id GitHub.cli")
        say("没有 GitHub 工具,正在从 GitHub 官方下载(免费,不用密码)...")
        arch = "arm64" if "arm64" in (platform.machine() + platform.version()).lower() else "amd64"
        base = "https://github.com/cli/cli/releases"
        tag = run("curl", "-fsSLI", "-o", os.devnull, "-w", "%{url_effective}",
                  base + "/latest").rsplit("/", 1)[-1]
        name = f"gh_{tag.lstrip('v')}_macOS_{arch}.zip"
        zpath = os.path.join(WORK, name)
        run("curl", "-fsSL", "-o", zpath, f"{base}/download/{tag}/{name}")
        sums = run("curl", "-fsSL", f"{base}/download/{tag}/gh_{tag.lstrip('v')}_checksums.txt")
        digest = run("shasum", "-a", "256", zpath).split()[0]
        if f"{digest}  {name}" not in sums:
            os.remove(zpath)
            raise Stop("下载的 GitHub 工具核对不通过,已删掉。请再跑一次。")
        found = os.path.join(WORK, "gh")
        with zipfile.ZipFile(zpath) as z:
            src = next(n for n in z.namelist() if n.endswith("/bin/gh"))
            with open(found, "wb") as f:
                f.write(z.read(src))
        os.chmod(found, 0o755)
        os.remove(zpath)
    GH = found


def login():
    status = subprocess.run([GH, "auth", "status", "-h", "github.com"], stdin=subprocess.DEVNULL,
                            stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
                            encoding="utf-8", errors="replace")
    if status.returncode == 0 and "'workflow'" in status.stdout:
        return
    cmd = (["auth", "refresh", "-h", "github.com", "-s", "workflow"] if status.returncode == 0 else
           ["auth", "login", "-h", "github.com", "-p", "https", "-w", "-s", "workflow",
            "--skip-ssh-key"])
    p = subprocess.Popen([GH, *cmd], stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                         stderr=subprocess.STDOUT, text=True, encoding="utf-8", errors="replace")
    for line in p.stdout:
        m = re.search(r"\b([A-Z0-9]{4}-[A-Z0-9]{4})\b", line)
        if m:
            # 代码只给本人看,不写进报告
            print(f"\n>>> 需要你本人做一次:GitHub 网页已经打开,输入代码 {m.group(1)}"
                  "\n>>> 按 Continue,再按绿色的 Authorize。约 15 分钟内有效。\n", flush=True)
            url = "https://github.com/login/device"
            if platform.system() == "Darwin":
                run("open", url, ok=True)
                # 再跳一个视窗显示代码,不用回来找
                subprocess.Popen(["osascript", "-e", 'display dialog "GitHub 网页已经打开。\\n\\n'
                                  '1. 在网页的格子输入这个代码:\\n\\n        ' + m.group(1) +
                                  '\\n\\n2. 按 Continue\\n3. 按绿色的 Authorize\\n\\n'
                                  '做完会自动继续。" with title "爆款雷达:只差这一步" '
                                  'buttons {"知道了"} default button 1 giving up after 840'],
                                 stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                                 stderr=subprocess.DEVNULL)
            elif os.name == "nt":
                os.startfile(url)
    if p.wait():
        raise Stop("GitHub 登入没有完成(代码过期或没有按同意)。请再跑一次同样的指令。")
    say("GitHub 登入成功。")


# ---------- 2. 找项目 ----------

def find_repo(want):
    me = gh("api", "user", "--jq", ".login")
    if want:
        return me, want if "/" in want else f"{me}/{want}"
    found = []
    for r in gh_json("repo", "list", "--limit", "100", "--no-archived", "--json",
                     "nameWithOwner,pushedAt"):
        files = gh("api", f"repos/{r['nameWithOwner']}/contents", "--jq", ".[].name", ok=True).split("\n")
        if "sync_content.py" in files and "generate_dashboard.py" in files:
            found.append(r["nameWithOwner"])
    if not found:
        raise Stop(f"账号 {me} 里面找不到爆款雷达项目。可能登入了别的 GitHub 账号。")
    if len(found) > 1:
        # 自动选最近有在抓资料的那一个
        def last_sync(name):
            runs = json.loads(gh("run", "list", "-R", name, "-L", "30", "--json",
                                 "createdAt,name", ok=True) or "[]")
            return max([r["createdAt"] for r in runs if "sync" in r["name"].lower()] or [""])
        found.sort(key=last_sync, reverse=True)
        say("找到好几个爆款雷达:" + "、".join(found) + f"\n自动选最近有在更新的:{found[0]}")
    return me, found[0]


def clone(me, repo):
    d = os.path.join(WORK, repo.replace("/", "__"))
    if not os.path.isdir(os.path.join(d, ".git")):
        gh("repo", "clone", repo, d)
    cred = "credential.https://github.com.helper"
    run("git", "config", "--replace-all", cred, "", cwd=d)
    run("git", "config", "--add", cred, f'!"{GH}" auth git-credential', cwd=d)
    uid = gh("api", "user", "--jq", ".id")
    run("git", "config", "user.name", me, cwd=d)
    run("git", "config", "user.email", f"{uid}+{me}@users.noreply.github.com", cwd=d)
    branch = gh("api", f"repos/{repo}", "--jq", ".default_branch")
    run("git", "fetch", "-q", "--tags", "origin", cwd=d)
    # 这个文件夹只给本工具用,每次都从 GitHub 最新版开始
    run("git", "checkout", "-q", "-f", "-B", branch, f"origin/{branch}", cwd=d)
    run("git", "clean", "-fdq", cwd=d)
    return d, branch


def posts_in(path):
    if not os.path.exists(path):
        return None
    with open(path, encoding="utf-8") as f:
        return posts_of(f.read())


def posts_of(html):
    m = re.search(r'<script id="data" type="application/json">(.*?)</script>', html, re.S)
    try:
        return json.loads(m.group(1)) if m else None
    except ValueError:
        return None


def flow_file(d, script):
    for p in sorted(glob.glob(os.path.join(d, ".github", "workflows", "*.y*ml"))):
        with open(p, encoding="utf-8") as f:
            if re.search(r"run: python3? " + re.escape(script), f.read()):
                return os.path.basename(p)
    raise Stop(f"找不到运行 {script} 的 workflow。")


# ---------- 3. 备份 ----------

def backup(d, repo):
    if not run("git", "ls-remote", "--tags", "origin", TAG, cwd=d):
        run("git", "tag", "-f", TAG, cwd=d)
        run("git", "push", "-q", "origin", f"refs/tags/{TAG}", cwd=d)
    if not run("git", "ls-remote", "--heads", "origin", BACKUP, cwd=d):
        run("git", "push", "-q", "origin", f"refs/tags/{TAG}^{{commit}}:refs/heads/{BACKUP}", cwd=d)
    zpath = os.path.join(DESK, "爆款雷达-Chalette原版备份.zip")
    if not os.path.exists(zpath):
        run("git", "archive", "--format=zip", "-o", zpath, TAG, cwd=d)
    with open(os.path.join(DESK, "爆款雷达-如何还原.txt"), "w", encoding="utf-8") as f:
        f.write(f"""爆款雷达:怎么还原成 Chalette 原版

方法 A(最简单)
打开 Claude,贴这一句:
把爆款雷达还原成 Chalette 原版,照 https://github.com/pychangefact/viralpost-facebook-kit 的 README 做。

方法 B(不用 Claude,自己在网页按)
1. 打开 https://github.com/{repo}/actions/workflows/undo_facebook.yml
   按 Run workflow,再按绿色的 Run workflow,等它变绿勾。
2. 打开 https://github.com/{repo}/settings
   往下找 Default branch,按两个箭头的图标,选 {BACKUP},按 Update。
3. 打开 https://github.com/{repo}/settings/pages
   如果 Branch 写着 main,也换成 {BACKUP}(文件夹保持 /docs),按 Save。
4. 打开 https://github.com/{repo}/actions
   左边按 Deploy Dashboard,按 Run workflow,等它变绿勾。

桌面的「爆款雷达-Chalette原版备份.zip」是原版程序,请留着。
""")
    for ref in (f"refs/tags/{TAG}", f"refs/heads/{BACKUP}"):
        if not run("git", "ls-remote", "origin", ref, cwd=d):
            raise Stop("备份没有成功,所以什么都没有改。")
    if not zipfile.is_zipfile(zpath):
        raise Stop("桌面的备份 zip 打不开,所以什么都没有改。")
    say("备份完成:GitHub 标签、备份分支、桌面 zip。")


# ---------- 4. 链接 ----------

def slug_func():
    with open(os.path.join(HERE, "sync_facebook.py"), encoding="utf-8") as f:
        src = f.read()
    ns = {}
    exec("import re, urllib.parse\n" + src[src.index("NOT_PAGES ="):src.index("def read_list")], ns)
    return ns["slug_of"]


def good_links(links):
    slug, out = slug_func(), []
    for link in links:
        s = slug(link)
        if not s and re.search(r"(facebook|fb)\.(com|me)", link):
            s = slug(run("curl", "-sL", "-m", "20", "-o", os.devnull, "-w", "%{url_effective}",
                         "-A", "Mozilla/5.0", link, ok=True))
        if s:
            out.append(s)
        else:
            say(f"跳过这个链接,认不出是哪个专页:{link}(请打开专页首页,复制上面的网址)")
    if not out:
        raise Stop("没有一个可以用的 Facebook 专页链接。")
    return out


# ---------- 5. 跑 workflow ----------

def latest(repo, flow):
    r = gh_json("run", "list", "-R", repo, "-w", flow, "-L", "1", "--json",
                "databaseId,status,conclusion")
    return r[0] if r else {"databaseId": 0, "status": "", "conclusion": ""}


def start_run(repo, flow, branch):
    before = latest(repo, flow)["databaseId"]
    gh("workflow", "enable", flow, "-R", repo, ok=True)
    gh("workflow", "run", flow, "-R", repo, "--ref", branch)
    for _ in range(30):
        time.sleep(4)
        now = latest(repo, flow)["databaseId"]
        if now != before:
            return now
    raise Stop(f"{flow} 没有开始跑。")


def wait_run(repo, rid, minutes):
    for _ in range(minutes * 6):
        r = json.loads(gh("run", "view", str(rid), "-R", repo, "--json", "status,conclusion",
                          ok=True) or "{}")
        if r.get("status") == "completed":
            return r["conclusion"]
        time.sleep(10)
    raise Stop(f"等了 {minutes} 分钟还没跑完:https://github.com/{repo}/actions/runs/{rid}")


def log_of(repo, rid, pattern):
    text = gh("run", "view", str(rid), "-R", repo, "--log", ok=True)
    lines = [re.sub(r"^.*?\d{4}-\d\d-\d\dT[\d:.]+Z ?", "", l) for l in text.splitlines()]
    return [l for l in lines if re.search(pattern, l)]


def wait_deploy(repo, flow, before, branch):
    """Sync 之后会接力跑;断了就自己补跑 Deploy(不重抓,不花额度)。"""
    idle = 0
    for i in range(90 * 3):
        now = latest(repo, flow)
        if now["databaseId"] != before:
            rid = now["databaseId"]
            break
        busy = [r for r in gh_json("run", "list", "-R", repo, "-L", "10", "--json", "status")
                if r["status"] != "completed"]
        idle = 0 if busy else idle + 1
        if idle >= 9:
            say("接力中断了,直接更新网页。")
            rid = start_run(repo, flow, branch)
            break
        if i and i % 15 == 0:
            say("还在整理帖子,请再等一下...")
        time.sleep(20)
    else:
        rid = start_run(repo, flow, branch)
    result = wait_run(repo, rid, 20)
    return rid, result


# ---------- 指令 ----------

def install(me, repo, links, keep_all=False, remove=""):
    names = list(dict.fromkeys(good_links(links)))
    d, branch = clone(me, repo)
    mine = os.path.join(d, "sync_facebook.py")
    listing = os.path.join(d, "facebook_competitors.txt")
    if os.path.exists(mine) and not os.path.exists(listing):
        raise Stop("这个项目已经有另一个版本的 Facebook 功能,为了安全,什么都没有改。")
    fresh = not os.path.exists(listing)
    lines = []
    if not fresh:
        with open(listing, encoding="utf-8-sig") as f:
            lines = f.read().splitlines()
    slug = slug_func()
    old = [s for s in (slug(l) for l in lines if not l.strip().startswith("#")) if s]
    if remove:
        gone = slug(remove)
        if gone not in old:
            raise Stop(f"名单里没有 {remove},现在有:{'、'.join(old)}。什么都没有改。")
        old.remove(gone)
        with open(listing, "w", encoding="utf-8") as f:
            f.write("\n".join([l for l in lines if l.strip().startswith("#")] + old) + "\n")
    new = [n for n in names if n not in old]
    room = max(0, MAX_PAGES - len(old))
    if len(new) > room and len(new) < len(names):  # 重跑同样的指令:已经在名单里的照旧
        say(f"最多 {MAX_PAGES} 个 Facebook 竞争对手,没有加:{'、'.join(new[room:])}")
        names = [n for n in names if n in old] + new[:room]
        new = new[:room]
    if old and new and len(old) + len(new) > MAX_PAGES:
        raise Stop(f"最多 {MAX_PAGES} 个 Facebook 竞争对手,现在已经有:{'、'.join(old)}。"
                   "要先选一个换掉。什么都没有改。")
    if len(new) > MAX_PAGES:
        say(f"最多 {MAX_PAGES} 个 Facebook 竞争对手(免费额度有限),只用前 {MAX_PAGES} 个,"
            f"没有加:{'、'.join(new[MAX_PAGES:])}")
        names = new[:MAX_PAGES]
    if fresh:
        backup(d, repo)
    ig = posts_in(os.path.join(d, "docs", "index.html"))
    args = []
    if keep_all:
        args = ["--keep-all"]
    if keep_all and ig is not None:
        ig = [p for p in ig if p.get("tracker") != "FB"]
        accounts = len({p.get("competitor") for p in ig}) or 1
        if len(ig) < TARGET:
            args += ["--ig-top", str(-(-TARGET // accounts))]
            say(f"Instagram 现在只有 {len(ig)} 篇,顺便调成往回看三年,尽量补到约 {TARGET} 篇。")
    p = subprocess.run([sys.executable, "-X", "utf8", os.path.join(HERE, "install_facebook.py"),
                        d, *names, *args], stdin=subprocess.DEVNULL, capture_output=True,
                       text=True, encoding="utf-8", errors="replace")
    if p.returncode:
        raise Stop((p.stderr or p.stdout).strip())
    say(p.stdout.strip())
    run("git", "add", "-A", cwd=d)
    changed = run("git", "status", "--porcelain", cwd=d)
    if not changed and posts_in(os.path.join(d, "docs", "facebook.html")):
        say("已经装好了,没有新的改动,不用重抓。")
        return report(d, repo)
    if changed:
        run("git", "commit", "-qm", "爆款雷达:更新 Facebook 竞争对手", cwd=d)
        run("git", "pull", "-q", "--rebase", "origin", branch, cwd=d)
        run("git", "push", "-q", "origin", f"HEAD:{branch}", cwd=d)
    sync, deploy = flow_file(d, "sync_content.py"), flow_file(d, "generate_dashboard.py")
    before = latest(repo, deploy)["databaseId"]
    rid = start_run(repo, sync, branch)
    say("正在抓帖子,大约 3-10 分钟...")
    result = wait_run(repo, rid, 60)
    notes = log_of(repo, rid, r"^\[FB\]|^::warning::|^ERROR|HTTP Error|抓到 \d+ 篇|usage|limit exceeded")
    for l in notes:
        say("  " + l[:300])
    if result != "success":
        raise Stop(f"抓取失败:https://github.com/{repo}/actions/runs/{rid}")
    if not any("[FB] 成功" in l for l in notes):
        raise Stop("Facebook 没有抓成功(Instagram 没有受影响)。")
    say("抓好了,正在整理和更新网页。帖子多的话可能要 20-60 分钟...")
    rid, result = wait_deploy(repo, deploy, before, branch)
    if result != "success" or not log_of(repo, rid, r"\[FB 页\] 成功"):
        raise Stop(f"网页没有产生成功:https://github.com/{repo}/actions/runs/{rid}")
    run("git", "pull", "-q", "--rebase", "origin", branch, cwd=d)
    report(d, repo)


def report(d, repo):
    ig = posts_in(os.path.join(d, "docs", "index.html")) or []
    fb = posts_in(os.path.join(d, "docs", "facebook.html")) or []
    if any(p.get("tracker") == "FB" for p in ig) or not fb:
        raise Stop(f"检查不通过:IG 页 {len(ig)} 篇,Facebook 页 {len(fb)} 篇。")
    url = gh("api", f"repos/{repo}/pages", "--jq", ".html_url", ok=True).rstrip("/")
    live = False
    want = {p["id"] for p in fb}
    for i in range(30 if url else 0):  # 等新版真的上线,不是只看打不打得开
        page = posts_of(run("curl", "-sL", "-m", "30", f"{url}/facebook.html?v={int(time.time())}",
                            ok=True))
        if page and {p["id"] for p in page} == want:
            live = True
            break
        time.sleep(10)
    say(f"\n全部完成。Instagram {len(ig)} 篇,Facebook {len(fb)} 篇。")
    if live:
        say(f"Instagram 页:{url}/\nFacebook 页:{url}/facebook.html")
    else:
        say("网页正在发布,几分钟后打开你平时的 dashboard 网址,按上面的「Facebook」。")


def undo(me, repo):
    d, branch = clone(me, repo)
    if not run("git", "tag", "-l", TAG, cwd=d):
        raise Stop("这个项目没有原版备份标签,什么都没有改。")
    if os.path.exists(os.path.join(d, ".github", "workflows", "undo_facebook.yml")):
        rid = start_run(repo, "undo_facebook.yml", branch)
        result = wait_run(repo, rid, 20)
        for l in log_of(repo, rid, r"^\[Undo\]"):
            say("  " + l)
        if result != "success":
            raise Stop(f"Facebook 资料没有删成功:https://github.com/{repo}/actions/runs/{rid}")
    for f in KIT_FILES:
        in_tag = run("git", "ls-tree", "--name-only", TAG, f, cwd=d)
        if os.path.exists(os.path.join(d, f)) and not in_tag:
            os.remove(os.path.join(d, f))
    run("git", "checkout", TAG, "--", ".", ":(exclude)brand_voice.md", cwd=d)
    run("git", "add", "-A", cwd=d)
    if run("git", "status", "--porcelain", cwd=d):
        run("git", "commit", "-qm", "还原成 Chalette 原版", cwd=d)
        run("git", "pull", "-q", "--rebase", "origin", branch, cwd=d)
        run("git", "push", "-q", "origin", f"HEAD:{branch}", cwd=d)
    if wait_run(repo, start_run(repo, flow_file(d, "generate_dashboard.py"), branch), 20) != "success":
        raise Stop("程序已还原,但网页没有更新成功。")
    say("\n已还原成 Chalette 原版。Instagram 资料没有动。")


def main():
    args = sys.argv[1:]
    want = ""
    if "--repo" in args:
        i = args.index("--repo")
        want = args[i + 1]
        del args[i:i + 2]
    remove = ""
    if "--remove" in args:
        i = args.index("--remove")
        remove = args[i + 1]
        del args[i:i + 2]
    keep_all = "--keep-all" in args
    args = [a for a in args if a != "--keep-all"]
    if not args:
        sys.exit(__doc__)
    os.makedirs(WORK, exist_ok=True)
    if platform.system() == "Darwin":  # 跑的时候不让 Mac 自动睡觉
        subprocess.Popen(["caffeinate", "-i", "-w", str(os.getpid())], stdin=subprocess.DEVNULL,
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        if not shutil.which("git"):
            raise Stop("这台电脑没有 git。Mac 请跑 xcode-select --install,按 Install 装好再来。")
        get_gh()
        login()
        me, repo = find_repo(want)
        say(f"项目:{repo}")
        if args[0] == "undo":
            undo(me, repo)
        else:
            install(me, repo, args, keep_all, remove)
    except (Stop, OSError, ValueError, KeyError) as e:
        say(f"\n停止:{e}")
        path = os.path.join(DESK, "爆款雷达-错误报告.txt")
        with open(path, "w", encoding="utf-8") as f:
            f.write("\n".join(LOG) + "\n")
        print(f"错误报告在桌面:{path}", flush=True)
        sys.exit(1)


if __name__ == "__main__":
    main()

"""Interactive Linux deployment helper for the ATC release directory."""
import gzip
import hashlib
import json
import os
from pathlib import Path
import shutil
import signal
import sqlite3
import subprocess
import sys
import tempfile
import time
from http.client import HTTPConnection

HERE = Path(__file__).resolve().parent
APP = Path("/home/share/atc_datahub")
PID = Path("/tmp/aftn_web.pid")
PY = "/usr/bin/python3"
CONFIG = APP / "config.json"
SAFE = Path.home() / ".atc-backups"


def require(ok, message):
    if not ok:
        raise RuntimeError(message)


def run(*args):
    subprocess.run(args, cwd=APP, check=True)


def verify():
    for line in (HERE / "SHA256SUMS").read_text().splitlines():
        digest, name = line.split("  ", 1)
        require(hashlib.sha256((HERE / name).read_bytes()).hexdigest() == digest,
                "交付文件校验失败 " + name)
    return json.loads((HERE / "manifest.json").read_text())["version"]


def install(action):
    run(PY, HERE / "install.py", action, APP)


def process():
    if not PID.exists():
        return None
    pid = int(PID.read_text().strip())
    require(pid > 1, "PID 无效")
    proc = Path("/proc") / str(pid)
    if not proc.exists():
        return None
    args = (proc / "cmdline").read_bytes().decode().split("\0")
    require((proc / "cwd").resolve() == APP and args[1:3] == ["-m", "aftn_web"]
            and "-c" in args and (APP / args[args.index("-c")+1]).resolve() == CONFIG,
            "PID、工作目录或配置不符，已取消")
    require(proc.stat().st_uid == os.geteuid(), "请使用平台运行账号")
    require(not any(line.endswith(".service") for line in (proc / "cgroup").read_text().splitlines()),
            "检测到服务管理器，请按手动部署说明操作")
    return pid


def page(path="/"):
    conn = HTTPConnection("127.0.0.1", 5000, timeout=3)
    try:
        conn.request("GET", path)
        response = conn.getresponse()
        require(response.status == 200, "HTTP " + str(response.status))
        return response.read()
    finally:
        conn.close()


def stop(pid):
    require(process() == pid, "运行进程发生变化")
    os.kill(pid, signal.SIGTERM)
    for _ in range(90):
        if not Path("/proc", str(pid)).exists():
            require(process() is None, "服务自动重启，取消安装")
            return
        time.sleep(1)
    raise RuntimeError("停止超时，未强制结束，未安装")


def start(version=None):
    run("bash", APP / "start_aftn.sh")
    for _ in range(30):
        try:
            require(process(), "未找到 PID")
            html = page()
            if version:
                require((version + "</title>").encode() in html, "首页版本不符")
                health = json.loads(page("/api/aftn_health"))
                require(health["alive"], "AFTN 处理线程未启动")
                print("AFTN", health)
            return
        except (OSError, RuntimeError) as exc:
            last = str(exc)
            time.sleep(1)
    raise RuntimeError("启动检查失败 " + last)


def database_path():
    config = json.loads(CONFIG.read_text(encoding="utf-8-sig"))
    return (APP / config["database"]["path"]).resolve(strict=True)


def list_archives():
    archives = [p for p in SAFE.glob("atc-*/aftn.db.gz")
                if p.is_file() and not p.is_symlink() and not p.parent.is_symlink()
                and (p.parent / "verified.sha256").is_file()]
    return sorted(archives, key=lambda p: p.stat().st_mtime_ns, reverse=True)


def checksum(path):
    sha = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            sha.update(block)
    return sha.hexdigest()


def prune(manual=False):
    archives = list_archives()
    if len(archives) <= 3:
        print("无需清理")
        return
    for path in archives[:3]:
        require(checksum(path) == (path.parent / "verified.sha256").read_text(),
                "近期备份校验失败，保留所有历史文件")
    for path in archives[3:]:
        print("过期数据库快照", path)
    if manual and input("输入 YES 清理上述快照：") != "YES":
        return
    for path in archives[3:]:
        path.unlink()
        (path.parent / "verified.sha256").unlink()


def show_space():
    db = database_path()
    free = shutil.disk_usage(SAFE if SAFE.exists() else SAFE.parent).free
    print("数据库 %.2f GiB，备份分区可用 %.2f GiB，完整备份建议预留 %.2f GiB" %
          (db.stat().st_size / 2**30, free / 2**30, db.stat().st_size * 2.1 / 2**30))
    for path in sorted(SAFE.glob("atc-*/aftn.db*")):
        print(path, "%.2f GiB" % (path.stat().st_size / 2**30))


def needs_snapshot():
    manifest = json.loads((HERE / "manifest.json").read_text())
    if manifest.get("database_backup") is not False:
        return True
    # 仅放行已核对的 v4.2.0 现场包，绑定全部 Python 文件的升级前后摘要。
    if (manifest.get("version") == "v4.2.0" and
            manifest.get("commit") == "ead77fff123fa47cf7dee7125a19c7249539f280"):
        modules = {k: v for k, v in manifest["files"].items() if k.endswith(".py")}
        digest = hashlib.sha256(json.dumps(modules, sort_keys=True).encode()).hexdigest()
        return digest != "7b012bb646c750a876d9a80475e73d001038abd72fbe3b247a3a1d4cecb20f6e"
    return any(
        name.startswith("aftn_web/") and name.endswith(".py") and name != "aftn_web/__init__.py"
        for name in manifest["files"])


def backup(full=True):
    db = database_path()
    SAFE.mkdir(mode=0o700, exist_ok=True)
    if full:
        require(shutil.disk_usage(SAFE).free > 2.1 * db.stat().st_size, "备份空间不足")
    dest = Path(tempfile.mkdtemp(prefix="atc-", dir=SAFE))
    print("备份目录", dest, flush=True)
    shutil.copyfile(CONFIG, dest / "config.json")
    if (APP / "config").is_dir():
        shutil.copytree(APP / "config", dest / "config", symlinks=True)
    if not full:
        return
    from contextlib import closing
    with closing(sqlite3.connect(db.as_uri()+"?mode=ro", uri=True)) as src, \
            closing(sqlite3.connect(str(dest / "aftn.db"))) as dst:
        src.backup(dst, pages=1024)
        require(dst.execute("PRAGMA quick_check").fetchall() == [("ok",)], "数据库备份异常")


    raw = dest / "aftn.db"
    archive = dest / "aftn.db.gz"
    with raw.open("rb") as src, gzip.open(archive, "wb", compresslevel=1) as out:
        shutil.copyfileobj(src, out, 1024 * 1024)
    with gzip.open(archive, "rb") as stream:
        check = hashlib.sha256()
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            check.update(block)
    require(check.hexdigest() == checksum(raw), "压缩回读失败，保留原始快照")
    (dest / "verified.sha256").write_text(checksum(archive))
    raw.unlink()
    prune()


def deploy(action):
    if action == "space":
        return show_space()
    if action == "status":
        print("PID", process())
        print("首页", page().decode().split("<title>")[-1].split("</title>")[0][:100])
        return
    if action == "clean":
        return prune(manual=True)
    if action == "backup":
        show_space()
        return backup()
    force = action == "full"
    if force:
        action = "apply"
    version = verify()
    old = APP.with_name(APP.name + ".backup-" + version)
    print("目标", APP, version, "操作", action)
    if action == "rollback":
        require(old.is_dir(), "没有本版本程序备份")
        install("check-rollback")
    else:
        install("check")
        require(not old.exists(), "程序备份目录已存在，请先核对")
    run(PY, "-c", "import flask, sqlite3")
    pid = process()
    if pid:
        page()
    full = force or action == "rollback" or needs_snapshot()
    show_space()
    print("当前 PID", pid, "完整备份" if full else "仅程序及配置备份，跳过数据库快照")
    if action == "check":
        return
    require(pid or action == "rollback", "未找到运行实例，请检查 PID")
    if input("将备份并停服，期间可能漏收 UDP。输入 YES 继续：").strip() != "YES":
        print("已取消")
        return
    backup(full)
    if pid:
        stop(pid)
    else:
        import socket
        with socket.socket() as probe:
            require(probe.connect_ex(("127.0.0.1", 5000)) != 0, "仍有服务监听")
    try:
        install(action)
        if action == "apply":
            run(PY, "-m", "unittest", "discover", "-s", "tests", "-p", "test_release.py", "-v")
            start(version)
        else:
            start()
    except (Exception, KeyboardInterrupt):
        if action == "apply":
            print("升级失败，尝试恢复原版本", flush=True)
            current = process()
            if current:
                stop(current)
            if old.exists():
                try:
                    install("check")
                except subprocess.CalledProcessError:
                    install("rollback")
            start()
        raise
    print("完成。请核对雷达、AFTN、语音及最近入库时间。")


if __name__ == "__main__":
    import fcntl
    options = dict(zip("12345678", ("check", "apply", "full", "rollback", "backup", "space", "clean", "status")))
    choice = sys.argv[1] if len(sys.argv) > 1 else input(
        "ATC 综合数据中心 · 部署管理\n"
        "1 预检           2 智能升级\n3 完整备份升级   4 回退上一版\n"
        "5 手动备份       6 查看备份和空间\n7 清理历史快照   8 运行状态\n0 退出\n请选择：")
    action = options.get(choice, choice)
    if action not in options.values():
        sys.exit(0 if choice == "0" else "无效选项")
    try:
        fd = os.open(APP, os.O_RDONLY)
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        deploy(action)
    except Exception as exc:
        sys.exit("操作未完成，请核对服务状态和日志：" + str(exc))

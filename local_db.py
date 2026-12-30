"""Start, check or stop this project's private PostgreSQL development instance."""

import argparse
import os
from pathlib import Path
import secrets
import subprocess
import sys


ROOT = Path(__file__).resolve().parent
STATE = ROOT / ".local"
DISK = Path("/mnt/d/学习内容/数据库/数据库大作业/DTR-data")
VOLUME = Path("/mnt/dtr-db")
# Only the standalone offline sample launcher selects a private temporary cluster.
SAMPLE_DIR = os.environ.get("DTR_PILOT_TMP")
if SAMPLE_DIR:
    import re
    VOLUME = Path(SAMPLE_DIR)
    if (not re.fullmatch(r"/dev/shm/dtr-pilot-[a-z0-9_]{8}", SAMPLE_DIR)
            or VOLUME.is_symlink() or VOLUME.stat().st_uid != os.getuid()
            or VOLUME.stat().st_mode & 0o077):
        raise SystemExit("无效的教学目录")
    STATE = VOLUME / "private"
    DISK = ROOT
DATA = VOLUME / "main"
PASSWORD = STATE / "pg-password-wsl.txt"
HOST = str(STATE / "pg")
PORT = 55432
ROLE = "drugtarget_dev"
DATABASE = "drugtargetrna"
POSTGRESQL_ROOT = Path("/usr/lib/postgresql")


def program(name):
    if override := os.environ.get("PGBIN"):
        directories = [Path(override).expanduser()]
    else:
        directories = sorted(
            POSTGRESQL_ROOT.glob("[0-9]*/bin"),
            key=lambda path: int(path.parent.name),
            reverse=True,
        )
    for bin_dir in directories:
        path = bin_dir.resolve() / name
        if path.is_file() and os.access(path, os.X_OK):
            return path
    raise SystemExit(f"找不到 Linux PostgreSQL 的 {name}。请在 Ubuntu 安装 postgresql，或设置 PGBIN。")


def command(name, *args, check=True, **options):
    return subprocess.run([program(name), *map(str, args)], check=check, **options)


def connection_options(dbname=DATABASE):
    return {
        "host": HOST,
        "port": PORT,
        "user": ROLE,
        "dbname": dbname,
        "password": PASSWORD.read_text(encoding="ascii").strip(),
        "connect_timeout": 3,
    }


def check_data_location():
    if SAMPLE_DIR:
        if not (DATA / "PG_VERSION").is_file():
            raise SystemExit("教学库尚未初始化")
        return
    block = Path("/sys/dev/block") / f"{os.major(VOLUME.stat().st_dev)}:{os.minor(VOLUME.stat().st_dev)}" if VOLUME.is_mount() else None
    backing = block / "loop/backing_file" if block else None
    if not backing or not backing.exists() or backing.read_text().strip() != str(DISK / "postgres.ext4"):
        raise SystemExit("D 盘数据卷没有挂载。请在 WSL 执行 sudo bash mount_data.sh 后重试。")
    if not (DATA / "PG_VERSION").is_file():
        raise SystemExit("D 盘项目数据库未初始化，拒绝自动创建空库。")


def start():
    check_data_location()
    Path(HOST).mkdir(mode=0o700,parents=True,exist_ok=True)
    program("initdb")
    program("pg_ctl")
    from psycopg import connect, sql

    STATE.mkdir(mode=0o700, exist_ok=True)
    if not PASSWORD.exists():
        if (DATA / "PG_VERSION").exists():
            raise SystemExit("项目数据库已存在，但找不到原密码文件。请恢复该文件再启动。")
        fd = os.open(PASSWORD, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(fd, "w", encoding="ascii") as f:
            f.write(secrets.token_urlsafe(32) + "\n")
    if not (DATA / "PG_VERSION").is_file():
        command(
            "initdb", "-D", DATA, "-U", ROLE, "--encoding=UTF8", "--locale=C",
            "--auth=scram-sha-256", "--pwfile", PASSWORD,
        )
    status = command("pg_ctl", "-D", DATA, "status", check=False, capture_output=True)
    if status.returncode == 3:
        command(
            "pg_ctl", "-D", DATA, "-l", VOLUME / "postgres.log", "-w", "-t", "20",
            "-o", f"-h '' -k {HOST} -p {PORT} -c unix_socket_permissions=0700", "start",
        )
    elif status.returncode != 0:
        raise SystemExit(status.stderr.decode(errors="replace").strip() or "无法检查项目数据库状态。")
    with connect(**connection_options("postgres"), autocommit=True) as conn:
        exists = conn.execute("SELECT 1 FROM pg_database WHERE datname = %s", (DATABASE,))
        if exists.fetchone() is None:
            conn.execute(sql.SQL("CREATE DATABASE {}").format(sql.Identifier(DATABASE)))
    print(f"PostgreSQL 已就绪 · 私有套接字 · {DATABASE}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("start", "status", "stop"))
    action = parser.parse_args().action
    check_data_location()
    if action == "start":
        start()
    elif action == "stop":
        command("pg_ctl", "-D", DATA, "-w", "-t", "20", "stop", "-m", "fast")
    else:
        if not (DATA / "PG_VERSION").is_file():
            print("实例尚未初始化")
            return
        result = command("pg_ctl", "-D", DATA, "status", check=False)
        if result.returncode not in (0, 3):
            raise SystemExit(result.returncode)


if __name__ == "__main__":
    main()

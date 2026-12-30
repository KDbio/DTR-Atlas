"""练习一。先做 DB01 到 DB03，再运行 start。"""

import argparse
import os
from pathlib import Path
import secrets

from psycopg import connect, sql

from local_db import VOLUME, check_data_location, command, HOST


ROOT = Path(__file__).resolve().parent
STATE = VOLUME / "study"
DATA = STATE / "pgdata"
PASSWORD = STATE / "pg-password.txt"
PORT = 55433
ROLE = "drugtarget_student"
DATABASE = "drugtarget_study"


def connection_options(dbname=DATABASE):
    """返回 psycopg.connect 所需的参数字典。"""
    # TODO DB01：组装 host、port、user、dbname、password、connect_timeout。
    # 用传进来的 dbname。密码文件末尾有换行，读取后先去掉它。
    raise NotImplementedError("DB01：请填写 connection_options")


def ensure_cluster():
    """第一次运行时准备凭据并初始化 PostgreSQL 数据目录。"""
    STATE.mkdir(mode=0o700, parents=True, exist_ok=True)
    if not PASSWORD.exists():
        if (DATA / "PG_VERSION").exists():
            raise RuntimeError("已有练习数据目录，但找不到原密码。")
        fd = os.open(PASSWORD, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(fd, "w", encoding="ascii") as output:
            output.write(secrets.token_urlsafe(32) + "\n")
    if (DATA / "PG_VERSION").exists():
        return
    # TODO DB02：用 command("initdb", ...) 初始化。
    # 查阅 initdb 的 -D、-U、--encoding、--locale、--auth、--pwfile。
    # 想一想 initdb 初始化的是一整套实例目录，还是下面的业务数据库？
    raise NotImplementedError("DB02：请调用 initdb")


def ensure_database():
    """在已经启动的实例中创建本项目的逻辑数据库。"""
    # TODO DB03：连到 postgres，开启 autocommit。
    # 用 SELECT 1 FROM pg_database WHERE datname = %s 查目标库。
    # 缺库时用 sql.Identifier 拼出 CREATE DATABASE 的库名。
    raise NotImplementedError("DB03：请创建练习数据库")


def start():
    Path(HOST).mkdir(mode=0o700,parents=True,exist_ok=True)
    ensure_cluster()
    status = command("pg_ctl", "-D", DATA, "status", check=False, capture_output=True)
    if status.returncode == 3:
        command(
            "pg_ctl", "-D", DATA, "-l", STATE / "postgres.log", "-w", "-t", 20,
            "-o", f"-h '' -k {HOST} -p {PORT} -c unix_socket_permissions=0700", "start",
        )
    elif status.returncode != 0:
        raise RuntimeError(status.stderr.decode(errors="replace").strip())
    ensure_database()
    check()


def check():
    with connect(**connection_options()) as conn:
        print(conn.execute("SELECT current_database(), inet_server_port()").fetchone())


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("init", "start", "check", "stop"))
    action = parser.parse_args().action
    check_data_location()
    if action == "init":
        Path(HOST).mkdir(mode=0o700,parents=True,exist_ok=True)
    ensure_cluster()
        print(f"已初始化 {DATA}")
    elif action == "start":
        start()
    elif action == "check":
        check()
    else:
        command("pg_ctl", "-D", DATA, "-w", "-t", 20, "stop", "-m", "fast")


if __name__ == "__main__":
    main()

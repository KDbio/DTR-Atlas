#!/usr/bin/env bash
# 从共享工作区安装学习副本。已有文件保留，方便继续之前的练习。
set -euo pipefail

if [[ "$(uname -s)" != Linux ]]; then
  printf '请从 Ubuntu 的 WSL 终端运行此脚本。\n' >&2
  exit 1
fi

source_dir="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)"
destination="$HOME/projects/drugtargetrna"
if [[ "$source_dir" != "$destination" ]]; then
  mkdir -p "$destination/项目计划书"
  rsync -rt --ignore-existing --exclude='.local/' --exclude='.venv/' \
    --exclude='__pycache__/' --exclude='.git/' \
    "$source_dir/drugtargetrna-backend" "$source_dir/可行性验证" "$destination/"
  rsync -rt --ignore-existing "$source_dir/项目计划书/通用导入验证" \
    "$source_dir/项目计划书/images" "$destination/项目计划书/"
  rsync -rt --ignore-existing "$source_dir/项目计划书/DrugTargetRNA-DB_项目计划书.qmd" \
    "$destination/项目计划书/"
  rsync -rt --ignore-existing "$source_dir/WSL迁移说明.md" \
    "$source_dir/bio3514-bioinformatics-database-projects.qmd" "$destination/"
fi

cd "$destination/drugtargetrna-backend"
if [[ ! -f .venv/bin/activate ]]; then
  python3 -m venv --without-pip .venv
fi
if ! .venv/bin/python -m pip --version >/dev/null 2>&1; then
  mkdir -p -m 700 .local
  curl -fsSL --max-time 45 https://bootstrap.pypa.io/get-pip.py -o .local/get-pip.py
  .venv/bin/python .local/get-pip.py --no-cache-dir
fi
.venv/bin/python -m pip install --no-cache-dir -r backend/requirements.lock
.venv/bin/python -c 'import sys, psycopg; print(sys.executable, psycopg.__version__)'
printf '项目目录：%s\n' "$PWD"

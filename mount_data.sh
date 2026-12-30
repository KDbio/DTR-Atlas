#!/bin/bash
# Run in WSL as sudo bash mount_data.sh. No automatic startup or formatting.
set -eu
image='/mnt/d/学习内容/数据库/数据库大作业/DTR-data/postgres.ext4'
dest=/mnt/dtr-db
test -f "$image" && test ! -L "$image" || { echo '找不到 D 盘数据卷'; exit 1; }
mkdir -p "$dest"
if ! mountpoint -q "$dest"; then
  mount -t ext4 -o loop,nosuid,nodev,noexec "$image" "$dest"
fi
dev=$(findmnt -n -o SOURCE -T "$dest")
test "$(cat "/sys/class/block/${dev##*/}/loop/backing_file")" = "$image"
test -f "$dest/main/PG_VERSION"
echo "D 盘已就绪：$dest"

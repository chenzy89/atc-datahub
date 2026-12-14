#!/usr/bin/env bash
# 在远程 Linux 主机执行：把当日 W 盘同步交付包中的源码落位到项目目录。
# 用法：bash apply_on_server.sh [YYYY-MM-DD]
# 可通过环境变量覆盖：SHARE_ROOT（默认 /home/share）、PROJECT_ROOT。
# 行为：先备份原文件 -> 覆盖 -> py_compile 校验 -> 失败自动回滚。
set -euo pipefail

DATE="${1:-$(date +%F)}"
SHARE_ROOT="${SHARE_ROOT:-/home/share}"
PKG_DIR="$SHARE_ROOT/atc_datahub_sync/$DATE"
PROJECT_ROOT="${PROJECT_ROOT:-$SHARE_ROOT/atc_datahub}"
BACKUP_DIR="$PROJECT_ROOT/.sync_backup/$DATE"

if [ ! -d "$PKG_DIR" ]; then
  echo "错误：交付包不存在 $PKG_DIR" >&2
  exit 1
fi
if [ ! -d "$PROJECT_ROOT/aftn_web" ]; then
  echo "错误：项目目录不存在 $PROJECT_ROOT" >&2
  exit 1
fi

# 收集待落位文件（排除说明类文件与包根脚本自身）
# v3.7.6 重要修复：白名单必须与 scripts/sync_to_w.ps1 的 $exts 对齐；此前漏了 *.html，
# 导致 aftn_web/templates/index.html 从未落位（远程一直停在旧版 3D 界面，重启也看不到新程序）。
# *.js / *.css / *.yaml / *.yml / *.cfg / *.ini / *.sql 一并按同步脚本补齐。
EXT_MATCH=(
  -name '*.py'      -o -name '*.json'  -o -name '*.md'      -o -name '*.toml'
  -o -name '*.txt'  -o -name '*.sh'    -o -name '*.ps1'     -o -name '*.service'
  -o -name '*.csv'  -o -name '*.html'  -o -name '*.js'      -o -name '*.css'
  -o -name '*.yaml' -o -name '*.yml'   -o -name '*.cfg'     -o -name '*.ini'
  -o -name '*.sql'  -o -name 'prd_*.png' -o -name 'prd_*.jpg' -o -name '.gitignore'
)
FILES=()
while IFS= read -r f; do
  FILES+=("$f")
done < <(cd "$PKG_DIR" && find . -type f \( "${EXT_MATCH[@]}" \) \
            ! -path './MANIFEST.md' ! -path './CHANGELOG.md' ! -path './README.md' \
            ! -path './apply_on_server.sh' \
            | sed 's|^\./||' | sort)

if [ "${#FILES[@]}" -eq 0 ]; then
  echo "错误：交付包内没有待落位文件" >&2
  exit 1
fi

# 防呆：包内任何未命中白名单的文件都显式列出，杜绝"核心文件被静默跳过"。
# 只排除包根那份脚本（-path 而非 -name），scripts/apply_on_server.sh 会同步到项目 scripts/ 下。
ALL_FILES=()
while IFS= read -r f; do
  ALL_FILES+=("$f")
done < <(cd "$PKG_DIR" && find . -type f \
            ! -path './MANIFEST.md' ! -path './CHANGELOG.md' ! -path './README.md' \
            ! -path './apply_on_server.sh' \
            | sed 's|^\./||' | sort)
SKIPPED=()
for f in "${ALL_FILES[@]}"; do
  hit=0
  for g in "${FILES[@]}"; do if [ "$g" = "$f" ]; then hit=1; break; fi; done
  if [ "$hit" -eq 0 ]; then SKIPPED+=("$f"); fi
done
if [ "${#SKIPPED[@]}" -gt 0 ]; then
  echo "警告：以下包内文件未命中白名单，本次不会落位（请核对扩展名）：" >&2
  printf '  %s\n' "${SKIPPED[@]}" >&2
fi

echo "交付包   : $PKG_DIR"
echo "项目目录 : $PROJECT_ROOT"
echo "备份目录 : $BACKUP_DIR"
echo "待落位 ${#FILES[@]} 个文件："
printf '  %s\n' "${FILES[@]}"
echo

rollback() {
  echo "!! 落位失败，正在从备份回滚" >&2
  for f in "${FILES[@]}"; do
    if [ -f "$BACKUP_DIR/$f" ]; then
      mkdir -p "$(dirname "$PROJECT_ROOT/$f")"
      cp -p "$BACKUP_DIR/$f" "$PROJECT_ROOT/$f"
    fi
  done
  echo "回滚完成" >&2
}
trap rollback ERR

for f in "${FILES[@]}"; do
  # 重复执行同一日期时保留最初的原始备份，避免回滚基准被"半新半旧"的文件覆盖
  if [ -f "$PROJECT_ROOT/$f" ] && [ ! -f "$BACKUP_DIR/$f" ]; then
    mkdir -p "$(dirname "$BACKUP_DIR/$f")"
    cp -p "$PROJECT_ROOT/$f" "$BACKUP_DIR/$f"
  fi
  mkdir -p "$(dirname "$PROJECT_ROOT/$f")"
  cp "$PKG_DIR/$f" "$PROJECT_ROOT/$f"
  echo "  已覆盖 $f"
done

# 语法校验（只校验 Python 文件）
PYFILES=()
for f in "${FILES[@]}"; do
  case "$f" in *.py) PYFILES+=("$PROJECT_ROOT/$f") ;; esac
done
if [ "${#PYFILES[@]}" -gt 0 ]; then
  python3 -m py_compile "${PYFILES[@]}"
  echo "  py_compile 校验通过（${#PYFILES[@]} 个文件）"
fi

trap - ERR

# 团队更新日志同步到项目主目录（便于协同核对）
if [ -f "$PKG_DIR/CHANGELOG.md" ]; then
  cp "$PKG_DIR/CHANGELOG.md" "$PROJECT_ROOT/CHANGELOG.md"
  echo "  已更新 CHANGELOG.md"
fi

echo
echo "落位完成：${#FILES[@]} 个文件，原文件备份在 $BACKUP_DIR"
echo "注意：Python 进程仍加载旧模块，且 Jinja 模板有缓存；请重启服务后 Ctrl+F5 强刷浏览器再回归验证。"
if [ "${#SKIPPED[@]}" -gt 0 ]; then
  echo "提示：上面 ${#SKIPPED[@]} 个跳过文件如需交付，请补齐白名单并重新生成本日期交付包后再执行一次。"
fi

#!/bin/bash
# ATC DataHub 启动 / 重启脚本
# Usage:
#   ./start_aftn.sh            # 未运行时启动；已在运行则提示并退出
#   ./start_aftn.sh -r|--restart   # 先优雅停止旧实例，等端口释放后再启动（推荐）
#   ./start_aftn.sh -s|--stop      # 只停止
#   ./start_aftn.sh -t|--status    # 只查看状态
#
# 说明（v2）：旧版脚本在 pkill 后 1s 就做端口检查，而 aftn_web 优雅关闭需要 2~4s，
# 此时 5000 仍在监听 → 误判"服务运行中，无需重启"直接退出，结果旧进程退出后没人拉起。
# 现改为：停止时轮询等待端口真正释放（最多 30s），再启动；启动后轮询确认监听成功。

PROJECT_DIR="/home/share/atc_datahub"
PIDFILE="/tmp/aftn_web.pid"
PORT=5000
PYTHON="/usr/bin/python3"
STOP_WAIT=30      # 等待端口释放上限（秒）
START_WAIT=40     # 等待端口监听上限（秒）

cd "$PROJECT_DIR" || { echo "❌ 目录不存在: $PROJECT_DIR"; exit 1; }

port_up() { ss -tln 2>/dev/null | grep -q ":$PORT "; }
web_pids() { pgrep -f "python3? -m aftn_web" 2>/dev/null; }

status() {
    if port_up; then
        echo "✅ 端口 $PORT 在监听"
        ss -tlnp 2>/dev/null | grep ":$PORT "
        local pids; pids=$(web_pids)
        [ -n "$pids" ] && echo "   aftn_web PID: $(echo $pids | tr '\n' ' ')"
        # 尽力输出当前版本
        if command -v curl >/dev/null 2>&1; then
            local v; v=$(curl -s --noproxy '*' -m 3 "http://127.0.0.1:$PORT/" 2>/dev/null | grep -o 'v[0-9]\+\.[0-9]\+\.[0-9]\+' | head -1)
            [ -n "$v" ] && echo "   页面版本: $v"
        fi
        return 0
    else
        echo "⛔ 端口 $PORT 未监听（服务未运行）"
        return 1
    fi
}

stop_svc() {
    if ! port_up && [ -z "$(web_pids)" ]; then
        echo "ℹ️  服务未运行，无需停止"
        return 0
    fi
    echo "🛑 停止 aftn_web ..."
    pkill -f "python3? -m aftn_web" 2>/dev/null
    local i=0
    while [ $i -lt $((STOP_WAIT * 2)) ]; do
        if ! port_up && [ -z "$(web_pids)" ]; then
            echo "✅ 已停止（耗时 $((i / 2))s，端口 $PORT 已释放）"
            rm -f "$PIDFILE"
            return 0
        fi
        sleep 0.5; i=$((i + 1))
    done
    echo "⚠️  $((STOP_WAIT))s 内未完全退出，强制结束"
    pkill -9 -f "python3? -m aftn_web" 2>/dev/null
    sleep 1
    rm -f "$PIDFILE"
    if port_up; then
        echo "❌ 端口 $PORT 仍被占用，请手工排查: ss -tlnp | grep :$PORT"
        return 1
    fi
    return 0
}

start_svc() {
    if port_up; then
        echo "✅ 端口 $PORT 已在监听，服务运行中（如需重启用 -r）"
        ss -tlnp 2>/dev/null | grep ":$PORT "
        return 0
    fi

    # 清理僵尸 PID 文件：仅当其中的 PID 已不是 aftn_web 进程时才删
    # （PID 文件由应用自己写入/删除，脚本绝不能预先写，否则应用会把自己判成"已在运行"）
    if [ -f "$PIDFILE" ]; then
        local oldpid; oldpid=$(cat "$PIDFILE" 2>/dev/null)
        if [ -n "$oldpid" ] && ps -p "$oldpid" -o args= 2>/dev/null | grep -q "aftn_web"; then
            echo "❌ 检测到仍在运行的旧实例 (PID=$oldpid)，请先执行: bash start_aftn.sh -r"
            return 1
        fi
        echo "⚠️  清理残留 PID 文件 (PID=${oldpid:-空})"
        rm -f "$PIDFILE"
    fi

    echo "🚀 启动 aftn_web ..."
    nohup $PYTHON -m aftn_web \
        -c "$PROJECT_DIR/config.json" \
        --log-dir "$PROJECT_DIR/logs" \
        > "$PROJECT_DIR/logs/_start_stdout.log" 2>&1 &
    local pid=$!

    # 启动加载数据较慢，轮询确认而非固定 sleep 2
    local i=0
    while [ $i -lt $((START_WAIT * 2)) ]; do
        if port_up; then
            echo "✅ 启动成功（耗时 $((i / 2))s）PID=$pid，端口 $PORT 已监听"
            command -v curl >/dev/null 2>&1 && \
                echo "   页面版本: $(curl -s --noproxy '*' -m 3 "http://127.0.0.1:$PORT/" | grep -o 'v[0-9]\+\.[0-9]\+\.[0-9]\+' | head -1)"
            return 0
        fi
        if ! kill -0 "$pid" 2>/dev/null; then
            echo "❌ 进程已退出，启动失败。最后 20 行输出："
            tail -20 "$PROJECT_DIR/logs/_start_stdout.log" 2>/dev/null
            echo "   完整日志: $PROJECT_DIR/logs/aftn-web.log"
            return 1
        fi
        sleep 0.5; i=$((i + 1))
    done
    echo "❌ ${START_WAIT}s 内端口未监听，请检查: tail -50 $PROJECT_DIR/logs/_start_stdout.log"
    return 1
}

case "${1:-}" in
    -r|--restart) stop_svc && start_svc ;;
    -s|--stop)    stop_svc ;;
    -t|--status)  status ;;
    -h|--help)    sed -n '2,12p' "$0" ;;
    "")           start_svc ;;
    *)            echo "未知参数: $1（可用: -r 重启 / -s 停止 / -t 状态）"; exit 1 ;;
esac

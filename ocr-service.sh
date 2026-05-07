#!/bin/bash
# OCR GPIO 触发服务管理脚本

set -e

SERVICE_NAME="ocr-gpio"
SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
MAIN_PY="$SCRIPT_DIR/main/main.py"
VENV_PYTHON="$HOME/ocr-env/bin/python"
SERVICE_FILE="/etc/systemd/system/$SERVICE_NAME.service"
LOG_FILE="/tmp/$SERVICE_NAME.log"

show_help() {
    cat << EOF
用法: $0 [选项]

选项:
  --help      查看脚本帮助
  --status    查看运行状态
  --logs      实时查看日志
  --start     启动服务并注册开机自启
  --restart   重启服务
  --stop      停止服务并取消开机自启
EOF
}

show_status() {
    echo "════════════════════════════════"
    echo "  OCR GPIO 触发服务"
    echo "════════════════════════════════"

    if systemctl is-active --quiet "$SERVICE_NAME" 2>/dev/null; then
        echo "  运行状态: ✅ 运行中"
    else
        echo "  运行状态: ⛔ 未运行"
    fi

    if systemctl is-enabled --quiet "$SERVICE_NAME" 2>/dev/null; then
        echo "  开机自启: ✅ 已启用"
    else
        echo "  开机自启: ⛔ 未启用"
    fi

    gpio19=$(gpio read 19 2>/dev/null || echo "?")
    gpio20=$(gpio read 20 2>/dev/null || echo "?")
    echo "  PD0(wPi19): $gpio19"
    echo "  PD1(wPi20): $gpio20"

    if [ -f "$LOG_FILE" ]; then
        echo "──────────────────────────────"
        tail -5 "$LOG_FILE" | while read line; do echo "  $line"; done
    fi
    echo "════════════════════════════════"
}

show_logs() {
    [ -f "$LOG_FILE" ] || { echo "日志文件尚不存在"; exit 1; }
    tail -f "$LOG_FILE"
}

do_start() {
    echo "[启动] OCR GPIO 触发服务..."

    if systemctl is-active --quiet "$SERVICE_NAME" 2>/dev/null; then
        echo "[警告] 服务已在运行，请使用 --restart 重启"
        exit 1
    fi

    sudo tee "$SERVICE_FILE" > /dev/null << EOF
[Unit]
Description=OCR GPIO Trigger Service
After=network.target

[Service]
Type=simple
User=$USER
WorkingDirectory=$SCRIPT_DIR
ExecStart=$VENV_PYTHON -u $MAIN_PY
Restart=always
RestartSec=3
StandardOutput=append:$LOG_FILE
StandardError=append:$LOG_FILE

[Install]
WantedBy=multi-user.target
EOF

    sudo systemctl daemon-reload
    sudo systemctl enable "$SERVICE_NAME"
    sudo systemctl start "$SERVICE_NAME"
    sleep 1

    if systemctl is-active --quiet "$SERVICE_NAME"; then
        echo "[成功] 服务已启动并注册开机自启"
        echo "       日志: journalctl -u $SERVICE_NAME -f"
        echo "       日志: $LOG_FILE"
    else
        echo "[失败] 启动失败，查看: journalctl -u $SERVICE_NAME -xe"
        exit 1
    fi
}

do_restart() {
    echo "[重启] OCR GPIO 触发服务..."

    if [ -f "$SERVICE_FILE" ]; then
        sudo systemctl restart "$SERVICE_NAME"
        sleep 1
        systemctl is-active --quiet "$SERVICE_NAME" && echo "[成功] 已重启" || { echo "[失败] 启动失败"; exit 1; }
    else
        echo "[提示] 未注册，先启动..."
        do_start
    fi
}

do_stop() {
    echo "[停止] OCR GPIO 触发服务..."

    if [ -f "$SERVICE_FILE" ]; then
        sudo systemctl stop "$SERVICE_NAME" 2>/dev/null || true
        sudo systemctl disable "$SERVICE_NAME" 2>/dev/null || true
        sudo rm -f "$SERVICE_FILE"
        sudo systemctl daemon-reload
    fi

    echo "[成功] 已停止，开机自启已取消"
}

case "${1:-}" in
    --help)    show_help ;;
    --status)  show_status ;;
    --logs)    show_logs ;;
    --start)   do_start ;;
    --restart) do_restart ;;
    --stop)    do_stop ;;
    *)         echo "用法: $0 [--help|--status|--logs|--start|--restart|--stop]"; exit 1 ;;
esac

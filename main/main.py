#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
GPIO触发OCR识别
PD0 (wPi 19, 物理引脚29): 下降沿触发拍照识别
PD1 (wPi 20, 物理引脚31): 0=本地NPU, 1=云端OCR
"""

import os
import sys
import time
import subprocess

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
CAMERA_SCRIPT = os.path.join(os.path.dirname(SCRIPT_DIR), 'Camera', 'script.py')

PD0 = 19  # wPi编号, 物理引脚29
PD1 = 20  # wPi编号, 物理引脚31


def gpio(cmd_args):
    """调用 gpio 命令"""
    result = subprocess.run(['gpio'] + cmd_args, capture_output=True, text=True)
    return result.stdout.strip()


def setup():
    """初始化GPIO"""
    gpio(['mode', str(PD0), 'in'])
    gpio(['mode', str(PD0), 'up'])
    gpio(['mode', str(PD1), 'in'])
    gpio(['mode', str(PD1), 'up'])
    print(f"[初始化] PD0=输入上拉, PD1=输入上拉")
    print(f"          PD0下降沿触发 → 拍照识别")
    print(f"          PD1=0 → 本地NPU | PD1=1 → 云端OCR")


def read_pin(pin):
    return int(gpio(['read', str(pin)]))


def main():
    setup()

    last_pd0 = read_pin(PD0)
    print(f"[监控] PD0={last_pd0} PD1={read_pin(PD1)}  等待PD0下降沿...")

    while True:
        current = read_pin(PD0)

        # 下降沿检测: 上一次高，这次低
        if last_pd0 == 1 and current == 0:
            pd1 = read_pin(PD1)
            device = 0 if pd1 == 1 else 1
            mode_name = "云端OCR" if device == 0 else "本地NPU OCR"
            print(f"\n[触发] PD0下降沿! PD1={pd1} → {mode_name}")

            # 执行Camera脚本
            print(f"[执行] python {CAMERA_SCRIPT} -d {device}")
            result = subprocess.run(
                ['python', CAMERA_SCRIPT, '-d', str(device)],
                capture_output=True, text=True, timeout=300
            )
            print(result.stdout.strip())
            if result.stderr:
                print(result.stderr.strip())

            print(f"[完成] 继续监控...\n")
            # 等待按键释放再继续（防抖）
            while read_pin(PD0) == 0:
                time.sleep(0.05)
            time.sleep(0.3)  # 额外消抖

        last_pd0 = read_pin(PD0)
        time.sleep(0.05)


if __name__ == '__main__':
    try:
        main()
    except KeyboardInterrupt:
        print("\n[退出]")
        sys.exit(0)

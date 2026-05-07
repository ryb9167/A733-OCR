#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
摄像头抓拍 + OCR识别 + 飞书推送
自动完成：抓拍图片 → 调用 local_ocr.py / cloud_ocr.py → 调用 scripts/script.py 推送到飞书

使用方式：
    python script.py -d 0      # 云端OCR
    python script.py -d 1      # 本地NPU OCR（默认）
    python script.py -d 2      # 本地+云端
"""

import os
import sys
import argparse
import subprocess
import shutil
from datetime import datetime


def load_config(config_path: str) -> dict:
    config = {}
    if not os.path.exists(config_path):
        return config
    with open(config_path, 'r', encoding='utf-8') as f:
        for line in f:
            line = line.strip()
            if not line or line.startswith('#'):
                continue
            if '=' in line:
                key, value = line.split('=', 1)
                config[key.strip()] = value.strip()
    return config


def camera_connected() -> bool:
    """检查USB摄像头是否连接"""
    try:
        result = subprocess.run(['v4l2-ctl', '--list-devices'],
                                capture_output=True, text=True, timeout=5)
        return '/dev/video' in result.stdout
    except:
        return False


def capture_image(output_path: str, resolution: str = "1280x720") -> bool:
    try:
        cmd = ['fswebcam', '-r', resolution, '--no-banner', '-q', output_path]
        result = subprocess.run(cmd, capture_output=True, text=True, timeout=10)
        return result.returncode == 0 and os.path.exists(output_path)
    except:
        return False


def run_ocr_script(script_path: str, image_path: str, output_dir: str, timeout: int = 120) -> dict:
    cmd = ['python', script_path, '-i', image_path, '-o', output_dir]
    print(f"        调用 {os.path.basename(script_path)} -i {image_path}")

    try:
        result = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
        if result.returncode == 0:
            # OCR脚本在 output_dir 下创建了 时间戳_文件名/ 子目录
            subdirs = sorted(
                [os.path.join(output_dir, d) for d in os.listdir(output_dir)
                 if os.path.isdir(os.path.join(output_dir, d))],
                key=os.path.getmtime, reverse=True
            )
            if not subdirs:
                return {"success": False, "error": "未找到输出目录"}

            result_dir = subdirs[0]
            result_txt = os.path.join(result_dir, "result.txt")
            visual_img = os.path.join(result_dir, "visual.jpg")

            text = ""
            if os.path.exists(result_txt):
                with open(result_txt, 'r', encoding='utf-8') as f:
                    text = f.read().strip()

            return {
                "success": True,
                "text": text,
                "result_dir": result_dir,
                "result_txt": result_txt if os.path.exists(result_txt) else None,
                "visual_img": visual_img if os.path.exists(visual_img) else None
            }
        return {"success": False, "error": result.stderr}
    except subprocess.TimeoutExpired:
        return {"success": False, "error": "执行超时"}


def push_to_feishu(scripts_path: str, text: str, title: str, level: str, image_path: str = None):
    """调用 scripts/script.py 推送消息到飞书"""
    cmd = ['python', scripts_path, '-m', text, '-t', title, '--level', level]
    if image_path and os.path.exists(image_path):
        cmd += ['-i', image_path]
    result = subprocess.run(cmd, capture_output=True, text=True, timeout=30)
    print(result.stdout.strip())
    if result.stderr:
        print(result.stderr.strip())


def main():
    parser = argparse.ArgumentParser(description='摄像头抓拍+OCR识别+飞书推送')
    parser.add_argument('-d', '--device', type=int, choices=[0, 1, 2], default=1,
                        help='0=云端OCR, 1=本地NPU OCR(默认), 2=本地+云端')
    args = parser.parse_args()

    script_dir = os.path.dirname(os.path.abspath(__file__))
    ocr_root = os.path.dirname(script_dir)
    cloud_script = os.path.join(ocr_root, 'cloud', 'cloud_ocr.py')
    local_script = os.path.join(ocr_root, 'local', 'local_ocr.py')
    push_script = os.path.join(ocr_root, 'scripts', 'script.py')

    device_name = {0: '云端OCR', 1: '本地NPU OCR', 2: '本地+云端'}
    mode_name = device_name.get(args.device, '本地NPU OCR')

    output_root = os.path.join(ocr_root, 'output')
    os.makedirs(output_root, exist_ok=True)

    print("=" * 60)
    print(f"摄像头抓拍 + {mode_name} + 飞书推送")
    print("=" * 60)

    # 1. 抓拍（或使用备用图片）
    fallback_img = os.path.join(ocr_root, 'image', 'image.png')
    capture_path = os.path.join(output_root, "capture.jpg")

    if not camera_connected():
        print("\n[警告] 摄像头未连接，使用备用图片识别")
        push_to_feishu(push_script, "USB摄像头未连接，已使用备用图片进行识别。", "摄像头未连接", "warning")
        # 使用备用图片
        shutil.copy2(fallback_img, capture_path)
    elif not capture_image(capture_path):
        print("\n[警告] 抓拍失败，使用备用图片")
        push_to_feishu(push_script, "摄像头抓拍失败，已使用备用图片进行识别。", "摄像头异常", "warning")
        shutil.copy2(fallback_img, capture_path)
    else:
        print(f"[成功] 抓拍成功: {capture_path}")

    # 2. OCR识别
    local_text, cloud_text = "", ""
    local_dir, cloud_dir, visual_img = None, None, None
    local_fail, cloud_fail = False, False

    if args.device in (1, 2):
        print("\n[信息] 调用本地NPU OCR...")
        local_output = os.path.join(output_root, 'local')
        local_result = run_ocr_script(local_script, capture_path, local_output)
        if local_result['success']:
            local_text = local_result['text']
            local_dir = local_result['result_dir']
            visual_img = local_result['visual_img']
        else:
            local_fail = True

    if args.device in (0, 2):
        print("\n[信息] 调用云端OCR...")
        cloud_output = os.path.join(output_root, 'cloud')
        cloud_result = run_ocr_script(cloud_script, capture_path, cloud_output)
        if cloud_result['success']:
            cloud_text = cloud_result['text']
            cloud_dir = cloud_result['result_dir']
            if not visual_img:
                visual_img = cloud_result.get('visual_img')
        else:
            cloud_fail = True

    # 3. 推送（根据结果决定level）
    # 检查是否真正识别到文字（result.txt中是否有 [n] xxx 格式的识别结果行）
    def has_ocr_text(text):
        if not text or not text.strip():
            return False
        import re
        for line in text.strip().split('\n'):
            if re.match(r'\[\d+\]\s+\S', line.strip()):
                return True
        return False
    has_local_result = not local_fail and has_ocr_text(local_text)
    has_cloud_result = not cloud_fail and has_ocr_text(cloud_text)

    if args.device == 1:
        if local_fail:
            push_text = "本地NPU OCR执行失败，请检查NPU驱动。"
            level = "error"
            title = "本地NPU OCR异常"
        elif not has_local_result:
            push_text = "本地NPU未识别到文字"
            level = "warning"
            title = "本地NPU OCR"
        else:
            push_text = local_text
            level = "success"
            title = "本地NPU OCR"
        print(f"\n[信息] 本地结果:\n{local_text or '(空)'}")

    elif args.device == 0:
        if cloud_fail:
            push_text = "云端OCR请求失败，请检查网络或API配置。"
            level = "error"
            title = "云端OCR异常"
        elif not has_cloud_result:
            push_text = "云端OCR未识别到文字"
            level = "warning"
            title = "云端OCR"
        else:
            push_text = cloud_text
            level = "success"
            title = "云端OCR"
        print(f"\n[信息] 云端结果:\n{cloud_text or '(空)'}")

    else:  # device == 2
        local_status = "执行失败" if local_fail else (local_text or "未识别到文字")
        cloud_status = "执行失败" if cloud_fail else (cloud_text or "未识别到文字")

        if not has_local_result and not has_cloud_result:
            level = "error" if local_fail and cloud_fail else "warning"
            title = "OCR双路异常" if local_fail and cloud_fail else "OCR双路无结果"
        elif not has_local_result:
            level = "warning"
            title = "OCR（仅云端）"
        elif not has_cloud_result:
            level = "warning"
            title = "OCR（仅本地）"
        else:
            level = "success"
            title = "OCR双路对比"

        push_text = f"【本地NPU】\n{local_status}\n\n"
        push_text += f"【云端OCR】\n{cloud_status}"
        print(f"\n[信息] 本地结果:\n{local_text or '(空)'}")
        print(f"[信息] 云端结果:\n{cloud_text or '(空)'}")

    push_to_feishu(push_script, push_text, title, level, visual_img or capture_path)

    print(f"\n{'─' * 40}")
    if local_dir: print(f"本地输出: {local_dir}")
    if cloud_dir: print(f"云端输出: {cloud_dir}")


if __name__ == '__main__':
    main()

#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
本地NPU OCR识别脚本
调用本地编译的chineseocr C++程序进行文字识别

使用方式:
    python local_ocr.py -i input.jpg

配置文件: config.txt (同目录下)
"""

import os
import sys
import json
import argparse
import subprocess
import shutil
from pathlib import Path
from datetime import datetime


def load_config(config_path: str) -> dict:
    """加载配置文件"""
    config = {}
    if not os.path.exists(config_path):
        print(f"[警告] 配置文件不存在: {config_path}，使用默认配置")
        return config

    with open(config_path, 'r', encoding='utf-8') as f:
        for line in f:
            line = line.strip()
            if not line or line.startswith('#'):
                continue
            if '=' in line:
                key, value = line.split('=', 1)
                key = key.strip()
                value = value.strip()
                config[key] = value
    return config


def run_local_ocr(script_dir: str, image_path: str, config: dict) -> dict:
    """调用本地C++ OCR程序"""
    exe_path = config.get('OCR_EXE_PATH', os.path.join(script_dir, 'chineseocr', 'build', 'chineseocr'))
    model_dir = config.get('MODEL_DIR', os.path.join(script_dir, 'chineseocr', 'model', 'v3'))
    dbnet_model = config.get('DBNET_MODEL', 'dbnet_1024')
    angle_model = config.get('ANGLE_MODEL', 'angle_net')
    crnn_model = config.get('CRNN_MODEL', 'crnn_lite_lstm_256')
    keys_file = config.get('KEYS_FILE', 'keys.txt')

    # 检查可执行文件
    if not os.path.exists(exe_path):
        print(f"[错误] OCR可执行文件不存在: {exe_path}")
        sys.exit(1)

    # 检查图片
    if not os.path.exists(image_path):
        print(f"[错误] 图片文件不存在: {image_path}")
        sys.exit(1)

    # 准备工作目录
    image_dir = os.path.dirname(os.path.abspath(image_path))
    image_name = os.path.basename(image_path)

    # NPU OCR需要root权限运行
    cmd = [
        'sudo', '-S', exe_path,
        '-d', model_dir,
        '-1', dbnet_model,
        '-2', angle_model,
        '-3', crnn_model,
        '-4', keys_file,
        '-i', image_path
    ]

    print(f"[信息] 正在调用本地NPU OCR...")
    print(f"       模型目录: {model_dir}")

    try:
        result = subprocess.run(
            cmd,
            cwd=image_dir,
            capture_output=True,
            text=True,
            input='orangepi\n',
            timeout=30
        )

        # 检查输出文件
        result_txt = os.path.join(image_dir, f"{image_name}-result.txt")
        result_img = os.path.join(image_dir, f"{image_name}-result.jpg")

        # 解析识别结果
        text_lines = []
        raw_output = result.stdout.strip()

        # 解析输出行，提取识别结果
        lines = raw_output.split('\n')
        text_content = []
        import re

        for line in lines:
            line = line.strip()
            if not line:
                continue
            # 从textLine[n](内容)中提取识别结果
            text_match = re.match(r'textLine\[\d+\]\((.+)\)', line)
            if text_match:
                text = text_match.group(1)
                text_content.append(text)
                text_lines.append({
                    'text': text,
                    'confidence': 1.0,
                    'bbox': []
                })

        return {
            'success': True,
            'text': '\n'.join(text_content),
            'text_lines': text_lines,
            'result_txt': result_txt if os.path.exists(result_txt) else None,
            'result_img': result_img if os.path.exists(result_img) else None,
            'raw_output': raw_output,
            'return_code': result.returncode
        }

    except subprocess.TimeoutExpired:
        print(f"[错误] 执行超时")
        sys.exit(1)
    except Exception as e:
        print(f"[错误] 执行失败: {e}")
        sys.exit(1)


def save_text_result(result: dict, output_path: str) -> None:
    """保存文字识别结果"""
    output_dir = os.path.dirname(output_path)
    if output_dir and not os.path.exists(output_dir):
        os.makedirs(output_dir, exist_ok=True)

    with open(output_path, 'w', encoding='utf-8') as f:
        f.write(f"# OCR 识别结果 (本地NPU)\n")
        f.write(f"# 识别时间: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}\n")
        f.write(f"# {'=' * 50}\n\n")

        text_lines = result.get('text_lines', [])
        if text_lines:
            for i, item in enumerate(text_lines, 1):
                text = item.get('text', '')
                confidence = item.get('confidence', 0)

                f.write(f"[{i}] {text}\n")
                f.write(f"    置信度: {confidence:.4f}\n")
                f.write("\n")

            f.write(f"\n{'=' * 50}\n")
            f.write(f"共识别 {len(text_lines)} 行文字\n")
        else:
            f.write("未识别到文字\n")

    print(f"[完成] 文字结果已保存: {output_path}")


def save_raw_json(result: dict, output_path: str) -> None:
    """保存原始JSON结果"""
    output_dir = os.path.dirname(output_path)
    if output_dir and not os.path.exists(output_dir):
        os.makedirs(output_dir, exist_ok=True)

    with open(output_path, 'w', encoding='utf-8') as f:
        json.dump(result, f, ensure_ascii=False, indent=2)

    print(f"[完成] 原始JSON已保存: {output_path}")


def main():
    parser = argparse.ArgumentParser(
        description='本地NPU OCR识别工具',
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
示例:
  python local_ocr.py -i ./data/doc.jpg
  python local_ocr.py -i ./data/doc.jpg --no-visual
        """
    )

    parser.add_argument('-i', '--input', required=True,
                        help='输入图片路径（支持 jpg/png/bmp）')
    parser.add_argument('-c', '--config', default='config.txt',
                        help='配置文件路径（默认: 当前目录下 config.txt）')
    parser.add_argument('--no-visual', action='store_true',
                        help='不生成可视化图片')
    parser.add_argument('-o', '--output-dir',
                        help='输出根目录（默认: ../output/local）')

    args = parser.parse_args()

    script_dir = os.path.dirname(os.path.abspath(__file__))
    config_path = args.config if os.path.isabs(args.config) else os.path.join(script_dir, args.config)
    config = load_config(config_path)

    timestamp = datetime.now().strftime('%Y%m%d_%H%M%S')
    input_stem = Path(args.input).stem

    output_root = args.output_dir or os.path.join(script_dir, '..', 'output', 'local')
    output_dir = os.path.join(output_root, f"{timestamp}_{input_stem}")

    print("=" * 60)
    print("本地NPU OCR识别工具")
    print("=" * 60)
    print(f"输入文件: {args.input}")
    print(f"输出目录: {output_dir}")
    print("=" * 60)

    # 调用本地OCR
    result = run_local_ocr(script_dir, args.input, config)

    # 保存结果
    print("\n[信息] 正在保存结果...")

    # 1. 复制原始图片
    input_ext = Path(args.input).suffix or '.jpg'
    original_output = os.path.join(output_dir, f"original{input_ext}")
    output_dir_path = os.path.dirname(original_output)
    if output_dir_path and not os.path.exists(output_dir_path):
        os.makedirs(output_dir_path, exist_ok=True)
    shutil.copy2(args.input, original_output)
    print(f"[完成] 原始图片已复制: {original_output}")

    # 2. 保存文字识别结果 (txt)
    text_output = os.path.join(output_dir, "result.txt")
    save_text_result(result, text_output)

    # 3. 保存原始 JSON
    json_output = os.path.join(output_dir, "result.json")
    save_raw_json(result, json_output)

    # 4. 复制可视化标注图片
    if not args.no_visual and result.get('result_img') and os.path.exists(result['result_img']):
        visual_output = os.path.join(output_dir, "visual.jpg")
        shutil.copy2(result['result_img'], visual_output)
        print(f"[完成] 可视化图片已保存: {visual_output}")
        # 清理临时文件
        try:
            os.remove(result['result_img'])
            if result.get('result_txt') and os.path.exists(result['result_txt']):
                os.remove(result['result_txt'])
        except:
            pass

    print("\n" + "=" * 60)
    print(f"识别完成！结果保存在:")
    print(f"  {output_dir}")
    print("=" * 60)


if __name__ == '__main__':
    main()

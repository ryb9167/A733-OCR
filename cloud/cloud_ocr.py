#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
PaddleOCR 云端识别脚本
调用 PaddleOCR 官方云服务（AI Studio 星河社区）进行文字识别

使用方式：
    python cloud_ocr.py -i input.jpg -t output.txt -v output_visual.jpg
    
配置文件：config.txt（同目录下）
"""

import os
import sys
import json
import argparse
import requests
import base64
from pathlib import Path
from datetime import datetime


def load_config(config_path: str) -> dict:
    """加载配置文件"""
    config = {}
    if not os.path.exists(config_path):
        print(f"[错误] 配置文件不存在: {config_path}")
        sys.exit(1)
    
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


def check_config(config: dict) -> bool:
    """检查必要配置"""
    server_url = config.get('SERVER_URL')
    access_token = config.get('ACCESS_TOKEN')
    
    if not server_url:
        print("[错误] 未配置 SERVER_URL，请编辑 config.txt")
        print("       获取方式：https://aistudio.baidu.com/paddleocr/task")
        return False
    
    if not access_token:
        print("[错误] 未配置 ACCESS_TOKEN，请编辑 config.txt")
        print("       获取方式：https://aistudio.baidu.com/paddleocr/task")
        return False
    
    return True


def encode_image(image_path: str) -> str:
    """将图片编码为 Base64"""
    if not os.path.exists(image_path):
        print(f"[错误] 图片文件不存在: {image_path}")
        sys.exit(1)
    
    with open(image_path, 'rb') as f:
        image_data = f.read()
    
    # 检查文件大小（限制 10MB）
    if len(image_data) > 10 * 1024 * 1024:
        print(f"[警告] 图片文件过大 ({len(image_data) / 1024 / 1024:.1f}MB)，可能影响识别速度")
    
    return base64.b64encode(image_data).decode('utf-8')


def ocr_request(server_url: str, access_token: str, image_base64: str, 
                language: str = 'ch', timeout: int = 60) -> dict:
    """调用云端 OCR API"""
    # 使用 layout-parsing 端点（用户配置的 URL 已包含）
    if server_url.endswith('/layout-parsing') or server_url.endswith('/ocr'):
        api_url = server_url
    else:
        api_url = f"{server_url.rstrip('/')}/layout-parsing"
    
    headers = {
        'Content-Type': 'application/json',
        'Authorization': f'token {access_token}'  # 注意：是 token 不是 Bearer
    }
    
    # 按照官方 MCP Server 的格式构建请求体
    payload = {
        'file': image_base64,
        'fileType': 1,  # 1=图片, 0=PDF
        'useDocUnwarping': False,
        'useDocOrientationClassify': False
    }
    
    print(f"[信息] 正在调用云端 OCR 服务...")
    print(f"       服务地址: {api_url}")
    
    try:
        response = requests.post(api_url, json=payload, headers=headers, timeout=timeout)
        response.raise_for_status()
        return response.json()
    except requests.exceptions.Timeout:
        print(f"[错误] 请求超时（{timeout}秒）")
        sys.exit(1)
    except requests.exceptions.ConnectionError:
        print("[错误] 无法连接到云端服务，请检查 SERVER_URL")
        sys.exit(1)
    except requests.exceptions.HTTPError as e:
        print(f"[错误] HTTP 错误: {e.response.status_code} - {e.response.text}")
        sys.exit(1)
    except json.JSONDecodeError:
        print("[错误] 服务返回了无效的 JSON 数据")
        print(f"       原始响应: {response.text[:500]}")
        sys.exit(1)


def parse_service_result(result: dict) -> dict:
    """解析云端返回的结果，统一格式"""
    result_data = result.get('result', result)
    
    # 尝试解析 layout-parsing 格式
    layout_results = result_data.get('layoutParsingResults')
    
    if layout_results:
        all_texts, all_confidences, text_lines = [], [], []
        
        for layout_result in layout_results:
            pruned = layout_result.get('prunedResult', layout_result)
            parsing_list = pruned.get('parsing_res_list', [])
            
            for item in parsing_list:
                block_label = item.get('block_label', '')
                text = item.get('block_content', '')
                bbox = item.get('block_polygon_points', item.get('block_bbox', []))
                score = item.get('block_score', 0.9)  # layout-parsing 可能没有单独的 score
                
                # 处理文本块和标题块，跳过页码等
                if block_label in ('text', 'paragraph_title', 'title') and text and text.strip():
                    all_texts.append(text.strip())
                    all_confidences.append(score)
                    instance = {
                        'text': text.strip(),
                        'confidence': round(score, 3),
                        'bbox': bbox
                    }
                    text_lines.append(instance)
        
        return {
            'text': '\n'.join(all_texts),
            'confidence': sum(all_confidences) / len(all_confidences) if all_confidences else 0,
            'text_lines': text_lines
        }
    
    # 尝试解析 ocrResults 格式（备用）
    ocr_results = result_data.get('ocrResults')
    if ocr_results:
        all_texts, all_confidences, text_lines = [], [], []
        
        for ocr_result in ocr_results:
            pruned = ocr_result.get('prunedResult', ocr_result)
            
            texts = pruned.get('rec_texts', [])
            scores = pruned.get('rec_scores', [])
            boxes = pruned.get('rec_boxes', [])
            
            for i, text in enumerate(texts):
                if text and text.strip():
                    conf = scores[i] if i < len(scores) else 0
                    all_texts.append(text.strip())
                    all_confidences.append(conf)
                    instance = {
                        'text': text.strip(),
                        'confidence': round(conf, 3),
                        'bbox': boxes[i] if i < len(boxes) else []
                    }
                    text_lines.append(instance)
        
        return {
            'text': '\n'.join(all_texts),
            'confidence': sum(all_confidences) / len(all_confidences) if all_confidences else 0,
            'text_lines': text_lines
        }
    
    # 直接返回原始结果
    return result


def save_text_result(result: dict, output_path: str) -> None:
    """保存文字识别结果"""
    output_dir = os.path.dirname(output_path)
    if output_dir and not os.path.exists(output_dir):
        os.makedirs(output_dir, exist_ok=True)
    
    # 解析结果
    parsed = parse_service_result(result)
    
    with open(output_path, 'w', encoding='utf-8') as f:
        # 写入时间戳
        f.write(f"# OCR 识别结果\n")
        f.write(f"# 识别时间: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}\n")
        f.write(f"# {'=' * 50}\n\n")
        
        # 写入识别的文字
        text_lines = parsed.get('text_lines', [])
        if text_lines:
            for i, item in enumerate(text_lines, 1):
                text = item.get('text', '')
                confidence = item.get('confidence', 0)
                
                f.write(f"[{i}] {text}\n")
                f.write(f"    置信度: {confidence:.4f}\n")
                f.write("\n")
            
            # 统计信息
            avg_conf = parsed.get('confidence', 0)
            f.write(f"\n{'=' * 50}\n")
            f.write(f"共识别 {len(text_lines)} 行文字\n")
            f.write(f"平均置信度: {avg_conf * 100:.1f}%\n")
        else:
            # 原始 JSON 输出
            f.write(json.dumps(result, ensure_ascii=False, indent=2))
    
    print(f"[完成] 文字结果已保存: {output_path}")


def save_raw_json(result: dict, output_path: str) -> None:
    """保存原始 JSON 结果"""
    output_dir = os.path.dirname(output_path)
    if output_dir and not os.path.exists(output_dir):
        os.makedirs(output_dir, exist_ok=True)
    
    with open(output_path, 'w', encoding='utf-8') as f:
        json.dump(result, f, ensure_ascii=False, indent=2)
    
    print(f"[完成] 原始JSON已保存: {output_path}")


def save_visual_result(result: dict, image_path: str, output_path: str) -> None:
    """保存带标注的可视化图片"""
    try:
        from PIL import Image, ImageDraw, ImageFont
    except ImportError:
        print("[警告] PIL 未安装，跳过可视化图片生成")
        return
    
    output_dir = os.path.dirname(output_path)
    if output_dir and not os.path.exists(output_dir):
        os.makedirs(output_dir, exist_ok=True)
    
    # 打开原图
    img = Image.open(image_path)
    draw = ImageDraw.Draw(img)
    img_width, img_height = img.size
    
    # 尝试加载中文字体
    font = ImageFont.load_default()
    font_paths = [
        "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc",
        "/usr/share/fonts/opentype/noto/NotoSansCJK-Bold.ttc",
        "/usr/share/fonts/truetype/arphic/uming.ttc",
        "/usr/share/fonts/truetype/arphic/ukai.ttc",
        "/usr/share/fonts/truetype/noto/NotoSansCJK-Regular.ttc",
    ]
    for fp in font_paths:
        try:
            font = ImageFont.truetype(fp, 14)
            break
        except:
            continue
    
    # 解析结果
    parsed = parse_service_result(result)
    text_lines = parsed.get('text_lines', [])
    
    if not text_lines:
        print("[警告] 未检测到文字，跳过可视化图片生成")
        img.save(output_path)
        return
    
    colors = ['#FF0000', '#00FF00', '#0000FF', '#FFFF00', '#FF00FF', '#00FFFF', '#FFA500', '#008080']
    
    for i, item in enumerate(text_lines):
        bbox = item.get('bbox', [])
        text = item.get('text', '')
        confidence = item.get('confidence', 0)
        
        if not bbox or len(bbox) < 2:
            continue
            
        color = colors[i % len(colors)]
        
        # 处理 bbox 格式：可能是 [[x1,y1], [x2,y2], [x3,y3], [x4,y4]]
        try:
            if isinstance(bbox[0], list):
                # 多边形格式 [[x1,y1], [x2,y2], ...]
                points = [(int(p[0]), int(p[1])) for p in bbox]
                draw.polygon(points, outline=color, width=2)
                # 计算左上角位置
                x = min(p[0] for p in points)
                y = min(p[1] for p in points) - 18
            else:
                # 可能是 [x1, y1, x2, y2] 或其他格式
                # 假设是四个点的坐标 [x1,y1, x2,y2, x3,y3, x4,y4]
                if len(bbox) == 4 and not isinstance(bbox[0], list):
                    # 可能是 [x1, y1, x2, y2] 矩形格式
                    if all(isinstance(c, (int, float)) for c in bbox):
                        # 检测是否是四个点还是矩形坐标
                        if len(bbox) == 4:
                            # 假设是 [x1, y1, x2, y2]
                            x1, y1, x2, y2 = [int(c) for c in bbox]
                            draw.rectangle([x1, y1, x2, y2], outline=color, width=2)
                            x, y = x1, y1 - 18
                        else:
                            continue
                    else:
                        continue
                elif len(bbox) >= 8:
                    # 四个点 [x1,y1,x2,y2,x3,y3,x4,y4]
                    points = [(int(bbox[j]), int(bbox[j+1])) for j in range(0, min(len(bbox), 8), 2)]
                    draw.polygon(points, outline=color, width=2)
                    x = min(p[0] for p in points)
                    y = min(p[1] for p in points) - 18
                else:
                    continue
            
            # 绘制文字标签（带背景）
            label = f"{text[:15]}{'...' if len(text) > 15 else ''}"
            y = max(0, y)
            
            # 计算文字背景框
            bbox_text = draw.textbbox((x, y), label, font=font)
            draw.rectangle([bbox_text[0]-2, bbox_text[1]-2, bbox_text[2]+2, bbox_text[3]+2], 
                          fill='white', outline=color)
            draw.text((x, y), label, fill=color, font=font)
            
        except Exception as e:
            # 跳过有问题的 bbox
            continue
    
    img.save(output_path)
    print(f"[完成] 可视化图片已保存: {output_path}")


def copy_file(src: str, dst: str) -> None:
    """复制文件"""
    import shutil
    output_dir = os.path.dirname(dst)
    if output_dir and not os.path.exists(output_dir):
        os.makedirs(output_dir, exist_ok=True)
    shutil.copy2(src, dst)
    print(f"[完成] 原始图片已复制: {dst}")


def main():
    # 解析命令行参数
    parser = argparse.ArgumentParser(
        description='PaddleOCR 云端识别工具',
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
示例:
  python cloud_ocr.py -i ./data/doc.jpg
  python cloud_ocr.py -i ./data/doc.jpg -l en
  python cloud_ocr.py -i ./data/doc.jpg --no-visual
        """
    )
    
    parser.add_argument('-i', '--input', required=True,
                        help='输入图片路径（支持 jpg/png/bmp/pdf）')
    parser.add_argument('-c', '--config', default='config.txt',
                        help='配置文件路径（默认: 当前目录下 config.txt）')
    parser.add_argument('-l', '--lang', 
                        help='识别语言（覆盖配置文件，如 ch/en/ja）')
    parser.add_argument('--no-visual', action='store_true',
                        help='不生成可视化图片')
    parser.add_argument('-o', '--output-dir',
                        help='输出根目录（默认: ../output/cloud）')
    
    args = parser.parse_args()
    
    # 加载配置
    script_dir = os.path.dirname(os.path.abspath(__file__))
    config_path = args.config if os.path.isabs(args.config) else os.path.join(script_dir, args.config)
    config = load_config(config_path)
    
    # 检查配置
    if not check_config(config):
        sys.exit(1)
    
    # 获取配置值
    server_url = config.get('SERVER_URL', '').strip()
    access_token = config.get('ACCESS_TOKEN', '').strip()
    language = args.lang or config.get('LANGUAGE', 'ch')
    timeout = int(config.get('TIMEOUT', '60'))
    save_visual = config.get('SAVE_VISUAL_IMAGE', 'true').lower() == 'true'
    
    # 生成时间戳文件夹名
    timestamp = datetime.now().strftime('%Y%m%d_%H%M%S')
    input_stem = Path(args.input).stem
    
    # 设置输出目录：~/OCR/output/cloud/20260326_003900_原始文件名/
    output_root = args.output_dir or os.path.join(script_dir, '..', 'output', 'cloud')
    output_dir = os.path.join(output_root, f"{timestamp}_{input_stem}")
    
    # 如果用户没指定可视化输出且配置为不保存，则跳过
    if not save_visual:
        args.no_visual = True
    
    print("=" * 60)
    print("PaddleOCR 云端识别工具")
    print("=" * 60)
    print(f"输入文件: {args.input}")
    print(f"识别语言: {language}")
    print(f"输出目录: {output_dir}")
    print("=" * 60)
    
    # 编码图片
    print("[信息] 正在编码图片...")
    image_base64 = encode_image(args.input)
    print(f"       图片大小: {len(image_base64) / 1024:.1f} KB (Base64)")
    
    # 调用云端 API
    result = ocr_request(server_url, access_token, image_base64, language, timeout)
    
    # 保存结果到时间戳目录
    print("\n[信息] 正在保存结果...")
    
    # 1. 复制原始图片
    input_ext = Path(args.input).suffix or '.jpg'
    original_output = os.path.join(output_dir, f"original{input_ext}")
    copy_file(args.input, original_output)
    
    # 2. 保存文字识别结果 (txt)
    text_output = os.path.join(output_dir, "result.txt")
    save_text_result(result, text_output)
    
    # 3. 保存原始 JSON
    json_output = os.path.join(output_dir, "result.json")
    save_raw_json(result, json_output)
    
    # 4. 生成可视化标注图片
    if not args.no_visual:
        visual_output = os.path.join(output_dir, "visual.jpg")
        save_visual_result(result, args.input, visual_output)
    
    print("\n" + "=" * 60)
    print(f"识别完成！结果保存在:")
    print(f"  {output_dir}")
    print("=" * 60)


if __name__ == '__main__':
    main()

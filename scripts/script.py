#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
飞书机器人消息推送脚本
支持通过飞书应用 API 或 Webhook 主动推送消息
支持在卡片中嵌入文本 + 图片

使用方式：
    python script.py -m "消息内容"
    python script.py -m "识别完成" -t "OCR 通知"
    python script.py -m "有错误发生" -t "告警" --level error
    python script.py -m "结果" -i result.jpg  # 附带图片
    python script.py -f result.txt  # 推送文件内容
    python script.py --test  # 测试连通性
    
配置文件：config.txt（同目录下）
"""

import os
import sys
import json
import hmac
import time
import hashlib
import base64
import argparse
import requests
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
                config[key.strip()] = value.strip()
    return config


# ==================== 应用 API 模式 ====================

class FeishuAppAPI:
    """飞书应用 API 客户端"""
    
    BASE_URL = "https://open.feishu.cn/open-apis"
    
    def __init__(self, app_id: str, app_secret: str):
        self.app_id = app_id
        self.app_secret = app_secret
        self._token = None
        self._token_expires = 0
    
    def get_token(self) -> str:
        """获取 tenant_access_token"""
        if self._token and time.time() < self._token_expires - 60:
            return self._token
        
        url = f"{self.BASE_URL}/auth/v3/tenant_access_token/internal"
        payload = {"app_id": self.app_id, "app_secret": self.app_secret}
        
        try:
            resp = requests.post(url, json=payload, timeout=10)
            resp.raise_for_status()
            data = resp.json()
            
            if data.get("code") == 0:
                self._token = data["tenant_access_token"]
                self._token_expires = time.time() + data.get("expire", 7200)
                return self._token
            else:
                print(f"[错误] 获取 token 失败: {data.get('msg')}")
                sys.exit(1)
        except Exception as e:
            print(f"[错误] 获取 token 异常: {e}")
            sys.exit(1)
    
    def upload_image(self, image_path: str) -> str:
        """上传图片，返回 img_key"""
        token = self.get_token()
        url = f"{self.BASE_URL}/im/v1/images"
        
        headers = {"Authorization": f"Bearer {token}"}
        
        if not os.path.exists(image_path):
            print(f"[错误] 图片文件不存在: {image_path}")
            sys.exit(1)
        
        # 检查文件大小
        file_size = os.path.getsize(image_path)
        if file_size > 10 * 1024 * 1024:  # 10MB
            print(f"[警告] 图片文件较大 ({file_size/1024/1024:.1f}MB)")
        
        try:
            with open(image_path, 'rb') as f:
                files = {'image': (os.path.basename(image_path), f, 'image/jpeg')}
                data = {'image_type': 'message'}
                resp = requests.post(url, headers=headers, files=files, data=data, timeout=30)
            
            resp.raise_for_status()
            result = resp.json()
            
            if result.get("code") == 0:
                img_key = result["data"]["image_key"]
                print(f"[成功] 图片已上传: {img_key}")
                return img_key
            else:
                print(f"[错误] 图片上传失败: {result.get('msg')}")
                sys.exit(1)
        except Exception as e:
            print(f"[错误] 图片上传异常: {e}")
            sys.exit(1)
    
    def send_message(self, receive_id: str, receive_id_type: str, 
                     msg_type: str, content: str) -> dict:
        """发送消息"""
        token = self.get_token()
        url = f"{self.BASE_URL}/im/v1/messages"
        params = {"receive_id_type": receive_id_type}
        
        headers = {
            "Authorization": f"Bearer {token}",
            "Content-Type": "application/json; charset=utf-8"
        }
        
        payload = {
            "receive_id": receive_id,
            "msg_type": msg_type,
            "content": content
        }
        
        try:
            resp = requests.post(url, json=payload, headers=headers, 
                               params=params, timeout=10)
            resp.raise_for_status()
            result = resp.json()
            
            if result.get("code") == 0:
                print(f"[成功] 消息已推送")
                return result
            else:
                print(f"[错误] 推送失败: {result.get('msg')} (code: {result.get('code')})")
                return result
        except Exception as e:
            print(f"[错误] 推送异常: {e}")
            sys.exit(1)
    
    def send_text(self, receive_id: str, receive_id_type: str, text: str) -> dict:
        """发送纯文本消息"""
        content = json.dumps({"text": text}, ensure_ascii=False)
        return self.send_message(receive_id, receive_id_type, "text", content)
    
    def send_rich_text(self, receive_id: str, receive_id_type: str, 
                       title: str, text: str) -> dict:
        """发送富文本消息"""
        lines = text.strip().split('\n')
        content_lines = []
        for line in lines:
            if line.strip():
                content_lines.append([{"tag": "text", "text": line}])
        
        content = json.dumps({
            "zh_cn": {"title": title, "content": content_lines}
        }, ensure_ascii=False)
        return self.send_message(receive_id, receive_id_type, "post", content)
    
    def send_card(self, receive_id: str, receive_id_type: str,
                  title: str, text: str, level: str = "info", 
                  img_key: str = None, img_alt: str = "图片") -> dict:
        """发送消息卡片（支持嵌入图片）"""
        color_map = {
            "info": "blue", "success": "green", 
            "warning": "orange", "error": "red"
        }
        emoji_map = {
            "info": "ℹ️", "success": "✅",
            "warning": "⚠️", "error": "❌"
        }
        
        color = color_map.get(level, "blue")
        emoji = emoji_map.get(level, "ℹ️")
        timestamp = datetime.now().strftime('%Y-%m-%d %H:%M:%S')
        
        # 构建卡片元素
        elements = []
        
        # 1. 文本内容
        if text:
            elements.append({"tag": "markdown", "content": text})
        
        # 2. 图片（如果有）
        if img_key:
            elements.append({"tag": "hr"})
            elements.append({
                "tag": "img",
                "img_key": img_key,
                "alt": {"tag": "plain_text", "content": img_alt}
            })
        
        # 3. 分割线 + 时间备注
        elements.append({"tag": "hr"})
        elements.append({
            "tag": "note",
            "elements": [
                {"tag": "plain_text", "content": f"📅 {timestamp}"}
            ]
        })
        
        card = {
            "config": {"wide_screen_mode": True},
            "header": {
                "title": {"tag": "plain_text", "content": f"{emoji} {title}"},
                "template": color
            },
            "elements": elements
        }
        
        content = json.dumps(card, ensure_ascii=False)
        return self.send_message(receive_id, receive_id_type, "interactive", content)


# ==================== Webhook 模式 ====================

def gen_sign(secret: str, timestamp: str) -> str:
    """生成飞书机器人签名"""
    string_to_sign = f"{timestamp}\n{secret}"
    hmac_code = hmac.new(string_to_sign.encode('utf-8'), digestmod=hashlib.sha256).digest()
    return base64.b64encode(hmac_code).decode('utf-8')


def send_webhook(webhook_url: str, msg_type: str, content: dict, 
                 secret: str = None) -> dict:
    """通过 Webhook 发送消息"""
    payload = {"msg_type": msg_type, "content": content}
    
    if secret:
        timestamp = str(int(time.time()))
        sign = gen_sign(secret, timestamp)
        payload["timestamp"] = timestamp
        payload["sign"] = sign
    
    headers = {'Content-Type': 'application/json; charset=utf-8'}
    
    try:
        resp = requests.post(webhook_url, json=payload, headers=headers, timeout=10)
        resp.raise_for_status()
        result = resp.json()
        
        if result.get('code') == 0 or result.get('StatusCode') == 0:
            print(f"[成功] 消息已推送 (webhook)")
            return result
        else:
            print(f"[错误] 推送失败: {result}")
            return result
    except Exception as e:
        print(f"[错误] 推送异常: {e}")
        sys.exit(1)


def send_webhook_card(webhook_url: str, title: str, text: str, 
                      level: str = "info", secret: str = None) -> dict:
    """Webhook 发送消息卡片"""
    color_map = {"info": "blue", "success": "green", "warning": "orange", "error": "red"}
    emoji_map = {"info": "ℹ️", "success": "✅", "warning": "⚠️", "error": "❌"}
    
    color = color_map.get(level, "blue")
    emoji = emoji_map.get(level, "ℹ️")
    timestamp = datetime.now().strftime('%Y-%m-%d %H:%M:%S')
    
    card = {
        "config": {"wide_screen_mode": True},
        "header": {
            "title": {"tag": "plain_text", "content": f"{emoji} {title}"},
            "template": color
        },
        "elements": [
            {"tag": "markdown", "content": text},
            {"tag": "hr"},
            {
                "tag": "note",
                "elements": [{"tag": "plain_text", "content": f"📅 {timestamp}"}]
            }
        ]
    }
    
    return send_webhook(webhook_url, "interactive", card, secret)


# ==================== 统一接口 ====================

def send_message(config: dict, content: str, title: str = None,
                 level: str = "info", msg_type: str = None,
                 image_path: str = None) -> dict:
    """统一的消息发送接口"""
    mode = config.get('MODE', 'app_api').strip()
    title = title or config.get('DEFAULT_TITLE', '通知').strip()
    msg_type = msg_type or config.get('MESSAGE_TYPE', 'card').strip()
    img_alt = config.get('CARD_IMAGE_ALT', '图片').strip()
    
    print(f"[信息] 推送消息到飞书 (模式: {mode})")
    print(f"       标题: {title}")
    print(f"       级别: {level}")
    print(f"       类型: {msg_type}")
    if image_path:
        print(f"       图片: {image_path}")
    
    if mode == 'app_api':
        app_id = config.get('FEISHU_APP_ID', '').strip()
        app_secret = config.get('FEISHU_APP_SECRET', '').strip()
        receive_id = config.get('FEISHU_RECEIVE_ID', '').strip()
        receive_id_type = config.get('FEISHU_RECEIVE_ID_TYPE', 'open_id').strip()
        
        if not all([app_id, app_secret, receive_id]):
            print("[错误] 应用 API 模式需要配置 FEISHU_APP_ID, FEISHU_APP_SECRET, FEISHU_RECEIVE_ID")
            sys.exit(1)
        
        api = FeishuAppAPI(app_id, app_secret)
        
        # 上传图片（如果有）
        img_key = None
        if image_path:
            img_key = api.upload_image(image_path)
        
        if msg_type == 'text':
            return api.send_text(receive_id, receive_id_type, content)
        elif msg_type == 'rich_text':
            return api.send_rich_text(receive_id, receive_id_type, title, content)
        else:  # card
            return api.send_card(receive_id, receive_id_type, title, content, level, img_key, img_alt)
    
    elif mode == 'webhook':
        webhook_url = config.get('FEISHU_WEBHOOK_URL', '').strip()
        secret = config.get('FEISHU_WEBHOOK_SECRET', '').strip() or None
        
        if not webhook_url:
            print("[错误] Webhook 模式需要配置 FEISHU_WEBHOOK_URL")
            sys.exit(1)
        
        if image_path:
            print("[警告] Webhook 模式不支持嵌入图片，图片将被忽略")
        
        template = config.get('DEFAULT_TEMPLATE', '{content}').strip()
        formatted = template.format(
            title=title,
            content=content,
            timestamp=datetime.now().strftime('%Y-%m-%d %H:%M:%S')
        )
        
        return send_webhook_card(webhook_url, title, content, level, secret)
    
    else:
        print(f"[错误] 未知模式: {mode}，支持 webhook / app_api")
        sys.exit(1)


def test_connection(config: dict) -> bool:
    """测试机器人连通性"""
    mode = config.get('MODE', 'app_api').strip()
    print(f"[信息] 测试飞书机器人连通性 (模式: {mode})...")
    
    result = send_message(config, "✅ 机器人配置正常，可以接收消息。", "连通性测试", "success")
    
    if mode == 'app_api':
        success = result.get('code') == 0
    else:
        success = result.get('code') == 0 or result.get('StatusCode') == 0
    
    if success:
        print("[成功] 测试通过！")
    else:
        print("[失败] 测试未通过")
    
    return success


def main():
    parser = argparse.ArgumentParser(
        description='飞书机器人消息推送工具',
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
示例:
  python script.py -m "识别完成"
  python script.py -m "发生错误" -t "告警" --level error
  python script.py -m "识别结果" -i result.jpg  # 附带图片
  python script.py -f result.txt -t "OCR 结果"
  python script.py --test  # 测试连通性
        """
    )
    
    parser.add_argument('-m', '--message', help='要推送的消息内容')
    parser.add_argument('-f', '--file', help='读取文件内容作为消息（自动截取前 2000 字符）')
    parser.add_argument('-i', '--image', help='附带的图片路径')
    parser.add_argument('-t', '--title', help='消息标题（覆盖配置文件）')
    parser.add_argument('--level', default='info',
                       choices=['info', 'success', 'warning', 'error'],
                       help='消息级别（默认: info）')
    parser.add_argument('--type', choices=['text', 'rich_text', 'card'],
                       help='消息类型（覆盖配置文件）')
    parser.add_argument('--test', action='store_true', help='测试机器人连通性')
    parser.add_argument('-c', '--config', default='config.txt',
                       help='配置文件路径（默认: 当前目录下 config.txt）')
    
    args = parser.parse_args()
    
    # 加载配置
    script_dir = os.path.dirname(os.path.abspath(__file__))
    config_path = args.config if os.path.isabs(args.config) else os.path.join(script_dir, args.config)
    config = load_config(config_path)
    
    # 测试模式
    if args.test:
        success = test_connection(config)
        sys.exit(0 if success else 1)
    
    # 获取消息内容
    if args.file:
        if not os.path.exists(args.file):
            print(f"[错误] 文件不存在: {args.file}")
            sys.exit(1)
        with open(args.file, 'r', encoding='utf-8') as f:
            content = f.read(2000)
        print(f"[信息] 从文件读取消息: {args.file}")
    elif args.message:
        content = args.message
    else:
        print("[错误] 请指定消息内容 (-m) 或文件 (-f)")
        parser.print_help()
        sys.exit(1)
    
    # 发送消息
    send_message(
        config,
        content=content,
        title=args.title,
        level=args.level,
        msg_type=args.type,
        image_path=args.image
    )


if __name__ == '__main__':
    main()

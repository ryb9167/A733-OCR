# OCR 文字识别系统

基于 PaddleOCR 云服务 + 本地 NPU 加速推理的双引擎 OCR 系统，支持摄像头实时抓拍、GPIO 硬件触发、飞书消息推送。

## 目录结构

```
OCR/
├── cloud/                  # 云端OCR（百度 AI Studio）
│   ├── cloud_ocr.py        #   识别脚本
│   └── config.txt          #   API 配置
├── local/                  # 本地NPU OCR
│   ├── local_ocr.py        #   Python 包装脚本
│   ├── config.txt          #   模型路径配置
│   └── chineseocr/         #   C++ OCR 引擎 + NPU 模型
│       ├── build/chineseocr  # 编译好的可执行文件
│       └── model/v3/       #   dbnet_1024 / angle_net / crnn_lite_lstm_256 / keys.txt
├── Camera/                 # 摄像头抓拍 + OCR + 推送
│   └── script.py           #   抓拍 → 调用本地/云端OCR → 飞书推送
├── main/                   # GPIO 硬件触发服务
│   └── main.py             #   监听 GPIO 触发拍照识别
├── scripts/                # 飞书消息推送
│   ├── script.py           #   推送脚本
│   └── config.txt          #   飞书应用配置
├── image/                  # 备用图片（摄像头不可用时使用）
│   └── image.png
├── output/                 # 识别结果输出
│   ├── cloud/              #   云端识别结果
│   └── local/              #   本地识别结果
├── ocr-service.sh          # 系统服务管理脚本（systemd）
└── README.md
```

## 环境要求

- 操作系统：Linux ARM64（Orange Pi 4 Pro / 全志 sun60iw2）
- Python：3.10+（使用 venv 虚拟环境）
- 摄像头：USB 摄像头（fswebcam）
- 硬件：NPU（VIPLite driver 2.0.3.2+）
- GPIO：WiringPi（gpio 命令）

## 安装部署

### 1. 创建虚拟环境

```bash
python3 -m venv ~/ocr-env
source ~/ocr-env/bin/activate
```

### 2. 安装依赖

```bash
# PaddlePaddle + PaddleOCR（云端OCR依赖）
pip install paddlepaddle==3.2.0 -i https://www.paddlepaddle.org.cn/packages/stable/cpu/
pip install paddleocr -i https://pypi.org/simple/

# 验证
python -c "import paddle; print('PaddlePaddle:', paddle.__version__)"
python -c "from paddleocr import PaddleOCR; print('PaddleOCR OK')"
```

### 3. 安装系统工具

```bash
# 摄像头抓拍
sudo apt install -y fswebcam v4l-utils

# 中文字体（可视化标注需要）
sudo apt install -y fonts-noto-cjk
```

### 4. 配置 API 密钥

编辑 `cloud/config.txt` 和 `scripts/config.txt`，填入你的 API 信息。详见各模块文档。

---

## 使用方式

### 云端 OCR

```bash
source ~/ocr-env/bin/activate
python ~/OCR/cloud/cloud_ocr.py -i 图片路径

# 指定语言、输出目录
python ~/OCR/cloud/cloud_ocr.py -i image.jpg -l en -o /tmp/result

# 不生成可视化图片
python ~/OCR/cloud/cloud_ocr.py -i image.jpg --no-visual
```

### 本地 NPU OCR

```bash
source ~/ocr-env/bin/activate
python ~/OCR/local/local_ocr.py -i 图片路径

# 指定输出目录，跳过可视化
python ~/OCR/local/local_ocr.py -i image.jpg -o /tmp/result --no-visual
```

| 对比 | 本地 NPU | 云端 OCR |
|------|---------|---------|
| 速度 | ~150ms | ~3-5s |
| 准确率 | 中等 | 高 |
| 网络 | 不需要 | 需要 |
| 权限 | 需要 sudo（NPU驱动） | 不需要 |

### 摄像头抓拍 + 识别 + 推送

```bash
source ~/ocr-env/bin/activate

# 仅云端OCR
python ~/OCR/Camera/script.py -d 0

# 仅本地NPU（默认）
python ~/OCR/Camera/script.py -d 1

# 本地 + 云端对比
python ~/OCR/Camera/script.py -d 2
```

摄像头不可用时自动使用 `image/image.png` 作为备用图片。

### GPIO 硬件触发

硬件接线：

| 引脚 | wPi | 物理引脚 | 功能 |
|------|-----|---------|------|
| PD0 | 19 | 29 | 按键触发（下降沿 → 拍照识别） |
| PD1 | 20 | 31 | 模式选择（0=云端, 1=本地） |

```bash
source ~/ocr-env/bin/activate
python ~/OCR/main/main.py
```

### 系统服务（开机自启）

```bash
~/OCR/ocr-service.sh --help      # 查看帮助
~/OCR/ocr-service.sh --start     # 启动服务 + 注册开机自启
~/OCR/ocr-service.sh --stop      # 停止服务 + 取消开机自启
~/OCR/ocr-service.sh --restart   # 重启服务
~/OCR/ocr-service.sh --status    # 查看运行状态 + GPIO电平
~/OCR/ocr-service.sh --logs      # 实时查看日志
```

---

## 飞书推送

```bash
source ~/ocr-env/bin/activate

# 测试连通性
python ~/OCR/scripts/script.py --test

# 推送文本
python ~/OCR/scripts/script.py -m "识别完成"

# 推送卡片（文本 + 图片）
python ~/OCR/scripts/script.py -m "识别结果" -i visual.jpg

# 推送文件内容
python ~/OCR/scripts/script.py -f result.txt -t "OCR 结果"

# 指定级别
python ~/OCR/scripts/script.py -m "错误" --level error  # info/success/warning/error
```

消息级别：

| 级别 | 图标 | 颜色 | 用途 |
|------|------|------|------|
| success | ✅ | 绿色 | 识别成功 |
| warning | ⚠️ | 橙色 | 无结果/摄像头异常 |
| error | ❌ | 红色 | 执行失败 |
| info | ℹ️ | 蓝色 | 普通通知 |

---

## 输出格式

```
output/cloud/20260507_160311_capture/
├── original.jpg       # 原始图片
├── result.txt         # 可读识别结果
├── result.json        # 原始 JSON（仅云端）
└── visual.jpg         # 可视化标注图片
```

`result.txt` 示例：

```
# OCR 识别结果
# 识别时间: 2026-05-07 16:03:15

[1] 感冒灵颗粒
    置信度: 0.9000

[2] 用于感冒引起的头痛
    置信度: 0.9000

==================================================
共识别 2 行文字
平均置信度: 90.0%
```

---

## GPIO 触发流程

```
PD0 下降沿（按键按下）
    │
    ├─ PD1 = 0 ──→ local_ocr.py ──→ 本地NPU识别
    │
    └─ PD1 = 1 ──→ cloud_ocr.py ──→ 云端识别
                      │
                      ▼
              scripts/script.py ──→ 飞书推送
```

## 常见问题

### Q: 本地 OCR 提示 "OCR可执行文件不存在"
A: 检查 `local/chineseocr/build/chineseocr` 是否存在，`local/config.txt` 中 `OCR_EXE_PATH` 是否正确。

### Q: 本地 OCR 段错误
A: 使用 v3 模型目录（`chineseocr/model/v3/`），v2 模型可能与当前 NPU 驱动不兼容。

### Q: 可视化图片中文标注显示方框
A: 安装中文字体：`sudo apt install -y fonts-noto-cjk`

### Q: 飞书推送失败
A: 检查 `scripts/config.txt` 中的 `FEISHU_APP_ID`、`FEISHU_APP_SECRET`、`FEISHU_RECEIVE_ID` 是否正确，运行 `python scripts/script.py --test` 测试。

### Q: 摄像头未检测到
A: 脚本会自动使用 `image/image.png` 备用图片并发送飞书告警。检查：`ls /dev/video*` 和 `v4l2-ctl --list-devices`

### Q: GPIO 命令无权限
A: gpio (WiringPi) 无需 root 权限。如果 `gpio readall` 报错，检查是否安装了 WiringPi：`dpkg -l | grep wiringpi`

## 相关链接

- PaddleOCR GitHub：https://github.com/PaddlePaddle/PaddleOCR
- AI Studio 星河社区：https://aistudio.baidu.com/paddleocr
- OcrLite：https://github.com/ouyanghuiyu/chineseocr_lite

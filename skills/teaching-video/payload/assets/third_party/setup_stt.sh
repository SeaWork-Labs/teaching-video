#!/usr/bin/env bash
# ---------------------------------------------------------------------------
# 离线 STT 环境准备（一次性，允许联网）。
# 完成后：assets/third_party/stt-main/venv（Python3.11 + faster-whisper）
#         assets/third_party/stt-main/models（small + medium 权重）
# 注意：只有「环境准备」需要联网；正式转写（local_stt.py）严格离线、零外连。
# 用法：bash assets/third_party/setup_stt.sh
# ---------------------------------------------------------------------------
set -euo pipefail
HERE="$(cd "$(dirname "$0")" && pwd)"
STT="$HERE/stt-main"
VENV="$STT/venv"
MODELS="$STT/models"

# 1) uv（Python 版本管理器）
if ! command -v uv >/dev/null 2>&1; then
  echo "[setup] 安装 uv ..."
  brew install uv
fi

# 2) 独立 Python 3.11 虚拟环境（faster-whisper / torch 不支持 3.12+）
if [ ! -x "$VENV/bin/python" ]; then
  echo "[setup] 创建 Python 3.11 venv ..."
  uv venv --python 3.11 "$VENV"
fi

# 3) 安装依赖（自动化适配层只用 faster-whisper，不装 torch/flask/Web 界面）
echo "[setup] 安装 faster-whisper ..."
"$VENV/bin/python" -m pip install -q --upgrade pip
"$VENV/bin/python" -m pip install -q \
  "faster-whisper==1.2.1" "ctranslate2" "opencc-python-reimplemented"

# 4) 预下载模型（环境准备阶段联网，正式转写时不再下载）
mkdir -p "$MODELS"
echo "[setup] 预下载 small / medium 模型（约 1.9GB，仅一次）..."
"$VENV/bin/python" - "$MODELS" <<'PY'
import sys
from faster_whisper import WhisperModel
root = sys.argv[1]
for m in ("small", "medium"):
    print(f"  - 下载 {m} ...")
    WhisperModel(m, download_root=root)
print("模型就绪。")
PY

echo "[setup] 完成。正式转写示例："
echo "  $VENV/bin/python scripts/local_stt.py <最终音轨/视频> --model medium"

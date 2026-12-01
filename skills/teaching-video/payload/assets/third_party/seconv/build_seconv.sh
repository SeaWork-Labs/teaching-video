#!/usr/bin/env bash
# ---------------------------------------------------------------------------
# 从源码构建 Subtitle Edit 的无头命令行工具 SeConv（跨平台，无需 GUI）。
# 完成后产物在 assets/third_party/seconv/build/.../seconv/bin/Release/net10.0/。
# 用法：bash assets/third_party/seconv/build_seconv.sh
# ---------------------------------------------------------------------------
set -euo pipefail
HERE="$(cd "$(dirname "$0")" && pwd)"
ROOT="$(cd "$HERE/.." && pwd)"
ARCH="$ROOT/archives"
BUILD="$HERE/build"

# 1) .NET SDK（SeConv 为 .NET 项目）
if ! command -v dotnet >/dev/null 2>&1; then
  echo "[seconv] 安装 .NET SDK ..."
  brew install dotnet
fi
# 让其它工具能找到 dotnet 运行时（Homebrew 安装布局）
if [ -d "$(brew --prefix dotnet 2>/dev/null)/libexec" ]; then
  export DOTNET_ROOT="$(brew --prefix dotnet)/libexec"
fi

# 2) 解压 Subtitle Edit 源码
rm -rf "$BUILD"
mkdir -p "$BUILD"
ZIP="$ARCH/SubtitleEdit-v5.3.0-source.zip"
if [ ! -f "$ZIP" ]; then
  echo "[seconv] 未找到源码存档：$ZIP"
  echo "         最小化交付包不含 archives（为控制体积已移除）；请从 SubtitleEdit 官方发布页获取 5.3.0 源码，"
  echo "         放到该路径后重试。无 .NET 环境时可用 scripts/verify_subtitles.py 做等价字幕校验。"
  exit 2
fi
echo "[seconv] 解压源码 ..."
unzip -q "$ZIP" -d "$BUILD"
SRC="$(find "$BUILD" -maxdepth 1 -type d -name 'subtitleedit-*' | head -1)"

# 3) 构建 SeConv
echo "[seconv] 构建（约 1 分钟）..."
dotnet build "$SRC/src/seconv/SeConv.csproj" -c Release

OUT="$SRC/src/seconv/bin/Release/net10.0"
echo "[seconv] 完成。可执行入口：$OUT/seconv.dll"
echo "  校验：dotnet \"$OUT/seconv.dll\" lint <review.srt>"
echo "  信息：dotnet \"$OUT/seconv.dll\" info <review.srt>"

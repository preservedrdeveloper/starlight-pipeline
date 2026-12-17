# Starlight Pipeline

用 Python 处理 Seestar 已堆栈的三通道 16 位 FITS，输出无损 RGB16 PNG。所有图像计算都在本地进行，使用数值滤波和亮度曲线，不调用生成模型。第一套预设复现了猎户座大星云的处理流程。

## 启动星空暗房

开发环境使用 Python 3.11+、Node.js 22+ 和 Make。网页无需 npm 安装依赖。在 macOS 或 Linux 上运行以下命令，首次启动会自动创建 .venv 并安装 Python 依赖。

```sh
make web
```

打开 http://127.0.0.1:8765 ，拖入一张堆栈图。可通过 `make web PORT=9000` 更换端口。退出时按 Ctrl+C。服务仅监听本机，每次处理一张图，不把文件写入项目目录。网页限制为 96 MiB 和 1200 万像素，超出时请用 CLI。

选择文件后能看到目标、尺寸、位深、文件大小和可读取的曝光信息。点缩略图查看各阶段，开启「对比原图」拖动分界线。前三步使用相同的显示曲线。缩放和平移只影响查看范围。

浏览器在 Web Worker 里做快速预览。先按整数倍分箱到长边最多 1920 像素，边缘不足一格时略去余数，再做二次曲面背景拟合、保留亮点的平滑和反双曲正弦拉伸。最终预览为 8 位 PNG。预览仅用于调参，不能代表全尺寸渲染的每一个像素。导出的 TOML 可以传给命令行。

本机网页的「导出 16 位 PNG」把文件送到本机 Python 进程，执行与 CLI 相同的完整流程，保留原始分辨率。使用 M42 的裁切视图时，先处理完整图像再裁切。独立静态网页只提供快速预览和参数下载，用户选择的 FITS 不会发送到网站。私有示例文件独立于代码仓库。

## 构建与测试

| 命令 | 用途 |
| --- | --- |
| make setup | 初始化开发环境 |
| make format | 自动修复并格式化 Python 代码 |
| make lint | Ruff 检查和 JavaScript 语法检查 |
| make test | Python 单元与集成测试，以及 Node.js 预览测试 |
| make build | 隔离构建 wheel、源码包并用 Twine 检查 |
| make check | 执行静态检查、测试和构建 |
| make clean | 清理构建产物，保留虚拟环境和照片 |

Python 入口是 src/starlight/web.py，网页文件位于 src/starlight/static。engine.js 负责读取 FITS 和预览算法，worker.js 调度计算，studio.js 管理交互。增加参数时请同步更新 Settings、网页可调参数、服务端白名单和 TOML 导出，并用相同配置检查网页与 CLI 输出。

## 仅安装命令行

使用 Python 3.11 或更新版本。以下命令在项目根目录执行，适用于 macOS 和 Linux。

```sh
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -e .
starlight --help
```

## 处理照片

把本地文件路径赋给 INPUT。双引号能保留文件名中的空格。初次处理新目标时建议先看全图。

```sh
INPUT="data/stack.fit"
starlight "$INPUT" out/full.png
starlight "$INPUT" out/orion.png --preset m42
starlight "$INPUT" out/detail.png --preset m42 --view detail
starlight "$INPUT" out/wide.png --preset m42 --view wide
```

默认输出完整画面。内置 m42 针对 2160 × 3840 的特定构图，特写为 1360 × 1700，宽视场为 1926 × 3424。先对整幅拟合背景和拉伸，再裁切。换了构图要检查裁切位置。已有文件默认不会被覆盖，确认后可加 `--force`。

## 用自己的参数

```sh
cp src/starlight/m42.toml custom.toml
# 编辑 custom.toml 后运行
starlight "$INPUT" out/experiment.png --preset custom.toml
```

| 参数 | 怎么调整 |
| --- | --- |
| exclude | 背景拟合排除椭圆。依次为中心横纵坐标、水平和垂直半径，分别除以宽和高。原点在左上角 |
| noise_scale | 控制分离星点与云气时的残差阈值。提高阈值可能会把暗星纳入平滑层 |
| stretch | 反双曲正弦变换的尺度，越小越容易提亮暗部，也会放大噪声 |
| contrast | 多尺度局部对比度。出现光晕时调低 |
| highlights | 核心额外压暗的强度。无法恢复采集时已饱和的像素 |
| stars | 星点层亮度增益 |
| balance 和 saturation | 星云的 RGB 增益和饱和度。属于显示调色，不能用于光度测量或分离发射线 |
| black | 暗背景的 RGB 基准，按 0 到 255 设置，最终量化为 16 位 |
| views | 自定义视图名，对应左上角 x、y 和宽、高，单位为原图像素 |

## 代码入口

```python
from pathlib import Path
from dataclasses import replace
from starlight.cli import process, read_rgb, write_png
from starlight.config import load_settings

image = read_rgb(Path("data/stack.fit"))
cfg = replace(load_settings("m42"), contrast=0.85)
result = process(image, cfg)
write_png(Path("out/softer.png"), result)
```

- `cli.py` 读取 FITS 主图，应用 BZERO 和 BSCALE，按 RGB 三平面处理。数组形状为 (3, H, W)。底层 write_png 会替换目标文件。
- `background.py` 避开目标，在小块中取截尾均值，通过迭代加权最小二乘拟合各通道的四次曲面。
- `filters.py` 按局部亮度残差降权，估计平滑云气和较细结构。卷积在边界重新归一化。
- `render.py` 分别处理暗部、核心和星点，再合成 PNG。要尝试另一种色彩映射，可以先从白平衡所在的循环开始。
- `config.py` 校验参数。增加新预设只需要一个 TOML 文件。参数范围或新开关可在 Settings 里改。

## 可选中文标注

需要 Inkscape、ImageMagick 7 和思源系列 Noto Sans CJK SC、Noto Serif CJK SC 字体。仅用于原构图的 M42 特写。

```sh
python examples/annotate_m42.py "$INPUT" out/detail.png out/notes.png --date 2026-12-16
```

脚本按 FITS 天球坐标系将五个星点或星团中心投影到裁切图。星名和坐标在 STARS 和 overlay 中，暗尘带等弥散结构使用手工锚点。星点偏离当前模板超过 10 个排版单位时会停止，避免沿用错误标注。日期由你指定，不传则留空。星表编号采用 HD、M 和 NGC。可参考 [SIMBAD](https://simbad.cds.unistra.fr/simbad/) 核对坐标。

## 验证

```sh
make test
python examples/compare.py reference.png out/detail.png --tolerance 1
```

测试使用本地计算的数值样本，不需要真实照片。第二条命令需在激活虚拟环境后运行，用于可选的 RGB16 回归比对，需自行准备同构图、同尺寸的参考成片。原始 M42 样本为 54 帧、每帧 10 秒的堆栈。在开发环境中，Python 特写与早期 C++ 版本逐通道最大差值为 1 个 16 位色阶。不同平台的浮点运算可能略有差异。

## 输入限制与隐私

只接收主图为 RGB 三平面的 16 位 FITS。当前流程从已堆栈图开始，不做单帧配准、暗场标定或拜耳解码。大面积云气占满画面时，背景曲面可能扣掉部分真实信号，建议先检查全图再调整排除区域。处理八百万像素图像建议预留数 GB 可用内存。

FITS 头可能包含精确拍摄位置、设备编号和日期。请将数据放在默认忽略的 data 目录。导出的 PNG 不复制原始文件头。仓库中不包含观测文件或成片。

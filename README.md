<img src="src/starlight/web/static/shixing-icon.svg" alt="银杏叶与星光" width="72" />

# 拾星 · Starleaf

拾起来自过去的光。 *Collecting light from the past.*

从 Seestar 单帧 FITS 开始堆叠，也可直接打开已有堆叠图，输出线性 Master FITS 或调色后的 RGB16 PNG。所有图像计算都在本地进行，使用数值滤波和亮度曲线，不调用生成模型。第一套预设复现了猎户座大星云的处理流程。

## 启动星空暗房

启动本机网页需要 Python 3.11+ 和 Make。运行前端测试还需要 Node.js 22+。网页无需 npm 安装依赖。在 macOS 或 Linux 上运行以下命令，首次启动会自动创建 .venv 并安装 Python 依赖。

```sh
make web
```

打开 http://127.0.0.1:8765 ，拖入一张堆栈图。可通过 `make web PORT=9000` 更换端口。退出时按 Ctrl+C。服务仅监听本机，每次处理一张图，不把文件写入项目目录。本机暗房的单图上限为 192 MiB 和 1200 万像素。

## 第一次堆叠

1. 在 Seestar 开始观测前打开「保存单帧」。保留同一目标、构图、曝光和滤镜的单帧，并另存设备合成的 FITS 作对照。
2. 运行 `make web`，在「单帧堆叠」多选或拖入亮场文件。取消勾选不想使用的帧。第一轮建议使用全部可用帧、逆方差加权和 4σ。计算期间可以查看阶段和进度。
3. 查看参考帧、星点数、星点宽度 FWHM、噪声估计、配准 RMS 误差和权重。FWHM 和 RMS 的单位为像素。青色图越亮，覆盖越充分。金色图越亮，被剔除的样本越多。预览缩小时分别取区域内最小覆盖和最大剔除数。
4. 下载 Master FITS 和 JSON 报告，再改参数做第二次实验。改变堆叠设置、勾选或重新选文件会清除当前堆叠结果。点击「进入暗房」可直接处理合成图。之后调色只需重跑渲染。关闭页面前保存需要的文件。
5. 做对照时保持输入顺序、勾选、保留比例与后期设置一致。先选择等权平均并关闭异常剔除，再逐项启用加权或剔除。比较同一片空白天空的噪声、亮星周围的残差和边缘覆盖。单独比较设备合成图时还要确认两边实际采用的曝光数量与像素尺度。

## 用 CLI 处理文件夹

以下命令从同一个目录读取未压缩的 .fit、.fits、.fts 文件，按文件名排序，不递归。也可以按所需顺序提供多个文件路径。将输出放在输入目录之外。默认保护现有文件，--force 也不能覆盖输入。

```sh
make setup
.venv/bin/starlight stack data/lights -o out/master.fits --report out/quality.json
.venv/bin/starlight stack data/lights -o out/mean.fits --method mean --sigma 0 --keep 1 --tile 256
.venv/bin/starlight out/master.fits out/photo.png --preset auto
```

## 堆叠的输入和输出

- 本机网页每次接收 2 至 512 帧，含表单开销的整个请求上限为 12 GiB。Flask 在本机临时目录缓冲上传，一个请求打开多份文件。留足临时磁盘空间。大批量、内存紧张、文件句柄受限时直接使用 CLI。
- 使用同一设备和采集设置的 16 位主图。每边至少 128 像素，每帧最多 1200 万像素。支持 RGB 三平面或带 RGGB、GRBG、GBRG、BGGR 标记的二维拜耳亮场。按存储行顺序解释 BAYERPAT，应用 XBAYROFF 和 YBAYROFF，双线性解码。缺失排列不猜测。需用真实单帧确认具体固件的排列与颜色。
- EXPTIME 必填且以秒计。核对尺寸、通道、BZERO、BSCALE、目标、滤镜、曝光、增益、合并像素、设备及 CALSTAT 和 DARKCOR 标记。像素完全相同的副本会被拦下。缺少校准字段时无法判断设备做过哪些校准。此版按采集端已处理的数据使用，不额外做暗场、平场或偏置校准。
- 线性 Master 主图为三通道 float32，保留输入信号量级。COVERAGE 和 REJECTED 扩展分别记录每个像素有效帧数和因异常被剔除的帧数。画面外样本不参与统计。STACKCNT 和 TOTALEXP 按成功纳入的整帧计算，边缘的实际覆盖可能更少。
- 合成图仅带目标、滤镜、曝光和堆叠参数等必要字段。不会复制设备标识、观测位置和原始 WCS。报告里的 index 从 1 开始，按提交顺序编号，跳过网页中未勾选的帧，不写入路径。请保留原始观测文件和顺序。
- 在本机使用 `POST /stack/<uuid>` 提交 multipart 表单的多个 frames，响应为 FITS。使用同一标识的 GET 查询阶段与最后一份报告。两者都要同源并带 X-Starlight 请求头，处理锁与暗房共用。下一个批次会替换上一份状态。服务使用单进程多线程，无持久任务队列。

## 堆叠代码导览

先读 `stacking/pipeline.py` 中的 stack。它接收一组路径或可寻址的本地文件，返回 MasterFrame。渲染可以直接使用内存里的数组。

```python
from pathlib import Path
from starlight.stacking import StackOptions, stack, save_master
from starlight.pipeline import prepare_rgb
from starlight.image_io import write_png

files = sorted(Path("data/lights").glob("*.fit"))
master = stack(files, StackOptions(method="weighted", sigma=4, keep=1), progress=print)
save_master(Path("out/master.fits"), master)
job = prepare_rgb(master.image, master.metadata, preset="auto")
write_png(Path("out/photo.png"), job.render())
```

| 源文件 | 负责的步骤 |
| --- | --- |
| stacking/models.py | StackOptions、逐帧统计、参考坐标系和 MasterFrame |
| stacking/session.py | 检查文件头、检查重复像素、按窗口读取、Bayer 解码 |
| stacking/quality.py | 复用 Photutils 星点检测，按局部二阶矩估算宽度、偏心率，按星点数、形状和噪声进行相对排名。keep 在 (0, 1] 内，向上取整且至少保留两张可用帧 |
| stacking/registration.py | 最高分帧作参考。Astroalign 初配后，按互为最近邻的星点迭代拟合旋转和平移。至少 6 对星点且匹配数达到较小候选集的 20%，最终 RMS 小于 0.8 像素。跳过失败帧 |
| stacking/integration.py | 按通道将各帧的背景中位数平移至参考值，逆映射采样，剔除异常并按每像素有效权重合成。时间维度的 RGB 分块上限 64 MiB，另需单帧分析、统计临时数组与合成图内存 |
| stacking/export.py | 写入浮点 FITS 及两张计数图 |
| stacking/cli.py、web/stacking.py、web/static/stack.js | 命令行、HTTP 接口与本机工作区 |

mean 是等权平均，weighted 按亮度残差噪声估计的逆方差加权。剔除与加权独立。默认阈值 4σ，可选 2 至 10，CLI 传 0 或 Python 传 None 关闭。只在至少 5 帧有效的位置按时间轴进行中位数和 MAD 剔除，设置空间噪声下限来缓解小样本误剔除。任一通道异常时整个 RGB 样本退出。若所有候选都被剔除则回退到原有效样本。

这套算法面向单次、同视场观测。背景归一化只校正加性偏移，没有做透光率标定。星点宽度是近似估计，排名分数只作同批相对比较。星点稀少、严重变形、中心饱和或云层遮挡时要复查结果。初配使用随机抽样，临界帧的匹配结果可能不同。未实现跨夜自动分组、Drizzle 或混合曝光 HDR。

## 第一次处理一张照片

1. 在「输入文件」选择 Seestar 堆栈后的 RGB16 FITS。文件名、目标、尺寸、帧数和曝光来自你选择的文件。文件头没有的曝光字段会留空。
2. 选择「背景模型」。这是从原始信号中实际扣掉的背景，按第 1 到第 99 百分位单独拉伸。若模型中能清楚看到星云轮廓，请检查构图与 TOML 的 exclude。背景模型不会叠在成片上。
3. 切换「原图」「背景校正」「降噪层」看中间结果。这三幅图使用固定显示曲线。本机降噪层展示细节分量，最终渲染才重新合并星点。耗时仅指各步骤的计算，不含浏览器下载时间。
4. 在「拉伸成片」点「对比原图」，拖动中线。点「1:1」检查局部，拖动图像平移。调整拉伸尺度时，数值越小，暗部通常越亮。
5. 本机模式下，改好一组参数后点「应用参数并重新渲染」。等待期间仍能查看上一版成片。系统会禁用旧结果的下载，直到新渲染完成。下载 16 位 PNG 时直接保存预览使用的文件，无需重复计算。屏幕显示精度由浏览器和显示器决定。
6. 导出 TOML 保存当前处理参数。命令行使用 `--preset starlight.toml` 重放。使用特写裁切时同时指定 `--view detail`。下载始终保存成片，星点圆圈、对比线、屏幕缩放和临时平移不会写入。

## 如何读检测结果

**RGB 直方图** 按通道分为 256 组，纵轴为 log(1 + 数量)。中间图统计显示用的 8 位像素，本机成片直接统计原生 16 位输出。勾选「输入信号」查看拉伸前的线性数值。黑端和白端是三个通道中达到或越过数值上下限的样本总数，同一像素可能贡献多个样本。这些数值不能单独用来判断传感器是否过曝。

**候选星点** 在背景校正后、拉伸前测量。点击「标记星点」查看最亮的至多 250 个候选位置。切换到背景模型会暂时隐藏圆圈。计数包括未画圈的候选点。星云亮核、热像素和密集星群可能造成误检或漏检。亮度、饱和度和降噪滑块不会修改这一步的输入。

| 项目 | 本机 Python 工作台 | 私有静态网页 |
| --- | --- | --- |
| 处理位置 | 本机回环地址，首次选择和重新渲染时发送到本机进程 | 浏览器 Web Worker，照片不会发送到网站 |
| 输出 | 原画幅或预设裁切，RGB16 PNG | 分箱后长边最多 1920 像素，RGB8 PNG |
| 渲染 | 与 CLI 共用 Python 处理核心 | 轻量 JavaScript 算法，调参自动刷新 |
| 背景 | 四次曲面拟合，支持 TOML 排除椭圆 | 二次曲面拟合，固定中心保护区 |
| 检测 | Photutils DAOStarFinder，假设 FWHM 3 像素，阈值参数 5σ | 分箱图局部峰值与邻域检查，结果仅供参考 |
| 输入统计 | 当前裁切范围的完整像素 | 分箱均值，去掉不足一格的边缘，缩小示例不提供原始统计 |

两种模式各自导出当前成片，算法和星点计数不能跨模式直接比较。需要最终精度时请选择本机模式。私有站点用去掉文件头的 preview.bin 作为示例，源码包不含个人照片。请用 `make web` 启动本机版。

## 构建与测试

| 命令 | 用途 |
| --- | --- |
| make setup | 初始化开发环境 |
| make format | 自动修复并格式化 Python 代码 |
| make lint | Ruff 检查和 JavaScript 语法检查 |
| make test | Python 单元与集成测试，以及 Node.js 预览测试 |
| make test-ui | 运行本机与静态页面的浏览器测试 |
| make benchmark | 使用 12 张模拟 RGB 帧比较平均和加权剔除。附加 BENCH_ARGS=--full 使用 6 张 2160 × 3840 模拟 Bayer 帧。峰值内存为进程累计高水位 |
| make build | 隔离构建 wheel、源码包并用 Twine 检查 |
| make check | 执行静态检查、测试和构建 |
| make clean | 清理构建产物，保留虚拟环境和照片 |

GitHub Actions 在 Python 3.11 和 3.13 上执行检查、构建和安装验证，在 3.11 上额外运行桌面和移动视口的浏览器测试。测试全部使用数值样本。运行浏览器测试需要 Chrome 或 Chromium，可指定已安装的文件路径。

```sh
make check
CHROME_BIN="/Applications/Google Chrome.app/Contents/MacOS/Google Chrome" make test-ui
```

Linux 可使用 `CHROME_BIN="$(command -v google-chrome)" make test-ui`。若已安装 Playwright 管理的 Chromium，直接运行 `make test-ui` 即可。

## 模块与运行方式

项目只构建一个 Python 安装包。运行 `make web` 后，同一个 Flask 应用提供网页和 HTTP 接口。界面资源随包安装，无需启动前端进程、数据库或后台队列。命令行通过同一个渲染入口运行，可以单独使用。

| 想修改的功能 | 在 src/starlight 中查看 |
| --- | --- |
| 命令行参数、覆盖文件保护 | cli.py |
| 预设匹配、画幅校验、渲染与裁切 | pipeline.py 中的 prepare 和 RenderJob |
| 设置校验、FITS 和 PNG 读写 | config.py、image_io.py |
| 数值计算的执行顺序、阶段计时 | core/stages.py |
| 背景、降噪和星点合成 | core/background.py、core/filters.py、core/render.py |
| 直方图、星点检测、诊断视图 | diagnostics/analysis.py、diagnostics/inspection.py |
| Flask 应用、同源校验、请求和响应 | web/__init__.py、web/routes.py |
| 内嵌操作界面、图像查看和统计图 | web/static/ 下的 studio.js、viewer.js、histogram.js |
| 本机请求、浏览器轻量处理 | web/static/ 下的 native.js、worker.js、engine.js、diagnostics.js |

阅读代码时从 `pipeline.prepare` 开始。它读取堆栈图并生成一个 RenderJob。CLI 和网页都调用 `job.render()`，先在原始分辨率计算，再裁切。诊断模块通过 observe 回调查看同一次渲染的中间结果。只有 HTTP 接口把 PNG 字节转换成 JSON 所需的 Base64。直接调用计算核心不依赖 Flask。

```python
from pathlib import Path
from starlight.pipeline import prepare
from starlight.image_io import write_png

job = prepare(Path("data/stack.fit"), preset="auto")
write_png(Path("out/full.png"), job.render())
```

`auto` 只在 FITS 的 OBJECT 为 M42 且图像为 2160 × 3840 时启用原构图预设，其他情况按通用预设处理。命令行仍默认使用通用预设。自定义 TOML 在 Python 中用 Path 传入。网页只接受内置名称。

处理函数接收上一步的 StageResult 和 Settings，返回新的 StageResult。中间图按 RGB 三平面排列，使用 float32，最后一步输出 uint16。artifacts 携带后续步骤需要的数组，elapsed_ms 记录计算时间。背景模型由输入减去校正图的对应位置获得，不参与后续的图像计算。

要新增一个处理步骤，在 core/stages.py 的 STAGES 中接入函数，保留下游依赖的图层。观察回调只读，避免原地修改或持有所有全尺寸数组。若还要展示新视图，同步更新 inspection.py、viewer.js 和浏览器测试。增加滑块时同步检查 Settings、网页选项、服务端参数白名单和 TOML 导出。

本机网页向 `POST /inspect` 发送未压缩的 FITS 字节和查询参数，取回包含图像和统计的 JSON。最终 PNG 解码后直接用于查看和下载。保留 `POST /render` 作为只需要 PNG 的接口。两者均要求同源、`Content-Type: application/octet-stream` 和 `X-Starlight: 1`，一次只处理一个任务。

## 以后部署到单台服务器

WSGI 入口为 `starlight.web:app`。网页和接口使用同一域名，静态资源已经打进 wheel。默认只信任本机地址，当前版本没有公网登录保护。若以后部署，请先配置访问认证、HTTPS、可信主机和正确的同源转发，再用生产 WSGI 服务托管。渲染锁仅在单进程内生效，内存有限时先使用单个进程，按实际图像尺寸测量峰值内存并设置请求超时。当前保持本机默认设置。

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
from starlight.pipeline import process
from starlight.image_io import read_rgb, write_png
from starlight.config import load_settings

image = read_rgb(Path("data/stack.fit"))
cfg = replace(load_settings("m42"), contrast=0.85)
result = process(image, cfg)
write_png(Path("out/softer.png"), result)
```

- `image_io.py` 读取 FITS 主图，应用 BZERO 和 BSCALE，按 RGB 三平面处理。数组形状为 (3, H, W)。底层 write_png 会替换目标文件。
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

暗房直接读取 RGB 三平面的 16 位 FITS，本机还可读取按相同信号尺度保存的 32 位浮点合成图。静态网页仅预览 RGB16 堆叠图，不支持单帧堆叠。大面积云气占满画面时，背景曲面可能扣掉部分真实信号，建议先检查全图再调整排除区域。处理八百万像素图像建议预留数 GB 可用内存。

FITS 头可能包含精确拍摄位置、设备编号和日期。请将数据放在默认忽略的 data 目录。导出的 PNG 不复制原始文件头。仓库中不包含观测文件或成片。

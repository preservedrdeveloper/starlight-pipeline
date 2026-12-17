<img src="src/starlight/web/static/shixing-icon.svg" alt="银杏叶与星光" width="72" />

# 拾星 · Starleaf

拾起来自过去的光。 *Collecting light from the past.*

从 Seestar 单帧 FITS 开始堆叠，也可直接打开已有堆叠图，输出线性 Master FITS 或调色后的 RGB16 PNG。所有图像计算都在本地进行，使用数值滤波和亮度曲线，不使用生成式图像处理。可以让 DeepSeek 根据统计报告建议堆叠参数。模型没有图像访问权或执行权限。第一套预设复现了猎户座大星云的处理流程。

## 启动星空暗房

启动本机网页需要 Python 3.11+ 和 Make。运行前端测试还需要 Node.js 22+。网页无需 npm 安装依赖。在 macOS 或 Linux 上运行以下命令，首次启动会自动创建 .venv 并安装 Python 依赖。

```sh
make web
```

如果 macOS 自带的 Python 版本低于 3.11，可以使用 Homebrew 安装 Python 3.12 后运行以下命令。已创建的虚拟环境不会随 `PYTHON` 参数自动切换版本。如果之前安装失败且旧环境版本不足，请先用 `python3.12 -m venv --clear .venv` 重新创建项目的虚拟环境。它会清除该环境中原有的依赖。

```sh
brew install python@3.12
make setup PYTHON=python3.12
make web
```

安装脚本会检查 Python 版本，并确保虚拟环境内的 pip 至少为 23，再安装基于 pyproject.toml 的 editable 包。旧环境中出现 setup.py 或 setup.cfg 找不到的错误时，可更新代码并重试 `make setup`，无需添加 setup.py。

打开 http://127.0.0.1:8765 ，拖入一张堆栈图。可通过 `make web PORT=9000` 更换端口。退出时按 Ctrl+C。服务仅监听本机，每次处理一张图，不把文件写入项目目录。本机暗房的单图上限为 192 MiB 和 1200 万像素。

## 查看画幅与局部色彩映射

暗房只有一个「打开 FITS / 更换 FITS」入口，仍支持拖入文件。文件尺寸和曝光信息在预览上方。默认预览按完整画幅比例调整尺寸；「铺满」扩大至整个工作区（可能暂时裁切显示），「适应画面」恢复完整画幅，「大图」扩大至整个窗口，按 Esc 退出。缩放、平移和视图模式不改变导出尺寸或内容。

本机暗房的「局部色彩映射」提供一种可选的冷蓝模拟配色，例如将玫瑰星云的内部与红色外围分开表现。默认关闭，不会按目标名称自动调色。

**推荐：自动生成配色预览。** 点击「自动生成配色预览」后，程序在完整传感器的降噪弥散层上分析主要红色区域，使用实际信号估计亮度倍率，然后显示普通 RGB、仅亮度增强、当前色的柔和/平衡/浓郁映射以及其他三种目标色（最多八张）。点击任一方案才会采用相应的映射参数并重新渲染全分辨率成片。默认放大显示同一选区的真实采样特写，可切换全幅；不改变导出裁切。关闭对话框不改变参数或已渲染的照片。按照当前画幅生成预览，当前尚未应用的其他调色参数也参与计算。

- `core/nebula_region.py`：在长边不超过 384 个采样点的弥散层上做中值和高斯平滑，依据红色超额、背景中位数和 MAD 阈值寻找主要连通区域，估算几何中心及第 90 百分位半径。区域太小、太大、太细、接触边缘、存在竞争区域或不在当前画幅时，不强行生成方案。这个中心只是几何估计，不是天体识别、物理空腔检测或光谱分离。
- `diagnostics/palette_proofs.py`：一次背景校正、降噪和原分辨率渲染层准备；对多个亮度、色相、色度、强度及半径组合，仅计算当前画幅长边不超过 768 像素的采样输出，并转为 8 位预览。重复或变化不明显的方案会省略。候选使用新版亮度保留的显示空间映射，默认不需要 AI 或外部 API，不向外部上传图片。
- `diagnostics/palette_metrics.py`：对相同输入派生的弥散、中心、外围、背景及亮星掩膜统计实际候选的显示亮度、RGB 中位数、外围红色超额、背景亮度、保护星点差异 P95 与高光比例。自动亮度以弥散中位数约 80/255 为显示目标，倍率限制 1–3.5；信号不足时不放大。这些值不是测光、光谱或视觉质量评分。
- 选中方案后仍走原有完整 RGB16 渲染流程、TOML 配方与 CLI 重放。缩小采样可能漏掉细小星点，最终以原分辨率成片为准。
- 未找到可靠区域时可展开「手动微调」。当前版本仅支持单个主要区域的圆形近似、四种模拟目标色与连续色相微调，不会自动寻找多处不同色彩，也不处理缺少可用红色信号的区域。相关阈值是启发式，尚未用大量真实观测标定。

**可选：AI 科学参考配色建议。** 在「AI 设置」配置 DeepSeek API Key（也支持环境变量）。在配色预览窗口展开「让 AI 提议配色」，查看完整的待发送统计，点击「确认发送给 DeepSeek」才会请求同一 DeepSeek Flash 接口（按量计费）。

- 通过已有 WCS/星点匹配核验后，在本机计算主要红色区域附近的星表中心。只有去掉坐标的天体 ID/类型、星点匹配计数、核验状态、设备标签（明确为未核验）、白名单滤镜以及红色弥散信号与已渲染候选的标量摘要可以进入报告。星表中心落在附近不表示拍到了该天体的某元素。
- 模型只看到上述报告、实际已渲染方案的参数/量化指标及内置的 NASA 科学参考。引用资料必须选自当前报告（通用哈勃说明；确认匹配到玫瑰星云相关编号或 M42 时添加相应 SHO 示意参考）。这不是在线光谱检索服务，也不是从 RGB 反解独立光谱。
- 确认请求仅含服务端签发的报告 token，10 分钟有效；签名防止客户端篡改报告。模型不能读取图像、星点坐标、任意 FITS 头或调用工具。返回值限定为已有候选方案及其确切目标色、简短理由、检查项和可验证的参考 ID；不能推荐未渲染组合，也不能自行判断照片的美学质量。
- 点击「采用建议参数」只填入本地 UI；必须单独点击「应用参数并重新渲染」才会改成片。新配色仍由同一数值算法执行并记录在 TOML 配方。若无密钥、报告过期、模型返回不合法、无法检测可靠红色区域，本地流程仍可用。模型解释属于待验证的建议，不能当作光谱结论。

**手动微调：**

1. 展开「局部色彩映射」，调整强度，或点击「在图上选择中心」再点击星图（首次选点将强度设为 0.75）。
2. 独立调整弥散亮度倍率（只增强有红色弥散信号的区域）、映射强度、目标色浓度、色相、半径与中心位置。未应用时的虚线圆只是预览辅助，实际区域会平滑羽化，并受到原始红色弥散信号的限制。
3. 点击「应用参数并重新渲染」，与原图比较。将强度设为 0 恢复原色，将弥散亮度倍率也设为 1 恢复无额外增强的普通 RGB。导出的 16 位 PNG 含已应用的配色，不含辅助线。使用「导出参数」或堆叠配方保留参数。

| 参数 | 默认 | 含义 |
| --- | --- | --- |
| palette_model | legacy（旧配方）；新 UI 默认 display | 旧版兼容或新版显示空间映射 |
| palette_gain | 1 | 红色弥散亮度倍率，1–3.5 |
| palette_hue | 0 | 新版色相偏移，−35° 至 +35° |
| palette_chroma | 0.6 | 新版目标色浓度，0–1.2 |
| palette_strength | 0 | 色彩映射强度，0–1 |
| palette_target | blue | 冷蓝、青蓝、紫色或金色（blue / cyan / violet / gold） |
| palette_x / palette_y | 0.5 / 0.5 | 中心，完整传感器坐标归一化至 0–1（左上为原点） |
| palette_radius | 0.18 | 半径相对于完整画幅短边的比例，0.03–0.8 |

`core/palette.py` 计算红色弥散支持、软边选区与亮星保护权重。新版先按已有信号提升拉伸后的弥散亮度，经高光压缩后，再在显示 RGB 空间混合目标色相与色度，保持加权弥散亮度，自动限制到 RGB 色域，最后合成星点。增强不局限于着色圆形区域，着色则受空间与信号掩膜双重限制。不引入新亮度结构，不影响背景校正和星点检测。旧 TOML 无 palette_model 时仍走原先算法。映射在裁切之前执行，导出参数可用 CLI 的 `--preset starlight.toml` 重放（若使用特写，请同时指定相应 `--view`）。原始 FITS 不变。

这是艺术化的 RGB 映射，不是 O III 光谱分离或氧元素分布测量。暗星、星晕和边缘可能仍受颜色混合影响，不能宣称所有星点完全不变。它不适用于真正的科学测光；用于展示时建议注明模拟配色。静态浏览器预览不提供此功能。

## 直方图与成片体检

在暗房处理流程中选择任一阶段，RGB 直方图下方会显示当前阶段的解读。原图、背景校正和降噪层采用固定显示曲线，背景模型另行拉伸；这些预览的黑白端不能当作成片或传感器的曝光诊断。勾选「输入信号」查看 FITS 导入值（限制在 0–65535 范围，不代表传感器原始饱和度）。最终成片统计的是实际导出 RGB16。

- 横轴为通道数值（黑 → 亮），纵轴为每个数值区间的数量，对数显示且每张图自动缩放。移动指针、点击或聚焦图表按左右键查看当前区间的 R/G/B 计数。每个通道有 256 个 bin；16 位时一个 bin 包含 256 个值。
- 暗部占比 = 最低 32 个 bin 的通道值数 / 所有 RGB 通道值数。黑端和白端只统计触及范围上下限的通道值（不是整个端点 bin，也不是像素数）。暗天空占多数不等于欠曝，不要求三条曲线重合或居中。
- 选「拉伸成片」可见天空亮度、弥散亮度、背景起伏、估计天空 RGB 和区域覆盖。亮度使用渲染器的 RGB 加权平均，归一化至 0–255 显示单位。后台 `diagnostics/tone.py` 在同一画幅的背景校正图上按长边最多 768 个采样点、5×5 中值滤波与残差 MAD 估计近零天空和连续正信号区域；孤立亮点被排除。区域少于 64 个样本或 2% 时不报告相应值。区域独立于降噪、拉伸和配色，便于同一画幅、预设下比较。亮度取区域中位数，背景起伏取天空局部亮度残差的 MADσ（不是传感器噪声、科学测光或真实天体分割）。天空 RGB 需与设定底色一起看，不要求三通道相同。
- 成片体检为本地启发式提醒：白端 ≥0.1%、黑端 ≥0.5%、估计天空亮度 >32、背景起伏 >3、弥散显示亮度 <60 或与天空的显示亮度差 <25（并有足够区域、未触发端点/天空亮度提醒；仅在想进一步突出星云时尝试）。这些阈值不是通用最佳画质标准，弱信号、密集星场或充满画面的星云可能导致区域估计失准。请以放大成片的实际细节为准。建议按钮只定位对应控件，不修改参数。较小的拉伸尺度会使现有信号更亮。
- 每次只改一个参数，再点击「应用参数并重新渲染」。同一输入、画幅和预设下展示与上一张成片的区域亮度、背景起伏差值；参数未应用时明确提示仍显示上次结果。换图或画幅/预设改变时清除比较基线。浏览器简化模式只提供全局分布和端点提醒。本功能无需 LLM、不上传数据、不改变图像输出。

## 自动识别天体

运行 `make web`，在本机星图暗房打开带天球坐标（WCS）的 RGB FITS。预览下方的「天体识别」会自动列出结果。整个识别过程离线运行，不调用 AI，不上传照片。静态浏览器预览版没有此功能。

- 蓝色标记表示照片中实际检测到、与亮星表唯一匹配的星点。看「匹配偏差」可以了解实测位置离星表预测位置有多远。
- 金色标记表示画幅内的深空天体星表中心。它只说明位置，不能证明星云或星系在这次曝光里可见。画面可能只包含中心在画外的星云边缘，此时不会列出该星云。
- 筛选恒星或深空天体，选择目标后点「定位」。标注优先放在两侧较暗的空白处，用细线指向目标。画面拥挤时优先显示选中的目标。缩放和平移会重新排版。对比模式和背景模型隐藏标注。
- 「保存标注图」基于当前裁切范围内的完整成片另存 8 位 PNG，保留当前分类和目标优先级。它不截取屏幕缩放区域。「导出 16 位 PNG」和 Drive 的 processed.png 始终是无标注成片。

支持以度为单位、赤经在前的 J2000 或 ICRS TAN 和 TAN-SIP 变换（CD 或 CDELT 与 PC）。堆叠输出沿用实际合成参考帧的天球坐标，忽略站点、设备和拍摄时间等头字段。缺少 WCS 时可换用设备导出的带坐标堆叠 FITS。当前不提供无坐标盲解，支持的视场中心到角点约小于 20°。

识别沿用校正后亮度图上最亮的 250 个候选点，在 2 像素半径内双向排除歧义。至少需要 3 颗匹配星，星点密集时根据随机重合估计提高门槛。未通过核验时保留原有暗房功能。这里的中位偏差只统计已配对的星点，不能代表全图定标精度。星表未校正自行，快速移动的近邻星、过曝星、密集星团和小裁切区域可能漏配。

离线数据包含 41,394 颗亮星和 12,159 个深空天体。列表每类最多展示 80 个目标，优先常用名称和亮天体。详见 [HYG 和 OpenNGC 数据来源、授权与重建说明](src/starlight/astrometry/CATALOG.md)。

## 艺术排版与 ChatGPT 提示词

在本机暗房打开已通过坐标核验的 FITS，完成调色和裁切后，在「天体识别」中选好分类与主角，点「艺术排版」。排版使用当前裁切范围内的完整成片，不受暗房的平移和缩放影响。候选包括主角和当前分类中最多两个配角，优先有常用名称的天体。深空目标仅代表星表中心，请自行判断是否值得标注。

1. 选「相册版」让主角只出现在标题里，或选「只放标题」「标注」对比。展开「微调文字与引线」选择标题位置、字体、色调、各条引线方向和可选中文题记。位置不足时会提示省略的目标。
2. 可选「用 ChatGPT 试排」。检查提示词后点「复制提示词」，自行粘贴到聊天窗口。可追加审美偏好，例如「主角只放在标题，保留两侧留白」。只需发送文字。复制受限时按提示手动复制。
3. 粘贴返回的 JSON，点「预览方案」。程序只接受当前画幅模板中的键、限定选项和最多 24 个汉字、空格或中文标点。画幅编号基于尺寸和候选天体的相对位置等信息，用于减少误用。选错主角、方案过期或格式错误时请重新复制模板。早期独立小样的 JSON 缺少画幅编号，需要重新生成。
4. 用「看底图」「原尺寸」检查结果。不满意可微调或撤销上一次修改，确认后点「保存相册 PNG」。输出 starleaf-album.png，按当前画幅原尺寸另存 8 位 PNG。关闭面板后可继续编辑，换图、重新处理或切换候选组合时会重置方案。常规 16 位 PNG 与 Drive 归档内容不变。

本功能无需 API 密钥，不发送网络请求。提示词只包含画幅比例和编号、候选目标的名称、编号、位置来源、归一化坐标与排版模板，不含照片、像素、文件名、拍摄地点、FITS 头或手写题记。聊天服务只能根据这段文字给出建议。天体名称及锚点由本地星表和实测结果决定，浏览器在独立画布上排字和绘制引线。不同设备的可用字体会影响排版。

## 归档到 Google Drive

本机网页支持把完成的作品存入自己的 Google Drive。此功能可选，平时启动、调色、堆叠和本地下载都不连接 Google。纯静态预览页不提供归档。本机单用户版由电脑上的 Python 进程持有授权，切勿把这个进程开放到局域网或公网。

1. 在 [Google Cloud 控制台](https://console.cloud.google.com/) 选择或创建项目，启用 Google Drive API，配置 Google Auth Platform 的授权同意页面。外部应用处于测试状态时，将自己的 Google 账号添加为测试用户。可参考 [Google 官方 Python 指南](https://developers.google.com/workspace/drive/api/quickstart/python)。
2. 创建类型为「桌面应用」的 OAuth 客户端，下载 JSON。在本机执行 `mkdir -p ~/.config/starleaf`，将 JSON 存成 `~/.config/starleaf/google-client.json`。不要把文件放进仓库或发送到聊天中。
3. 在项目目录执行 `make drive-auth`，在这台电脑打开的浏览器里授权。使用回环地址、PKCE 和单个 `drive.file` 权限，只能访问应用创建或用户明确授予访问权的文件。本机令牌放在 `~/.config/starleaf/drive-token.json`，包含刷新令牌，按私密凭据保管。更换账号或授权过期时重新执行此命令。
4. 执行 `make web`。渲染或堆叠完成后点「归档到 Google Drive」。打开窗口只核对账号，检查邮箱、文件名、文件大小和目录。目录默认按本机导出日期命名，可以改成观测日期和目标，如「2026-12-17 玫瑰星云」。确认上传后可点链接查看云端目录。
5. 停用时删除本机的 `drive-token.json`，在 [Google 账号的第三方连接](https://myaccount.google.com/connections) 中撤销授权。已上传的文件保留在 Drive。

| 入口 | 默认选中 | 可另外勾选 |
| --- | --- | --- |
| 暗房直接导入 FITS | processed.png（16 位成片） | settings.toml（调色参数） |
| 单帧堆叠完成 | stack.toml、report.json | master.fits（拾星合成图） |
| 从堆叠进入暗房 | processed.png | master.fits、recipe.toml（堆叠与调色配方）、report.json |

原始亮场和外部导入的 FITS 不进上传列表。Master FITS 可包含目标名称、天球坐标、曝光和滤镜信息，配方和报告包含输入摘要、帧序号或质量统计。需要重放堆叠时，请另行保存原始单帧。

归档只使用「我的云端硬盘 / Starleaf / 自选目录」中带本应用标记的目录。不会修改共享权限。遇到已共享、非本人所有或多个匹配项目会停止。逐个文件分块上传，使用 SHA-256 校验。同名同内容跳过，同名不同内容停止，请换目录另存。已完成的文件不会回滚。网络中断可重新确认，已完成的文件会被核对，未完成的单个文件在新请求中从头上传。请避免多个拾星进程同时写入同一目录。

## 第一次堆叠

1. 在 Seestar 开始观测前打开「保存单帧」。保留同一目标、构图、曝光和滤镜的单帧，并另存设备合成的 FITS 作对照。
2. 用 `make web` 启动「单帧堆叠」，拖入一组亮场，点「分析并配准」。网页按文件名排序。先看星点宽度和背景随文件顺序的变化，点击趋势图可定位到对应的帧。背景取三个通道背景中位数的平均，平移量是配准变换中平移向量的长度，包含绕画面中心旋转带来的影响。
3. 取消勾选不需要的帧，或展开「高级筛选与合成」。表格会列出排除原因和预计权重，图上同步更新累计入选曝光。评分只在这一批内比较。第一轮建议保留全部可用帧，采用逆方差加权和 4σ。
4. 点「开始堆叠」。青色图越亮，覆盖越充分。金色图越亮，被剔除的样本越多。预览缩小时分别取区域内最小覆盖和最大剔除数。下载 Master FITS、报告和配方，或点「进入暗房」直接调色。
5. 返回堆叠页调参数，旧合成结果会从堆叠页清除，分析可继续复用。暗房保留已打开的那次结果，需再次点击「进入暗房」切换到新结果。建议逐次只改一个参数，对比同一块天空的噪声、亮星周围的残差和边缘覆盖。

## 离线试用堆叠调参

1. 在源码仓库运行 `make demo`。脚本会在 out 下新建一个独立目录，生成 30 张模拟亮场，在第 13 至 16 帧人为调亮背景、减弱星光。它会运行本地分析，在条件允许时做两次实际合成，把统计和实验结果写入该目录的 observation.json。无需密钥或真实照片。
2. 运行 `make web`，打开「单帧堆叠」，选中这 30 张 .fit 文件，点击「分析并配准」。在「堆叠调参」选择综合平衡、保留微弱星云或优先星点锐度，点击「生成本地报告」。
3. 查看标记帧和可用帧中位数，比较四个保留比例。只有当前保留 100%、标记组不超过 24 组、手选参考帧未被标记、还能留下至少两帧且能排除至少一帧时，可预览仅排除标记帧。应用预览会更新勾选或保留比例并清除旧合成结果，请先保存。它不会删除源文件，也不会启动堆叠。
4. 有合适的本地方案时，可查看参数变化、入选帧数、曝光总秒数和入选单帧的 FWHM 中位数，点「采用本地参数」试用。网页不会根据这些数字预测成片质量。点「开始堆叠」才能验证成片效果。仅 demo 脚本针对已知的空白区域计算红通道标准差，该指标无法单独代表星云信噪比。网页端的 experiments 暂为空。

## LLM Provider 扩展

堆叠和配色共用一个很小的接口 `LLMProvider.generate_json(system_prompt=..., report=...)`。它只接收固定提示与经用户确认的脱敏报告，返回未受信任的 JSON；`advisor/response.py` 与对应任务 validator 始终在本地检查输出。模型不能执行工具或自行渲染。图像 pipeline 不依赖任何 provider。

默认仅注册 DeepSeek。要增加其他服务，新增一个 `llm/<provider>.py` adapter，在 `llm/providers.py` 登记 ProviderSpec（名称、模型、环境变量、密钥页面、factory）。启动时用 `STARLEAF_LLM_PROVIDER=<已注册 ID> make web` 选择；后端只接受注册 ID，不允许浏览器注入服务地址。UI 自动展示当前 provider，凭据各自保存到 `config/<provider>.key`，不会跨 provider 复用。无需更改 advisor 业务逻辑、参数校验或数值渲染。当前不提供运行时多 provider 选择器；其他真实服务待新增适配器后才能使用。

## 可选的 DeepSeek 调参建议

默认离线运行。运行 `make web` 后，打开右上角「AI 设置」，粘贴 DeepSeek API Key 并点击「保存到本机」。堆叠和配色建议共用这一配置。密钥保存在启动目录的 `./config/deepseek.key`（在仓库运行 make web 时即项目根目录），重启自动读取。它以明文保存在本机（新目录权限 0700、密钥文件 0600，macOS/Linux），不回显、不写入浏览器存储，整个 config/ 目录已加入 Git 忽略和构建排除列表。不要分享该目录或将其上传到云端。保存不会发起网络验证或产生 API 费用。配置文件优先于环境变量；点击「清除本机密钥」删除配置文件后恢复环境变量（如有）。仅在本机使用，勿向公网暴露带有密钥的服务。

也可以在本机 Bash 中用以下命令启动，密钥由终端隐藏输入：

```bash
read -rsp 'DeepSeek API key ' key && echo
DEEPSEEK_API_KEY="$key" make web
unset key
```

先点「生成本地报告」，展开「查看待发送的统计报告」核对内容。仅点击「向 DeepSeek 请求调参建议」时，本机后端才会把报告和固定说明发给 [DeepSeek API](https://api-docs.deepseek.com/zh-cn/)，使用 deepseek-flash。服务按量计费。目标编号、滤镜、设备型号只接受有限的格式或枚举，未知值留空。不会发送像素、文件名、路径、原始时间、站点坐标、序列号、输入摘要或任意文件头文本。报告仍包含观测特征，请在发送前检查。

模型只能返回文字说明、指标名和候选参数。它不能访问图片、调用工具、启动堆叠或修改像素。后端用预览摘要校验待发报告，只接受白名单内的参数和值，并用本地选帧逻辑核算整组改动。手动取消的帧保持排除。若方案排除了指定的参考帧、入选不足两帧，或要求调整无法生效的剔除参数，后端会拒绝方案。

1. 对照「AI方案」的参数和曝光变化。合成权重或异常值剔除可能不改变入选帧数，需要实际合成才能看出差异。模型对天气、跟踪和对焦的解释仍需核实。
2. 先保存已有合成结果。点击「采用AI参数」只填入设置、刷新选帧预览并清除堆叠页的旧结果。继续手动改动前，可点「撤销调参」恢复上一组参数。撤销不会恢复旧成片。
3. 确认设置后，单独点「开始堆叠」，本地数值算法才会读取单帧完成合成。原始 FITS 保持只读。更改选帧设置或处理目标会清除旧建议。没有密钥、请求超时或响应无效时，离线流程仍可用。

## 诊断依据和限制

- `advisor/report.py` 构造版本 2 报告。configuration.sigma 为 0 表示关闭剔除。capabilities 列出当前批次允许建议的值。统计范围是成功测量和配准的帧，包含手动排除的帧。RMS 不计入配准基准帧。每组最多 10 帧，保留原始编号，若全部 DATE-OBS 可解析且唯一则按拍摄时序分析，否则按输入顺序。图表仍按文件顺序显示。
- `advisor/statistics.py` 计算分位数、MAD、前后四分之一中位数变化和部分指标的 Spearman 相关性。可用帧不足 8 张时跳过异常检测。规则同时要求偏离中位数至少 3 倍标准化 MAD 和一定的实际变化幅度。检查星点宽度增加 20%、偏心率增加 0.15、或背景升高至少 20% 且超过 5 倍噪声并伴随星点减少至少 25%。最多返回 24 组，超出时标记省略数量。
- 保留比例建议采用启发式规则。综合、星云、锐度模式分别要求相对全部合格帧至少保留 80%、90%、50% 的曝光，同时入选帧宽度中位数至少降低 5%、10%、3%。取满足条件的最高保留比例，否则维持全部合格帧作基线。这些阈值尚未在真实 Seestar 单帧上标定。
- `advisor/tuning.py` 限制模型可建议的保留比例、合成方式、剔除阈值和迭代次数（1 至 5 次）。至少 8 张可用帧时，最少星点数可取第 10 百分位向下取整，最大 FWHM、偏心率和 RMS 可取第 90 百分位向上保留三位小数，或取 0 取消条件。模型不能指定参考帧、分块大小或单帧勾选。
- 离线方案独立于模型。保留全部且目标并非微弱星云时，可根据异常类型尝试一道阈值，最多减少 20% 的入选帧。等权平均且噪声第 90 百分位超过第 10 百分位的 1.3 倍时，可建议对比逆方差加权。没有合适的对照时不显示方案。
- `web/advisor.py` 提供同源 POST `/stack/<uuid>/advisor`。请求包含 stack、indices 和 objective，可选 balanced、faint_nebula 或 sharp_stars。首次返回报告、confirmation 和本地方案 local_trial。只有再提交匹配的 confirm 才会调用 `advisor/stack.py`，通过 `llm/` 中配置的 provider 适配器，返回 advice 和本地核算的 trial。没有实际改动时 trial 为空。网页通过 advisor.js 展示结果。

## 选帧和堆叠参数

| 控件 | 默认值 | 对结果的影响 |
| --- | --- | --- |
| 最少星点数、最大 FWHM、最大偏心率、最大 RMS | 0 | 0 表示不设该条件。FWHM 和 RMS 用像素表示。偏心率越低，星点越圆。测量或配准失败的帧始终排除 |
| 保留质量排名 | 全部可用帧 | 先应用手动勾选和阈值，再从剩下的帧中保留 100%、90%、80% 或 50%。数量向上取整，尽可能保留至少两帧 |
| 合成参考帧 | 入选中最高分 | 决定输出网格和背景基准。手选帧必须勾选且通过阈值，会占一个保留名额。改参考帧只需重新组合坐标变换。配准统计仍相对最初的配准基准 |
| 合成方式 | 逆方差加权 | 可改等权平均。表中权重是全局权重，每个像素按实际覆盖与剔除结果重新归一化 |
| 异常值剔除、迭代上限 | 4σ、3 次 | 网页支持关闭、3σ、4σ、5σ，最多迭代 1 至 10 次。每个位置需有至少 5 帧有效样本 |
| 分块边长上限 | 256 像素 | 网页可选 128、256 或 512。较小的块降低工作内存，可能增加读取次数 |

## 用 CLI 处理文件夹

以下命令从同一个目录读取未压缩的 .fit、.fits、.fts 文件，按文件名排序，不递归。也可以按所需顺序提供多个文件路径。将输出放在输入目录之外。默认保护现有文件，--force 也不能覆盖输入。

```sh
make setup
.venv/bin/starlight stack data/lights -o out/master.fits --report out/quality.json
.venv/bin/starlight stack data/lights -o out/mean.fits --method mean --sigma 0 --keep 1 --tile 256
.venv/bin/starlight out/master.fits out/photo.png --preset auto
```

## 重放网页实验

在堆叠页导出 `starleaf-recipe.toml`。如果还要复现调色，在暗房中应用参数后选择「导出堆叠与调色配方」。配方保存勾选编号、堆叠设置和可选的渲染设置。它不包含图像、文件名和路径。保留整批原文件，包括未勾选的帧。CLI 会验证按顺序计算的像素与关键文件头摘要，避免将第 3 帧的选择误用于另一批数据。

```sh
.venv/bin/starlight stack data/lights --recipe starleaf-recipe.toml -o out/replay.fits --report out/replay.json --png out/replay.png
```

省略 `--png` 只运行堆叠。没有渲染设置时，`--png` 使用 auto 预设。重放会重新分析原始帧，依赖版本和浮点环境可能影响结果。可编辑配方的 [stack] 和 [render] 表做对照实验。`--recipe` 与单独的堆叠参数互斥。原有的 `starlight.toml` 仅用于暗房的 `--preset`。

## 堆叠的输入和输出

- 本机网页每次接收 2 至 512 帧，含表单开销的整个请求上限为 12 GiB。Flask 在本机临时目录缓冲上传，一个请求打开多份文件。留足临时磁盘空间。大批量、内存紧张、文件句柄受限时直接使用 CLI。
- 使用同一设备和采集设置的 16 位主图。每边至少 128 像素，每帧最多 1200 万像素。支持 RGB 三平面或带 RGGB、GRBG、GBRG、BGGR 标记的二维拜耳亮场。按存储行顺序解释 BAYERPAT，应用 XBAYROFF 和 YBAYROFF，双线性解码。缺失排列不猜测。需用真实单帧确认具体固件的排列与颜色。
- EXPTIME 必填且以秒计。核对尺寸、通道、BZERO、BSCALE、目标、滤镜、曝光、增益、合并像素、设备及 CALSTAT 和 DARKCOR 标记。像素完全相同的副本会被拦下。缺少校准字段时无法判断设备做过哪些校准。此版按采集端已处理的数据使用，不额外做暗场、平场或偏置校准。
- 线性 Master 主图为三通道 float32，保留输入信号量级。COVERAGE 和 REJECTED 扩展分别记录每个像素有效帧数和因异常被剔除的帧数。画面外样本不参与统计。STACKCNT 和 TOTALEXP 按成功纳入的整帧计算，边缘的实际覆盖可能更少。
- 合成图仅带目标、滤镜、曝光和堆叠参数等必要字段。不会复制设备标识、观测位置和原始 WCS。报告里的 index 从 1 开始，按提交顺序编号，保留未勾选帧的编号和排除原因，不写入路径。请保留原始观测文件和顺序。
- 本机缓存一批单帧和配准结果。文件用数字编号写入独立的系统临时目录。点击清空、替换批次或闲置 30 分钟会清理缓存。关闭页面时浏览器尝试释放缓存。异常终止进程可能留下临时文件。多个标签页共用一个批次，过期后需重新分析。
- HTTP 接口同源并要求 X-Starlight 请求头，使用单进程和暗房共用的处理锁。对 `/stack/<uuid>/analyze` 用 POST 提交 multipart 的 frames。对同一批的 `/preview` 和 `/integrate` 子路径用 POST 提交 JSON，例如 `{"indices":[1,2,4],"stack":{"method":"mean","sigma":0}}`，分别返回选帧报告和 FITS。对 `/stack/<uuid>` 用 GET 查阶段与最后一份报告，DELETE 清理缓存。原有的一次性 POST 保留。

## 堆叠代码导览

先读 `stacking/pipeline.py`。一次性处理可以调用 `stack(files)`。要多次尝试不同配置，保留 analyze 的结果并保持源文件可读且不变。preview 只计算选帧方案，stack_analyzed 按同一逻辑合成。

```python
from pathlib import Path
from starlight.stacking import StackOptions, analyze, preview, stack_analyzed, save_master
from starlight.pipeline import prepare_rgb
from starlight.image_io import write_png

files = sorted(Path("data/lights").glob("*.fit"))
analysis = analyze(files, progress=print)
options = StackOptions(method="weighted", sigma=4, keep=0.9)
plan = preview(analysis, options)
print(plan["accepted"], plan["seconds"])
master = stack_analyzed(analysis, options, progress=print)
save_master(Path("out/master.fits"), master)
job = prepare_rgb(master.image, master.metadata, preset="auto")
write_png(Path("out/photo.png"), job.render())
```

| 源文件 | 负责的步骤 |
| --- | --- |
| stacking/models.py | StackOptions、逐帧统计、参考坐标系和 MasterFrame |
| stacking/session.py | 检查文件头、检查重复像素、按窗口读取、Bayer 解码 |
| stacking/quality.py | 复用 Photutils 星点检测，按局部二阶矩估算宽度、偏心率，按星点数、形状和噪声进行相对排名 |
| stacking/selection.py | 合并手选与质量筛选、重算参考坐标和归一化权重 |
| stacking/recipe.py | 校验堆叠参数、读取有版本号的 TOML 配方 |
| web/cache.py | 管理本机单批次临时文件、分析结果和过期清理 |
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
| make drive-auth | 在本机浏览器授权 Google Drive，可选 |
| make format | 自动修复并格式化 Python 代码 |
| make lint | Ruff 检查和 JavaScript 语法检查 |
| make test | Python 单元与集成测试，以及 Node.js 预览测试 |
| make test-ui | 运行本机与静态页面的浏览器测试 |
| make benchmark | 使用 12 张模拟 RGB 帧共用一次分析，比较平均和加权剔除。附加 BENCH_ARGS=--full 使用 6 张 2160 × 3840 模拟 Bayer 帧。峰值内存为进程累计高水位 |
| make build | 隔离构建 wheel、源码包并用 Twine 检查 |
| make check | 执行静态检查、测试和构建 |
| make clean | 清理构建产物，保留虚拟环境和照片 |

GitHub Actions 在 Python 3.11 和 3.13 上执行检查、构建和安装验证，在 3.11 上额外运行桌面和移动视口的浏览器测试。测试全部使用数值样本。Drive 测试使用 Google 官方客户端和模拟 HTTP 响应，无需账号、授权或真实上传。运行浏览器测试需要 Chrome 或 Chromium，可指定已安装的文件路径。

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
| 天球坐标、星表、配对与中文标注 | astrometry/coordinates.py、astrometry/catalog.py、astrometry/identify.py、web/static/sky.js |
| 相册方案与校验、绘制、交互 | web/static/album.js、album-paint.js、album-ui.js |
| 直方图、星点检测、诊断视图 | diagnostics/analysis.py、diagnostics/inspection.py |
| Google Drive 归档与本机授权 | publishing/drive.py、publishing/auth.py、web/drive.py、web/static/drive.js |
| 堆叠调参、统计报告与模型接口 | advisor/tuning.py、advisor/report.py、advisor/stack.py、llm/、web/advisor.py |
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

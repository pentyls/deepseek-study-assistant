# DeepSeek 截屏学习助手 (Study Assistant)

一个轻量、跨平台（Windows / macOS / Linux）的桌面端学习助手：通过**全局快捷键框选屏幕题目**，直接调用 **DeepSeek 原生多模态视觉模型 (`deepseek-flash`)**，流式展示深度思考推导过程与分步解答。

## 核心特性

- **原生多模态识图解题**：直接对接 DeepSeek V4.1-Flash (`deepseek-flash`) Vision API，一步完成题目识图与推理，无需本地部署额外 OCR。
- **实时框选截屏遮罩**：按下全局快捷键（默认 `Ctrl+Alt+S`）或点击「框选截屏」，全屏暗化预览，拖动选区实时高亮显示并标注像素尺寸，松开鼠标立即解题（支持多屏与 HiDPI 缩放）。
- **多种图片输入方式**：除框选截屏外，还支持 `Ctrl+V` 直接粘贴剪贴板截图，或 `Ctrl+O` 导入本地题目图片。
- **深度思考 & 流式渲染**：支持开启/关闭 DeepSeek Thinking Mode（`low` / `high` / `max`），实时流式渲染思考过程（可一键折叠）与 Markdown 分步解答，并显示耗时与 Token 用量。
- **桌面学习体验优化**：支持窗口置顶悬浮、截屏前自动隐藏主窗口、补充提问重新解答、一键复制 Markdown 解答，以及内置「测试连接」的图形化设置面板。
- **极简依赖**：基于 Python 标准库 `tkinter` + `urllib` + `Pillow` 构建，安装极快、启动轻盈。

## 快速开始

### 1. 安装依赖

需要 Python 3.10 及以上版本：

```bash
cd study_assistant
pip install -r requirements.txt
```

> 核心运行仅需 `Pillow`；`mss` 和 `pynput` 为推荐增强依赖（用于更快的多屏截取以及 Windows / macOS 全局快捷键）。Linux X11 环境下未安装 `pynput` 时也会自动回退到 `python-xlib`。

### 2. 配置 DeepSeek API Key

方式 A（推荐）：启动程序后点击右上角 **「⚙ 设置」**，填入你在 [DeepSeek 开放平台](https://platform.deepseek.com) 获取的 API Key，点击 **「测试连接」** 验证后保存即可（配置自动保存在系统用户配置目录，POSIX 下权限为 `0600`）。

方式 B：复制 `.env.example` 为 `.env` 并填写：

```bash
cp .env.example .env
# 编辑 .env 填入 DEEPSEEK_API_KEY=sk-...
```

### 3. 启动运行

```bash
python3 main.py
```

常用命令行参数：

```bash
# 使用自定义配置文件或代理地址
python3 main.py --base-url https://api.deepseek.com --model deepseek-flash

# 启动时直接加载一张题目图片并解答
python3 main.py --image ./question.png
```

## 快捷键说明

| 快捷键 | 功能 |
| --- | --- |
| `Ctrl+Alt+S`（可在设置中修改） | 全局触发框选截屏 |
| `Ctrl+Shift+S` | 窗口内触发框选截屏 |
| `Ctrl+V` | 粘贴剪贴板中的截图并解答 |
| `Ctrl+O` | 打开本地图片文件并解答 |
| `Enter`（补充说明框内） | 附带补充说明重新解答当前截图 |
| `Esc` | 取消框选截屏 / 停止正在生成的回答 |

## 运行测试

项目包含完整的配置、截屏编码、DeepSeek SSE 模拟服务端以及虚拟桌面 GUI 端到端测试：

```bash
# 运行核心单元与 API 集成测试
python3 -m unittest discover -s tests -p "test_*.py" -v

# Linux 下使用 Xvfb 运行含真实屏幕截取与 GUI 交互的端到端测试
xvfb-run -a -s "-screen 0 1280x800x24" python3 -m unittest discover -s tests -v
```

## 项目结构

```text
study_assistant/
├── main.py                              # 直接启动入口
├── pyproject.toml                       # 项目元数据与依赖定义
├── requirements.txt                     # pip 依赖清单
├── .env.example                         # 环境变量配置模板
├── src/study_assistant/
│   ├── app.py                           # CLI 参数解析与主程序启动
│   ├── config.py                        # JSON 持久化与 .env 配置管理
│   ├── capture.py                       # 跨平台屏幕截取、剪贴板读取与图片编码
│   ├── hotkey.py                        # 全局快捷键监听（pynput + Xlib 回退）
│   ├── deepseek_client.py               # DeepSeek Vision + Thinking SSE 流式客户端
│   └── ui/
│       ├── theme.py                     # 深色护眼主题与中文字体适配
│       ├── overlay.py                   # 全屏框选截屏遮罩层
│       ├── markdown_view.py             # Markdown 与深度思考过程富文本渲染
│       ├── settings_dialog.py           # 设置与连通性测试弹窗
│       └── main_window.py               # 悬浮主窗口
└── tests/                               # 单元测试与 GUI 端到端测试
```

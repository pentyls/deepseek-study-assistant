# DeepSeek 截屏学习助手 (Study Assistant)

一个极致小巧、跨平台（Windows / macOS / Linux）的桌面悬浮学习助手：平时仅占一条 **`312 × 40 px` 迷你悬浮胶囊**，通过全局快捷键框选屏幕题目，直接调用 **DeepSeek 原生多模态视觉模型 (`deepseek-flash`)** 与 **服务端联网搜索**，流式展示深度思考过程、Markdown 分步解答与可点击参考来源。

## 核心特性

- **迷你悬浮胶囊 + 一键展开卡片**：
  - 平时收起为 `312 × 40 px` 无边框置顶胶囊，可拖动到屏幕任意角落；
  - 截屏或粘贴图片后自动展开为紧凑解答卡片（默认 `396 × 480 px`，右下角 `◢` 支持自由缩放）；
  - 取消大面积预览栏，改为 36px 顶部缩略条（点击缩略图可弹窗查看原图），按 `Esc` 立刻缩回胶囊。
- **半透明调节 & 老板键快速显隐**：
  - 点击胶囊栏 **`◐`** 一键循环切换透明度（`100%` → `88%` → `75%`），或到设置中自由滑动调节；
  - 全局快捷键 **`Ctrl+Alt+H`** 一键隐藏/呼出悬浮窗，不遮挡视频或电子书。
- **DeepSeek 原生视觉 + 服务端联网搜索**：
  - 直接对接 DeepSeek V4.1-Flash (`deepseek-flash`) Vision API，无需额外 OCR；
  - 胶囊栏一键开关 **`联网`**（DeepSeek 服务端联网搜索 / 深度思考搜索 / 以图搜图）与 **`思考`**（Thinking Mode），流式显示实时搜索状态并在文末附带可点击的 **参考来源**。
- **极简依赖**：基于 Python 标准库 `tkinter` + `urllib` + `Pillow` 构建，安装极快、启动轻盈。

## 快速开始

### 1. 安装依赖（Python 3.10+）

```bash
git clone https://github.com/pentyls/deepseek-study-assistant.git
cd deepseek-study-assistant
pip install -r requirements.txt
```

### 2. 启动与配置

```bash
# Windows
python main.py

# macOS / Linux
python3 main.py
```

启动后屏幕右上角会出现迷你悬浮胶囊，点击 **`⚙`** 填入你在 [DeepSeek 开放平台](https://platform.deepseek.com) 获取的 API Key，点 **「测试连接」** 通过后保存即可。

## 快捷键说明

| 快捷键 | 功能 |
| --- | --- |
| `Ctrl+Alt+S`（可在设置中修改） | 全局触发框选截屏 |
| `Ctrl+Alt+H`（可在设置中修改） | 全局一键隐藏 / 显示悬浮窗 |
| `Ctrl+V` | 粘贴剪贴板截图并立即解答 |
| `Ctrl+O` | 打开本地图片并解答 |
| `Enter`（底部输入框内） | 附带补充说明重新解答当前截图 |
| `Esc` | 取消截屏 / 停止生成 / 收起卡片回胶囊 |

## 运行测试

```bash
# 核心单元与 API 集成测试
python3 -m unittest discover -s tests -p "test_*.py" -v

# Linux 下使用 Xvfb 运行完整 GUI 端到端测试
xvfb-run -a -s "-screen 0 1280x800x24" python3 -m unittest discover -s tests -v
```

"""Application entry point for DeepSeek Screenshot Study Assistant."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path
from typing import Optional, Sequence

from .config import load_config
from .ui.main_window import StudyAssistantWindow


def build_arg_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="study-assistant",
        description="DeepSeek 截屏学习助手（基于 deepseek-flash 原生多模态视觉 API）",
    )
    parser.add_argument(
        "--config",
        type=Path,
        default=None,
        help="自定义配置文件路径（默认保存在系统用户配置目录）",
    )
    parser.add_argument(
        "--base-url",
        type=str,
        default=None,
        help="临时覆盖 DeepSeek API Base URL（便于接入代理或本地测试）",
    )
    parser.add_argument(
        "--model",
        type=str,
        default=None,
        help="临时覆盖模型名称（默认 deepseek-flash）",
    )
    parser.add_argument(
        "--image",
        type=Path,
        default=None,
        help="启动时直接加载指定本地图片进行解答",
    )
    parser.add_argument(
        "--no-hotkey",
        action="store_true",
        help="禁用全局快捷键监听",
    )
    return parser


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = build_arg_parser()
    args = parser.parse_args(argv)

    cfg = load_config(args.config)
    if args.base_url:
        cfg.base_url = args.base_url
    if args.model:
        cfg.model = args.model
    cfg = cfg.normalized()

    app = StudyAssistantWindow(
        config_path=args.config,
        config_override=cfg,
        enable_global_hotkey=not args.no_hotkey,
    )

    if args.image is not None:
        from .capture import load_image_file

        img = load_image_file(args.image)
        app.after(120, lambda: app.set_image(img, auto_solve=True))

    app.mainloop()
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))

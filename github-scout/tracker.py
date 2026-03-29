#!/usr/bin/env python3
"""
GitHub Tracker - 包装入口点

这个文件是为了向后兼容而保留的入口点。
实际的实现位于 src/github_tracker/cli.py
"""

import sys
from pathlib import Path

# 将 src 目录加入 Python 路径，确保能找到 github_tracker 模块
_src_dir = Path(__file__).parent / "src"
if _src_dir.exists() and str(_src_dir) not in sys.path:
    sys.path.insert(0, str(_src_dir))

from github_tracker.cli import main

if __name__ == "__main__":
    main()

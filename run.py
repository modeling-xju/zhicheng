#!/usr/bin/env python3
"""智程提示词工坊 · 一键启动脚本。

用法：
    python run.py                 # 启动 http://127.0.0.1:8787（首次自动写入演示数据）
    python run.py --port 8788     # 换端口
    python run.py --reset         # 启动前把演示数据重置为初始 seed
    python run.py --open          # 启动后自动打开默认浏览器
    python run.py --no-seed       # 不自动写入演示数据（空库启动）

可选 AI 润色（默认关闭，纯本地规则引擎确定性生成）：
    set ZC_LLM_API_KEY=sk-...     # Windows PowerShell: $env:ZC_LLM_API_KEY="sk-..."
    set ZC_LLM_MODEL=deepseek-chat
    set ZC_LLM_BASE_URL=https://api.deepseek.com
"""

from __future__ import annotations

import argparse
import os
import sys
import webbrowser
from pathlib import Path

ROOT = Path(__file__).resolve().parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app import ai, seed  # noqa: E402
from app.server import create_server  # noqa: E402
from app.store import Store  # noqa: E402


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="run.py",
        description="智程提示词工坊：软件工程 + 项目管理双标准驱动的全流程提示词编排多 Agent 系统",
    )
    parser.add_argument("--host", default=os.environ.get("ZC_HOST", "127.0.0.1"), help="监听地址（默认 127.0.0.1）")
    parser.add_argument(
        "--port",
        type=int,
        default=int(os.environ.get("ZC_PORT", "8787")),
        help="监听端口（默认 8787，也可用环境变量 ZC_PORT）",
    )
    parser.add_argument("--db", default=os.environ.get("ZC_DB") or None, help="SQLite 数据文件（默认 data/workshop.db）")
    parser.add_argument("--reset", action="store_true", help="启动前重置为初始演示数据（会清空现有数据）")
    parser.add_argument("--no-seed", action="store_true", help="启动时不自动写入演示数据")
    parser.add_argument("--open", action="store_true", help="启动后自动打开浏览器")
    parser.add_argument("--quiet", action="store_true", help="关闭请求访问日志")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = _build_parser().parse_args(argv)
    db_path: Path | None = Path(args.db).expanduser().resolve() if args.db else None

    if args.reset:
        store = Store(db_path)
        try:
            seed.reset_demo(store)
        finally:
            store.close()
        print("演示数据已重置。")

    try:
        server = create_server(
            args.host,
            args.port,
            db_path,
            ensure_demo=not args.no_seed and not args.reset,
            quiet=args.quiet,
        )
    except OSError as exc:
        print(f"启动失败：{exc}", file=sys.stderr)
        print("端口可能已被占用，请换一个端口重试：python run.py --port 8788", file=sys.stderr)
        return 2
    except Exception as exc:  # 数据库路径不可写等
        print(f"启动失败：{exc}", file=sys.stderr)
        return 1

    port = server.server_address[1]
    shown_host = "127.0.0.1" if args.host in ("0.0.0.0", "::") else args.host
    url = f"http://{shown_host}:{port}"

    store = Store(db_path)
    try:
        project_count = len(store.list_projects())
    finally:
        store.close()

    cfg = ai.public_info()
    print("")
    print("  智程提示词工坊 · Zhicheng Prompt Workshop")
    print("  " + "─" * 52)
    print(f"  本地地址 : {url}")
    print(f"  演示数据 : {'已就绪' if project_count else '空库'}（{project_count} 个项目；主项目 13 条提示词 / 次项目 5 条）")
    if cfg.get("enabled"):
        print(f"  AI 润色  : 已启用（{cfg.get('provider')} · {cfg.get('model')}）；失败自动回退规则引擎")
    else:
        print("  AI 润色  : 未启用（默认本地规则引擎 · 确定性生成）")
        print("             需要时设置 ZC_LLM_API_KEY 后重启即可启用 DeepSeek 润色")
    print("  停止服务 : 按 Ctrl+C")
    print("  " + "─" * 52)
    print("")

    if args.open:
        try:
            webbrowser.open(url)
        except Exception:
            pass

    try:
        server.serve_forever(poll_interval=0.25)
    except KeyboardInterrupt:
        print("\n正在停止服务…")
    finally:
        server.server_close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

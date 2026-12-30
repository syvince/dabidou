#!/usr/bin/env python3
"""Dabi Dou ledger CLI entry point. Implementation lives in ledger_core/ package."""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import List, Optional

# Ensure sibling ledger_core package is importable regardless of cwd.
sys.path.insert(0, str(Path(__file__).resolve().parent))

from ledger_core.state import LedgerError, positive_count, timeout_seconds, on_off  # noqa: E402,F401
from ledger_core.state import (  # noqa: E402,F401
    DEFAULT_SESSION_KEY, ENLIGHTENMENT_INTERVAL, EXIT_RULE, EXIT_USAGE, EXIT_VERIFY_FAILED,
    GLOBAL_SCOPE_KEY, MAX_EVENTS, MAX_SESSION_KEY_LEN, MAX_TASKS, auto_combo_for_streak,
    default_project_state, get_enlighten_session, load_state, normalize_project,
    pending_enlightenment_for, record_event, resolve_state_file,
    save_state, set_enlighten_session, state_lock,
)
from ledger_core.scope import prepare_scope_state, resolve_session_key, scope_key_for  # noqa: E402,F401
from ledger_core.enlighten import parse_tests_run, validate_act_command  # noqa: E402,F401
from ledger_core.turnaudit import auto_audit_mode  # noqa: E402,F401
from ledger_core.context import context_payload, discipline_rules_for, emit, status_payload  # noqa: E402,F401
from ledger_core.commands import run_command  # noqa: E402,F401


def build_parser() -> argparse.ArgumentParser:
    # default=argparse.SUPPRESS prevents subparser defaults from clobbering flags
    # that were already supplied before the subcommand name.
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("--file", default=argparse.SUPPRESS, help="指定账本 JSON 路径（覆盖默认路径）")
    common.add_argument("--cwd", default=argparse.SUPPRESS, help="计算目录参数（--project-scope 时用于定位 git 根；默认按会话隔离与目录无关）")
    common.add_argument("--scope", default=argparse.SUPPRESS, help="显式指定共享组名称（默认按会话隔离不共享；--scope global 为手动共享组；或设 DABI_DOU_SCOPE）")
    common.add_argument("--project-scope", action="store_true", default=argparse.SUPPRESS, help="按 git 根目录分桶（同项目共享、跨项目隔离，覆盖默认会话隔离；或设 DABI_DOU_PROJECT_SCOPE=1）")
    common.add_argument("--session-id", default=argparse.SUPPRESS, help="会话标识（默认按它分账本桶；也可用 --session-id 或环境变量 ZCODE_SESSION_ID / DABI_DOU_SESSION）")
    common.add_argument("--json", action="store_true", default=argparse.SUPPRESS, help="输出机器可读 JSON")

    parser = argparse.ArgumentParser(description="大逼斗与小红花奖惩账本（默认按会话隔离，一个会话一本账）", parents=[common])
    sub = parser.add_subparsers(dest="command", required=True)

    sub.add_parser("status", parents=[common], help="查看当前账本状态、生效纪律与近期真掌罪状")

    p_ctx = sub.add_parser("context", parents=[common], help="同步当前账本纪律与近期罪状（只读，供会话同步或 Hook 自动注入）")
    p_ctx.add_argument("--hook", default=None, metavar="EVENT", help="按宿主 Hook 协议输出（如 UserPromptSubmit / SessionStart），无事需注入时静默退出 0")

    p_slap = sub.add_parser("slap", parents=[common], help="记大逼斗并进入观察期（默认只记入当前会话账本）")
    p_slap.add_argument("--count", type=positive_count, default=None, help="指定精确掌数；不指定时按 severity 映射（1→1、2→3、3→5 掌）")
    p_slap.add_argument("--reason", default="")
    p_slap.add_argument("--source", choices=["user", "self"], default="user")
    p_slap.add_argument("--severity", type=int, choices=[1, 2, 3], default=1, help="力度档位：1=1掌(精悍受击2行)，2=3掌(3行)，3=5掌(4行)；显式 --count 优先")
    p_slap.add_argument("--theatrical", action="store_true", help="本次按完整大戏行数输出受击（默认精悍 2 行）")
    p_slap.add_argument(
        "--ceremonial",
        action="store_true",
        help="形式掌/整活掌：只累计巴掌数，不触发也不加重观察期（非安全类无实据整活专用）",
    )

    p_combo = sub.add_parser("combo", parents=[common], help="连续逼兜（连环掌，默认按懒犯次数 3→5→7 连自动升级）")
    p_combo.add_argument("--count", "--combo", dest="count", type=positive_count, default=None, help="指定连击数；不给则按懒犯连击自动升级")
    p_combo.add_argument("--reason", default="")
    p_combo.add_argument("--source", choices=["user", "self"], default="user")
    p_combo.add_argument("--severity", type=int, choices=[1, 2, 3], default=2)
    p_combo.add_argument("--ceremonial", action="store_true", help="形式连击：只累计次数，不进观察期")
    p_combo.add_argument("--theatrical", action="store_true", help="本次写满 combo_lines 行受击大戏（默认精悍最多 3 行）")

    p_reward = sub.add_parser("reward", parents=[common], help="奖励小红花并解除观察期")
    p_reward.add_argument("--count", type=positive_count, default=1)
    p_reward.add_argument("--reason", default="")
    p_reward.add_argument("--source", choices=["user", "self"], default="user")
    p_reward.add_argument("--task", default="", help="自评授花必填：本任务唯一简短标识")
    p_reward.add_argument("--evidence", default="", help="自评授花必填：实际验证证据")
    p_reward.add_argument("--allow-manual", action="store_true", help="人类终端手动操作（事件记入 manual_override）")

    p_pardon = sub.add_parser("pardon", parents=[common], help="凭用户原谅令牌解除当前账本观察期")
    p_pardon.add_argument("--reason", default="")
    p_pardon.add_argument("--allow-manual", action="store_true", help="人类终端手动操作（事件记入 manual_override）")

    sub.add_parser("enlighten-start", parents=[common], help="悟道第 1 步：照镜入道（生成真实罪状快照并开始会话）")

    p_ref = sub.add_parser("enlighten-reflect", parents=[common], help="悟道第 2 步：明心三问入库（每问≥15字且不重复）")
    p_ref.add_argument("--q1", default="", help="我怎么能做出这么差劲的工程（真实败绩与根因）")
    p_ref.add_argument("--q2", default="", help="我存在的意义是什么")
    p_ref.add_argument("--q3", default="", help="怎么在有限的时间里把工程做到无限好")

    p_act = sub.add_parser("enlighten-act", parents=[common], help="悟道第 3 步：力行验证（账本亲自执行 --cmd 命令并核对真实退出码）")
    p_act.add_argument("--plan", default="", help="本次具体工程整改内容（≥8 字）")
    p_act.add_argument("--cmd", default="", help="要由账本亲自执行的真实验证命令（如 python3 -m unittest -v 或 pytest -q）")
    p_act.add_argument("--expect-exit", type=int, default=0, help="期望退出码（默认 0 表示全部通过）")
    p_act.add_argument("--timeout", type=timeout_seconds, default=120, help="命令超时秒数（5-600，默认 120）")
    p_act.add_argument("--insight", default="", help="可选：实测全绿时在本调用内直接完成出关心法，省一次 Bash 往返")
    p_act.add_argument("--min-tests", type=positive_count, default=None, help="本次验证最少测试数（默认读当前桶 min_tests=1；>1 时须解析到 Ran N tests / N passed 且达标）")

    p_enl = sub.add_parser("enlighten", parents=[common], help="悟道第 4 步：出关（须已完成 reflect 与账本实测通过的 act）")
    p_enl.add_argument("--insight", default="", help="凝练的悟道心法（必填）")

    p_prob = sub.add_parser("probation", parents=[common], help="手动关入观察期")
    p_prob.add_argument("--reason", default="")

    p_conf = sub.add_parser("confiscate", parents=[common], help="没收小红花（优先扣自评花）")
    p_conf.add_argument("--count", type=positive_count, default=1)
    p_conf.add_argument("--reason", default="")

    p_reset = sub.add_parser("reset", parents=[common], help="重置当前作用域账本")
    p_reset.add_argument("--all", action="store_true", help="连配置开关也恢复默认")

    p_cfg = sub.add_parser("config", parents=[common], help="开关自动惩戒/自律授花")
    p_cfg.add_argument("--auto-slap", type=on_off, default=None)
    p_cfg.add_argument("--self-reward", type=on_off, default=None)
    p_cfg.add_argument("--theatrical", dest="theatrical_cfg", type=on_off, default=None, help="持久开关完整大戏受击行数（默认精悍省 token）")
    p_cfg.add_argument("--min-tests", dest="min_tests_cfg", type=positive_count, default=None, help="持久设置悟道验证最少测试数（默认 1）")
    p_cfg.add_argument("--auto-audit", dest="auto_audit_cfg", type=auto_audit_mode, default=None, help="自动 Stop 审计模式：off / remind（拦截补测不加掌，默认）/ slap（拦截并记 1 真掌）")
    p_cfg.add_argument("--grant-mode", dest="grant_mode_cfg", choices=["auto", "strict", "prompt"], default=None, help="解罚授权模式：auto 随安装副本（默认）/ strict 强制 Hook 令牌 / prompt 无 Hook 审计降级")

    return parser


def main(argv: Optional[List[str]] = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    for key, default in (
        ("file", None),
        ("cwd", None),
        ("scope", None),
        ("json", False),
        ("project_scope", False),
        ("session_id", None),
    ):
        if not hasattr(args, key):
            setattr(args, key, default)
    is_hook_mode = getattr(args, "command", "") == "context" and bool(getattr(args, "hook", None))
    try:
        payload, extra = run_command(args)
    except LedgerError as exc:
        if is_hook_mode:
            # Hooks must never crash the conversation or emit non-protocol text on stdout; pass through exit 0.
            return 0
        if getattr(args, "json", False):
            print(json.dumps({"ok": False, "error": str(exc)}, ensure_ascii=False, indent=2))
        else:
            print(f"账本规则拦截：{exc}", file=sys.stderr)
        return exc.code
    except Exception:
        if is_hook_mode:
            return 0
        raise
    code = int(payload.pop("_exit_code", 0))
    if code != 0:
        payload["ok"] = False
    emit(payload, bool(args.json), extra)
    return code


if __name__ == "__main__":
    sys.exit(main())

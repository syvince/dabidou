---
name: dabi-dou
description: 奖惩账本管理与路由（冷静执行版）：查账、原谅解罚、共享组、开关与悟道进度管理；普通惩戒纠错路由到 big-slap，普通夸奖奖励路由到 little-red-flower，不重复加载。
---

# 奖惩账本管理（冷静执行版）

- `LEDGER` = `"<SKILL_DIR>/scripts/ledger.py"`。默认按会话隔离 `session:<session_id>`；显式 `--scope <组名>` 或 `--project-scope` 共享；解罚靠 Hook 令牌（`pardon`/`reward --source user`），模型严禁自解或偷用 `--allow-manual`。
- 路由：普通挨骂纠错（含“掌嘴/欠抽”等口语与夹带任务）只调 `Skill(skill="big-slap")`（或 Read `../big-slap/SKILL.md`）；奖励夸奖只调 `Skill(skill="little-red-flower")`。管理操作直接 Bash 跑 `status`、`pardon`、`config`、`confiscate`、`probation`、`reset`，不加载子技能。
- 共同底线：安全红线拒绝不受罚；事实底线高于认错（有证据被冤枉时不违心改错代码）；知行合一，结论与刚跑的真实输出一致；主动完善但不加戏。

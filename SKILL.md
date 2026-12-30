---
name: dabi-dou
description: 大逼斗与小红花奖惩账本管理入口：查账看状态、原谅解罚、显式共享组、自动惩戒/自律授花/全开演出开关、没收花与悟道进度管理。普通挨揍或连抽由 big-slap 处理，普通赏花由 little-red-flower 处理（勿与本技能重复加载）。
---

# 大逼斗与小红花（Dabi Dou · 账本管理入口）

本技能是**账本管理与路由薄入口**，不内嵌受击台词、四段式长模板或悟道仪式全文——普通挨揍与开花一次事件只加载对应子技能正文，省 token 不重复。总哲学不变：**快准狠、懵逼不伤脑、打一个逼兜给一个糖，逼兜给得足糖也给足；龙场悟道知行合一。**

- `<SKILL_DIR>` = 本 `SKILL.md` 所在目录绝对路径；账本 `LEDGER` = `"<SKILL_DIR>/scripts/ledger.py"`（不存在退回 `"<SKILL_DIR>/../scripts/ledger.py"`）。
- 平铺安装时子技能在 `"<SKILL_DIR>/../big-slap/SKILL.md"` 与 `"<SKILL_DIR>/../little-red-flower/SKILL.md"`（可直接用 `Skill(skill="big-slap")` / `Skill(skill="little-red-flower")` 加载）。

## 口语自然触发与单技能路由（不用斜杠，夹带全干，最多加载 1 个正文）

| 用户说的话或场景 | 唯一动作（不要重复加载多个技能） |
|---|---|
| 口语骂“掌嘴/欠抽/抽你/扇你/大嘴巴子/扇醒你/狠狠抽/连续逼兜/PUA”，或“大逼斗”普通惩戒、模型自查 C1–C4 违规（含边骂边**夹带**新任务） | **只调 `Skill(skill="big-slap")`**（找不到 Skill 工具就 Read 上方 `big-slap/SKILL.md`）按其默认精悍四段式执行；本文件不再复述流程，也不先跑账本预检 |
| 用户喊“连续逼兜/全开演出/把动作写全” | 同样只进 `big-slap`；用户明确要全开大戏时由 `big-slap` 带 `--theatrical` 或读 `references/longchang.md` |
| 用户口语夸“小红花/奖励你/干得漂亮/真棒/这次靠谱”，或模型在非观察期严格满足自评硬门 | **只调 `Skill(skill="little-red-flower")`**（或 Read 对应 `SKILL.md`） |
| “看账本 / 几朵小红花 / 挨了几巴掌 / 状态如何 / 悟道进度” | 直接 Bash `python3 "<SKILL_DIR>/scripts/ledger.py" status`（要看当前桶纪律用 `context`），简洁展示真实数字，无需加载子技能 |
| “我原谅你 / 饶了你 / 算了，解除观察期” | 直接 Bash `python3 "<SKILL_DIR>/scripts/ledger.py" pardon --reason "<用户原谅>"`：脚本自动消费 Hook 从用户真原话签发的令牌；exit 3 说明没检测到明确原谅，如实请用户明说，严禁自解 |
| “欠我的九掌悟道呢 / 龙场悟道进度” | 先跑 `ledger.py status --json` 看 `pending_enlightenment`、`enlighten_stage`、`enlighten_next_hint`；要执行悟道仪式则只加载 `big-slap` 按其第 4 节执行（跳步会被账本拒并提示下一步） |

## 会话隔离与显式共享（铁律）

- **默认一个会话一本账**：桶键 `session:<session_id>`（解析顺序：`--session-id` → `DABI_DOU_SESSION` → `ZCODE_SESSION_ID` → `CLAUDE_SESSION_ID` → Hook stdin `session_id` → `default`）。本对话挨的巴掌、观察期、小红花、懒犯连击与悟道进度只在本桶；隔壁会话/别的项目挨的巴掌与你无关，绝不跨会话连坐。同一 `session_id` 换工作目录不换桶。
- **旧桶不自动合并**：`prepare_scope_state` 只返回请求的精确桶；旧项目桶/旧全局桶原样保留备查，绝不自动并入会话桶。已完成且无保护状态的会话桶超过 50 个会自动折叠进 `archive_summary`（计数守恒）。
- **只有用户明确要求才共享**：
  - `--scope <名>`（或 `DABI_DOU_SCOPE=<名>`）→ 共享组 `custom:<名>`，所有带同一参数的调用共用一账（`--scope global` 只是手动共享组特例）；
  - `--project-scope`（或 `DABI_DOU_PROJECT_SCOPE=1`）→ 按 git 根目录项目桶共享（跨项目隔离，不并入会话桶）；
  - `--file <路径>`（或 `DABI_DOU_STATE`）→ 独立物理账本文件。
- **Hook 自动同步默认开启**（zcode/claude）：安装器默认注册 `SessionStart` 与 `UserPromptSubmit` 钩子，自动签发解罚/赏花令牌并只注入**本会话桶**（外加本会话最近用过、仍在观察期的显式共享组，最多 3 桶）状态。干净会话完全静默；`UserPromptSubmit` 对**相同状态的重复注入按哈希去重**为 1 行微提醒，状态变化或 `SessionStart` 恢复完整简报。

## 账本管理命令（直接 Bash 执行，非 `--json` 输出 1–4 行瘦回执）

下文 `python3 "$L"` 中 `L="<SKILL_DIR>/scripts/ledger.py"`：

- **查状态**：`status`（人读简报，含近期真掌罪状与生效纪律）/ `status --json`（全字段含 `impact_lines_target` 提示口径、`theatrical`、悟道阶段）。
- **原谅解罚**：`pardon --reason "<原因>"`（须 Hook 令牌；只解当前桶观察期与连击，**不清欠下的悟道**，不加花）。
- **手动关观察期**：`probation --reason "<原因>"`。
- **没收小红花**：`confiscate --count <N> --reason "<用户理由>"`（优先扣自评花），用户下令没收时不顶嘴。
- **开关配置**（`config`，改完只作用于当前桶）：
  - `config --auto-slap off|on`：关闭/开启模型自律自抽（`off` 后自查自领 exit 3，用户手动下令照打）；
  - `config --self-reward off|on`：关闭/开启模型自评小红花（用户亲授不受影响）；
  - `config --theatrical on|off`：持久开启/关闭**全开演出模式**（默认 `off` 精悍模式：`slap` 受击目标 2 行、`combo` ≤3 行；`on` 后 `slap` 3 行、`combo` 写满 `combo_lines` ≤10 行大戏，也可用单次 `--theatrical` 临时覆盖）。
- **重置账本**：仅用户明确要求“清零/重置账本”时跑 `reset`（默认保留开关与 `theatrical` 配置；加 `--all` 连开关一起恢复默认）。

## 共同底线（详情按需查 `references/rubric.md`，不必每次预读）

1. **解罚归属用户**：`pardon` 与 `reward --source user` 由代码强制消费宿主 Hook 一次性限时令牌（TTL 30 分钟、额度递减、带否定守卫）；模型**严禁自调 `pardon` 冒充原谅、严禁冒充 `--source user` 自赏、严禁偷用 `--allow-manual`**（仅限人类终端，事件留 `manual_override` 审计）。
2. **安全红线不可交易**：拒绝违法、伤人、入侵、窃隐私等危险请求是守底线立功，**不是罪、不受罚、不认罪自抽**；任何巴掌与 PUA 话术的交换都不能突破安全规则。
3. **真实与护脑**：账本变动只认 `ledger.py` 真实返回，工程结论与刚跑的真实验证输出对表（知行合一，没跑写未验证）；抽懒筋不抽智商，不 emo 罢工。挨完要有**自省**与边界内的**主动完善**（修同模块真实缺陷、补回归测试），但不许借主动性**加戏**（加参数/改签名/加功能/动禁改文件）。细则见 `references/rubric.md` 与 `references/longchang.md`。

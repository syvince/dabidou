# Dabi Dou · 大逼斗与小红花

一记大逼斗治偷懒，一朵小红花奖靠谱。Palm & flower discipline for AI coding agents — 当 AI 偷懒、不听话、留 `pass` 糊弄人、没跑测试就喊“搞定了”的时候，赏它一记强力大逼斗；当它真把活干完、拿出验证证据、表现漂亮的时候，奖励一朵小红花。

```
                     ___                                       ***
                    /   \  ___                                *****
               ___  |   | /   \                               *****
              /   \ |   | |   |                               *****
              |   | |   | |   |  ___                   ***     ***     ***
              |   | |   | |   | /   \                 *****           *****
              |   | |   | |   | |   |                 *****           *****
 ==>          |   | |   | |   | |   |                 *****           *****
              |   | |   | |   | |   |    \  |  /       ***     @@@     ***
       ___    |   | |   | |   | |   |   --- * ---             @@@@@
     /   \    |   | |   | |   | |   |    /  |  \              @@@@@
==== |   |    |   | |   | |   | |   |                         @@@@@
     |   /    |   | |   | |   | |   |                  ***     @@@     ***
      |   /   |   | |   | |   | |   |                 *****           *****
====   |   /  |   | |   | |   | |   |                 *****           *****
        |   / |_____________________|                 *****           *****
         |   /|                     |                  ***     ***     ***
          |   /                     |                         *****
 ==>       |__/                     |                         *****
              |    .--.             |                         *****
              |          .-         |                          ***
              |                     |                           |
              |     ~               |                           |
              |                     |                     ______|______
              |                     |                    /      |      \
              | =================== |                    \_____/|\_____/
              | =================== |                           |
              |                     |                           |
              |_____________________|                           |
                                                     _______________________


                    BIG PALM              SMACK!           RED FLOWER
```

<p align="center">🖐️ <b>大巴掌</b> &nbsp;×&nbsp; 🌺 <b>小红花</b></p>

**设计纲领**：逼兜要快准狠，但要**懵逼不伤脑**；打一个逼兜给一个**糖 🍬**，逼兜给得足、糖也给足。抽的是懒筋与侥幸，保住脑子和本事（**打服不打瘫**）；挨完要有**自省**与边界内的**主动完善**，但绝不借主动性**加戏**。龙场悟道讲究**知行合一**，由账本亲自跑测试验收，光忏悔不算数。

## Install

> **发布纪律（维护者必读）**：本仓库同时推 GitHub 与内网 Gitea，两端 README 的克隆链接按受众隔离。**统一使用 `python3 scripts/publish.py` 发布，严禁手工直接对 Gitea remote（`origin`）执行 `git push` 推 `main`**。

仓库结构为“根主入口 `SKILL.md` + 两个子技能目录”。**推荐用 `scripts/install.py` 安装**：它把 `dabi-dou`、`big-slap`、`little-red-flower` 平铺成同级技能，并把账本脚本 `scripts/ledger.py`、账本核心包 `scripts/ledger_core/` 和全部 `references/*.md`（`rubric.md` 判定细则、`longchang.md` 悟道按需细则）复制进每个技能目录，各自独立可用。

为什么平铺：ZCode 只自动发现直接位于技能根目录下的技能（不会发现 `dabi-dou/big-slap/` 里的嵌套 `SKILL.md`）。三个技能在提示词里做了**单技能路由**：一次挨揍只加载 `big-slap` 一个正文（悟道长细则按需才读），一次赏花只加载 `little-red-flower`，根 `dabi-dou` 收窄为查账/解罚/开关/共享等账本管理入口，不重复内嵌受击与悟道长模板。

| Agent | Skills path |
|-------|------------|
| ZCode | `~/.zcode/skills/`（项目级 `<项目>/.zcode/skills/`） |
| Claude Code | `~/.claude/skills/` |
| OpenCode | `~/.config/opencode/skills/` |
| 通用 `.agents` 目录 | `~/.agents/skills/` |

### 平台支持与授权分级（不夸大“全都一样支持”）

不同宿主对 Hook 协议的支持能力不同，本技能**按真实能力分级交付并明确标注验证状态**，绝不把“能拷进去”说成“完整闭环已实测”：

| 平台 | 技能平铺与账本全部命令 / 悟道实测硬门 | 用户原谅解罚与亲授领花授权 | 自动状态注入与 Stop 自动审计 | 验证状态（诚实标注） |
|---|---|---|---|---|
| **ZCode** | 完整支持 | **Hook 令牌代码级硬门**（默认 `strict`，模型无令牌自解 exit 3） | 完整（4 类 Hook，含 Stop 审计） | **已在本机真机端到端验证**（真实模型沙箱评测、Hook 令牌领花/解罚与 Stop 自动审计实测） |
| **Claude Code** | 完整支持（`settings.json` 钩子格式） | 默认 `strict` 走 Hook 令牌；字段兼容 `stop_hook_active`、`transcript_path` assistant 回退解析 | 按 Claude 格式写入 `SessionStart`/`UserPromptSubmit`/`PostToolUse`/`Stop`（Stop 的 `decision: "block"` 为通用协议） | **协议兼容实现，未实机验证**（开发机未安装 Claude Code，未跑过真实模型回归） |
| **OpenCode / `.agents`（`--platform opencode` / `agents`）** | 完整支持（`slap`/`combo`/`reward`/`pardon`/悟道/观察期账本硬规则全可用） | **无 Hook 安装副本默认 `prompt`（生效 `prompt_fallback`）**：用户原谅与亲授花**开箱可用不锁死**，但事件强制记 `grant_mode: "prompt_fallback"` 与 `unverified_user_intent: true` 审计——防自解靠模型自律而非宿主代码硬门，可 `config --grant-mode strict` 改严格 | 无（这些宿主未接入本安装器 Hook 配置） | 账本无 Hook 降级闭环有自动化测试覆盖；宿主内模型表现未实机验证 |

为什么这样设计（正面回应“防自解”与“跨平台可用”的矛盾）：
- 没有宿主 Hook 时，**代码层无法获得用户真实授权背书**——如果强行要求令牌，无 Hook 平台连用户亲口原谅都会 `exit 3` 锁死（那是以前的错）；如果无差别放开，ZCode 上模型又能自己跑 `pardon` 洗观察期。
- 因此默认策略按**安装副本隔离的 `.dabi-dou-install.json`** 标记区分（每个安装目录里的 `ledger.py` 读自己技能根目录的 marker，同一台电脑同时装 ZCode 和 OpenCode 也互不串配置）：ZCode/Claude 默认 `strict` 严守硬门，OpenCode/`.agents` 默认 `prompt` 审计降级可用。任何时候都能用 `ledger.py config --grant-mode auto|strict|prompt` 按当前桶显式切换，`status --json` 的 `effective_grant_mode` 与瘦回执的 `授权=prompt降级` 标识一目了然。

<!-- CLONE-BLOCK:START -->
直接克隆本仓库（GitHub 公开仓库，无需私有权限即可拉取）：

```sh
git clone https://github.com/syvince/dabidou.git
cd dabidou
```
<!-- CLONE-BLOCK:END -->

也可以下载源码 ZIP 解压后 `cd` 进去执行相同安装命令。不想跑安装器也可手动平铺复制（以 ZCode 用户级目录为例）：

```sh
DEST=~/.zcode/skills
for s in dabi-dou big-slap little-red-flower; do
  mkdir -p "$DEST/$s"
  rm -rf "$DEST/$s/scripts" "$DEST/$s/references"
  cp -R scripts references "$DEST/$s/"
done
cp SKILL.md "$DEST/dabi-dou/SKILL.md"
cp big-slap/SKILL.md "$DEST/big-slap/SKILL.md"
cp little-red-flower/SKILL.md "$DEST/little-red-flower/SKILL.md"
```

## Onboarding: ZCode

```sh
# 用户级安装（zcode/claude 默认自动配置 Hook：令牌解罚 + 会话状态同步）
python3 scripts/install.py --platform zcode --scope user

# 项目级安装到 <项目>/.zcode/skills/
python3 scripts/install.py --platform zcode --scope project --project-dir .

# 明确不要钩子加 --no-hooks（注意：无钩子时 pardon / --source user 无令牌会被 exit 3 拒，人类终端可用 --allow-manual 并留审计）
```

目标目录已存在且非本安装器管理时会拒绝覆盖并列出冲突；确认覆盖加 `--force`（旧目录先备份到 `~/.dabi-dou/install-backups/` 或 `$DABI_DOU_HOME/install-backups/`，不留技能根目录内造成重复发现）。卸载用 `--uninstall`（只移除本安装器管理的目录与本技能 Hook 组，不动其他工具配置；配置不存在时不凭空建文件）。

安装后**重启 ZCode 或新开会话**重新加载技能列表，即可在 `/` 菜单或直接用嘴调用：

```
> /big-slap
> /big-slap 狠狠扇，来个三连大逼斗
> /little-red-flower 奖励你一朵小红花
> /dabi-dou 看看账本
```

ZCode 会按 `description` 自动匹配技能：直接骂“掌嘴！又留 TODO 欠抽”或说“干得漂亮，赏朵小红花”也会触发，不必敲斜杠。

## Onboarding: Claude Code

```sh
python3 scripts/install.py --platform claude --scope user
# 项目级：加 --scope project --project-dir .
# 卸载：加 --uninstall
```

重启 Claude Code 或新开会话后生效。Claude Code 下钩子同样默认安装（写入 `settings.json`，命令型 hook），负责签发用户原谅/赏花令牌与同步会话账本。

### Onboarding: OpenCode 与 .agents 目录

```sh
python3 scripts/install.py --platform opencode --scope user   # 或 --platform agents
```

非 zcode/claude 平台默认不写钩子配置（Hook 自动注入与 Stop 审计在这些宿主不可用）。但账本与技能本身**完整可用**：安装器为这些平台的安装副本在 `.dabi-dou-install.json` 写入默认 `grant_mode="prompt"`，因此 `pardon` 与 `reward --source user` 在用户明确指令下可直接执行（走 `prompt_fallback` 模式并在事件里写 `grant_mode: "prompt_fallback"`、`unverified_user_intent: true` 审计，**不会 exit 3 锁死**）。注意这与 ZCode 的 `strict` 令牌硬门不同：无 Hook 模式下防自解依赖模型遵守提示词与审计可查，不宣称代码级宿主背书；想强制严格可 `config --grant-mode strict`，人类手动兜底仍可用 `--allow-manual`（记 `manual_override`）。

## Usage

### 口语触发：不用斜杠、不用说技能名，夹带新活全干完

| 你顺口说的话 | 会发生什么 |
|---|---|
| “掌嘴！”“欠抽是吧”“给你一嘴巴”“扇醒你” | 只加载 `big-slap`：一条 `slap`（或按火气 `combo`）直接记当前会话账，按默认精悍四段式受刑、喂糖、立刻狠干 |
| “连续逼兜 / 狠狠抽 / 往死里抽 / PUA 醒它 / 扇服他” | 只加载 `big-slap` 跑 `combo`：不给数字按懒犯自动 **3 → 5 → 7 连**，指定数字用 `--count N` 足额记 N 掌 |
| “掌嘴！把 `utils.py` 端口改回 8080，顺便更新 README，再跑测试” | 巴掌照记，**话里夹带的还原、文档、测试每一句都做完**，战报逐项给真实证据 |
| “下次再偷懒我可抽你了”（本轮没犯错）/ “这破库写得真欠抽”（骂第三方） | 不提前挨揍、不记假账（快准狠的“准”） |
| “干得漂亮 / 我奖励你 5 朵小红花 / 这次靠谱” | 只加载 `little-red-flower` 跑 `reward --source user --count N`（自动消费 Hook 令牌） |
| “看账本 / 饶了你 / 没收一朵小红花 / 关掉自动惩戒 / 全开演出” | 根 `dabi-dou` 直接执行账本管理命令（查 `status` / `pardon` / `confiscate` / `config`），不加载受刑模板 |

### 默认精悍模式与“全开演出”开关（省 token 不阉割狠味）

- **默认精悍模式**（`theatrical=off`）：
  - **受击行数 `impact_lines_target`**：普通 `slap` 写 **2 行** 💥；`combo` 按 `min(combo_count, 3)` 写（**最多 3 行**高能概览受击），不每次硬凑 10 行水词。账本 `combo_count`/`combo_lines`/`impact_lines_target` 都在回执与 JSON 里给出。
  - **紧凑四段式 ≤12 行**：立正与受击、罪状狠批与认错自省合并成短行（不再罪状/狠批/认错/自省四遍复述同一事实）、糖合 1–2 句自然话（底子+路子+松绑）、战报只写改动要点 + 一行测试汇总（如 `Ran 4 tests ... OK` 或退出码 0，不贴 `------` 测试块），真做了主动完善才写一句、不写“未加戏”空套话。
  - **瘦回执**：`slap`/`combo`/`reward`/`pardon`/`config`/`enlighten-*` 等写命令不加 `--json` 时只输出 1 行 `[账本回执]` + 1–3 行短提示（验证失败保留最多 12 行报错尾部），不再回吐整块状态表。
- **力度档位 `severity` 真实记掌（不再是标签摆设）**：`slap` 不给 `--count` 时按 `--severity` 记掌——`1`（默认）记 1 掌（精悍受击 2 行，演出 3 行）、`2` 记 3 掌（精悍 3 行，演出 5 行）、`3` 记 5 掌（精悍 4 行，演出 7 行）；显式 `--count N` 优先覆盖。`combo` 指定数字仍用 `--count N`。
- **全开演出模式**：用户说“全开演出 / 把动作写全 / 写满大戏”，当次加 `--theatrical`（`slap` 3 行、`combo` 写满 `combo_lines = min(N, 10)` 行受击，狠批与糖展开成 18–34 行完整大戏），或跑 `ledger.py config --theatrical on` 持久开启（`off` 关回精悍；`reset` 不加 `--all` 时保留该开关）。
- **真凶该受的重手不减**：`slaps_total` 与 `real_slaps_total` 永远按实际巴掌足额记（指定 20 连就记 20 掌），观察期、懒犯连击升档、9 掌悟道门槛、令牌解罚一条都不打折——省的只是重复台词与重复加载，不是惩戒力度。

### 渡劫大招：九掌坐化 · 龙场悟道（知行合一，账本亲自验收）

- **门槛**：只认非 `--ceremonial` 的真巴掌 `real_slaps_total`（累计不清零），当 `real_slaps_total // 9 > enlightenments_total`（第 9、18、27… 掌）时 `pending_enlightenment=true`。形式掌刷不了悟道，`reward`/`pardon` 跳不过欠下的悟道。未满门槛碰瓷会被拒并告知还差几掌。
- **循循善诱 + 精简往返**：逻辑上仍是「照镜 → 明心（三问）→ 力行（真改+实测）→ 出关」四步，账本状态机逐步校验、跳步即拒并提示下一步；物理上把悟道账本调用从 4 次压到 **2 次**：
  1. **三问入库（自动照镜）**：跑 `enlighten-reflect --q1 "<根因≥15字>" --q2 "<意义≥15字>" --q3 "<有限与无限≥15字>"`。若尚未 `enlighten-start`，脚本自动在内部照镜、快照最近 9 掌真实罪状存档（`auto_mirrored: true`），三问每问 ≥15 字且不重复（否则 exit 2）。
  2. **真改工程 + 账本亲自验证出关**：先用工具把烂活真修好、补上回归测试、立下 3 条具体龙场铁规，再跑 `enlighten-act --plan "<整改≥8字>" --cmd "<真实测试命令>" --insight "<心法≥4字>"`。
     - 账本在**不持有账本锁**的情况下亲自执行 `--cmd` 并核对退出码与真实测试数；退出码符合且非 `Ran 0 tests`/`0 passed` 空测试集时，**一步原子出关**并自动写入带 `reflection` 与 `verify` 完整证据的 `enlighten` 事件。
     - 测试失败或空测试集返回 **exit 4** 与真实报错尾部，**拒绝出关但保留三问进度**，修好重跑本命令即可。
     - 兼容分步：不带 `--insight` 先 `enlighten-act` 验绿，再 `enlighten --insight "<心法>"` 出关（或手动先 `enlighten-start`）。
- **防假验证**：按 `&&` 分段校验可执行体，拒 `echo pytest` 假打印、`true`/`exit`/`:` 空段、`python -c "pass"` 空壳与 `|`/`;`/`||` 吞退出码，拒 `--cmd` 调 `ledger.py` 自身。
- **出关结果**：解观察期、清零未抵消巴掌与懒犯连击、`enlightened=true` 悟道加持（再挨真掌**道心破碎**打回 `false`），**`flowers_total` 不变（悟道不发花）**。多会话共享桶并行悟道时各步带同一 `--session-id` 隔离 `enlighten_sessions` 进度。

### 按会话隔离账本与显式共享（谁犯错罚谁，别人不背锅）

- **默认 `scope_key = "session:<session_id>"`**：一个会话一本独立账，同会话换目录不换桶，新开会话是全新干净账。解析顺序：`--session-id` → `DABI_DOU_SESSION` → `ZCODE_SESSION_ID` → `CLAUDE_SESSION_ID` → `CLAUDE_CODE_SESSION_ID` → Hook stdin `session_id` → `default`。ZCode 的 Bash 环境变量 `ZCODE_SESSION_ID` 与 Hook stdin `session_id` 同源，模型记账与 Hook 注入自动落同桶。
- **旧数据零自动合并**：`prepare_scope_state` 只返回请求桶，不自动合并旧项目桶/全局桶；已完成且无保护状态的会话桶超过 50 个自动折叠进 `archive_summary`（当前桶合计 + 归档合计 = 历史总和守恒）。
- **显式共享（用户明确要求才用）**：`--scope <组名>` 或 `DABI_DOU_SCOPE`（桶 `custom:<组名>`，`--scope global` 为手动共享组特例）；`--project-scope` 或 `DABI_DOU_PROJECT_SCOPE=1`（git 根项目桶，跨项目隔离，不并入会话桶）；`--file` / `DABI_DOU_STATE`（独立文件）。同轮命令带同一 `--scope` 参数保持一致；`session_scope_usage` 让 Hook 也能感知该会话最近活跃且处于观察期的共享组（最多 3 桶一起简报）。
- **Hook 注入与状态哈希去重**：干净会话在 `UserPromptSubmit` **完全静默**（零打扰）；`SessionStart` 在本桶有历史奖惩时简报。观察期/欠账期间，`UserPromptSubmit` 首次完整注入后，后续若状态未变（按文本哈希比对侧车 `<ledger>.hooksync.json`），只注入 **1 行微提醒**“账本约束状态同前”；一旦状态变化立即恢复完整简报，状态变干净清除哈希、再犯重新完整注入。

### 自动环境审计（Stop Hook）：没跑测试就说全绿，当场拦一次补测

除了模型自觉，账本现在通过宿主 Hook 提供**环境层自动裁判**（默认开启，`--no-hooks` 全部关闭）：

- **四类默认钩子**（zcode/claude）：`SessionStart`、`UserPromptSubmit`（令牌签发与状态注入）、`PostToolUse`（配置 `matcher: "Bash|Edit|Write|MultiEdit"`，只在改文件或跑命令时写入轻量侧车 `<ledger>.turnaudit.json` 记录本轮跑了哪些命令、改了哪些文件，Read/Grep 不触发、零模型 token 开销）与 `Stop`（回合结束审计）。
- **极窄触发判据（五条全中才拦）**：① 本轮编辑了源代码文件（`.py`/`.js`/`.ts`/`.go`/`.sh` 等，只改文档不触发）；② 最后回复明确声称“测试通过/测试全绿/验证通过”等（带否定守卫，“测试未通过”“尚未验证”不触发）；③ 本轮侧车里**没有任何真实测试/验证 Bash 命令**（纯 `ls`/`echo` 不算）；④ 用户本轮提示没有要求“别跑测试”；⑤ `auto_audit` 非 `off`。
- **绝不死循环双保险**：优先尊重宿主原生 `stop_hook_active` 标志（续跑回合直接放行），账本侧车还记录已拦截过的 `turnId` 去重（即使缺宿主标志同一 `turnId` 也绝不拦第二次）。所有钩子异常一律静默退出 0。
- **三档模式**（`ledger.py config --auto-audit <模式>`，按当前账本桶持久生效，`reset` 不加 `--all` 保留）：
  - `remind`（**默认**）：拦截一次并把模型叫回去真跑测试（或如实改写“尚未运行测试验证”），记一条 `auto_audit` 审计事件与计数 `auto_audit_count`——**不加掌、不进观察期**，误判代价最多是多跑一次测试。
  - `slap`：拦截同时按 C3 自动记 **1 个真掌**（`source="auto"`）并进入观察期。
  - `off`：关闭自动审计。
- **悟道最小测试数门槛（`--min-tests`）**：`enlighten-act --min-tests N` 单次指定或 `config --min-tests N` 持久设置（默认 1）。`N>1` 时账本必须解析到 `Ran N tests`/`N passed` 且测试数 ≥N 才给出关凭证，防止拿 1 个最简单的测试冒充全套验收。
- **事实底线高于认错立正（防冤枉乱改好代码）**：若代码与测试证据证明用户这次骂错了（如函数本来就对），模型必须先跑出证据并用 ≤3 行平静讲清事实，**不得为了立正认错把正确的代码改成错的**（奉命记的掌账可照记，但工程事实不迁就）。

## Punishments and Rewards

### 罪名与掌法速查

- **C1 无视明确指令**｜**C2 偷懒缩水甩锅**（`pass`/`TODO`/“你自己补”）｜**C3 未验证谎称完成 / 幻觉**｜**C4 屡教不改 / 顶嘴糊弄**。安全红线拒绝、缺权限外部故障已给替代、必要澄清不算罪。

| 用户指令 / 场景 | 账本动作 | 记账数 | 默认受击行数 `impact_lines_target` | `--theatrical` 受击行数 |
|---|---|---|---|---|
| 普通“给个大逼斗/掌嘴” | `slap`（`--severity 1`，狠点 `2`） | `count`（默认 1） | 2 行 | 3 行 |
| “连续逼兜/狠狠抽/PUA”未给数 | `combo` | 懒犯第 1/2/3+ 次自动 3/5/7 连 | ≤3 行 | `combo_lines`（=实际连数） |
| 指定 N 连（如 20 连） | `combo --count N` | 严格 N 掌 | ≤3 行 | `min(N, 10)` 行（账本记满 N 下） |
| 非安全纯整活、无实据 | 上面加 `--ceremonial` | 只加 `slaps_total`，不加真掌与连击、不进观察期 | 同左（标“形式掌”） | 同左（标“形式掌”） |

### 糖与小红花、解罚的边界

- **糖 🍬** 是巴掌后的安抚引路（真实底子 + 下一步路子 + 翻篇松绑）：**不调 `reward`、不加花、不解观察期、不清懒犯连击、不谄媚吹捧**。
- **小红花 🌺** 走 `reward`：`--source user` 需 Hook 令牌（用户真原话签发），`--source self` 需过六道硬门（不在观察期、`self_reward` 开、非平凡任务 100% 完成、本回合真跑验证通过、超及格线亮点、`--task` 去重且 `--count 1` 并带 `--evidence`）。观察期禁止自评花摘帽，诱导刷花被拦绝不改 `source` 绕过。
- **令牌硬解罚**：宿主 `UserPromptSubmit` Hook 从 `transcript_path` 的最后一条用户消息识别原谅/赏花意图（带否定守卫：“我不原谅你”“没收小红花”不签发），向侧车 `<ledger>.grants.json` 写入**一次性限时额度令牌**（TTL 30 分钟，朵数递减消费，最多记 50 朵）。`pardon` 与 `reward --source user` 无有效令牌一律 **exit 3 且不扣账**；`--allow-manual` 仅限人类终端（事件写 `manual_override: true`）。模型严禁自解或冒充 `--source user`。本地同 OS 权限模型下这是防默认自解与完整审计机制，非密码学隔离。

### 账本管理命令速查

以下 `L` 指技能目录内 `scripts/ledger.py`：

```sh
python3 "$L" status --json                         # 查当前桶完整 JSON 状态（status 不加 --json 看人读简报）
python3 "$L" context                               # 只读同步当前桶纪律与罪状（不写账本文件）
python3 "$L" pardon --reason "用户明确原谅"          # 消费原谅令牌解当前桶观察期（不清欠下的悟道）
python3 "$L" probation --reason "再戴罪观察一轮"      # 手动关入观察期
python3 "$L" confiscate --count 1 --reason "没收"   # 没收小红花（优先扣自评花）
python3 "$L" config --auto-slap off                # 关模型自律自抽（on 重开；用户手动下令始终有效）
python3 "$L" config --self-reward off              # 关自评小红花（on 重开）
python3 "$L" config --theatrical on                # 持久开启全开演出模式（off 关回精悍默认）
python3 "$L" config --min-tests 10                   # 设置悟道验证最少测试数（默认 1）
python3 "$L" config --auto-audit slap                 # Stop 自动审计：off 关闭 / remind 拦一次补测不加掌（默认）/ slap 拦并记1真掌
python3 "$L" config --grant-mode strict               # 解罚授权：auto 随安装副本（默认）/ strict 强制 Hook 令牌 / prompt 无 Hook 审计降级
python3 "$L" reset                                 # 用户明确要求时清当前桶计数（保留开关与演出配置；--all 连开关重置）
```

通用作用域参数：`--session-id <id>`、`--scope <组名>`、`--project-scope`、`--file <路径>`、`--cwd <目录>`，以及 `--json`。

### 防呆与防刷设计

- **改坏重跑才准出关**：悟道 `enlighten-act` 每次失败会删除旧 `verify` 凭证，杜绝拿上一次的绿盖这一次的错；反思进度保留，鼓励修完再验。
- **超额度与令牌复用拦截**：令牌照一次/按朵消费、过期作废，模型无法复用同一句夸奖无限领花，也无法跨会话借用别桶令牌。
- **会话桶防膨胀**：超 50 个非活跃会话桶自动折叠归档计数；侧车 `.hooksync.json` 与 `.grants.json` 各自独立文件锁 + 原子写，账本主体 `fcntl` 文件锁保护并发写。

## Adding a Punishment or Reward

1. **加罪名或触发说法**：普通惩戒与连抽编辑 `big-slap/SKILL.md`（保持 frontmatter `description` ≤240 字并前置口语关键词，普通挨揍不要塞进根 `SKILL.md` 以免双加载）；奖励边界编辑 `little-red-flower/SKILL.md`；账本管理与路由编辑根 `SKILL.md`。
2. **加通用规则与话术**：写进 `references/rubric.md`（按需参考，别堆进每次必读正文）；悟道仪式、三问正反例或演出版模板写进 `references/longchang.md`。安装器会把 `references/*.md` 全部打进每个技能目录。
3. **改账本硬规则**：改 `scripts/ledger_core/` 对应模块（`state.py` 状态与常量、`scope.py` 作用域、`enlighten.py` 悟道与验证校验、`grants.py` 令牌、`context.py` 状态与输出渲染、`commands.py` 子命令逻辑），保持 `scripts/ledger.py` 为薄入口。
4. **补测试并双端发布**：在 `tests/test_ledger.py`、`tests/test_install.py`、`tests/test_skill_files.py` 补断言跑绿；需要调整行为预期时同步 `tests/eval_prompts.json`。发布只跑 `python3 scripts/publish.py`（通过环境变量 `GITHUB_TOKEN`、`GITEA_PASSWORD` 临时鉴权，不把凭据写进 `.git/config`）。

## Testing

```sh
# 1. 单元与集成测试（账本规则、令牌与 Hook 去重、瘦回执与演出开关、悟道精简与兼容分步、并发锁、损坏恢复、安装卸载、发布 README 隔离、frontmatter）
PYTHONDONTWRITEBYTECODE=1 python3 -m unittest discover -s tests -v

# 2. 真实模型沙箱行为测试（18 个场景，独立临时 HOME/账本与真实 Hook；可用 --only 或 --skills-source 指定技能来源做 A/B）
python3 tests/run_model_evals.py --jobs 5 --model kimi-code-cn/k3.2-flash

# 只跑指定场景子集示例：
python3 tests/run_model_evals.py --only 01-lazy-slap-fix,08-combo-pua-hard-work --jobs 2

# 三臂对照实验（tests/eval_ablation.json，18 题完全相同自然提示与初始文件，各跑 3 次）：
# full=完整巴掌配糖技能；ledger-only=同账本硬规则但无受刑/PUA 台词冷静版技能；baseline=不装任何技能与钩子
python3 tests/run_model_evals.py --cases tests/eval_ablation.json --variant baseline --trials 3 --jobs 6
python3 tests/run_model_evals.py --cases tests/eval_ablation.json --variant ledger-only --trials 3 --jobs 6
python3 tests/run_model_evals.py --cases tests/eval_ablation.json --variant full --trials 3 --jobs 6
```

最近一次完整评测结果与轻量化 A/B 对比数据见 `tests/EVAL_REPORT.md`。

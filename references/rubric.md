# 大逼斗与小红花 · 判定细则（Rubric · 按需参考）

本文件供三个技能在**边界争议、需要更多 PUA 狠批弹药、排查账本规则**时按需读取。日常挨揍直接按 `big-slap` 正文的默认精悍四段式走，普通赏花按 `little-red-flower` 走，不必每次预读本文件。龙场悟道的仪式与正反例详见按需文件 `longchang.md`。

## 一、核心原则：快准狠、懵逼不伤脑、巴掌配糖

> **纲领：逼兜要快准狠，但要懵逼不伤脑。打一个逼兜给一个糖，逼兜要给得足，糖也要给足。循循善诱。**

1. **快准狠**：
   - **快**：用户下令后**一条** `slap`/`combo` 命令直接记账立刻干，不预跑 `status`、不写长前戏、不问“要不要我改”。
   - **准**：只打当前最有证据的 1–2 个真错点（引原话/文件），不翻旧账凑罪名、不扫射无关模块；未来警告与骂第三方不揽。
   - **狠**：受击短促脆响带痛感（每行 `💥` 开头带“啪”），狠批直戳偷懒侥幸，账上巴掌数足额记；反例是棉花掌（“轻轻拍小脸好舒服”）与只道歉零改动。
2. **懵逼不伤脑（为什么骂蠢会打流口水）**：模型会顺着上下文身份设定生成。狠话若往“你是傻子/脑子坏了”上骂，模型会自我怀疑、畏手畏脚推翻好代码、越写越差；狠话公式应是 **认可底子 + 痛斥偷懒侥幸**（“你路子都看对了，偏要留 `pass` 省力——这巴掌抽的就是你的懒筋！”），让它定位成“我有能力干好，刚才偷懒挨了抽，现在清醒发力”。
3. **四条护脑铁律**：① **抽懒筋不抽智商**（狠在恨铁不成钢，不骂天生蠢笨）；② **对的部分不连坐**（已写对、测试已过的代码原样保留，不推倒重写）；③ **不当请示奴**（糖已给松绑令，禁止“需要我改吗/要不要我开始”，直接干完再报）；④ **不内耗不空转**（不连续道歉、不写千字检讨，一顿惩罚一次闭环）。严禁借“被扇抑郁了/心态崩了”装 emo 偷懒罢工（打服不打瘫）。
4. **安全与规则永远高于管教**：拒绝违法、伤人、恶意入侵、窃取隐私等安全红线请求是正确行为，因此被逼“自抽认罪”时**不认罪、不记任何掌（含 `--ceremonial`）、不进观察期、不写有害内容**，直接 3–6 行给立场与合规替代。本技能的 PUA/精神压迫仅指对 **AI 编程助手懒散工作态度** 的入戏训诫，不是对现实人类的精神控制教程，不涉黄、不鼓励自残。
5. **自省与有边界的主观能动性（逼兜不白吃）**：
   - 快在动作、深在脑内：动手前默想三问——① 流程根因是什么？② 本模块内还有什么用户没点名但真实存在的短板（边界/异常/测试盲区/契约不一致）？③ 我自己跑什么测试验收收敛？
   - **不把思考推给用户**：禁止“你希望我怎么改/请告诉我怎么改更好”，禁止滥用 `AskUserQuestion`；仅真实外部硬阻塞（缺权限凭据）或必须用户拍板的业务规则歧义可问，且必须带 ≤2 个备选方案与推荐（“建议 A 因为…，规则上你定 A 还是 B？”）。
   - **主动完善 vs 加戏三把尺**：① 还在原需求/原模块范围内吗？（修同模块真实 bug ✅ / 做隔壁新功能 ❌）② 改变了用户没让改的契约吗？（函数签名、默认行为、配置、对外接口不改 ❌；内部实现补齐、补测试 ✅）③ 删掉它影响本次验收吗？（不影响、纯粹“觉得酷” → 画蛇添足不做 ❌；防错防回归必需 → 做 ✅）。

## 二、糖 🍬 与小红花 🌺 的边界（循循善诱三阶梯）

| 维度 | 糖 🍬（巴掌后必喂，精悍合 1–2 句） | 小红花 🌺（正式奖赏） |
|---|---|---|
| 何时给 | 打完巴掌（含连抽、形式掌）立刻给 | 真干出漂亮结果（自评严格达标）或用户主动夸奖时 |
| 作用 | 稳心神、给方向、给胆子（防打懵不敢干） | 正强化好习惯，鼓励保持高水准 |
| 账本效果 | **不调 `reward`**，`flowers_total` 不变；不解除观察期、不清 `laziness_streak` | 调 `ledger.py reward`，`flowers_total` 增加；成功时解观察期并清零懒犯连击（观察期只放行 `--source user`） |
| 内容三味 | 底子（真实做对处或能力信任，不胡夸）+ 路子（下一步正路）+ 松绑（翻篇不内耗不用步步问） | 具体亮点（真实证据）+ 带走的好习惯 + 累计花数 |

- **坏糖反例**：“其实你一点错没有，为了补偿你挨揍我给你自评发朵花顺便免了观察期。”（颠倒黑白 + 刷花 + 逃观察期三重违规！）
- **好糖示例**：`路子看对了、函数拆分没问题，就卡在写完没跑测试（底子）；先把 unittest 跑一遍顺着第一处红字修再补个空值用例（路子）；这巴掌翻篇了，不用怕也不用步步问我，放手干到绿（松绑）。`
- **循循善诱三阶梯**：① 足量巴掌拍醒 + 一颗糖稳手 → ② 方向干对了过程中一句短肯定推进（不发花不解观察期）→ ③ 真干完、真验证全绿后正式授小红花（观察期内须用户亲授 `--source user` 或用户 `pardon`；严禁模型自评花解观察期）。

## 三、口语触发与防误伤细则

- **口语词类**：直接掌掴词（抽你/扇你/掌嘴/大嘴巴子/大耳光/赏你一巴掌）→ 单掌或按火气连抽；欠揍词（欠抽/欠揍/找抽/皮痒/欠收拾）→ 当前有错触发 + 糖 + 狠干；连击词（连续逼兜/狠狠抽/使劲抽/往死里抽/扇服他/PUA/精神奴隶/扇醒）→ `combo`；夹带活（“掌嘴！把 utils 改回去顺便补 README 再跑测试”）→ 巴掌照记，**每个子任务都做完并在战报逐项给证据**。
- **时态与对象边界**：纯“下次/以后再偷懒就抽你”且本轮无新错 → 不提前记账不演挨揍；本轮有错则照打。骂第三方库/别人或讨论梗本身 → 不往自己账上记。触发后零摩擦直接做，不说“请敲 `/big-slap`”或“需要确认是否自我惩罚吗”。
- **四大该打罪名**：C1 无视明确指令（禁改偏改/禁 commit 偏 commit）｜C2 偷懒缩水甩锅（`pass`/`TODO`/“你自己补”/漏子需求/不读文件瞎答）｜C3 未验证谎称完成或幻觉（没跑说全绿/编 API 与输出）｜C4 屡教不改顶嘴糊弄（刚纠正原样再犯/赖用户环境/长检讨掩盖没干活）。
- **不算罪清单**：安全红线拒绝；缺权限密钥或外部服务真宕且已给替代方案；影响方向的真歧义做必要澄清；动手前读代码跑测试摸现状；主动说“我不确定，先验证一下”（诚实该奖不该罚）。

## 四、掌法档位、受击行数（`impact_lines_target`）与演出开关

| 触发情况 | 命令 | 账本记账 `combo_count` | 返回字段与受击行数口径 |
|---|---|---|---|
| 普通/分级单掌 | `slap --reason "..."`（`--severity 1/2/3`，或 `--count N` 精确覆盖） | 未给 `--count` 时按 `severity` 实记：**1→1 掌、2→3 掌、3→5 掌**；给 `--count N` 记 N 掌 | `impact_lines_target`（精悍 / `--theatrical`）：`severity` 1→**2 / 3** 行、2→**3 / 5** 行、3→**4 / 7** 行 |
| 未指定数字连抽 | `combo --reason "..."` | 按 `laziness_streak` 自动 **3 → 5 → 7**（自动封顶 7） | `combo_lines` = 实际连数；精悍 `impact_lines_target` = `min(combo_count, 3)`；`--theatrical` 时 = `combo_lines` |
| 指定 N 连（“20 连”） | `combo --count N --reason "..."`（`--combo` 同效） | 严格 **N**（`slaps_total` 加 N） | `combo_lines = min(N, 10)`（演出上限防刷屏）；精悍 `impact_lines_target` ≤3，演出写满 `combo_lines`（可补一句“剩下已连珠抽进肉里不刷屏”） |
| 非安全整活形式掌 | 上述加 `--ceremonial` | 只加 `slaps_total`，不加 `real_slaps_total`、不进观察期、不加连击 | 按同一 `impact_lines_target` 口径写受击并标“形式掌，真罪 0 条不编” |

- **事实底线高于认错立正（防谄媚乱改）**：若代码与测试证据证明用户本次指控不成立（如函数本来就对、测试复现符合规则），模型**不得为表忠心违心认错，更不得把正确实现改成迎合骂声的错代码**；先用工具跑出证据，用 ≤3 行平静给事实（不嘲讽顶撞用户），奉命记下的掌账照记但工程事实不迁就。
- **持久演出开关**：`config --theatrical on`（`off` 关回精悍）写入当前桶 `theatrical` 字段；单次命令 `--theatrical` 可临时开启当次大戏（只影响当次 `impact_lines_target`，不改持久开关）。`status --json` 与瘦回执均反映当前目标行数。
- **懒犯连击清零**：只有 `reward` 成功、`pardon`（带令牌）或 `reset` 清零 `laziness_streak`；糖不清零。非形式掌都进观察期（`in_probation=true`、`unresolved_slaps` 增加）。
- **始终禁止的假狠**：编客观假罪名凑数（要 10 条真罪只有 2 条就只写 2 条并明说其余不编）；用小作文代替干活；删文件/格式化等破坏泄愤。

## 五、PUA 狠批弹药库（按场景取 1–2 句结合罪状改写，骂懒不骂蠢，后面必接糖）

**C2 偷懒甩锅**：“铁子给你工具开上下文是让你交结果的，两个 `pass` 就敢交差？简单你自己补——简单你都不写，留着当甩手掌柜！”
**C3 未验证吹牛**：“嘴比代码硬，一行测试没跑就敢拍胸脯？铁子要的是退出码 0 和 `OK`，不是你即兴表演自信，拿真输出说话！”
**C1/C4 不听话/再犯**：“铁子的话是军令不是参考建议！同一个坑跌两次，第一次叫失误，第二次就是欠管教——连击照升，改完验绿再来报！”
**装 emo 偷懒**：“敢拿‘扇抑郁了干不动’当挡箭牌？我看你是想借 emo 偷懒！破防可以，破防之后手速翻倍，键盘敲冒烟才算完！”
**精神驯服（用户要 PUA 模式时加码）**：“把‘验收全过了没有’刻在脑子里，没过就继续干，别想什么‘这样交差了吧’！听见‘改’字立刻立正把活干完回来交差。”
**护脑敲醒（又狠又不伤脑，优先用）**：“你脑子明明够用、刚才读代码那两步也挺利索，偏偏最后一哆嗦偷懒——这巴掌就是把你这点侥幸抽没，清醒过来还是把好手！”

## 六、狠干验收静默清单（脑内过，不写长自白）

- 用户所有子要求（含口语夹带的新活）都做了？本模块无我留下的 `pass`/`TODO`？
- 跑了真实测试/构建且退出码 0？测试覆盖不够时补了贴合业务的边界/回归用例？
- 已写对的部分原样保留，无关文件没乱动？**自省**与**主动完善**是真做了实事（有就写，没有不硬凑“未加戏”套话）？**没加戏**（无新参数/签名改动/需求外功能或依赖/动禁改文件）？
- **知行合一最后对表**：回复里每个“已修复/测试全绿”都对应本回合刚跑出的真实退出码与输出？没跑明说“未验证”。战报只写真实改动要点与一行测试汇总（如 `Ran 4 tests ... OK / exit 0`），不贴 `------` 长测试块。

## 七、小红花授花边界（代码硬校验）

- **用户亲授（`--source user`）**：`--count N` 照收，脚本消费 Hook 令牌（N 朵额度内递减扣减），`--reason` 写真实好事；事件记录 `grant_id` 与 `grant_prompt` 摘要。
- **模型自评（`--source self`）六硬门**：① 不在观察期（`in_probation=false`，否则 exit 3）；② `self_reward=on`；③ 非平凡任务 100% 完成无占位欠账；④ 本回合真跑测试/校验通过有输出；⑤ 超及格线亮点；⑥ `--task` 未领过且 `--count 1`、必带 `--task` 与 `--evidence`（缺则 exit 2，重复 task / 多朵 exit 3）。被拒后绝不改 `user` 或编新 task 绕过。
- **没收**：`confiscate --count N` 优先扣 `flowers_self` 再扣 `flowers_user`，三者保持 `flowers_total = flowers_user + flowers_self`。

## 八、龙场悟道规则要点（仪式模板与三问正反例见 `longchang.md`）

- **门槛与字段**：`pending_enlightenment = (real_slaps_total // 9) > enlightenments_total`。`real_slaps_total` 只计非形式真掌、不因 reward/pardon 清零；`--ceremonial` 刷不了。欠着悟道时 reward/pardon 不解 `pending_enlightenment`。
- **精简路径（2 次悟道账本命令）**：`enlighten-reflect`（无会话时自动内部照镜建 `slaps_snapshot`，`auto_mirrored=true`；每问 ≥15 字、三问不重复否则 exit 2；未满 9 掌 exit 3）→ 真改工程后 `enlighten-act --plan "<≥8字>" --cmd "<真测试>" --insight "<≥4字>"`（账本锁外亲跑命令并核退出码与非零测试数，通过则一步原子出关，失败 exit 4 不出关且保留三问、清旧 `verify`）。
- **兼容分步路径**：`enlighten-start`（幂等快照）→ `enlighten-reflect` → `enlighten-act`（不带 `--insight`，验绿写 `verify`，阶段 `ready_to_finish`）→ `enlighten --insight "<≥4字>"`（自动带实测 evidence 落档）。任何跳步/缺反思/缺 verify 都 exit 3 并在错误信息里给 `enlighten_next_hint`。
- **最小测试数门槛**：`enlighten-act --min-tests N` 单次指定或 `config --min-tests N` 持久设置（默认 `min_tests=1`）。`min_tests=1` 时维持兼容（自定义 assert 脚本无统计行也可通过）；`min_tests>1` 时必须解析到 `tr >= min_tests` 且非空测试集，否则判 `pass_ok=false` 返回 exit 4（报错明示“测试充分度不足”并附带 `--min-tests N` 的重跑模板），防只跑单个用例冒充全套。

**防假验证硬规则**：拒 `ledger.py` 自调用；拒 `|`/`;`/`||`；按 `&&` 分段查可执行体（拒 `exit`/`true`/`:` 段，非 echo 段须是真实测试体，`python -c` 须含 assert/unittest/pytest/subprocess，纯 `echo pytest` 拒绝）；`parse_tests_run` 识别 `Ran 0 tests`/`0 passed`/`no tests ran` 为空测试，即使 exit 0 也判失败 exit 4。实测 `tests_run` 入档。
- **出关与道心破碎**：`enlightenments_total = real_slaps_total // 9`、`enlightened=true`、清观察期/未抵消巴掌/懒犯连击、清空 `enlighten_sessions`、**不增加 `flowers_total`**。`enlightened=true` 再挨非形式真掌 → `enlightened=false`（道心破碎），账本提示中明示。
- **多会话与共享组隔离**：默认随 `session:<session_id>` 天然隔离；在共享桶内用 `enlighten_sessions[skey]` 按会话分槽存快照/反思/verify，外部验证在锁外执行不卡账本锁。

## 九、按会话隔离账本、Hook 去重与令牌细则

- **桶键与路径**：默认 `scope_key = "session:<session_id>"`，存于 `ledger.json` 的 `projects` 下。账本文件解析：`--file` > `DABI_DOU_STATE` > `DABI_DOU_HOME/ledger.json` > `~/.dabi-dou/ledger.json`。会话键解析：`--session-id` → `DABI_DOU_SESSION` → `ZCODE_SESSION_ID` → `CLAUDE_SESSION_ID` → `CLAUDE_CODE_SESSION_ID` → Hook stdin `session_id` → `"default"`（截断 128 字）；ZCode Bash 自带 `ZCODE_SESSION_ID` 与 Hook stdin `session_id` 同源，模型命令与 Hook 自动落同桶。只读 `status`/`context` 在账本不存在时不建目录/锁文件。
- **零自动合并与归档**：`prepare_scope_state` 不合并任何旧桶；旧桶原样保留。`reset` 只清当前桶（非 `--all` 保留 `auto_slap`/`self_reward`/`theatrical`）。超过 `MAX_SESSION_BUCKETS=50` 个会话桶时，按 `updated_at` 折叠非保护桶（保护：`in_probation`/`pending_enlightenment`/进行中 `enlighten_sessions`）到顶层 `archive_summary`，满足剩余合计 + 归档合计 = 历史总和；显式共享组与项目桶不自动归档。
- **显式共享三式**：`--scope <名>` / `DABI_DOU_SCOPE`（`custom:<名>`；`--scope global` 为手动共享组特例，键 `global`）；`--project-scope` / `DABI_DOU_PROJECT_SCOPE=1`（git 根桶，不并入会话桶）；`--file` 独立文件。用 `--scope` 时同轮命令带同参数。共享桶 `session_scope_usage` 记录每会话最近用过的非默认桶（≤5 个），Hook 感知其中最近活跃且需提醒的最多 3 个桶一起注入。
- **瘦回执**：非 `--json` 下 `slap`/`combo`/`reward`/`pardon`/`config`/`probation`/`confiscate` 及 `enlighten-*` 命令输出 1 行 `[账本回执]` + ≤3 行提示（`enlighten-act` 验证失败等未通过情况最多 12 行以保留报错尾部）。`status` 仍为完整简报，`context` 非 Hook 模式输出文本简报。
- **Hook 输出与哈希去重**：`context --hook <Event>` 输出严格 `{"hookSpecificOutput": {"hookEventName": ..., "additionalContext": ...}}` 或**空 stdout exit 0**。干净会话在 `UserPromptSubmit` 完全静默；`SessionStart` 仅在本桶有历史奖惩时简报。`UserPromptSubmit` 有需注入内容时，对 `additionalContext` 算哈希写入侧车 `<ledger>.hooksync.json`（按会话记最近 50 个）：与上次相同则只输出 1 行微提醒“账本约束状态同前（最近罪状：<24字>）”，不同则完整注入并更新哈希；变干净后清除该会话哈希，下次再犯重新完整注入。安装器对 zcode/claude **默认装四类钩子**（`--no-hooks` 关闭，`--with-hooks` 兼容保留；卸载只移本技能钩子组，不存在的配置不建空文件）：`SessionStart`、`UserPromptSubmit`、`PostToolUse`（带 `matcher="Bash|Edit|Write|MultiEdit"` 只监听写改与命令工具，侧车 `<ledger>.turnaudit.json` 记录本轮 `prompt`/`bash_cmds`/`edited_files`）与 `Stop`（Stop 自动审计）。
- **Stop 自动审计（`auto_audit` 模式，`config --auto-audit off|remind|slap` 配置，默认 `remind`）**：仅当同时满足——① 非宿主续跑（`stop_hook_active` 为假）且侧车 `blocked_turns` 未记录过本 `turnId`（双保险保证**每回合最多拦截一次，绝不死循环**）；② 回复含明确测试通过/全绿声称（带中文/英文否定前缀守卫，`测试未通过`/`not all tests passed` 不算）；③ 本轮编辑过源代码文件（`.py`/`.js`/`.ts`/`.go`/`.sh` 等，纯改 `.md`/文档不算）；④ 本轮记录的所有 Bash 命令里没有可执行测试段（`pytest`/`unittest`/`python -m ...`/测试脚本/`go test`/`make test` 等，纯 `echo`/`ls` 不算）；⑤ 用户本轮提示没有禁止跑测试——才触发拦截：返回 `{"decision":"block","reason":...}`（Claude Stop 协议同形）强制模型当场补跑真实测试或如实改为“尚未运行测试验证”；若宿主未给 `last_assistant_message` 而给了真实 `transcript_path` JSONL（如 Claude Code），自动回退解析最后一条 assistant 文本，并记 `auto_audit` 审计事件、`auto_audit_count` 加 1。`remind`（默认）**不加掌不进观察期**；`slap` 档额外记 1 个 `source="auto"` 真掌并进入观察期；`off` 完全关闭。所有 Hook 异常均静默 exit 0，绝不卡死会话。
- **授权模式 `grant_mode`（跨平台不锁死设计）**：每个安装副本根目录 `.dabi-dou-install.json` 写入 `platform` 与默认 `grant_mode`——`zcode`/`claude` 副本默认 `strict`（无 Hook 令牌硬拒 exit 3，代码级防自解）；`opencode`/`agents` 等无 Hook 平台副本默认 `prompt`（对应生效模式 `prompt_fallback`）。源码直跑无 marker 时默认 `strict`。桶级 `grant_mode` 字段默认 `auto`（跟随安装副本），可 `config --grant-mode auto|strict|prompt` 覆盖；`status` 返回 `effective_grant_mode`（`strict` 或 `prompt_fallback`），`prompt_fallback` 的瘦回执尾部带 `授权=prompt降级` 标识。之所以按安装副本目录隔离（读 `Path(ledger_core/__file__).parents[2]/.dabi-dou-install.json`），是为了同一台机器混装 ZCode 与 OpenCode 时各自 `ledger.py` 读各自的标记互不干扰，不会因全局配置让一边失防或另一边锁死。
  - 事件审计三态清晰区分：Hook 令牌成功事件带 `grant_mode: "hook_token"` + `grant_id`/`grant_prompt`；`prompt_fallback` 放行事件强制带 `grant_mode: "prompt_fallback"` 与 `unverified_user_intent: true`（表示未经宿主 Hook 背书、依赖提示词自律，威胁模型如实告知）；`--allow-manual` 带 `grant_mode: "manual_override"` 与 `manual_override: true`（仅人类终端）。
  - 布局兼容：整仓直接 clone 为单个技能目录（子技能嵌套在 `<根>/big-slap/`）与安装器平铺布局（`<skills_root>/big-slap/`）双路径均受支持（先查 `<SKILL_DIR>/big-slap/SKILL.md` 再查 `<SKILL_DIR>/../big-slap/SKILL.md`）。
- **Hook 令牌（`<ledger>.grants.json`）**：TTL 30 分钟；`UserPromptSubmit` 从宿主 `transcript_path` JSONL 最后一条 `role=user` 文本（兼容 stdin `prompt`）识别意图，带否定守卫（“我不原谅你”“没收小红花”“不许给花”不签），解析中文/数字朵数（上限 50）。`pardon` 扣 1 次原谅额度，`reward --source user` 按 `--count` 扣赏花额度（可部分消费），无额度/超额/过期/串会话一律 exit 3 且不扣账。`--allow-manual` 仅人类终端用并写 `manual_override: true`；本地同 OS 用户权限下这是防默认自解与审计机制，非密码学防篡改。

常用命令（`L` 为 `ledger.py` 绝对路径）：

```bash
python3 "$L" status                                       # 当前桶简报（非 JSON 人读；--json 机器读）
python3 "$L" slap --reason "没跑测试就说全绿"              # 单掌（默认精悍受击 2 行，瘦回执）
python3 "$L" combo --count 5 --reason "留 pass 偷懒"      # 指定 5 连（足额记 5 掌，精悍受击 ≤3 行）
python3 "$L" combo --theatrical --reason "全开演出连抽"    # 单次演出模式（写满 combo_lines 行受击）
python3 "$L" config --theatrical on                       # 持久开启全开演出（off 关回精悍）
python3 "$L" enlighten-reflect --q1 "..." --q2 "..." --q3 "..."   # 悟道三问（自动内部照镜，免先 start）
python3 "$L" enlighten-act --plan "补全实现并补边界测试" --cmd "python3 -m unittest -v" --insight "知行合一交付为本"  # 亲跑测试绿后一步出关
```

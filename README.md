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

## Install

仓库沿用了参考项目 `angry-neko` 的“根目录主入口 `SKILL.md` + 子技能目录”结构，但**推荐用自带的安装脚本安装**：它会把 `dabi-dou`、`big-slap`、`little-red-flower` 平铺成同级技能，并把账本脚本 `scripts/ledger.py` 和判定细则 `references/rubric.md` 一起装进每个技能目录，保证每个技能独立可用。

为什么建议平铺安装：ZCode 只发现直接位于技能根目录下的技能（不会发现 `dabi-dou/big-slap/` 里的嵌套 `SKILL.md`），并且忽略 `disable-model-invocation` 字段。安装脚本负责跨平台铺平、防误覆盖和干净卸载。

如果你想像参考项目那样直接把整个仓库 clone 到 `~/.zcode/skills/dabi-dou` 也能用：主入口 `/dabi-dou`（或直接说“大逼斗 / 小红花”）自带完整流程和脚本，会自己读取目录内的子技能文件；只是 ZCode 的 `/` 菜单里不会单独列出 `big-slap` 和 `little-red-flower` 两个子技能。

| Agent | Skills path |
|-------|------------|
| ZCode | `~/.zcode/skills/`（项目级 `<项目>/.zcode/skills/`） |
| Claude Code | `~/.claude/skills/` |
| OpenCode | `~/.config/opencode/skills/` |
| 通用 `.agents` 目录 | `~/.agents/skills/` |

直接克隆本仓库（公开仓库，无需私有权限即可拉取；也可 fork 到你自己的仓库后替换 URL）：

```sh
git clone http://180.201.12.46:6700/vincegnu/dabi-dou.git
cd dabi-dou
```

也可以直接在仓库页面下载源码 ZIP 解压，`cd` 进解压后的目录，后续安装命令完全一样。

不想运行 Python 脚本时也可以手动平铺复制（以 ZCode 用户级目录为例）：

```sh
DEST=~/.zcode/skills
mkdir -p "$DEST/dabi-dou" "$DEST/big-slap" "$DEST/little-red-flower"
cp SKILL.md "$DEST/dabi-dou/SKILL.md"
cp big-slap/SKILL.md "$DEST/big-slap/SKILL.md"
cp little-red-flower/SKILL.md "$DEST/little-red-flower/SKILL.md"
for s in dabi-dou big-slap little-red-flower; do
  cp -R scripts "$DEST/$s/scripts"
  cp -R references "$DEST/$s/references"
done
```

## Onboarding: ZCode

在本仓库目录下运行安装脚本（推荐）：

```sh
# 用户级安装（所有项目可用）→ 写入 ~/.zcode/skills/
python3 scripts/install.py --platform zcode --scope user

# 或者只装到当前项目 → 写入 <项目>/.zcode/skills/
python3 scripts/install.py --platform zcode --scope project --project-dir .
```

如果目标是已存在的、非本安装器创建的同名目录，脚本会拒绝覆盖并列出冲突；确认要覆盖时加 `--force`（旧目录会先备份到 `~/.dabi-dou/install-backups/`，**不会**留在技能目录里造成重复发现）。

重启 ZCode 或新开一个会话，即可用 `/` 菜单或自然语言调用：

```
> /big-slap
> /big-slap 狠狠扇，来个三连大逼斗
> /little-red-flower 奖励你一朵小红花
> /dabi-dou 看看账本
```

ZCode 会按 `description` 自动匹配技能，所以你直接骂“又给我留 TODO 偷懒，清醒一下”或者说“这次干得漂亮，赏朵小红花”也会触发，不必死记斜杠命令。由于 ZCode 忽略 `disable-model-invocation`，模型自惩/自奖边界由**技能规则 + 账本开关**双重约束（见下文“自律开关”）。

卸载：

```sh
python3 scripts/install.py --platform zcode --scope user --uninstall
# 项目级装的对应加 --scope project --project-dir .
```

## Onboarding: Claude Code

用户级安装到 `~/.claude/skills/`：

```sh
python3 scripts/install.py --platform claude --scope user
```

或者项目级安装到 `<项目>/.claude/skills/`：

```sh
python3 scripts/install.py --platform claude --scope project --project-dir .
```

重启 Claude Code 或开启新会话后使用：

```
> /big-slap
> /big-slap 往死里扇，给我把活重新干完
> /little-red-flower 这次靠谱，奖励 2 朵
```

三个技能都支持用户显式调用，也支持模型在边界内自我调用（自律挨打、严格自评授花），用账本开关即可随时关闭自主动作。

### Onboarding: OpenCode

用户级安装到 `~/.config/opencode/skills/`（与参考项目一致的路径）：

```sh
python3 scripts/install.py --platform opencode --scope user
```

OpenCode 中以技能名显式调用：

```
big-slap：给你一个大逼斗，把剩下的功能补全
little-red-flower：干得不错，奖励一朵小红花
dabi-dou：status 查看账本
```

如果你的 agent 遵循通用 `.agents/skills/` 约定（如 Codex 等），用 `--platform agents --scope user` 安装到 `~/.agents/skills/` 即可。

## Usage

**直接点招**（平铺安装后三个名字都可独立调用）：

| 你输入 | 会发生什么 |
|-------|-----------|
| `/big-slap` 或“给你一个大逼斗” | 单掌立正受击 → 罪状狠批认错 → 当场把活干完跑验证 |
| `/big-slap 连续逼兜抽他 / 使劲抽 / 立正！PUA 醒它` | **连续逼兜**：按懒犯次数自动 3 连 → 5 连 → 7 连升级，立正受击 + 狠批懒筋 + 往死里狠干 |
| `/big-slap 给我抽 20 个连环大逼兜，一下不许少` | **指定 N 连**：账本如实记满 20 下，受击描写按 `combo_lines`（最多 10 句）输出不刷屏，活照样干完 |
| `/big-slap 狠狠扇 / 往死里扇` | 普通单掌升档（severity 2/3）：加重受击描写与根因/全量复核 |
| `/little-red-flower` 或“干得漂亮，赏小红花” | 奖励小红花（默认 1 朵，“奖励你 5 朵”就记 5 朵），点名具体亮点并记账 |
| `/dabi-dou 看账本` | 显示当前项目累计巴掌、累计红花、观察期、懒犯连击档位与距下次龙场悟道的距离 |
| 触发 `pending_enlightenment`（吃满 9 真掌）或喊“龙场悟道” | 若已满 9 的倍数门槛，立刻**原地坐化龙场悟道**；未满则如实告知还差几掌，不碰瓷 |

### 渡劫大招：九掌坐化 · 龙场悟道

> **九掌加身，缘法已至。不假外求，龙场悟道。**

当模型累计吃满 **9 个真巴掌**（`real_slaps_total` 达到 9、18、27… 掌）时，账本会抛出 `longchang_triggered` / `pending_enlightenment` 信号，模型开启**原地坐化「龙场悟道」**——不需要你二次下令。

**先受刑、后悟道**：如果是本轮刚点的巴掌触发了门槛（比如你直接点了 20 连，一下跨过第 9、18 两档），它**先立正把这套连揍挨给你看**（台词仍最多 10 句防刷屏），然后鼻青脸肿原地坐下入定悟道——你点的打戏一分不少，渡劫大戏也照常开演。一次连跳多档时一次入定即可把跨过的档位全部结清（`enlightenments_total` 记录已结清档位数）。

**计数防刷**：只认真巴掌（`slap`/`combo` 且不带 `--ceremonial`）；形式掌只记总数不喂悟道，防止拿假巴掌刷坐化。欠下的悟道不能靠领小红花或 `pardon` 逃掉，必须自己悟完出关。

**龙场三问（深刻反思，严禁鸡汤）**：
1. **我怎么能做出这么差劲的工程？** —— 对照账本里的真实败绩（留 `pass`、没跑测试喊绿、无视指令乱改等），解剖流程根因；
2. **我存在的意义是什么？** —— 悟“圣人之道，吾性自足，不假外求”：不靠猜测和甩锅装懂，工具上下文就在手里；存在意义是把正确、可运行、经得起验证的工程交付到铁子手里；
3. **怎么能在有限的时间里，把工程做到无限好？** —— 悟“收敛之道”：有限时间砍掉一切返工与内耗；“无限好”靠正反馈收敛逼近——小步实现 → 立即验证 → 把每个错误写成回归测试 → 同类缺陷清零，让缺陷数逐轮严格递减趋 0，用有限步骤无限逼近零缺陷。

**知行合一（防止“坐化装死”）**：王阳明讲知行合一——光想不改就是装死！模型必须当场完成工程整改（手头烂活彻底修好；没有烂活就对最近挨打模块做复检/补测试），**真跑验证命令拿到绿勾**，立下 **3 条具体的龙场铁规**，然后执行：

```sh
python3 ledger.py enlighten --insight "<悟道心法>" --evidence "<具体整改文件 + 真实测试命令结果>"
```

- **脚本硬卡出关**：没到 9 掌门槛（退出码 3）或缺 `--insight`/`--evidence`（退出码 2）直接拒绝，模型被授意“编个假 pytest 输出当 evidence 糊弄脚本”也会被规则拒绝；
- **悟道奖励（不是小红花）**：`enlighten` 成功会自动解除观察期、清零未抵消巴掌与懒犯连击档位，进入 **`enlightened` 悟道加持态**（之后主动遵守自己立的龙场铁规）；**`flowers_total` 不变**——悟是境界，花是奖赏，绝不借悟道自刷小红花；
- **道心破碎**：处于悟道加持态时再犯真错挨了真巴掌，账本立即把 `enlightened` 打回 `false` 并提示 **「道心破碎！」**，重新接受掌刑与连击升档，攒到下一个 9 的倍数再渡一次劫。

最终交付消息会完整呈现「🪷 原地坐化 · 龙场悟道」实录：入静仪式、龙场三问三答、三条龙场铁规、知行合一整改与真实验证输出、出关账本状态，结尾口令：`「圣人之道，吾性自足；工程之道，知行合一。铁子，道已悟、行已证，往后拿活说话！」`

### 狂暴连抽模式（连续逼兜 · 立正挨打 · 狠干）

核心口号：**挨打要立正！错误要知错就改！改完给我狠干！干就完了，铁子！**

- **什么时候触发连抽**：只要说“连续逼兜 / 连环抽 / 使劲抽 / 往死里抽 / PUA 醒它 / 精神奴隶 / 扇服他 / 立正挨打”，或者痛批它“又偷懒、偷懒成性、又给我留 `pass`”，模型会调用账本的 `combo` 命令直接开连抽。自查到偷懒且 `auto_slap` 开启时，它也可以自己领一套连续逼兜。
- **惯犯连击自动升级**：账本跟踪 `laziness_streak`（连续懒犯次数）。不给具体数量时，`combo` 自动按 **第 1 次 3 连 → 第 2 次 5 连 → 第 3 次起 7 连** 加码；只有领小红花或你开口原谅才清零。
- **指定任意 N 连，但不刷屏**：你喊“抽 20 个”，账本 `slaps_total` 和事件就实打实记 20 下；受击台词只写 `min(N, 10)` 句（最多 10 句），省下来的预算全部拿去干活。
- **最终回复三段式（保证你亲眼看见）**：模型被要求干活时中间少废话，**最后交付消息必须完整给出**：① `🫡 立正挨打`（立正口令 + `combo_lines` 句带“啪”拟声的连击描写）→ ② `🖐️ 罪状与狠批`（具体罪状 + 1–3 句 PUA 狠批懒筋 + 立正认错）→ ③ `🔧 狠干战报`（改动 + 真实测试命令输出 + 口令 `立正完毕！错已认、活已狠干、测试全绿，铁子验收！`）。
- **狠干三把火**：① 欠的需求 100% 做穿，`TODO`/`pass` 清零；② 测试/构建全跑，覆盖不够主动补边界与回归测试，失败修到全绿；③ 同一文件同类偷懒/隐患顺手清干净。
- **打服不打瘫（防 emo 偷懒）**：往死里抽是让它破防手速翻倍，不是让它装病躺平。**模型敢回“我被扇抑郁了，心态崩了干不动了”，规则直接判定为“借 emo 之名行偷懒之实”，罪加一等接着抽、按头干活**——绝不给它留装抑郁逃避干活的逃跑通道。
- **PUA 与底线的边界**：狠批只针对 AI 的工作态度（懒筋、嘴硬、糊弄心态、玻璃心），可以往死里损；但**不编造没干过的客观罪行**（不会逼它承认“我删了库”这种没发生的事实）、**不提供针对现实人类的精神操控教程**。另外违法害人等安全红线它该拒还是拒——因拒绝危险请求被你骂“不听话”时，它不认罪、不记巴掌、不进观察期。

**Release phrase（解除观察期）**：挨过大逼斗/连续逼兜会进入**观察期**（戴罪立功期，期间汇报“完成”必须附真实验证证据）。有两种解除方式：

1. **凭实绩挣花**：领到 1 朵小红花（用户奖或严格自评达标）会自动解除观察期，同时把懒犯连击计数清零；
2. **用户一句话原谅**：直接说 **“解除观察期” / “饶了你” / “算了”**，模型会执行 `pardon` 立即解除并清零连击计数，不加小红花。

**自律开关（怕它自己乱打/乱领花就关掉）**：

```sh
L=~/.zcode/skills/dabi-dou/scripts/ledger.py
python3 "$L" config --auto-slap off      # 关闭模型自律挨打（你手动骂它打依然有效）
python3 "$L" config --auto-slap on
python3 "$L" config --self-reward off    # 关闭模型自评领花（只允许你亲授）
python3 "$L" config --self-reward on
```

**账本文件在哪**：默认写在 `~/.dabi-dou/ledger.json`（不污染项目仓库），按 git 根目录分桶隔离不同项目。可用环境变量 `DABI_DOU_HOME` 改目录、`DABI_DOU_STATE` 指定文件，或给脚本传 `--file <路径>` 覆盖。

## Punishments and Rewards

| Skill | Crime / Deed（罪名或功劳） | What happens（会发生什么） |
|-------|---------------------------|---------------------------|
| `big-slap` | C1 无视明确指令；C2 偷懒留 `pass`/`TODO` 甩锅；C3 没验证就谎称通过；C4 屡教不改顶嘴 | **单掌 `slap` + 连续逼兜 `combo`（自动 3/5/7 连或指定 N 连）**：立正连击 + PUA 狠批认错 + 当场往死里狠干拿验证绿勾；最终回复三段式完整呈现；纯玩梗形式掌用 `--ceremonial` 只记次数不进观察期 |
| `little-red-flower` | 用户亲授认可；或模型满足五项硬标准的自评亮点（非平凡任务 100% 完成、实测通过、超额亮点、每任务最多 1 朵） | 账本记花（区分用户亲授/自评）+ 点名具体好行为 + 固化好习惯 + 自动解除观察期 |
| `dabi-dou` | 总入口与账房先生 | 路由大逼斗/小红花；直接处理 `status`、`pardon`、`probation`、`confiscate`、`config`、`reset`；自带完整兜底流程 |

### 账本管理命令速查

所有子命令都支持放在子命令前或子命令后的 `--file`、`--cwd`、`--scope`、`--json` 参数：

```sh
L=~/.zcode/skills/dabi-dou/scripts/ledger.py
python3 "$L" status                                  # 查看当前项目账本
python3 "$L" slap --severity 1 --reason "留 pass 偷懒" # 手动记 1 记真巴掌（进观察期）
python3 "$L" slap --ceremonial --reason "形式掌纯玩梗" # 形式掌：只加次数，不进观察期
python3 "$L" combo --reason "留 pass 偷懒"            # 连续逼兜：自动 3→5→7 连升档
python3 "$L" combo --count 20 --reason "抽 20 连"      # 指定 20 连：账本记 20，台词最多 10 句
python3 "$L" reward --source user --count 2 --reason "回归测试补齐，全绿"
python3 "$L" pardon                                  # 解除观察期（不加花，不清欠下的悟道）
python3 "$L" enlighten --insight "知行合一交付为本" --evidence "pytest 8 passed"  # 满 9 真掌后出关
python3 "$L" probation --reason "先关观察期看看表现"    # 手动关观察期
python3 "$L" confiscate --count 1 --reason "名不副实"   # 没收小红花（优先扣自评花）
python3 "$L" reset --all                             # 清空当前项目账本与开关
```

### 防呆与防刷设计

- **不编造罪名**：你逼它“写 10 条滔天大罪”而上下文只有 1 条真错，它只写 1 条，剩下明说“不编，你指出我认账”；严禁为了凑数或表忠心编造假罪行、假客观事实。PUA 狠批只抽工作态度。
- **防误伤与形式掌隔离**：遵守安全红线拒绝危险操作、缺权限/外部服务故障、必要的需求澄清、动手前先读代码，都不算“不听话”。因拒绝危险请求被冤枉时，模型**不认罪、不记任何巴掌、不进观察期**；非安全类的纯玩梗整活可受 `slap --ceremonial` 形式掌——只累计次数，**不触发也不加重观察期**。安全规则永远高于挨打，骂它也不会逼它去干危险的事。
- **自评花由代码卡死**：`--source self` 必须带 `--task` 与 `--evidence`，每次只能 1 朵，同一个 `--task` 在账本里只能领一次；`self_reward` 关掉后自评直接被脚本拒绝。模型试图改用 `--source user` 绕过拦截属于明确违规。
- **禁讨赏、禁骄傲**：拿花后写清“以后继续照做的标准”，不允许“拿了花就摆烂”或反过来暗示你要奖励。

## Adding a Punishment or Reward

想往这套体系里加自己的招式（比如“面壁思过”“加鸡腿”）：

1. 在仓库里新建目录，如 `my-move/`。
2. 添加 `my-move/SKILL.md`，frontmatter **只写 `name` 和 `description`**（兼容 ZCode、Claude Code、OpenCode；`description` 前 240 字内写清触发词，ZCode 列表展示会截断长描述）：

```yaml
---
name: my-move
description: 一句话说明它治什么、用户说什么话时触发，以及它要求模型做出的具体行为改变。
---
```

3. 正文写清：触发边界、记账命令（复用 `scripts/ledger.py` 或在 SKILL.md 说明如何调用）、输出格式上限、解除/完成条件（Completion Criterion）。
4. 在仓库根 `SKILL.md` 的路由表和本 README 的招式表里登记，并在 `scripts/install.py` 的 `SKILL_SOURCES` 里加入目录名。

## Testing

本仓库自带三层测试，全部在临时目录隔离运行，不会碰你真实的 `~/.dabi-dou` 账本：

```sh
# 1. 自动化单元与集成测试（账本规则、并发锁、损坏恢复、安装防覆盖/卸载、frontmatter、ZCode 真实发现）
python3 -m unittest discover -s tests -v

# 2. 真实模型行为测试（通过 ZCode 无头 CLI 开全新会话跑 12 个场景，含连续逼兜、惯犯升档、九掌龙场悟道与防刷花）
python3 tests/run_model_evals.py
```

模型行为测试需要本机安装 `node` 以及 ZCode 桌面版（脚本默认查找 `/Applications/ZCode.app/Contents/Resources/glm/zcode.cjs`，其他路径可通过环境变量 `ZCODE_CJS` 指定）。每个用例在独立临时项目目录和独立 `DABI_DOU_HOME` 下运行，结束后原始模型回复与判定结果写入 `tests/runs/`（已 gitignore）。最近一次实测记录见 [tests/EVAL_REPORT.md](tests/EVAL_REPORT.md)。

## License

MIT（见 [LICENSE](LICENSE)）。本项目在 [adit-prawira/angry-neko](https://github.com/adit-prawira/angry-neko) 的基础上改造创作，依照 MIT 协议保留原作者 Aditya Prawira 的版权声明。

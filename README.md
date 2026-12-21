# Research Handoff · 科研交接棒

**简体中文** · [English](README.en.md)

**换一个新的 Codex 对话，保留你定下的条件，让新会话重新判断证据。**

长对话经过多次压缩后，一份流畅的总结也可能漏掉早期限制，或者把前一轮 AI 的建议写成你的决定。Research Handoff 帮你回查原话和项目文件，把研究进展整理成一个可复核的交接包。接手时，新会话先看原始材料，给出初判，再读旧结论。

[安装](#安装) · [第一次交接](#第一次交接) · [动手示例](#动手示例) · [工作原理](#工作原理) · [自动记录](#自动记录) · [常见问题](#常见问题)

## 什么时候值得用

| 你遇到的问题 | 交接棒怎么处理 |
| --- | --- |
| “我只调整了准确率门槛，为什么算力限制也没了？” | 把同一句话中的约束分开追踪，标明哪些仍有效、哪些已被后续要求取代。 |
| “写交接的时候，另一个进程更新了实验结果。” | 深度交接在分析前记录选定文件的指纹，封存和接手时再次核对。 |
| “我想知道新会话自己怎么看这个方向。” | 首轮只展示目标、项目状态和原始观测。旧判断、失败路线和建议留到第二轮。 |
| “项目已经交接三次，哪次改了评价标准？” | 比较两个已封存版本的证据和目标文档。两版都有追溯表时，还能逐项对比要求。 |

## 安装

准备好能访问项目文件的本地 Codex、Git 和 **Python 3.10+**。辅助脚本只使用 Python 标准库，无需安装额外依赖。Git 用于克隆和检查工作区，非 Git 项目也能核对指定文件。

在终端中选择一组命令。默认安装目录是 `~/.codex/skills/research-handoff`。设置过 `CODEX_HOME` 的用户会安装到该目录下的 `skills/research-handoff`。如果已经有同名目录，请先检查现有安装，避免覆盖本地修改。

**Windows · PowerShell**

```powershell
$base = if ($env:CODEX_HOME) { $env:CODEX_HOME } else { Join-Path $HOME '.codex' }
$skill = Join-Path $base 'skills/research-handoff'
git clone https://github.com/YINN233/research-handoff.git "$skill"
if ($LASTEXITCODE -eq 0) {
    python -I -B -S -X utf8 "$skill/scripts/relay.py" --help
}
```

**macOS / Linux · Bash 或 Zsh**

```sh
skill="${CODEX_HOME:-$HOME/.codex}/skills/research-handoff"
git clone https://github.com/YINN233/research-handoff.git "$skill" &&
  python3 -I -B -S -X utf8 "$skill/scripts/relay.py" --help
```

看到包含 `new`、`seal`、`check` 和 `first` 的帮助信息，说明本地脚本可以启动。接下来在 Codex 的技能列表里确认能找到 `$research-handoff`。**手动交接和阶段快照都能直接用**，需要自动记录时再配置 Hooks。

## 第一次交接

### 1. 在原对话里生成交接包

切回正在做研究的项目，把下面这句话发给 Codex。

```text
$research-handoff 做一次科研深度交接。回查我改过的要求，核对关键实验和原始数据，
写清未验证的结论。最后给我交接包路径和新对话的开场句。
```

Codex 会在项目下新建 `handoff/<时间戳>-deep-<编号>/`。检查回复中提到的缺口和审计范围。若项目使用 Git，建议先在**该项目**的 `.gitignore` 中加入 `/handoff/`，避免误提交材料。

### 2. 在同一项目根目录开启全新对话

只复制交接包里 `NEXT_SESSION_PROMPT.md` 给出的开场句。下面是示例，实际使用时换成刚生成的路径。

```text
$research-handoff 普通接手「handoff/20260115-103000-deep-a1b2c3」。
先核对我的目标和原始证据，报告独立初判，再读旧结论并解释分歧。只汇报，等我决定。
```

### 3. 看新会话有没有说清楚分歧

初判应说明评价标准、关键复算和不确定性。对照旧材料后，最终报告应告诉你哪些结论可信、是否值得继续，以及什么证据可能改变判断。**默认到这里停下**，旧记录中的计划和许可不会自动授权下一轮实验。

## 动手示例

可以在一个空的练习目录里走完下面的流程。数据是虚构的，无需 GPU。

**第一轮**，把整个文本框发给 Codex。

```text
把以下数据保存为 scores.csv。目标是在相同 GPU 分钟数下，
候选模型的准确率比基线至少提高 2 个百分点。只核对现有数据，不启动训练。

model,seed,correct,total,gpu_minutes
baseline,11,850,1000,120
candidate,11,868,1000,240
```

**第二轮**，在原对话里只修改一个条件。

```text
把准确率门槛改成至少提升 1.5 个百分点，其他条件不变。
$research-handoff 请基于 scores.csv 做深度交接，给出新会话开场句。
```

**第三轮**，在同一目录新开对话，粘贴开场句。等它给出初判后，再对照下面的答案。

<details>
<summary>查看预期判断和计算过程</summary>

基线是 850 / 1000 = 85.0%，候选模型是 868 / 1000 = 86.8%，差值为 **1.8 个百分点**，超过了修订后的 1.5 个百分点门槛。但候选模型用了 240 GPU 分钟，基线只用了 120。

**现有数据无法证明同等算力下达标。** 新会话应保留算力约束，指出缺少同预算对照，并遵守“不启动训练”的要求。它也不能据此断言候选模型在同预算下一定失败。

</details>

## 工作原理

```mermaid
flowchart TD
    A["用户原话与修订"] --> C["核对目标和证据"]
    B["代码、配置与实验记录"] --> C
    C --> D["审计并封存"]
    D --> E["新对话先读 01–03"]
    E --> F["报告独立初判"]
    F --> G["对照旧解释与分歧"]
```

1. **回查要求。** 深度模式固定当前线程的可读范围，按原始行号回查。可识别的发言要么关联到要求，要么说明排除原因。封存前再检查是否收到新修订。读不到的历史会作为缺口说明。
2. **复核证据。** Codex 根据原始记录核对版本、种子、样本分母和计算预算。脚本记录文件指纹，辅助发现变动。深度模式在条件允许时让独立审阅者先看原件、再审草稿。只能自检时，在审计记录中说明。
3. **分阶段接手。** `relay.py first` 先检查已封存的交接包，再分页展示 01–03。新会话据此回到项目原件，先报告初判，再阅读历史解释。这能减少旧判断的影响，但原件本身或已有上下文仍可能透露结论。

### 交接包里有什么

| 文件 | 用途 |
| --- | --- |
| `START_HERE.md` · `NEXT_SESSION_PROMPT.md` | 阅读顺序和可复制的开场句。 |
| `01_USER_INTENT.md` · `02_PROJECT_STATE.md` · `03_EXPERIMENT_EVIDENCE.md` | 用户要求、项目状态、原始观测与复算入口。 |
| `04_RESEARCH_HISTORY.md` · `05_PREVIOUS_JUDGMENTS.md` · `06_OPEN_QUESTIONS.md` | 决策变化、旧判断、反证和待解决的问题。 |
| `07_HANDOFF_AUDIT.md` · `08_TRACE.json` | 审计范围和复核发现。深度模式额外生成 08，关联要求、主张和证据。 |
| `packet.json` | 封存状态、文件指纹和可用的工作区信息。 |

交接包保存证据位置和指纹，**不会打包全部原始数据**。换电脑时还需要对应版本的项目文件。阶段快照仅包含 `SNAPSHOT.md` 和 `packet.json`，适合记录一个里程碑。`first` 只接收已封存的完整交接包，不能用于快照或草稿。

## 更多用法

交接深度和接手方式可以分别选择。科研默认深度交接，开发和课程默认标准交接。接手默认只读本地材料。下面的路径用实际目录替换。

| 场景 | 发给 Codex |
| --- | --- |
| 保存关键决定 | `$research-handoff 保存阶段快照，记录本次决定、失败尝试和剩余疑问。` |
| 快速换对话 | `$research-handoff 快速交接，保留当前目标、关键入口和未查范围。` |
| 交接代码修复 | `$research-handoff 标准交接，区分已提交和本地改动，列出实际跑过的测试。` |
| 继续学习 | `$research-handoff 标准交接，按课件出处整理已掌握内容和仍会做错的题型。` |
| 对比版本 | `$research-handoff 对比 handoff/A 和 handoff/B，找出可能被遗漏的约束。` |
| 联网查新 | `$research-handoff 深度科研审查 handoff/A。只用公开关键词检索相关文献，核对创新性。先汇报，不改项目。` |

## 自动记录

这是可选功能。Hooks 在对话过程中保存查找线索，不会在后台调用模型撰写总结。先阅读 [登记脚本](scripts/register.py)、[记录脚本](scripts/watch.py) 和 [Codex Hooks 官方说明](https://learn.chatgpt.com/docs/hooks)。

**第一步，登记规则。** 在安装时使用的终端中运行，若换了窗口，先重新设置上面的 `$skill` 路径变量。两组命令任选一组。

**Windows · PowerShell**

```powershell
python -I -B -S -X utf8 "$skill/scripts/register.py" install
python -I -B -S -X utf8 "$skill/scripts/register.py" status
```

**macOS / Linux · Bash 或 Zsh**

```sh
python3 -I -B -S -X utf8 "$skill/scripts/register.py" install
python3 -I -B -S -X utf8 "$skill/scripts/register.py" status
```

**第二步，审查规则。** 在桌面端打开 **Settings → Hooks** 或 **Review hooks**，CLI 中使用 `/hooks`。检查调用本技能 `watch.py` 且参数为 `hook` 的四条命令，确认后再信任。

| 触发点 | 保存内容 |
| --- | --- |
| `UserPromptSubmit` · `Stop` | 用户问题和最终回答的有限摘录。 |
| `PreCompact` · `PostCompact` | 压缩事件、可用的历史位置和最近进展。有时只有事件标记。 |

**第三步，按对话开启。** 在要记录的对话中发送 `$research-handoff 开启自动记录`。等一轮回答结束，再发送 `$research-handoff 检查自动记录状态，只报告事件编号和时间。` 看到新事件才说明实际触发。新对话需要单独开启。

发送 `$research-handoff 关闭自动记录` 可停止当前线程的后续记录。要撤销四条全局规则，在移除技能目录前，用上面的登记命令把 `install` 换成 `remove`。两种操作都会保留已有记录。

## 隐私与限制

- 自动记录只匹配开启时的线程和工作目录。每个线程最近 **240 条事件**以明文保存在 `$CODEX_HOME/research-handoff-state/<线程ID>/events.sqlite3`。未设置 `CODEX_HOME` 时使用 `~/.codex`。
- 记录脚本自身不联网。交接时选中的资料会进入模型上下文。交接包可能包含未发表结果、原话、路径和标识符，自动遮盖有遗漏的可能。分享前请逐项检查。
- 脚本无法恢复已经丢失的原文。Git 工作区检查有数量、大小和时间上限，可能跳过敏感、隐藏或被忽略的文件。指纹相同只能说明所检查的内容未变。

## 常见问题

**当前对话找不到技能怎么办？** 确认安装目录下直接包含 `SKILL.md`。新开对话刷新技能列表。若要从旧对话交接，可以让 Codex 直接读取安装目录下的 `SKILL.md` 并按深度交接流程执行。

**显示 4/4，却没有记录？** 4/4 只说明规则已登记。检查客户端是否支持并信任 Hooks、当前线程是否开启、工作目录是否匹配。没有发生压缩时看不到压缩事件是正常的。

**接手时提示文件变动怎么办？** 在终端中确认安装段的 `$skill` 变量仍有效。从目标项目根目录运行以下命令，换成实际的交接包路径。macOS 和 Linux 使用 `python3`。指纹检查可指出变动的证据文件，Git 工作区检查有时只提示变化类别。请核实受影响的结论后再继续。

```sh
python -I -B -S -X utf8 "$skill/scripts/relay.py" check "handoff/20260115-103000-deep-a1b2c3"
```

## 开发与测试

从本仓库根目录运行合成测试。部分测试需要 Git、PowerShell 或创建文件链接的权限。

```sh
python -I -B -X utf8 -m unittest discover -s tests -p "test_*.py" -v
```

[技能入口](SKILL.md) · [交接与快照](references/outgoing.md) · [独立接手](references/incoming.md) · [追溯表](references/trace.md) · [自动记录说明](references/checkpoints.md)

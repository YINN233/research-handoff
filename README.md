# Research Handoff 3.1 · 科研交接棒

**简体中文** · [English](README.en.md)

**科研交接棒是一个 Codex Skill，帮你在新对话里从上次核实过的进度继续工作。** 它把研究目标、关键决定、证据出处和待核实事项整理成一份本地交接包。

[安装](#安装) · [第一次交接](#第一次交接) · [动手示例](#动手示例) · [工作原理](#工作原理) · [保护在途实验](#保护在途实验) · [自动记录](#自动记录) · [常见问题](#常见问题)

## 为什么我做了这个 Skill

用 Codex 做长期研究，讨论可能从选题一路延伸到实验设计、调参和论文写作。几次上下文压缩之后，我最担心 AI 还记得研究目标，却漏掉了判断实验结果是否有效的关键条件。

比如，我只把准确率提升的门槛从 2 个百分点调到 1.5 个百分点，**算力预算没有变**。如果摘要只留下新门槛，下一次分析就可能把用了双倍算力的结果当成达标。数字记对了，结论仍然可能出错。

我想随时开一个干净的新对话，不必从头解释每次取舍。我也希望能请另一个 AI 重新审视研究问题，让它先看原始证据，独立判断。**什么时候沿用原来的路线，什么时候重新评估，应该由我决定。**

## 它怎么帮你接着做

换对话前，调用 `$research-handoff`，让 Codex 回查当前对话中还能读到的原话，对照项目文件、Git 变更和实验记录，生成交接包。把它给出的开场提示复制到同一项目目录的新对话里，就可以核对三个问题。

- **哪些决定仍然有效？** 回查你改过的条件、保留的约束和当时明确说过的理由。分清哪些方案已被你否决，哪些只是暂缓，哪些是 AI 提过但你还没同意的建议。
- **哪些工作可以直接沿用？** 从结果表、代码版本或日志定位已有成果。遇到缺失的结果，先查对应任务的状态，减少重复训练和额外开销。
- **下一步最需要核实什么？** 标明证据冲突、缺失的原话和未验证的假设，让你能针对具体问题做决定。交接包无法恢复已经丢失的原文。

开发和学习也能用。继续排查故障时，可以先看哪些原因已经排除。继续学习时，可以从上次没弄懂的那一步推导讲起。

## 选择接手方式

| 我想做什么 | 模式 | 新会话的第一步 |
| --- | --- | --- |
| 只换上下文，继续既定任务 | **连续接手** `resume`，默认 | 核实进度、在途任务和已确认决定。只推进本轮明确指定的工作。 |
| 再找一个独立判断 | **独立复核** `review` | 先看目标和原始证据，给出初判，再读旧解释。兼容旧指令“普通接手”。 |
| 考虑是否换方向 | **深度重审** `reassess` | 重评课题和方法，比较改道成本和收益。仅在允许时查公开文献。 |

**科研默认深度交接，接手默认连续。** 前者决定旧对话查得多细，后者决定新对话从哪里开始。旧许可不会自动沿用。未指定执行范围时，先汇报再等你决定。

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

### 在 Google Antigravity 中使用

同一份代码也支持 Antigravity。安装到全局技能目录 `~/.gemini/config/skills/research-handoff`：

```powershell
$skill = Join-Path $HOME '.gemini/config/skills/research-handoff'
git clone https://github.com/YINN233/research-handoff.git "$skill"
```

新开对话后技能列表里会出现 `research-handoff`，直接说“用 research-handoff 做深度交接”即可。与 Codex 的差别：

- 脚本通过 `AGY_CONVERSATION_ID`（Agent 自动填入本对话 ID）识别当前对话，并读取 `~/.gemini/antigravity/brain/<对话ID>/.system_generated/logs/transcript_full.jsonl` 回查原话。未设置该变量时行为与 Codex 版完全一致。
- 交接包与自动记录默认存在 `~/.gemini/antigravity/brain/research-handoff/`（Antigravity 沙箱可直接读写），可用 `RH_HOME` 改位置。
- 自动记录：在 Antigravity 对话中让 Agent 运行 `register.py install`，会在 `~/.gemini/config/hooks.json` 登记名为 `research-handoff` 的 PreInvocation + Stop Hook。Antigravity 没有压缩事件，只记录每轮的用户问题和最后回复。

## 第一次交接

### 1. 在原对话生成交接包

```text
$research-handoff 做科研深度交接。只是换个对话，请保留已定路线。
核对我的修订、已完成的实验、还在运行的任务和下一步。给我新对话开场句。
```

默认写入 `$CODEX_HOME/research-handoff-packets/<项目键>/<版本号>/`，不在科研仓库新建文件。项目键由项目根目录路径计算。未设置 `CODEX_HOME` 时使用 `~/.codex`。若需要写权限，只授权对应交接目录即可。写入失败时不会自动改写科研仓库。

### 2. 在同一个项目根目录新开对话

复制 `NEXT_SESSION_PROMPT.md` 中的开场句。以下示例使用虚构版本号，请替换成实际编号。若已经知道下一步，可以一并授权具体任务。

```text
$research-handoff 连续接手「20260115-103000-deep-a1b2c3」。
沿用已确认的评价口径。只读检查新到的汇总表有没有缺失种子，给我一张核对表。
不要补跑，不修改代码或数据。
```

### 3. 核对进度

新会话应该指出最后核实的位置、尚未确认的任务和不能重复的工作。如果你只要求交接，它会等你决定。要独立判断时，将“连续接手”换成“独立复核”，先不要粘贴旧结论。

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
$research-handoff 请基于 scores.csv 做深度交接，下一会话使用独立复核。给我开场句。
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
    A["用户原话与修订"] --> C["核对要求和已完成的证据"]
    B["稳定文件指纹与活动输出元数据"] --> C
    C --> D["审计并封存到项目外"]
    D --> E["连续接手 · 核对进度与决定"]
    D --> F["独立复核 · 先看原始证据"]
    F --> G["初判后对照旧解释"]
    G --> H["深度重审时再比较研究路线"]
```

1. **回查要求。** 深度交接固定当前线程的可读范围，按行号追踪用户要求及局部修订。封存前检查是否又有新输入。无法回查的部分要说明。
2. **验证证据。** 对已完成结果，先记录文件指纹，复算关键数字，封存和接手时再检查。独立审计可用时，审阅者先看原件再审草稿。只能自检时注明局限。
3. **保护已定路线。** 分开记录用户确认与 AI 提议。建议改道时要交代新增证据、额外工作量、算力、可能损失、能复用的成果和预期收益。用同一问题标识关联历次决定，发现 A → B → A 时提示核对依据，不替用户裁决。
4. **按目标接手。** `resume` 聚焦 09 的进度和 01 的原始边界。复核与重审先用 `first` 读 01–03，给出初判，再看历史解释。原件或已有上下文仍可能透露旧判断。

### 查清一项决定为什么仍然有效

例如，用户暂缓第三轮训练，因为额外算力尚未获批。交接时保留原因、出处和重新讨论的条件。实验未获支持、理论限制、条件不足、暂缓、用户否决和 AI 判断分别记录。原话没有说明选择理由时留空。再次提出同一问题下的同名路线，程序会提示核对历史依据。

连续接手会展示前六项决定，列出其余 ID，并标记含用户否决的项目。可以这样要求 Codex 核查。

```text
$research-handoff 连续接手「20260115-103000-deep-a1b2c3」。查预算决定的依据，区分被否决和暂缓的方案。
核对哪些现行要求还缺少结果支持。只汇报，不补跑。
```

深度包会分别统计已关联与说明排除的用户消息、要求状态和旧主张的证据情况。一条消息可能含多个约束，行号全部关联仍有可能漏掉细节。独立复核的首读会隐藏这些旧判断。

## 保护在途实验

```text
$research-handoff 生成交接包。results/baseline.csv 已定稿，请核对指纹。
logs/train.log 仍在追加，results/final.csv 尚未生成，这两项登记为活动输出。
记录最后观察到的作业状态和只读检查方式。不要等它跑完，也不要重启。
```

活动输出只记录指定路径的存在性、大小、修改时间等元数据。日志增长、截断、替换或文件刚出现会给出提示，单凭这些变化不会阻断接手。同一路径不能同时充当稳定证据。未登记的新文件、Git 暂存变化或稳定证据不符仍须核实。

**交接棒不托管进程。** 它不能保证关闭终端后作业继续运行，也不能凭日志增长宣布实验成功。需要访问真实调度器时，先确认权限。

### 交接包里有什么

| 文件 | 用途 |
| --- | --- |
| `START_HERE.md` · `NEXT_SESSION_PROMPT.md` | 阅读顺序和可复制的开场句。 |
| `01_USER_INTENT.md` · `02_PROJECT_STATE.md` · `03_EXPERIMENT_EVIDENCE.md` | 用户要求、项目状态、原始观测与复算入口。 |
| `04_RESEARCH_HISTORY.md` · `05_PREVIOUS_JUDGMENTS.md` · `06_OPEN_QUESTIONS.md` | 决策变化、旧判断、反证和待解决的问题。 |
| `07_HANDOFF_AUDIT.md` · `08_TRACE.json` | 审计范围和复核发现。深度模式额外生成 08，关联要求、主张和证据。 |
| `09_CONTINUITY.json` | 最近进度、下一步、不可重复的工作、在途作业、用户决定及理由、历史路线和待定提议。 |
| `packet.json` | 封存状态、文件指纹和可用的工作区信息。 |

交接包保存证据位置和指纹，不复制全部原始数据。阶段快照只有 `SNAPSHOT.md` 和 `packet.json`。草稿和快照不能用于 `first` 或 `resume`。

## 更多用法

| 场景 | 发给 Codex |
| --- | --- |
| 保存关键决定 | `$research-handoff 保存阶段快照，记录决定、失败尝试和剩余疑问。` |
| 快速交接 | `$research-handoff 快速交接，保留进度、证据入口和未查范围。` |
| 开发与课程 | `$research-handoff 标准交接，区分做过和验证过的工作。` |
| 关联前版 | `$research-handoff 沿用同一任务的前版 20260115-103000-deep-a1b2c3，做新交接并检查遗漏。` |
| 查反复建议 | `$research-handoff 按时间比较指定三版，检查同一问题的路线建议有没有反复。` |

**命令行核对**　从科研项目根目录运行，先设置安装段的 `$skill`。在 macOS 和 Linux 上把 `python` 换为 `python3`。将 A、B、C 替换为实际版本号。

```sh
python -I -B -S -X utf8 "$skill/scripts/relay.py" location
python -I -B -S -X utf8 "$skill/scripts/relay.py" list
python -I -B -S -X utf8 "$skill/scripts/relay.py" diff A B
python -I -B -S -X utf8 "$skill/scripts/relay.py" timeline A B C
python -I -B -S -X utf8 "$skill/scripts/relay.py" resume A --decision budget
python -I -B -S -X utf8 "$skill/scripts/relay.py" resume A --coverage
```

`--decision` 的参数是摘要中的问题 ID。仅深度包支持 `--coverage`，可查原话排除行、要求修订、待定项及关联主张的证据缺口。两种视图都先核验当前包，较长时用 `--page 2` 等继续阅读。

若项目根目录下另有独立 Git 仓库，在建档的 `new` 命令后加 `--repo work/source`。最多明确指定 8 个相对目录，要求有提交且使用独立的 `.git` 实目录。建档读取分支和 HEAD，封存时为已登记仓库建立工作区基线。接手时核对同一范围，未登记的子仓库不会自动获得单独基线。工作区没有变化也可能保留着封存时的未提交编辑。

`diff` 对比两个已封存版本的证据和目标，逐项要求对比需要两版都有 08。`timeline` 按指定顺序对比至少两个已封存的 v3 完整包。生成新包时用 `--previous` 绑定同一任务的外置前版裸编号，`resume` 会沿已关联的历史检查最近最多 24 版。未关联、改名或缺失的决定仍需人工核对。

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

**3.0 交接包要转换吗？** 3.1 可以直接读取 3.0 包。使用新增的决策字段或子仓库登记时，接手方也需更新至 3.1。旧包没有记录的理由和仓库基线不会自动补齐。

**还能用原来的交接包吗？** 旧文件保留原位。用 `handoff/<版本号>` 明确指定 1.0 或 2.0 已封存包，先用 `first` 复核。旧包没有 09。用 Git 克隆安装的用户可在技能目录检查本地改动，确认后用 `git pull --ff-only` 更新。原来的自动记录开关和 Hooks 配置无需重建。

**项目移动后找不到版本？** v3 按项目根目录隔离，移动或更换工作树后不会自动把旧包绑定到新位置。先核对项目和原件，再在新位置重新交接。需要自定义存储时可明确指定 `--base`，并保存返回的确切路径。

**当前对话找不到技能怎么办？** 确认安装目录下直接包含 `SKILL.md`。新开对话刷新技能列表。若要从旧对话交接，可以让 Codex 直接读取安装目录下的 `SKILL.md` 并按深度交接流程执行。

**显示 4/4，却没有记录？** 4/4 只说明规则已登记。检查客户端是否支持并信任 Hooks、当前线程是否开启、工作目录是否匹配。没有发生压缩时看不到压缩事件是正常的。

**接手时提示文件变动怎么办？** 在终端中确认安装段的 `$skill` 变量仍有效。从目标项目根目录运行以下命令，换成实际的交接包路径。macOS 和 Linux 使用 `python3`。指纹检查可指出变动的证据文件，Git 工作区检查有时只提示变化类别。请核实受影响的结论后再继续。

```sh
python -I -B -S -X utf8 "$skill/scripts/relay.py" check "20260115-103000-deep-a1b2c3"
```

## 开发与测试

从本仓库根目录运行合成测试。部分测试需要 Git、PowerShell 或创建文件链接的权限。

```sh
python -I -B -X utf8 -m unittest discover -s tests -p "test_*.py" -v
```

[技能入口](SKILL.md) · [连续接手](references/continuity.md) · [保护在途任务](references/live.md) · [决策记录](references/decisions.md) · [交接与快照](references/outgoing.md) · [独立接手](references/incoming.md) · [追溯表](references/trace.md) · [自动记录说明](references/checkpoints.md)

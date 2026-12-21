# Research Handoff · 科研交接棒

一个给 Codex 长对话用的 Skill。准备换会话时，回查用户修订过的要求，核对项目文件和原始实验结果，生成可以追溯的交接包。新会话先基于原始材料做出判断，再对照前一轮的结论。

例如，你最初要求在相同算力下提升 2 个百分点，后来只把门槛改为 1.5。交接时应保留算力限制。接手时如果发现新实验用了双倍算力，即使旧报告写着达标，也应指出证据不足。

## 安装

需要本地 Codex、Git 和 Python 3.10 或更高版本。辅助脚本只使用 Python 标准库。以下命令在 PowerShell 中运行。

```powershell
$base = if ($env:CODEX_HOME) { $env:CODEX_HOME } else { Join-Path $HOME '.codex' }
$skill = Join-Path $base 'skills/research-handoff'
if (Test-Path -LiteralPath $skill) { throw '目录已存在，请先检查现有版本。' }
git clone https://github.com/YINN233/research-handoff.git "$skill"
```

在项目中新开一个 Codex 对话，输入 `$research-handoff`。若使用其他系统，可以将仓库克隆到 `$CODEX_HOME/skills/research-handoff`，未设置 `CODEX_HOME` 时默认放在 `~/.codex/skills/research-handoff`。

## 日常使用

| 场景 | 发给 Codex 的指令 |
| --- | --- |
| 刚做完一次关键实验 | `$research-handoff 保存阶段快照，记录本次决定的依据与缺口。` |
| 上下文太长，准备换对话 | `$research-handoff 做科研深度交接，给我新会话的开场句。` |
| 新对话独立复核 | `$research-handoff 普通接手「交接包路径」，先汇报，等我决定。` |
| 需要核查最新公开文献 | `$research-handoff 深度科研审查「交接包路径」，先独立初判，再联网查新。` |

默认在项目的 `handoff/` 下新建版本目录。在同一项目开启全新对话，粘贴包内 `NEXT_SESSION_PROMPT.md` 的开场句。为减少旧结论的影响，先不要粘贴整篇旧总结。

- **交接**有快速、标准、深度三档。科研默认深度，开发和课程默认标准。深度交接核对可识别的用户发言，锁定引用文件的内容指纹，在封存前复查变化。有独立审阅能力时使用两阶段复核，降级自检时注明局限。
- **接手**先看目标、项目状态和原始观测，报告初判后再看旧解释和分歧。普通接手默认核对本地材料，完成后等用户决定。深度交接本身不会开启联网查新。

更多细节见 [交接与快照](references/outgoing.md)、[独立接手](references/incoming.md) 和 [要求与证据追溯](references/trace.md)。

## 可选的自动记录

不登记 Hooks 也能手动交接。希望在用户提交、回合结束和压缩前后留下本地线索时，先检查 [登记脚本](scripts/register.py) 和 [记录脚本](scripts/watch.py)，再在上面的 PowerShell 窗口运行以下命令。

```powershell
python -I -B -S -X utf8 "$skill/scripts/register.py" install
```

在支持 Hooks 的客户端中审查这四项规则，按需信任。在希望记录的**具体对话**里发送 `$research-handoff 开启自动记录`，下一回合发送 `$research-handoff 检查自动记录状态`。有新的实际事件才能确认记录生效。详见 [自动记录说明](references/checkpoints.md)。

单个对话可用 `$research-handoff 关闭自动记录`。如需解除本技能的四条规则，在移除技能目录前运行下面的命令。既有记录会保留。

```powershell
python -I -B -S -X utf8 "$skill/scripts/register.py" remove
```

## 数据和可靠性边界

- 开启的线程按工作目录匹配，最近 240 条事件以明文存于本机 Codex 用户目录下的 `research-handoff-state/`。记录脚本自身不联网。交接时，选中的内容会进入模型上下文。
- 自动遮盖只覆盖部分常见凭据。交接包可能包含原话、实验结论、线程标识和项目路径。请在**实际研究项目**的忽略规则中单独加入 `/handoff/`，分享前人工核对。本仓库的 `.gitignore` 仅对本仓库生效。
- 历史接口和本地记录格式可能变化。日志缺失、脱敏或压缩可能导致遗漏。文件指纹用于发现变动，不能证明结论正确。旧版 1.0 交接包可读取，但缺少新版的逐条追溯信息。

## 运行测试

从仓库根目录执行。测试使用合成数据，部分测试需要 Git、PowerShell 或操作系统提供的文件链接权限。

```sh
python -I -B -X utf8 -m unittest discover -s tests -p "test_*.py" -v
```

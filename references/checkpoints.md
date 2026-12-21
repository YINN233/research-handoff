# 自动记录与手动快照

自动记录依赖客户端的事件规则（Hooks）：Codex 用 `CODEX_HOME/hooks.json`，Antigravity 用 `~/.gemini/config/hooks.json`。它保存查找线索，不在后台启动 AI。手动快照由模型核对后写入独立 Markdown，可随时使用。两者可同时使用。

## 操作

使用当前线程实际工作目录。S 指技能位置，见 SKILL.md（Antigravity 每条命令前都要设置 `AGY_CONVERSATION_ID`）。只按用户要求运行相应的一条。on 写入当前线程开关，off 停止以后写入且保留旧记录。脚本在状态目录（Codex 为 CODEX_HOME，Antigravity 为 `<appDataDir>/brain/research-handoff`）下写用户状态，若沙箱要求授权则按客户端规则申请，不能伪报已开启。

```powershell
python -I -B -S -X utf8 "$S/scripts/watch.py" on
python -I -B -S -X utf8 "$S/scripts/watch.py" status
python -I -B -S -X utf8 "$S/scripts/health.py"
python -I -B -S -X utf8 "$S/scripts/watch.py" show --limit 3
python -I -B -S -X utf8 "$S/scripts/watch.py" show --before 30 --limit 3
python -I -B -S -X utf8 "$S/scripts/watch.py" off
python -I -B -S -X utf8 "$S/scripts/register.py" status
```

检查是否生效或深度交接时，优先运行 health.py，查看事件计数、可查编号范围、压缩前后配对和摘录缺口，不展示聊天正文。压缩记录没有配对可能是窗口边界、正在压缩或漏记；仅在确需回查时用 show 定位。不要从事件数量直接推测完整度。

区分三个状态。register status 表示已登记几条规则。watch status 表示本线程开关和最近记录时间。近期事件才是实际运行过的证据。若只开了开关，明确说“开关已打开，尚未观察到事件”。检查时对比最新编号和时间，旧条目不能证明现在仍生效。检查点倒序排列，--before 取小于指定编号的旧事件。不要在其他聊天里伪造环境变量读取本线程历史。

## Antigravity 差异

- register.py 在设置了 `AGY_CONVERSATION_ID` 时改写 `~/.gemini/config/hooks.json`，只增删名为 `research-handoff` 的一项（PreInvocation + Stop），保留其他 Hook，修改前备份。该文件在沙箱外，执行需要用户批准；仅在用户明确要求时运行 install / remove。新开对话后生效。
- 事件映射：每轮第一次 PreInvocation（invocationNum 为 0）记为 UserPromptSubmit，摘录 `<USER_REQUEST>` 内的用户原话；Stop 记最后一条可见回复（Stop Hook 续跑中的不重复记）。Antigravity 没有压缩事件，PreCompact / PostCompact 永远为 0，health.py 会说明。工具调用、思考过程不记录。
- 开关绑定对话 ID 和开启时的目录；Hook 的 cwd 或 workspacePaths 之一与该目录一致才会记录。子代理有自己的对话 ID，不会写入父对话记录。
- PreInvocation 在每次模型调用前都会运行（对所有对话），脚本对非首轮调用和未开启的对话立即返回，但每次仍有一次 Python 启动开销。

## 范围和限制

- Codex 官方事件说明见 https://learn.chatgpt.com/docs/hooks 。本地受支持客户端会为对应事件启动脚本；Codex 用户须亲自在桌面设置的 Hooks（或 Review hooks、CLI 的 /hooks）审查并信任。规则变化后可能要重新审查。不能绕开信任或替用户批准。云端、管理员策略、不同版本、当前线程未重新加载配置都可能影响触发。
- UserPromptSubmit 摘录新问题，Stop 摘录最后可见回答，单条约 2000 字符上限。PreCompact / PostCompact（仅 Codex）保存触发类型和可用的本地记录字节位置，尽量从末尾 512 KiB 取本轮最近可见进展，最多约 1000 字符。没有可靠来源时只记事件。没有完整压缩摘要。附件、工具结果和未展示的内部推理不入自动记录。过大输入、脚本超时、磁盘问题或事件缺失可能漏记；脚本不阻断对话。
- 开关只绑定当前线程 ID 及开启时的工作目录。其他线程即使同项目也不默认写入。每条已开启线程独立保留最近 240 条事件，早期记录滚动淘汰。设置与摘录保存在 状态目录/research-handoff-state/线程ID/events.sqlite3。本地明文，常见密钥尝试遮盖，无法保证全部脱敏。脚本不联网。将记录用于交接时会把选中内容带入模型上下文。不要自动纳入代码仓库或发给他人。
- 用户要求全局登记/撤销规则时才用 register.py install / remove。保留其他规则，已有配置发生变化时备份。remove 不删除旧记录；关闭单一会话用 off。旧包和旧记录的清理由用户决定。

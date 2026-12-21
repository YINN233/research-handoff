# Research Handoff 3.1

[简体中文](README.md) · **English**

**Research Handoff is a Codex skill that helps you start a fresh chat at the last point you verified.** It saves your research goal, key decisions, evidence sources, and open questions in a local handoff packet.

[Installation](#installation) · [Your first handoff](#your-first-handoff) · [Worked example](#worked-example) · [How it works](#how-it-works) · [Jobs in flight](#jobs-in-flight) · [Automatic checkpoints](#automatic-checkpoints) · [Troubleshooting](#troubleshooting)

## Why I built this skill

A single Codex conversation can span the life of a research project, from choosing a question to designing experiments, tuning models, and writing a paper. After several rounds of context compression, my biggest concern is that the AI might remember the goal but lose the conditions that determine whether a result counts.

Suppose I lower the required accuracy gain from 2 percentage points to 1.5. **The compute budget stays the same.** If the summary keeps only the new threshold, the next analysis might declare success for a model that used twice the compute. The number is right, but the conclusion could be wrong.

I want to start a fresh chat whenever I need one without explaining every tradeoff again. Sometimes I also want a second opinion on the research question itself, with the new assistant examining the original evidence before reading the previous interpretation. **I want to choose when to stay the course and when to reconsider it.**

## How it helps you pick up the work

Before you switch chats, invoke `$research-handoff` to have Codex check the messages still available in the current thread against project files, Git changes, and experiment records. It creates a handoff packet and an opening prompt you can paste into a fresh chat at the same project root. The new chat can then answer three questions.

- **Which decisions still apply?** Identify what you changed, which constraints you kept, and any reasons you gave. Separate approaches you rejected from work you deferred and suggestions you never approved.
- **What work can you reuse?** Trace results to tables, code revisions, or logs. When a result is missing, check the existing job's status first to avoid duplicate training and extra costs.
- **What needs checking next?** Locate conflicting evidence, gaps in the conversation, and untested assumptions so you can decide what to investigate. A packet cannot recover messages that are already lost.

The same approach works for development and learning. You can resume debugging with a record of the causes already ruled out, or return to the exact step in a derivation that you found difficult.

## Choose how to pick up the work

| Your goal | Mode | What happens first |
| --- | --- | --- |
| Keep working with a fresh context | **Resume** (`resume`, default) | Verify progress, active jobs, and decisions. Continue only the work you specify in the new chat. |
| Get a second opinion | **Independent review** (`review`) | Inspect the original requirements and evidence, report an initial assessment, then compare earlier judgments. |
| Decide whether to change direction | **Reassessment** (`reassess`) | Revisit the problem and method, weigh switching costs against benefits, and check public literature when permitted. |

**Research defaults to a deep handoff and a routine resume.** The first setting controls how closely the outgoing chat checks its work. The second controls where the incoming chat starts. Earlier permissions do not carry over. If you have not specified what to execute, Codex reports back and waits.

## Installation

Use local Codex with permission to read your project, Git, and **Python 3.10+**. The helper scripts use only the Python standard library. Git handles cloning and working tree checks. You can also verify selected files in a project without Git.

Choose one block below. The default installation path is `~/.codex/skills/research-handoff`. If you set `CODEX_HOME`, the commands use the `skills/research-handoff` directory under it. If the destination already exists, inspect your current installation before making changes.

**Windows · PowerShell**

```powershell
$base = if ($env:CODEX_HOME) { $env:CODEX_HOME } else { Join-Path $HOME '.codex' }
$skill = Join-Path $base 'skills/research-handoff'
git clone https://github.com/YINN233/research-handoff.git "$skill"
if ($LASTEXITCODE -eq 0) {
    python -I -B -S -X utf8 "$skill/scripts/relay.py" --help
}
```

**macOS / Linux · Bash or Zsh**

```sh
skill="${CODEX_HOME:-$HOME/.codex}/skills/research-handoff"
git clone https://github.com/YINN233/research-handoff.git "$skill" &&
  python3 -I -B -S -X utf8 "$skill/scripts/relay.py" --help
```

The help output should list `new`, `seal`, `check`, and `first`. In Codex, look for `$research-handoff` in the skills list. **Manual handoffs and snapshots are ready to use.** Configure hooks only if you want automatic checkpoints.

### Using it in Google Antigravity

The same code also runs in Antigravity. Install it into the global skills directory `~/.gemini/config/skills/research-handoff`:

```powershell
$skill = Join-Path $HOME '.gemini/config/skills/research-handoff'
git clone https://github.com/YINN233/research-handoff.git "$skill"
```

Open a fresh chat and `research-handoff` appears in the skills list; just ask for a deep handoff with research-handoff. Differences from Codex:

- Scripts identify the conversation through `AGY_CONVERSATION_ID` (the agent fills in its own conversation ID) and read `~/.gemini/antigravity/brain/<id>/.system_generated/logs/transcript_full.jsonl`. Without that variable the behaviour is identical to the Codex version.
- Packets and checkpoint state default to `~/.gemini/antigravity/brain/research-handoff/` (readable and writable from the Antigravity sandbox). Override with `RH_HOME`.
- Automatic checkpoints: ask the agent to run `register.py install` in an Antigravity chat. It adds one named `research-handoff` hook (PreInvocation + Stop) to `~/.gemini/config/hooks.json`. Antigravity has no compaction events, so only each turn's prompt and final reply are recorded.

## Your first handoff

### 1. Prepare a packet in the original chat

```text
$research-handoff Prepare a deep research handoff in English. I'm switching
chats, so keep the agreed approach. Check my revisions, completed experiments,
jobs in flight, and the next step. Give me the prompt for a fresh chat.
```

By default, packets go to `$CODEX_HOME/research-handoff-packets/<project-key>/<version-id>/` outside your research repository. The key derives from the project root path. The default Codex home is `~/.codex`. If asked for write access, the project's packet directory is sufficient. The skill will not silently fall back to writing inside the project.

### 2. Open a fresh chat at the same project root

Copy the prompt from `NEXT_SESSION_PROMPT.md`. Templates and some script messages are in Chinese. Here is an English example with a specific task. Replace the sample ID with yours.

```text
$research-handoff Resume 20260115-103000-deep-a1b2c3 in English.
Keep the agreed evaluation criteria. Check the new results table for missing seeds
and report them in a table. Do not rerun experiments or edit code or data.
```

### 3. Check the status

The new chat should identify the last verified milestone, uncertain job states, and work to avoid repeating. If you only ask for a handoff, it waits for your decision. For a second opinion, ask for an independent review instead of a resume. Give the reviewer a chance to reach its own conclusion before showing it the previous analysis.

## Worked example

Try this in an empty practice directory. The data is synthetic and you need no GPU.

**First message.** Send the entire block to Codex.

```text
Save the following rows as scores.csv. The candidate must beat the baseline
by at least 2 percentage points at the same GPU-minute budget.
Check only the supplied data. Do not start training.

model,seed,correct,total,gpu_minutes
baseline,11,850,1000,120
candidate,11,868,1000,240
```

**Second message.** Change just one condition in the same chat.

```text
Lower the accuracy threshold to a gain of at least 1.5 percentage points.
Keep all other conditions unchanged.
$research-handoff Create a deep handoff using scores.csv. Set the next chat to independent review and give me the opening prompt.
```

**Fresh chat.** Open the same directory and paste the generated prompt. Wait for the preliminary assessment before opening the answer below.

<details>
<summary>Check the calculation and expected decision</summary>

The baseline scores 850 / 1000 = 85.0%. The candidate scores 868 / 1000 = 86.8%. The gain of **1.8 percentage points** clears the revised threshold of 1.5 points. The candidate used 240 GPU minutes, though, and the baseline used 120.

**The data cannot establish an improvement at equal compute.** The new session should preserve the budget constraint, identify the missing comparison, and respect the instruction to avoid starting a training job. The available evidence also cannot show that the candidate would fail at equal compute.

</details>

## How it works

```mermaid
flowchart TD
    A["User instructions and revisions"] --> C["Check goals and completed work"]
    B["File fingerprints and live metadata"] --> C
    C --> D["Audit and seal outside the project"]
    D --> E["Resume · check progress and decisions"]
    D --> F["Review · read original evidence first"]
    F --> G["Report findings before comparing interpretations"]
    G --> H["For reassessment, weigh alternative approaches"]
```

1. **Recover requirements.** A deep handoff fixes a boundary for available history, tracks user requirements and partial revisions by line number, and checks for new instructions before sealing. Missing history is reported as a gap.
2. **Verify evidence.** Fingerprint stable files before analysis, recompute key numbers, and check for changes when sealing and opening the packet. When independent auditing is available, the reviewer sees original materials before the draft. Otherwise the audit states that only a self-review was possible.
3. **Preserve decisions.** Keep user choices separate from model proposals. Changing direction requires a reason, extra work and compute estimates, likely losses, reusable work, and expected benefits. Stable question IDs help flag A → B → A reversals for review. The user makes the decision.
4. **Read by purpose.** `resume` prioritizes progress in 09 and requirements in 01. Review and reassessment use `first` to read 01–03 before reporting a preliminary view and comparing earlier interpretations. Source documents and existing context may still reveal prior conclusions.

### Recover the reason for a decision

A user might defer a third run until extra compute is approved. Capture the reason, the source and any conditions for reopening the question. Distinguish a user veto, a deferral, an empirical result, a theoretical limitation, an implementation obstacle and an AI opinion. Leave the rationale out if the user never gave one. A proposal that matches a recorded route under the same question ID triggers a reminder to check the history.

The resume preview shows six decisions, lists the remaining IDs and flags entries with a user veto. For example, you can ask Codex for a focused check.

```text
$research-handoff Resume packet 20260115-103000-deep-a1b2c3. Check why we kept the budget
and which routes were rejected or deferred. Which current requirements still
lack supporting results? Report only. Do not rerun anything.
```

Deep packets summarize mapped and excluded user messages, requirement states and the evidence behind earlier claims. One message can contain several constraints. Even complete line coverage can miss a condition. The first pass of an independent review keeps earlier assessments hidden.

## Jobs in flight

```text
$research-handoff Prepare a handoff. Fingerprint the final results/baseline.csv.
Register logs/train.log, which is growing, and the expected results/final.csv
as live outputs. Record the last observed job state and a read-only way to
check it. Do not wait for training to finish or restart it.
```

The live-file check records metadata such as presence, size, and modification time for named paths. Growth, truncation, replacement, or a newly created file triggers a notice. Those changes alone do not block a resume. A live path cannot double as stable evidence. New, unregistered files, changes to the Git index, or mismatched stable evidence still warrant investigation.

**Research Handoff does not supervise processes.** It cannot guarantee a job will survive closing a terminal or infer success from a growing log. Check permissions before inspecting a remote scheduler.

### Inside a packet

| Files | Purpose |
| --- | --- |
| `START_HERE.md` · `NEXT_SESSION_PROMPT.md` | Reading order and a prompt for the next chat. |
| `01_USER_INTENT.md` · `02_PROJECT_STATE.md` · `03_EXPERIMENT_EVIDENCE.md` | Requirements, project state, observations, and pointers for recalculation. |
| `04_RESEARCH_HISTORY.md` · `05_PREVIOUS_JUDGMENTS.md` · `06_OPEN_QUESTIONS.md` | Decisions, previous interpretations, counterevidence, and open questions. |
| `07_HANDOFF_AUDIT.md` · `08_TRACE.json` | Audit scope and findings. Deep mode adds 08 to link requirements, claims, and evidence. |
| `09_CONTINUITY.json` | Last verified progress, next step, work to avoid repeating, jobs, decisions and their rationale, earlier approaches and outstanding proposals. |
| `packet.json` | Seal status, file fingerprints, and available working tree information. |

Packets store pointers and fingerprints, not full copies of the data. Milestone snapshots contain only `SNAPSHOT.md` and `packet.json`. Neither drafts nor snapshots can be opened with `first` or `resume`.

## More examples

| Goal | Prompt for Codex |
| --- | --- |
| Save a decision | `$research-handoff Save a milestone snapshot with decisions, failed attempts, and open questions.` |
| Switch quickly | `$research-handoff Create a quick handoff with progress, evidence locations, and gaps.` |
| Development or coursework | `$research-handoff Make a standard handoff. Distinguish what we did from what we verified.` |
| Link a previous packet | `$research-handoff Continue the same task from 20260115-103000-deep-a1b2c3. Link that packet to the new handoff and check for omissions.` |
| Check for reversals | `$research-handoff Compare the three specified packets in chronological order. Flag changes of advice on the same question.` |

**Command-line checks.** Use the project root and the `$skill` variable from installation. On macOS and Linux, use `python3` in place of `python`. Replace A, B, and C with actual packet IDs.

```sh
python -I -B -S -X utf8 "$skill/scripts/relay.py" location
python -I -B -S -X utf8 "$skill/scripts/relay.py" list
python -I -B -S -X utf8 "$skill/scripts/relay.py" diff A B
python -I -B -S -X utf8 "$skill/scripts/relay.py" timeline A B C
python -I -B -S -X utf8 "$skill/scripts/relay.py" resume A --decision budget
python -I -B -S -X utf8 "$skill/scripts/relay.py" resume A --coverage
```

Use a question ID from the preview with `--decision`. Deep packets also support `--coverage` to inspect excluded line numbers, revisions, pending requirements and gaps in the evidence for linked claims. Both views verify the packet first. Use `--page 2` and subsequent pages for long reports.

For an independent Git repository inside the project, add `--repo work/source` to `new`. Specify up to eight relative directories, each with a commit and a standalone `.git` directory. Registration records the branch and HEAD. Sealing establishes a worktree baseline for each registered repository. Future checks cover the same set. Other nested repositories get no separate baseline. A match can include uncommitted edits present at sealing.

`diff` compares evidence and goals in two sealed packets. Item-level comparison of requirements needs 08 in both. `timeline` takes two or more sealed, full v3 packets in the order you supply. When creating a packet, use `--previous` with the bare ID of a related packet in the default store. Then `resume` checks up to 24 linked versions for changes. Unlinked, renamed, or missing decisions still need manual review.

## Automatic checkpoints

This feature is optional. Hooks save short local records that help locate earlier decisions. They do not call a model to summarize your chat in the background. Before enabling them, review the [registration script](scripts/register.py), [recorder](scripts/watch.py), and [Codex hooks documentation](https://learn.chatgpt.com/docs/hooks).

**Step 1. Register the commands.** Use the same terminal as installation, or set the `$skill` variable again first. Choose one block.

**Windows · PowerShell**

```powershell
python -I -B -S -X utf8 "$skill/scripts/register.py" install
python -I -B -S -X utf8 "$skill/scripts/register.py" status
```

**macOS / Linux · Bash or Zsh**

```sh
python3 -I -B -S -X utf8 "$skill/scripts/register.py" install
python3 -I -B -S -X utf8 "$skill/scripts/register.py" status
```

**Step 2. Review the commands.** In the desktop app, open **Settings → Hooks** or **Review hooks**. In the CLI, use `/hooks`. Review the four commands that run this skill's `watch.py` with the `hook` argument. Trust them only after checking their contents.

| Event | What the recorder can save |
| --- | --- |
| `UserPromptSubmit` · `Stop` | Bounded excerpts of the user prompt and final response. |
| `PreCompact` · `PostCompact` | Compaction markers, available transcript positions, and recent visible progress. Sometimes only a marker is available. |

**Step 3. Opt in for one chat.** Send `$research-handoff Enable automatic checkpoints for this thread.` After a full turn, send `$research-handoff Check recording status. Show only event IDs and times.` A new event confirms that recording actually ran. Each new chat requires its own opt-in.

Send `$research-handoff Turn off recording for this thread.` to stop future writes. To unregister all four rules, replace `install` with `remove` in the registration command before deleting the skill directory. Both actions retain existing records.

## Privacy and limits

- Recording matches the enabled thread and working directory. The most recent **240 events per thread** are stored in plaintext at `$CODEX_HOME/research-handoff-state/<thread-id>/events.sqlite3`. The default home is `~/.codex`.
- The recorder itself makes no network requests. Material selected for a handoff enters model context. Packets can contain unpublished results, quotes, paths, and identifiers. Automatic redaction is limited, so inspect files before sharing.
- The scripts cannot recover missing text. Git checks have size, count, and time limits, and can skip sensitive, hidden, or ignored files. Matching fingerprints establish only that the checked content is unchanged.

## Troubleshooting

**Do 3.0 packets need conversion?** Version 3.1 reads them directly. Upgrade the receiving skill to 3.1 when using the new decision fields or registered repositories. Missing rationales and repository baselines cannot be reconstructed automatically.

**What happens to existing packets?** Files stay where they are. Use an explicit path such as `handoff/<version-id>` with `first` for a sealed 1.0 or 2.0 packet. Older packets have no 09. If you installed via Git, review local changes and run `git pull --ff-only` in the skill directory to update. Existing recording preferences and hook registrations can stay in place.

**Did the project move?** Version 3 separates projects by root directory. It will not silently attach old packets to a new directory or worktree. Verify the original material and create a new handoff in the new location. For custom storage, specify `--base` explicitly and keep the exact returned path.

**Codex cannot find the skill.** Check that `SKILL.md` sits directly inside the installation directory. Open a fresh chat to refresh the skill list. To hand off an existing chat, ask Codex there to read the installed `SKILL.md` directly and follow the deep handoff workflow.

**Registration says 4/4 but no events appear.** Registration alone does not establish trust. Check client support, hook trust, the thread's opt-in state, and the working directory. A chat that has never compacted will have no compaction events.

**A file has changed since handoff.** Make sure `$skill` still points to the installation directory. From the project root, run the command below with the actual packet path. Use `python3` on macOS and Linux. Evidence checks can flag specific files, while Git checks may only identify a category of changes. Recheck affected conclusions before continuing.

```sh
python -I -B -S -X utf8 "$skill/scripts/relay.py" check "20260115-103000-deep-a1b2c3"
```

## Development and testing

Run the synthetic tests from this repository's root. Some tests require Git, PowerShell, or permission to create file links.

```sh
python -I -B -X utf8 -m unittest discover -s tests -p "test_*.py" -v
```

[Skill entry point](SKILL.md) · [Resume](references/continuity.md) · [Live jobs](references/live.md) · [Decision records](references/decisions.md) · [Preparing a packet](references/outgoing.md) · [Independent review](references/incoming.md) · [Traceability](references/trace.md) · [Checkpoint details](references/checkpoints.md) · Reference files are in Chinese.

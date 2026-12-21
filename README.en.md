# Research Handoff

[简体中文](README.md) · **English**

**Start a fresh Codex chat, keep the constraints you set, and give the next session a chance to reach its own conclusion.**

After several rounds of context compaction, a polished summary can still omit an early constraint or turn an assistant's suggestion into a decision you never made. Research Handoff is a Codex skill that checks your instructions against project files and packages the evidence for review. The next session forms a preliminary assessment before it reads the previous assistant's conclusions.

[Installation](#installation) · [Your first handoff](#your-first-handoff) · [Worked example](#worked-example) · [How it works](#how-it-works) · [Automatic checkpoints](#automatic-checkpoints) · [Troubleshooting](#troubleshooting)

## When to use it

| What went wrong | How the skill helps |
| --- | --- |
| “I lowered the accuracy threshold. Why did the compute budget disappear?” | Tracks individual requirements from the same message and distinguishes active constraints from those you replaced. |
| “A background job updated the results while I was writing the handoff.” | A deep handoff fingerprints selected files before analysis and checks them again when sealing and opening the packet. |
| “I want a second opinion on whether this research direction still makes sense.” | The first pass shows the goal, project state, and observations. Prior judgments, failed approaches, and recommendations come later. |
| “We've changed chats three times. When did the evaluation criteria change?” | Compares evidence and goal documents in two sealed packets. If both include a trace file, it can also compare individual requirements. |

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

## Your first handoff

### 1. Create a packet in the original chat

Send this prompt in the Codex chat where you have been working.

```text
$research-handoff Create a deep research handoff in English. Check my revisions
against the original data and key experiments. Flag unverified conclusions.
Give me the packet path and a prompt for a fresh chat.
```

Codex creates a directory under `handoff/<timestamp>-deep-<id>/` in your project. Review the reported gaps and audit scope. If the project uses Git, consider adding `/handoff/` to **that project's** `.gitignore` before creating a packet.

### 2. Open a fresh chat at the same project root

Copy just the opening prompt from `NEXT_SESSION_PROMPT.md`. The bundled templates and some script messages are in Chinese. You can use the English prompt below with the actual packet path.

```text
$research-handoff Review handoff/20260115-103000-deep-a1b2c3 in English.
Check my goals and the raw evidence first. Report your preliminary assessment
before reading prior conclusions. Explain any disagreements, then wait for my decision.
```

### 3. Check what the new session concluded

The preliminary assessment should state the decision criteria, key calculations, and remaining uncertainty. After comparing the earlier analysis, the final report should explain which claims hold up, whether to continue, and what evidence could change the decision. **The default workflow stops here.** An old plan or approval does not authorize a new experiment.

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
$research-handoff Create a deep handoff using scores.csv and give me the next-chat prompt.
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
    A["Your instructions and revisions"] --> C["Check goals and evidence"]
    B["Code, settings and results"] --> C
    C --> D["Audit and seal"]
    D --> E["Read 01–03 in a fresh chat"]
    E --> F["Report an initial assessment"]
    F --> G["Compare prior conclusions"]
```

1. **Recover the requirements.** Deep mode fixes a boundary for the available thread history and indexes user messages by source line. Each recognized message must link to a requirement or have a reason for exclusion. The skill checks for new revisions before sealing and reports gaps in accessible history.
2. **Verify the evidence.** Codex checks data versions, seeds, denominators, and compute budgets against original records. The scripts fingerprint files to detect changes. When an independent reviewer is available, it sees the original materials before the draft. The audit records when only a self-review was possible.
3. **Review in two passes.** `relay.py first` checks the sealed packet and displays sections 01–03 in pages. The new session inspects the source material, reports an initial assessment, then reads earlier interpretations. This ordering reduces anchoring, although source documents or existing context can still reveal prior conclusions.

### Inside a packet

| Files | Purpose |
| --- | --- |
| `START_HERE.md` · `NEXT_SESSION_PROMPT.md` | Reading order and a prompt for the next chat. |
| `01_USER_INTENT.md` · `02_PROJECT_STATE.md` · `03_EXPERIMENT_EVIDENCE.md` | Requirements, project state, observations, and pointers for recalculation. |
| `04_RESEARCH_HISTORY.md` · `05_PREVIOUS_JUDGMENTS.md` · `06_OPEN_QUESTIONS.md` | Decisions, previous interpretations, counterevidence, and open questions. |
| `07_HANDOFF_AUDIT.md` · `08_TRACE.json` | Audit scope and findings. Deep mode adds 08 to link requirements, claims, and evidence. |
| `packet.json` | Seal status, file fingerprints, and available working tree information. |

A packet contains references and fingerprints. **Keep the original project files** if you move to another machine. A milestone snapshot contains just `SNAPSHOT.md` and `packet.json`. The `first` command requires a sealed handoff and cannot open a snapshot or draft.

## More examples

You can choose how much work to do when preparing the packet separately from how to review it. Research defaults to a deep handoff. Development and coursework default to standard. The default review is read-only and uses local materials. Replace sample paths with your own.

| Goal | Prompt for Codex |
| --- | --- |
| Save a milestone | `$research-handoff Save a snapshot of today's decision, failed attempts, and open questions.` |
| Switch chats quickly | `$research-handoff Make a quick handoff with the goal, key files, and gaps in coverage.` |
| Hand off a bug fix | `$research-handoff Make a standard handoff. Separate committed changes from local edits and list the tests actually run.` |
| Resume a course | `$research-handoff Make a standard handoff. Link course materials to what I can solve and mistakes I still make.` |
| Compare packets | `$research-handoff Compare handoff/A with handoff/B. Which constraints may have been lost?` |
| Check related work | `$research-handoff Do a deep research review of handoff/A. Use only public search terms to check novelty. Report without editing the project.` |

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

**Codex cannot find the skill.** Check that `SKILL.md` sits directly inside the installation directory. Open a fresh chat to refresh the skill list. To hand off an existing chat, ask Codex there to read the installed `SKILL.md` directly and follow the deep handoff workflow.

**Registration says 4/4 but no events appear.** Registration alone does not establish trust. Check client support, hook trust, the thread's opt-in state, and the working directory. A chat that has never compacted will have no compaction events.

**A file has changed since handoff.** Make sure `$skill` still points to the installation directory. From the project root, run the command below with the actual packet path. Use `python3` on macOS and Linux. Evidence checks can flag specific files, while Git checks may only identify a category of changes. Recheck affected conclusions before continuing.

```sh
python -I -B -S -X utf8 "$skill/scripts/relay.py" check "handoff/20260115-103000-deep-a1b2c3"
```

## Development and testing

Run the synthetic tests from this repository's root. Some tests require Git, PowerShell, or permission to create file links.

```sh
python -I -B -X utf8 -m unittest discover -s tests -p "test_*.py" -v
```

[Skill entry point](SKILL.md) · [Preparing a packet](references/outgoing.md) · [Independent review](references/incoming.md) · [Traceability](references/trace.md) · [Checkpoint details](references/checkpoints.md) · Reference files are in Chinese.

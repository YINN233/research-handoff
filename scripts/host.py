"""Host detection: Antigravity or Codex. Standard library only, no side effects.

Antigravity is selected when AGY_CONVERSATION_ID is set (the agent passes its own
conversation ID). Otherwise behaviour is identical to the original Codex skill.

Environment:
  AGY_CONVERSATION_ID  current Antigravity conversation ID (UUID)
  AGY_APP_DIR          Antigravity app data dir, default ~/.gemini/antigravity
  RH_HOME              override the state home for both hosts
  CODEX_THREAD_ID / CODEX_HOME  original Codex variables
"""
import os
from pathlib import Path


def is_agy():
    return bool(os.environ.get("AGY_CONVERSATION_ID"))


def thread_id():
    """Current thread / conversation ID, or empty string."""
    return os.environ.get("AGY_CONVERSATION_ID") or os.environ.get("CODEX_THREAD_ID") or ""


def agy_app_dir():
    return Path(os.environ.get("AGY_APP_DIR") or Path.home() / ".gemini" / "antigravity")


def home():
    """Directory holding packets and checkpoint state. Not resolved; callers validate."""
    if os.environ.get("RH_HOME"):
        return Path(os.environ["RH_HOME"])
    if is_agy():
        # Under brain/ so that the Antigravity sandbox can read and write it
        # without extra approval, and every conversation can find old packets.
        return agy_app_dir() / "brain" / "research-handoff"
    return Path(os.environ.get("CODEX_HOME") or Path.home() / ".codex")


def home_label():
    if os.environ.get("RH_HOME"):
        return "RH_HOME"
    return "AGY_APP_DIR/brain/research-handoff" if is_agy() else "CODEX_HOME"


def agy_transcript(tid):
    """Full transcript path for an Antigravity conversation (not validated)."""
    logs = agy_app_dir() / "brain" / tid.lower() / ".system_generated" / "logs"
    full = logs / "transcript_full.jsonl"
    return full if full.exists() else logs / "transcript.jsonl"

"""Skill authoring, test sandbox, and snapshot restore."""

from __future__ import annotations

import re
import shutil
import subprocess
from copy import deepcopy
from dataclasses import dataclass
from typing import Optional

from agent.runtime.transcript import TranscriptBlock
from overlay.widgets.slash_commands import parse_skill_command

_CREATE_RE = re.compile(
    r"^(please |can you |could you )?(create|make|write|save) (a |me a )?skill\b",
    re.I,
)


@dataclass
class OverlaySnapshot:
    blocks: list[TranscriptBlock]
    seq: int
    prompt: str
    activity_open: bool
    user_turn: int
    adopted: Optional[list[str]]
    authoring: bool
    show_compact: bool


def is_create_skill_intent(text: str) -> bool:
    stripped = text.strip()
    if parse_skill_command(stripped) is not None:
        return True
    return bool(_CREATE_RE.match(stripped))


class WindowSkillMixin:
    def _init_skills(self) -> None:
        from agent.skills.catalog import SkillCatalog
        from agent.skills.session import SkillSession

        self.skill_catalog = SkillCatalog()
        self.skill_session = SkillSession()
        self._skill_phase = "idle"
        self._skill_draft_slug: Optional[str] = None
        self._skill_unaccepted = False
        self._skill_snapshot: Optional[OverlaySnapshot] = None
        self._skill_test_armed = False

    def _skill_topic_from_text(self, text: str) -> str:
        rest = parse_skill_command(text)
        if rest is not None:
            return rest.strip()
        stripped = text.strip()
        match = _CREATE_RE.match(stripped)
        if match:
            return stripped[match.end() :].lstrip(" :,-")
        return stripped

    def _enter_skill_authoring(self, topic: str) -> None:
        self.skill_session.authoring = True
        self._skill_phase = "authoring"
        self.skill_actions.set_mode("")
        if topic:
            self._start_agent_turn(
                f"I want to create a skill for: {topic}",
                screen_query=None,
            )
            return
        self._show_status(
            "Describe the task step by step. When it is complete, Vega will "
            "write the skill and you can test it."
        )

    def _on_skill_proposed(self, slug: str) -> None:
        self._skill_draft_slug = (slug or "").strip() or None
        self._skill_unaccepted = True
        self.skill_session.authoring = False
        self._skill_phase = "proposed"
        self.skill_actions.set_mode("test_new")
        self._show_status(
            f"Skill `{self._skill_draft_slug}` is written. Test New Skill "
            "runs it on a fresh session; Accept or Delete when you are done."
        )
        self.place_top(animate=True)

    def _on_skill_action(self, action: str) -> None:
        if action == "test":
            self._skill_begin_test()
        elif action == "again":
            self._skill_test_again()
        elif action == "accept":
            self._skill_accept()
        elif action == "edit":
            self._skill_edit()
        elif action == "delete":
            self._skill_delete()

    def _skill_take_snapshot(self) -> OverlaySnapshot:
        blocks, seq = self.transcript.snapshot()
        return OverlaySnapshot(
            blocks=blocks,
            seq=seq,
            prompt=self.prompt.text(),
            activity_open=self._activity_open,
            user_turn=self.skill_session.user_turn,
            adopted=deepcopy(self.skill_session.adopted),
            authoring=self.skill_session.authoring,
            show_compact=self._show_compact_status,
        )

    def _skill_restore_snapshot(self) -> None:
        snap = self._skill_snapshot
        if snap is None:
            return
        self.transcript.restore(snap.blocks, snap.seq)
        self.prompt.blockSignals(True)
        self.prompt.setPlainText(snap.prompt)
        self.prompt.blockSignals(False)
        self._activity_open = snap.activity_open
        self.expand_control.set_activity_open(self._activity_open)
        self.skill_session.user_turn = snap.user_turn
        self.skill_session.adopted = deepcopy(snap.adopted)
        self.skill_session.authoring = snap.authoring
        self.skill_session.pinned = None
        self._show_compact_status = snap.show_compact
        self.activity.sync(self.transcript, reset=True)
        self.place_top(animate=True)

    def _skill_fresh_sandbox(self) -> None:
        self._chat_generation += 1
        self.transcript.clear()
        self._show_compact_status = False
        self._turn_failed = False
        self._pending_followup = None
        self.response.clear()
        self.prompt.clear()
        self.activity.sync(self.transcript, reset=True)
        self._clear_quick()
        self._hide_results_panel()
        self.slash_menu.hide()
        self.skill_session.user_turn = 0
        self.skill_session.authoring = False
        if self._skill_draft_slug:
            self.skill_session.pin([self._skill_draft_slug])
        self.skill_actions.set_mode("")
        self.place_top(animate=True)
        self.focus_prompt()

    def _skill_begin_test(self) -> None:
        if not self._skill_draft_slug:
            return
        self.stop_agent()
        self._skill_snapshot = self._skill_take_snapshot()
        self._skill_fresh_sandbox()
        self._skill_phase = "testing"
        self._skill_test_armed = True
        self._show_status(
            f"Testing `{self._skill_draft_slug}`. Prompt a task the skill should handle."
        )

    def _skill_test_again(self) -> None:
        self.stop_agent()
        self._skill_fresh_sandbox()
        self._skill_phase = "testing"
        self._skill_test_armed = True
        self._show_status("Skill updated. Prompt a task to test it again.")

    def _skill_on_turn_finished(self) -> None:
        if self._skill_phase != "testing" or not self._skill_test_armed:
            return
        self._skill_test_armed = False
        self._skill_phase = "test_done"
        self.skill_actions.set_mode("review")
        self.place_top(animate=True)

    def _skill_end_test(self, *, keep_file: bool) -> None:
        slug = self._skill_draft_slug
        if not keep_file and slug:
            self.skill_catalog.delete(slug)
        self._skill_unaccepted = False
        self._skill_draft_slug = None
        self._skill_test_armed = False
        self._skill_phase = "idle"
        self.skill_session.pinned = None
        self.skill_actions.set_mode("")
        if self._skill_snapshot is not None:
            self._skill_restore_snapshot()
            self._skill_snapshot = None
        self.skill_catalog.refresh(force=True)
        self.focus_prompt()

    def _skill_accept(self) -> None:
        self._skill_end_test(keep_file=True)
        self._show_status("Skill kept.")

    def _skill_delete(self) -> None:
        self._skill_end_test(keep_file=False)
        self._show_status("Skill discarded.")

    def _skill_edit(self) -> None:
        slug = self._skill_draft_slug
        skill = self.skill_catalog.by_slug(slug or "")
        if skill is None:
            self._show_status("Skill file is missing.")
            return
        binary = shutil.which("vscodium") or shutil.which("codium")
        if not binary:
            self._show_status("vscodium / codium not found on PATH.")
            return
        subprocess.Popen(  # noqa: S603
            [binary, str(skill.path)],
            start_new_session=True,
            close_fds=True,
        )
        self._skill_phase = "test_edited"
        self.skill_actions.set_mode("review_edit")
        self.place_top(animate=True)

    def _skill_prepare_archive(self) -> None:
        snap = self._skill_snapshot
        if snap is not None:
            self.transcript.restore(snap.blocks, snap.seq)

    def _skill_on_session_clear(self) -> None:
        if self._skill_unaccepted and self._skill_draft_slug:
            self.skill_catalog.delete(self._skill_draft_slug)
        self._skill_unaccepted = False
        self._skill_draft_slug = None
        self._skill_snapshot = None
        self._skill_phase = "idle"
        self._skill_test_armed = False
        self.skill_session.reset()
        self.skill_actions.set_mode("")


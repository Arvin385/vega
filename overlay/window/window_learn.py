"""Watch-and-learn: record a demo, mark steps, then propose a skill."""

from __future__ import annotations

import re

from overlay.widgets.slash_commands import parse_learn_command
from tools.learn.recorder import LearnRecorder

_WATCH_RE = re.compile(
    r"^(please |can you )?(watch me|watch and learn|teach (you|vega)|learn this)\b",
    re.I,
)


class WindowLearnMixin:
    def _init_learn(self) -> None:
        self.learn = LearnRecorder()

    def _is_learn_intent(self, text: str) -> bool:
        stripped = text.strip()
        if parse_learn_command(stripped) is not None:
            return True
        return bool(_WATCH_RE.match(stripped))

    def _learn_stop_phrase(self, text: str) -> bool:
        low = text.strip().lower()
        return low in {"stop", "done", "i'm done", "im done", "that's it", "thats it"}

    def _learn_topic_from_text(self, text: str) -> str:
        rest = parse_learn_command(text)
        if rest is not None:
            token = rest.strip().lower()
            if token in {"stop", "done", "mark", "step"}:
                return ""
            return rest.strip()
        match = _WATCH_RE.match(text.strip())
        if match:
            return text.strip()[match.end() :].lstrip(" :,-")
        return text.strip()

    def _enter_learn(self, topic: str) -> None:
        if self.learn.active:
            self._show_status("Already recording. /learn mark a step, or /learn stop.")
            return
        self.learn.start(topic)
        self._show_status(
            "Watching. Do the task. Mark important steps with the learn-mark "
            "keybind or /learn mark. Say /learn stop when you are done."
        )
        if hasattr(self, "minimize_to_orb"):
            self.minimize_to_orb()

    def _mark_learn(self, note: str = "") -> None:
        if not self.learn.active:
            self._show_status("Not recording. Start with /learn.")
            return
        voice = ""
        try:
            voice = str(getattr(self, "_last_voice_note", "") or "")
        except Exception:
            voice = ""
        step = self.learn.mark(note=note, voice=voice)
        n = len(self.learn.steps)
        label = step.get("name") or step.get("title") or "step"
        if getattr(self, "_overlay_minimized", False):
            return
        self._show_status(f"Marked step {n}: {label}")

    def _stop_learn(self) -> None:
        if not self.learn.active and not self.learn.events:
            self._show_status("Not recording.")
            return
        payload = self.learn.stop()
        if getattr(self, "_overlay_minimized", False) and hasattr(
            self, "_restore_from_orb"
        ):
            self._restore_from_orb(animate=True)
        trace = self.learn.format_trace()
        topic = payload.get("topic") or "the demonstrated task"
        self.skill_session.authoring = True
        self._skill_phase = "authoring"
        self.skill_actions.set_mode("")
        self._start_agent_turn(
            "I just demonstrated a task. Turn this watch-and-learn trace into a "
            f"Vega skill for: {topic}\n\n{trace}\n\n"
            "When the procedure is complete, call propose_skill. Prefer context, "
            "files, browser, and screen_interact click_element/set_text. Do not "
            "use raw pixel coordinates unless a step has no accessible target.",
            screen_query=None,
        )

"""Quick preview wiring for the overlay window."""

from __future__ import annotations

from overlay.widgets.quick_preview import QuickWorker, is_quick_candidate, try_eval_math


class WindowQuickMixin:
    def _clear_quick(self) -> None:
        self._quick_timer.stop()
        self._quick_generation += 1
        self._quick_pending_text = None
        self.quick_strip.clear()

    def _schedule_quick_reply(self) -> None:
        self._quick_timer.stop()
        text = self.prompt.text()
        if not is_quick_candidate(text):
            self.quick_strip.clear()
            self._quick_generation += 1
            self._quick_pending_text = None
            return
        if self._worker is not None and self._worker.isRunning():
            self.quick_strip.clear()
            return
        self._quick_timer.start()

    def _run_quick_reply(self) -> None:
        text = self.prompt.text().strip()
        if not is_quick_candidate(text):
            self.quick_strip.clear()
            self._quick_pending_text = None
            return
        if self._worker is not None and self._worker.isRunning():
            return
        self._quick_generation += 1
        gen = self._quick_generation
        exact = try_eval_math(text)
        if exact is not None:
            self._quick_pending_text = None
            self.quick_strip.set_answer(exact)
            self.place_top(animate=False)
            return
        if self._quick_worker is not None and self._quick_worker.isRunning():
            self._quick_pending_text = text
            return
        self._start_quick_worker(text, gen)

    def _start_quick_worker(self, text: str, generation_id: int) -> None:
        self._quick_pending_text = None
        worker = QuickWorker(self.quick_llm, text, generation_id, self)
        self._quick_worker = worker
        worker.answered.connect(self._on_quick_answered)
        worker.skipped.connect(self._on_quick_skipped)
        worker.finished.connect(self._on_quick_worker_finished)
        worker.start()

    def _on_quick_worker_finished(self) -> None:
        worker = self.sender()
        if isinstance(worker, QuickWorker):
            if self._quick_worker is worker:
                self._quick_worker = None
            worker.deleteLater()
        pending = self._quick_pending_text
        self._quick_pending_text = None
        if not pending:
            return
        current = self.prompt.text().strip()
        if current != pending or not is_quick_candidate(current):
            return
        if self._worker is not None and self._worker.isRunning():
            return
        if self._quick_worker is not None and self._quick_worker.isRunning():
            self._quick_pending_text = current
            return
        exact = try_eval_math(current)
        if exact is not None:
            self.quick_strip.set_answer(exact)
            self.place_top(animate=False)
            return
        self._start_quick_worker(current, self._quick_generation)

    def _on_quick_answered(self, generation_id: int, answer: str) -> None:
        if generation_id != self._quick_generation:
            return
        if not is_quick_candidate(self.prompt.text()):
            return
        self.quick_strip.set_answer(answer)
        self.place_top(animate=False)

    def _on_quick_skipped(self, generation_id: int) -> None:
        if generation_id != self._quick_generation:
            return
        self.quick_strip.clear()
        self.place_top(animate=False)

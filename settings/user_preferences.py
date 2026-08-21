"""Persisted Vega v2 settings (QSettings → ~/.config/vega/vega-v2.conf)."""

from __future__ import annotations

from PySide6.QtCore import QSettings

from settings.config import DEFAULT_LLM_MODE, MODE_LOCAL, MODE_PRIVATE


class VegaPrefs:
    ORG = "vega"
    APP = "vega-v2"
    KEY_WELCOME = "boot/welcomeShown"
    KEY_ANIM = "boot/animation"
    KEY_THINKING = "llm/thinking"
    KEY_LLM_MODE = "llm/mode"
    KEY_VOICE = "voice/enabled"
    KEY_VOICE_TTS = "voice/tts"
    KEY_VOICE_STT = "voice/stt"
    KEY_VOICE_WAKE = "voice/wake"
    KEY_VOICE_STYLE = "voice/style"
    STYLE_CONCISE = "concise"
    STYLE_VERBOSE = "verbose"
    STYLE_CHOICES = (STYLE_CONCISE, STYLE_VERBOSE)
    ANIM_LONG = "long"
    ANIM_SHORT = "short"
    ANIM_NONE = "none"
    ANIM_CHOICES = (ANIM_LONG, ANIM_SHORT, ANIM_NONE)

    @classmethod
    def _settings(cls) -> QSettings:
        return QSettings(cls.ORG, cls.APP)

    @classmethod
    def animation_preference(cls) -> str:
        raw = str(cls._settings().value(cls.KEY_ANIM, cls.ANIM_SHORT)).lower().strip()
        return raw if raw in cls.ANIM_CHOICES else cls.ANIM_SHORT

    @classmethod
    def set_animation_preference(cls, variant: str) -> str:
        v = variant.lower().strip()
        if v not in cls.ANIM_CHOICES:
            raise ValueError(variant)
        cls._settings().setValue(cls.KEY_ANIM, v)
        cls._settings().sync()
        return v

    @classmethod
    def thinking_enabled(cls) -> bool:
        return bool(cls._settings().value(cls.KEY_THINKING, False, type=bool))

    @classmethod
    def set_thinking_enabled(cls, enabled: bool) -> bool:
        value = bool(enabled)
        cls._settings().setValue(cls.KEY_THINKING, value)
        cls._settings().sync()
        return value

    @classmethod
    def toggle_thinking(cls) -> bool:
        return cls.set_thinking_enabled(not cls.thinking_enabled())

    @classmethod
    def llm_mode(cls) -> str:
        raw = str(cls._settings().value(cls.KEY_LLM_MODE, DEFAULT_LLM_MODE)).lower().strip()
        return raw if raw in {MODE_PRIVATE, MODE_LOCAL} else DEFAULT_LLM_MODE

    @classmethod
    def set_llm_mode(cls, mode: str) -> str:
        v = mode.lower().strip()
        if v not in {MODE_PRIVATE, MODE_LOCAL}:
            raise ValueError(mode)
        cls._settings().setValue(cls.KEY_LLM_MODE, v)
        cls._settings().sync()
        return v

    @classmethod
    def toggle_llm_mode(cls) -> str:
        current = cls.llm_mode()
        nxt = MODE_LOCAL if current == MODE_PRIVATE else MODE_PRIVATE
        return cls.set_llm_mode(nxt)

    @classmethod
    def resolve_boot_variant(cls) -> str:
        """First device run plays Long (welcome); afterward use preference."""
        s = cls._settings()
        welcome_shown = s.value(cls.KEY_WELCOME, False, type=bool)
        if not welcome_shown:
            s.setValue(cls.KEY_WELCOME, True)
            s.sync()
            return cls.ANIM_LONG
        return cls.animation_preference()

    @classmethod
    def _bool(cls, key: str, default: bool) -> bool:
        return bool(cls._settings().value(key, default, type=bool))

    @classmethod
    def _set_bool(cls, key: str, enabled: bool) -> bool:
        value = bool(enabled)
        cls._settings().setValue(key, value)
        cls._settings().sync()
        return value

    @classmethod
    def voice_enabled(cls) -> bool:
        return cls._bool(cls.KEY_VOICE, False)

    @classmethod
    def set_voice_enabled(cls, enabled: bool) -> bool:
        return cls._set_bool(cls.KEY_VOICE, enabled)

    @classmethod
    def toggle_voice(cls) -> bool:
        return cls.set_voice_enabled(not cls.voice_enabled())

    @classmethod
    def voice_tts(cls) -> bool:
        return cls._bool(cls.KEY_VOICE_TTS, True)

    @classmethod
    def set_voice_tts(cls, enabled: bool) -> bool:
        return cls._set_bool(cls.KEY_VOICE_TTS, enabled)

    @classmethod
    def toggle_voice_tts(cls) -> bool:
        return cls.set_voice_tts(not cls.voice_tts())

    @classmethod
    def voice_stt(cls) -> bool:
        return cls._bool(cls.KEY_VOICE_STT, True)

    @classmethod
    def set_voice_stt(cls, enabled: bool) -> bool:
        return cls._set_bool(cls.KEY_VOICE_STT, enabled)

    @classmethod
    def toggle_voice_stt(cls) -> bool:
        return cls.set_voice_stt(not cls.voice_stt())

    @classmethod
    def voice_wake(cls) -> bool:
        return cls._bool(cls.KEY_VOICE_WAKE, True)

    @classmethod
    def set_voice_wake(cls, enabled: bool) -> bool:
        return cls._set_bool(cls.KEY_VOICE_WAKE, enabled)

    @classmethod
    def toggle_voice_wake(cls) -> bool:
        return cls.set_voice_wake(not cls.voice_wake())

    @classmethod
    def voice_style(cls) -> str:
        raw = str(cls._settings().value(cls.KEY_VOICE_STYLE, cls.STYLE_CONCISE)).lower().strip()
        return raw if raw in cls.STYLE_CHOICES else cls.STYLE_CONCISE

    @classmethod
    def set_voice_style(cls, style: str) -> str:
        v = style.lower().strip()
        if v not in cls.STYLE_CHOICES:
            raise ValueError(style)
        cls._settings().setValue(cls.KEY_VOICE_STYLE, v)
        cls._settings().sync()
        return v

    @classmethod
    def voice_status_line(cls) -> str:
        flag = lambda on: "on" if on else "off"
        return (
            f"Voice {flag(cls.voice_enabled())}  "
            f"TTS {flag(cls.voice_tts())}  "
            f"STT {flag(cls.voice_stt())}  "
            f"Wake {flag(cls.voice_wake())}  "
            f"{cls.voice_style()}"
        )

    @classmethod
    def anim_label(cls, variant: str) -> str:
        return {
            cls.ANIM_LONG: "Long",
            cls.ANIM_SHORT: "Short",
            cls.ANIM_NONE: "None",
        }.get(variant, variant)

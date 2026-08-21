"""Stylesheet for the Vega overlay."""

from overlay.look import theme
from overlay.look.colors import RESPONSE, TEXT, TEXT_MUTED, THINKING_GREY


def overlay_stylesheet() -> str:
    r, g, b = theme.rgb()
    neon_dim = theme.neon_dim().name()
    return f"""
        QTextEdit#vegaPrompt {{
            background: transparent;
            border: none;
            color: {TEXT.name()};
            padding: 4px 0 0 0;
            selection-background-color: {neon_dim};
            selection-color: #101108;
        }}
        QTextBrowser#vegaResponse {{
            background: transparent;
            border: none;
            border-top: 1px solid rgba({r}, {g}, {b}, 0.18);
            color: {RESPONSE.name()};
            padding-top: 8px;
            selection-background-color: {neon_dim};
            selection-color: #101108;
        }}
        QScrollArea#vegaActivity {{
            background: transparent;
            border: none;
            border-top: 1px solid rgba({r}, {g}, {b}, 0.18);
        }}
        QWidget#vegaActivityInner {{
            background: transparent;
        }}
        QLabel#vegaActivityTag {{
            color: rgba(148, 152, 118, 0.95);
            font-size: 12px;
            font-weight: 600;
            letter-spacing: 0.04em;
            background: transparent;
            padding: 1px 0 0 0;
        }}
        QLabel#vegaActivityToolName {{
            color: {theme.neon().name()};
            font-size: 13px;
            font-weight: 700;
            background: transparent;
        }}
        QLabel#vegaActivityToolCommand {{
            color: {TEXT_MUTED.name()};
            font-size: 13px;
            font-weight: 500;
            background: transparent;
        }}
        QPushButton#vegaThinkingToggle {{
            color: {THINKING_GREY.name()};
            font-size: 12px;
            font-weight: 600;
            letter-spacing: 0.04em;
            text-align: left;
            border: none;
            background: transparent;
            padding: 1px 0;
        }}
        QPushButton#vegaThinkingToggle:hover {{
            color: {theme.neon().name()};
        }}
        QPushButton#vegaToolCancel {{
            color: {TEXT_MUTED.name()};
            border: none;
            background: transparent;
            font-size: 16px;
            padding: 0;
        }}
        QPushButton#vegaToolCancel:hover {{
            color: {TEXT.name()};
        }}
        QLabel#vegaActivityBody,
        QLabel#vegaActivityBodyVega,
        QLabel#vegaActivityBodyMuted,
        QLabel#vegaActivityThinking {{
            background: transparent;
            border: none;
            padding: 0;
            font-family: "Source Sans 3", "Source Sans Pro", sans-serif;
            font-size: 13px;
            selection-background-color: {neon_dim};
            selection-color: #101108;
        }}
        QLabel#vegaActivityBody {{
            color: {TEXT.name()};
        }}
        QLabel#vegaActivityBodyVega {{
            color: {RESPONSE.name()};
        }}
        QLabel#vegaActivityBodyMuted {{
            color: {TEXT_MUTED.name()};
        }}
        QLabel#vegaActivityThinking {{
            color: {THINKING_GREY.name()};
        }}
        QToolButton#vegaExpandControl,
        QToolButton#vegaMinimizeControl {{
            background: transparent;
            border: none;
        }}
        QFrame#vegaSkillActions {{
            background: transparent;
            border: none;
            border-top: 1px solid rgba({r}, {g}, {b}, 0.18);
        }}
        QPushButton#vegaSkillAction {{
            background: rgba(255, 255, 255, 0.05);
            border: 1px solid rgba({r}, {g}, {b}, 0.28);
            border-radius: 8px;
            color: {TEXT.name()};
            padding: 6px 12px;
            font-size: 12px;
            font-weight: 600;
            font-family: "Source Sans 3", "Source Sans Pro", sans-serif;
        }}
        QPushButton#vegaSkillAction:hover {{
            background: rgba({r}, {g}, {b}, 0.16);
            color: {theme.neon().name()};
            border-color: rgba({r}, {g}, {b}, 0.55);
        }}
        QFrame#vegaSlashMenu {{
            background: transparent;
            border: none;
            border-top: 1px solid rgba(255, 255, 255, 0.06);
        }}
        QListWidget#vegaSlashList, QListWidget#vegaResultsList {{
            background: transparent;
            border: none;
            outline: none;
            color: {TEXT.name()};
        }}
        QListWidget#vegaSlashList::item, QListWidget#vegaResultsList::item {{
            background: transparent;
            border-radius: 8px;
            margin: 1px 0;
            padding: 0;
        }}
        QListWidget#vegaSlashList::item:selected,
        QListWidget#vegaResultsList::item:selected {{
            background: rgba(255, 255, 255, 0.07);
        }}
        QListWidget#vegaSlashList::item:hover,
        QListWidget#vegaResultsList::item:hover {{
            background: rgba(255, 255, 255, 0.05);
        }}
        QLabel#vegaSlashCmd, QLabel#vegaResultTitle {{
            color: {TEXT.name()};
            font-weight: 600;
            background: transparent;
        }}
        QLabel#vegaSlashHint, QLabel#vegaResultSub {{
            color: {TEXT_MUTED.name()};
            background: transparent;
        }}
        QLabel#vegaResultSub {{
            font-size: 11px;
        }}
        QFrame#vegaResults {{
            background: transparent;
            border: none;
            border-top: 1px solid rgba({r}, {g}, {b}, 0.18);
        }}
        QFrame#vegaQuickStrip {{
            background: transparent;
            border: none;
            border-top: 1px solid rgba(255, 255, 255, 0.05);
        }}
        QLabel#vegaQuickTag {{
            color: rgba(148, 152, 118, 0.95);
            font-size: 12px;
            font-weight: 600;
            letter-spacing: 0.04em;
            background: transparent;
            padding-top: 3px;
        }}
        QLabel#vegaQuickBody {{
            color: {RESPONSE.name()};
            font-size: 18px;
            font-weight: 500;
            background: transparent;
        }}
        QScrollBar:vertical {{
            background: transparent;
            width: 6px;
            margin: 2px 0 2px 0;
        }}
        QScrollBar::handle:vertical {{
            background: rgba({r}, {g}, {b}, 0.34);
            border-radius: 3px;
            min-height: 24px;
        }}
        QScrollBar::handle:vertical:hover {{
            background: rgba({r}, {g}, {b}, 0.55);
        }}
        QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{
            height: 0;
        }}
        QScrollBar:horizontal {{
            height: 0px;
            background: transparent;
        }}
        QScrollBar::handle:horizontal,
        QScrollBar::add-line:horizontal,
        QScrollBar::sub-line:horizontal {{
            height: 0px;
            width: 0px;
            background: transparent;
        }}
    """

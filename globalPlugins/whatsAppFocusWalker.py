# -*- coding: utf-8 -*-
"""WhatsApp Focus Walker 0.9.1 - an NVDA add-on for WhatsApp Desktop.

Simple, fast, non-intrusive navigation using Arrow keys, Tab, Enter, Space, and Escape:
- Chat list: Down / Up / Left / Right Arrows and Enter pass straight through to
  WhatsApp Desktop so every chat (read and unread, including older scrolled-out chats)
  stays visible and reachable without triggering WhatsApp's unread filter or "Open context menu".
- Message area (only when focus is verifiably inside the open chat's message list):
  Down / Up / Right / Left Arrows step through message parts (text, Play, Download,
  slider, menu, checkbox) and move to the next / previous message.
- Enter: passes through unchanged everywhere (chat list, messages, message box).
  Use F3 or Alt+Enter to expand Read more and open the full message in a reading window.
- F2 / Alt+D: jump straight to the message input box.
- Tab / Shift+Tab: move between Chat List, Messages, and Message Box.
- Applications key / Shift+F10 / Insert+Space (NVDA+Space) / Shift+Enter: open
  context menu / More options (stays normal inside edit boxes and dialogs).
- Ctrl+Space / Ctrl+Shift+Enter: open Reactions list for the current message.
- Shift+Space / Ctrl+Shift+S: Select or Unselect the current message.
- Escape: close menus/dialogs, or go back to Chat List from messages.
- NVDA Menu > Preferences > Settings > WhatsApp Focus Walker:
  - When WhatsApp opens (also after opening a chat): Do nothing (default),
    Focus the message edit box, or Open the full chat.
  - Automatically check for updates (on by default; daily GitHub release check with
    one-click Download & Install, plus "Check for updates now" button).
  - Show all chats in the chat list (on by default; never filters, hides, or reorders chats).

Zero interference in any other app (Chrome, Edge, Notepad, Explorer, etc.).
"""

from collections import deque
import ctypes
import ctypes.wintypes as wt
import json
import os
import re
import threading
import time
import urllib.request
import webbrowser
import zipfile

import api
import controlTypes
import core
import globalPluginHandler
import ui
from scriptHandler import script

try:
	import keyboardHandler
except Exception:  # pragma: no cover
	keyboardHandler = None

try:
	import speech
except Exception:  # pragma: no cover
	speech = None

try:
	import buildVersion
except Exception:  # pragma: no cover
	buildVersion = None

try:
	import config
except Exception:  # pragma: no cover
	config = None

try:
	import gui
	from gui import settingsDialogs
except Exception:  # pragma: no cover
	gui = None
	settingsDialogs = None

try:
	import wx
except Exception:  # pragma: no cover
	wx = None

CATEGORY = "WhatsApp Focus Walker"
ADDON_VERSION = "0.9.1"
CONFIG_SECTION = "whatsAppFocusWalker"
OPEN_ACTION_CHOICES = (
	("do_nothing", "Do nothing"),
	("focus_edit", "Focus the message edit box"),
	("open_chat", "Open the full chat"),
)
OPEN_ACTION_VALUES = tuple(k for k, _label in OPEN_ACTION_CHOICES)
CONF_SPEC = {
	"onOpenAction": "option('do_nothing', 'focus_edit', 'open_chat', default='do_nothing')",
	"autoCheckUpdates": "boolean(default=True)",
	"showAllChats": "boolean(default=True)",
}
DEFAULT_SETTINGS = {
	"onOpenAction": "do_nothing",
	"autoCheckUpdates": True,
	"showAllChats": True,
}

GITHUB_REPO = "patelnitind-ctrl/whatsAppFocusWalker"
GITHUB_RELEASES_API = f"https://api.github.com/repos/{GITHUB_REPO}/releases?per_page=1"
GITHUB_RELEASES_PAGE = f"https://github.com/{GITHUB_REPO}/releases"
UPDATE_CHECK_INTERVAL_SEC = 24 * 60 * 60
UPDATE_STARTUP_DELAY_MS = 20000
UPDATE_HTTP_TIMEOUT_SEC = 8


def register_config_spec():
	"""Register our config.conf.spec section safely without breaking NVDA."""
	if config is None:
		return False
	conf = getattr(config, "conf", None)
	spec = getattr(conf, "spec", None)
	if spec is None:
		return False
	try:
		spec[CONFIG_SECTION] = dict(CONF_SPEC)
		return True
	except Exception:
		return False


def get_setting(key):
	"""Read a setting from config.conf with safe defaults when missing or unset."""
	default = DEFAULT_SETTINGS.get(key)
	if config is None:
		return default
	conf = getattr(config, "conf", None)
	if conf is None:
		return default
	try:
		section = conf.get(CONFIG_SECTION) if hasattr(conf, "get") else conf[CONFIG_SECTION]
	except Exception:
		section = None
	if section is None:
		return default
	try:
		val = section[key]
	except Exception:
		return default
	if key == "onOpenAction":
		return val if val in OPEN_ACTION_VALUES else "do_nothing"
	if key in ("autoCheckUpdates", "showAllChats"):
		if isinstance(val, bool):
			return val
		if isinstance(val, str):
			low = val.strip().lower()
			if low in ("true", "1", "yes", "on"):
				return True
			if low in ("false", "0", "no", "off"):
				return False
			return default
		if isinstance(val, (int, float)):
			return bool(val)
		return default
	return val if val is not None else default


def set_setting(key, value):
	"""Write a setting into config.conf when available."""
	if key == "onOpenAction" and value not in OPEN_ACTION_VALUES:
		value = "do_nothing"
	if key in ("autoCheckUpdates", "showAllChats"):
		value = bool(value)
	if config is None:
		return False
	conf = getattr(config, "conf", None)
	if conf is None:
		return False
	try:
		if CONFIG_SECTION not in conf:
			conf[CONFIG_SECTION] = {}
		conf[CONFIG_SECTION][key] = value
		return True
	except Exception:
		return False


register_config_spec()

# Applications that must NEVER be treated as WhatsApp Desktop even if a tab or
# document title contains the word "WhatsApp".
EXCLUDED_APPS = frozenset((
	"chrome",
	"msedge",
	"firefox",
	"brave",
	"opera",
	"vivaldi",
	"iexplore",
	"safari",
	"arc",
	"explorer",
	"notepad",
	"notepad++",
	"code",
	"winword",
	"excel",
	"powerpnt",
	"outlook",
	"olk",
	"teams",
	"ms-teams",
	"telegram",
	"discord",
	"slack",
	"nvda",
))

# NVDA 2022.1+ Role enum names (with legacy fallbacks checked defensively).
CONTROL_ROLES = (
	"BUTTON",
	"TOGGLEBUTTON",
	"SPLITBUTTON",
	"MENUBUTTON",
	"SLIDER",
	"LINK",
	"MENUITEM",
	"CHECKBOX",
	"RADIOBUTTON",
	"COMBOBOX",
)
MESSAGE_ROLES = ("LISTITEM", "ROW", "GROUPING", "GROUP", "TABLECELL", "TABLE_CELL", "TREEVIEWITEM")
LIST_ROLES = ("LIST", "TABLE", "DATAGRID", "DATA_GRID", "TREEVIEW")
POPUP_ROLES = ("MENU", "MENUBAR", "POPUPMENU", "DIALOG", "COMBOBOX")
EDIT_ROLES = ("EDITABLETEXT", "DOCUMENT")
SPACE_PASSTHROUGH_ROLES = ("EDITABLETEXT", "DOCUMENT", "SLIDER", "CHECKBOX", "RADIOBUTTON", "COMBOBOX")
UNNAMED_KEEP_ROLES = ("BUTTON", "TOGGLEBUTTON", "SPLITBUTTON", "SLIDER", "MENUBUTTON", "LINK", "CHECKBOX")

# Labels that indicate a chat filter/pill bar (All | Unread | Favorites | Groups),
# which classify_lists must NEVER mistake for the chat list itself.
FILTER_BAR_WORDS = (
	"filter", "chat filters", "unread filter", "favorites", "favourites",
	"groups", "फ़िल्टर", "फ़ेवरेट", "पसंदीदा", "समूह",
)
FILTER_PILL_EXACT = frozenset((
	"all", "unread", "favorites", "favourites", "groups", "contacts",
	"non-contacts", "drafts", "सभी", "अपठित", "पसंदीदा", "समूह",
))

DOWNLOAD_WORDS = ("download", "save", "डाउनलोड", "सेव", "सहेज", "सुरक्षित")
MENU_WORDS = ("menu", "options", "more", "context", "मेनू", "विकल्प", "और विकल्प")
CONTEXT_MENU_BTN_WORDS = (
	"open context menu", "context menu", "chat menu", "message menu", "more options",
	"मेनू खोलें", "अधिक विकल्प", "संदेश मेनू", "चैट मेनू",
)
REACT_WORDS = ("react", "reaction", "add reaction", "emoji", "प्रतिक्रिया", "रिएक्ट", "इमोजी")
SELECT_WORDS = ("select message", "select messages", "unselect", "deselect", "select", "चुनें", "सेलेक्ट", "चयन")
READ_MORE_WORDS = (
	"read more", "show more", "leer más", "ver más", "voir plus", "lire la suite",
	"mehr lesen", "leia mais", "baca selengkapnya", "अधिक पढ़ें", "और पढ़ें", "पूरा पढ़ें",
)
UNREAD_WORDS = ("unread", "अपठित", "नए संदेश", "no leído", "não lida", "non lu", "ungelesen")
RECORD_VOICE_WORDS = ("voice message", "record", "microphone", "ptt", "वॉइस संदेश", "रिकॉर्ड")
CLOSE_PLAYER_WORDS = ("close player", "close audio", "close video", "close", "dismiss", "बंद करें")
MESSAGE_FIELD_WORDS = ("message", "type a message", "संदेश", "मैसेज")
PLAY_WORDS = ("play", "pause", "voice message", "audio", "चलाएं", "रोकें", "वॉइस")

LINK_SCREEN_WORDS = (
	"link with phone number",
	"enter code on phone",
	"enter this code",
	"pairing code",
	"linking code",
	"open whatsapp on your phone",
	"linked devices",
	"link a device",
	"link device",
	"फ़ोन नंबर से लिंक",
	"फोन नंबर से लिंक",
	"कोड दर्ज",
	"लिंक किए गए डिवाइस",
)
VOICE_CALL_WORDS = ("voice call", "audio call", "वॉइस कॉल", "ऑडियो कॉल")
VIDEO_CALL_WORDS = ("video call", "वीडियो कॉल")
SECTION_WORDS = {
	"chats": ("chats", "चैट"),
	"status": ("status", "updates", "स्टेटस", "अपडेट"),
	"communities": ("communities", "समुदाय", "कम्युनिटी"),
	"channels": ("channels", "चैनल"),
	"calls": ("calls", "कॉल"),
	"meta_ai": ("meta ai", "मेटा एआई"),
}
NAV_CONTROL_ROLES = ("BUTTON", "TOGGLEBUTTON", "TAB", "RADIOBUTTON", "LINK", "LISTITEM", "MENUITEM")

# Match international / long phone numbers while avoiding short timestamps/years.
_PHONE_RE = re.compile(
	r"(?<!\w)(?:\+\d{1,3}[\s.\-()]*)?(?:\(?\d{2,5}\)?[\s.\-]+){2,4}\d{2,5}(?!\w)"
)
_LINK_CODE_RE = re.compile(r"\b([A-Za-z0-9]{4})\s*[-–—]\s*([A-Za-z0-9]{4})\b")
_SINGLE_CHAR_RE = re.compile(r"^[A-Za-z0-9]$")

# Repetitive WhatsApp Desktop usage hints stripped when silence_hints is enabled.
_USAGE_HINT_PATTERNS = (
	re.compile(
		r"[,;.\-\s]*for more options,?\s*press\s+.*?(?:arrow|menu|enter|key|context)[^.]*\.?",
		re.IGNORECASE,
	),
	re.compile(
		r"[,;.\-\s]*press\s+(?:the\s+)?(?:left|right|up|down|context|shift\+f10|enter|space|applications)[^.]*?(?:options|menu|actions|open|reply|more)[^.]*\.?",
		re.IGNORECASE,
	),
	re.compile(
		r"[,;.\-\s]*to\s+(?:open|view|show)\s+(?:the\s+)?(?:context\s+)?(?:menu|more options)[^.]*\.?",
		re.IGNORECASE,
	),
	re.compile(
		r"[,;.\-\s]*use\s+(?:left|right|up|down)\s+arrow\s+(?:keys?\s+)?to\s+[^.]*\.?",
		re.IGNORECASE,
	),
	re.compile(
		r"[,;.\-\s]*अधिक\s+विकल्पों?\s+के\s+लिए[^.।]*[.।]?",
		re.IGNORECASE,
	),
)

TEMP_DOWNLOAD_SUFFIXES = (".crdownload", ".part", ".tmp", ".opdownload")

HELP_TEXT = """WhatsApp Focus Walker 0.9.1 - Quick Help Guide

=== Simple Controls (no shortcuts required) ===
- Down / Up / Left / Right Arrow:
    In chat list: pass straight through to WhatsApp so every chat (read and unread, including older scrolled-out chats) stays visible and reachable. Never triggers the unread filter or "Open context menu".
    In messages (when focus is inside the open chat's message list): step through message text, Play/Pause, Download, seek slider, menu, checkbox, and next / previous message. On sliders, Left/Right seek normally.
- Enter:
    Passes through unchanged everywhere (chat list, messages, message box) so Enter keeps WhatsApp's normal behavior.
    After a chat opens, focus follows your "When WhatsApp opens" setting (Do nothing by default).
- Space:
    In chat list and edit boxes: passes through unchanged.
    On a focused message control (Play, Download, Read more, link, button): activates it.
- Tab / Shift+Tab:
    Move smoothly between Chat List <-> Messages <-> Message Box. Works normally in menus, dialogs, and edit fields.
- Applications key / Shift+F10 / Insert+Space (NVDA+Space) / Shift+Enter:
    Open the Context Menu / More Options (Reply, Forward, Star, Delete, Download, Mute, Pin, etc.).
    Shift+Enter stays a new line inside the message box; Applications/Shift+F10 stays normal inside edit boxes.
- Ctrl+Space:
    Open the Reactions emoji picker for the current message.
- Shift+Space:
    Select or Unselect the current message (toggles its checkbox, or opens the menu and chooses Select).
- Escape:
    Close menus, dialogs, or reading windows. Inside messages, return to the chat list.

=== Settings & Updates ===
- Open NVDA Menu -> Preferences -> Settings -> WhatsApp Focus Walker:
  - When WhatsApp opens (also after opening a chat): Do nothing (default), Focus the message edit box, or Open the full chat.
  - Automatically check for updates: On by default (checks GitHub daily for new releases including betas).
  - Check for updates now button: matches Alt+Shift+U and the NVDA Tools menu entry.
  - Show all chats in the chat list: On by default (never filters, hides, or reorders chats).

=== Login, Reading, Unread & All-in-One Features (optional) ===
- F3 / Alt+Enter: Expand all Read more sections and open the full message in a Browse Mode reading window.
- Ctrl+R: Expand all Read more sections and speak the full message aloud directly.
- F2 / Alt+D: Jump directly to the message input box.
- F12: Read the "Link with phone number" 8-character pairing code clearly character-by-character and copy it to the clipboard.
- Alt+3: Jump to the first unread message in the open chat.
- Alt+U: Jump to the next unread chat in the chat list (does not filter the list).
- Alt+T: Read the current open chat title.
- Alt+Shift+P: Toggle phone number filtering (hides cluttered unsaved international phone numbers).
- Alt+Shift+L: Repeat the last spoken message aloud.
- Alt+Shift+X: Open the last spoken message in a Browse Mode reading window for character/word review.
- Alt+M: Safely focus the Voice Message / Microphone record button (press Enter to start recording).
- Alt+0: Close an open audio/video player or dismiss a promo banner.
- Alt+Shift+C / Alt+Shift+V: Safely focus the Voice / Video Call button (press Enter to call).
- Alt+Shift+1 / 2 / 3 / 4 / 5 / 6: Jump to Chats / Status (Updates) / Communities / Channels / Calls / Meta AI.

=== More Optional Shortcuts ===
- Alt+Shift+U: Check for updates immediately.
- NVDA+Shift+Space / F5 / Alt+B: Toggle NVDA Browse Mode inside WhatsApp.
- F1: Announce where you are (and mention pairing code if on the login screen).
- F4 / Alt+Shift+R: Open the whole visible chat in a reading window.
- F6 / Alt+1: Return to the chat list.
- F7 / F8 / Alt+2: Previous / next message part or message.
- F9: Activate the current part (Play, Download, Open).
- F10: Download the message file and copy the file itself to the clipboard (paste with Ctrl+V).
- Ctrl+C: Copy the current message text to the clipboard (outside edit box with no selection).
- Ctrl+Shift+Enter: Open Reactions picker (alias for Ctrl+Space).
- Ctrl+Shift+S: Select or Unselect message (alias for Shift+Space).
- Ctrl+Shift+H: Toggle silencing repetitive WhatsApp usage hints.
- Ctrl+F1 / Alt+Shift+H: Open this Help window.
- F11: Write a diagnostic dump to Documents\\whatsapp-focus-dump.txt (includes key/scan timings and redacts login pairing codes).

Press Escape to close this window."""

# Lowercase gesture identifier -> script method suffix (without "script_").
_NAV_GESTURES = {
	"kb:downarrow": "arrowDown",
	"kb:uparrow": "arrowUp",
	"kb:rightarrow": "arrowRight",
	"kb:leftarrow": "arrowLeft",
	"kb:enter": "smartEnter",
	"kb:numpadenter": "smartEnter",
	"kb:space": "smartSpace",
	"kb:applications": "messageMenu",
	"kb:shift+f10": "messageMenu",
	"kb:shift+enter": "messageMenu",
	"kb:shift+numpadenter": "messageMenu",
	"kb:tab": "smartTab",
	"kb:shift+tab": "smartShiftTab",
	"kb:escape": "smartEscape",
	"kb:control+c": "copyMessageText",
}

_SHORTCUT_GESTURES = {
	# Easy requested combos (work in both Focus Mode and Browse Mode inside WhatsApp)
	"kb:nvda+space": "messageMenu",
	"kb:control+space": "reactToMessage",
	"kb:shift+space": "toggleSelectMessage",
	"kb:control+shift+s": "toggleSelectMessage",
	"kb:control+shift+enter": "reactToMessage",
	"kb:control+shift+numpadenter": "reactToMessage",
	"kb:nvda+shift+space": "toggleBrowserMode",
	# Optional function / Alt shortcuts
	"kb:f1": "whereAmI",
	"kb:f2": "messageField",
	"kb:alt+d": "messageField",
	"kb:f3": "readMessage",
	"kb:control+r": "speakCompleteMessage",
	"kb:alt+enter": "readMessage",
	"kb:alt+numpadenter": "readMessage",
	"kb:f4": "readChat",
	"kb:alt+shift+r": "readChat",
	"kb:f5": "toggleBrowserMode",
	"kb:alt+b": "toggleBrowserMode",
	"kb:f6": "backToChats",
	"kb:alt+1": "backToChats",
	"kb:f7": "previous",
	"kb:f8": "next",
	"kb:alt+2": "next",
	"kb:f9": "activate",
	"kb:f10": "copyFile",
	"kb:f11": "dump",
	"kb:f12": "readLinkCode",
	"kb:alt+t": "readChatTitle",
	"kb:alt+shift+p": "togglePhoneFilter",
	"kb:alt+shift+x": "reviewLastSpoken",
	"kb:alt+shift+c": "focusVoiceCall",
	"kb:alt+shift+v": "focusVideoCall",
	"kb:alt+shift+1": "openChatsSection",
	"kb:alt+shift+2": "openStatusSection",
	"kb:alt+shift+3": "openCommunitiesSection",
	"kb:alt+shift+4": "openChannelsSection",
	"kb:alt+shift+5": "openCallsSection",
	"kb:alt+shift+6": "openMetaAISection",
	"kb:alt+3": "firstUnreadMessage",
	"kb:alt+u": "nextUnreadChat",
	"kb:alt+m": "focusRecordVoice",
	"kb:alt+0": "closeMediaPlayer",
	"kb:alt+shift+l": "repeatLastSpoken",
	"kb:alt+shift+u": "checkForUpdates",
	"kb:control+shift+h": "toggleHints",
	"kb:control+f1": "showHelp",
	"kb:alt+shift+h": "showHelp",
}


# ---------------------------------------------------------------- helpers


def _role(name):
	try:
		return getattr(controlTypes.Role, name, None)
	except Exception:
		return None


def role_is(obj, *names):
	if obj is None:
		return False
	try:
		r = obj.role
	except Exception:
		return False
	for n in names:
		v = _role(n)
		if v is not None and r == v:
			return True
	return False


def role_text(obj):
	if obj is None:
		return ""
	try:
		r = obj.role
	except Exception:
		return ""
	ds = getattr(r, "displayString", None)
	if isinstance(ds, str) and ds:
		return ds
	try:
		return controlTypes.roleLabels[r]
	except Exception:
		pass
	try:
		return str(r).split(".")[-1].replace("_", " ").lower()
	except Exception:
		return ""


def _children(obj):
	if obj is None:
		return []
	try:
		return list(obj.children)
	except Exception:
		return []


def _name(obj):
	if obj is None:
		return ""
	try:
		return (obj.name or "").strip()
	except Exception:
		return ""


def _desc(obj):
	if obj is None:
		return ""
	try:
		return (obj.description or "").strip()
	except Exception:
		return ""


def _value(obj):
	if obj is None:
		return ""
	try:
		v = obj.value
	except Exception:
		return ""
	if v is None:
		return ""
	return str(v).strip()


def _parent(obj):
	if obj is None:
		return None
	try:
		return obj.parent
	except Exception:
		return None


def _next(obj):
	if obj is None:
		return None
	try:
		return obj.next
	except Exception:
		return None


def _prev(obj):
	if obj is None:
		return None
	try:
		return obj.previous
	except Exception:
		return None


def _location(obj):
	if obj is None:
		return None
	try:
		loc = obj.location
		if loc is None:
			return None
		return tuple(loc)
	except Exception:
		return None


def _app_name(obj):
	if obj is None:
		return ""
	try:
		return (obj.appModule.appName or "").strip().lower()
	except Exception:
		return ""


def element_key(obj):
	"""Stable identity key across distinct Python/COM wrappers for the same UIA node."""
	if obj is None:
		return None
	try:
		rid = getattr(obj, "UIAElement", None)
		if rid is not None:
			runtime_id = rid.GetRuntimeId()
			if runtime_id:
				return ("rid", tuple(runtime_id))
	except Exception:
		pass
	try:
		r = obj.role
	except Exception:
		r = None
	return ("geom", r, _name(obj), _desc(obj), _location(obj))


def same_element(a, b):
	if a is b:
		return True
	if a is None or b is None:
		return False
	try:
		if a == b:
			return True
	except Exception:
		pass
	try:
		return (
			a.role == b.role
			and _name(a) == _name(b)
			and _desc(a) == _desc(b)
			and _location(a) == _location(b)
		)
	except Exception:
		return False


def strip_usage_hints(text):
	"""Remove repetitive WhatsApp instruction phrases while preserving content/status."""
	if not text:
		return ""
	out = text
	for pat in _USAGE_HINT_PATTERNS:
		out = pat.sub("", out)
	out = re.sub(r"\s{2,}", " ", out)
	out = re.sub(r"\s*,\s*,+", ", ", out)
	out = out.strip(" ,;.")
	return out or text.strip()


def strip_phone_numbers(text):
	"""Remove cluttered unsaved international phone numbers while keeping names/messages/times."""
	if not text:
		return ""
	def _repl(match):
		digits = re.sub(r"\D", "", match.group(0))
		# Only strip strings that really look like phone numbers (7+ digits).
		if len(digits) >= 7:
			return ""
		return match.group(0)
	out = _PHONE_RE.sub(_repl, text)
	out = re.sub(r"\s{2,}", " ", out)
	out = re.sub(r"\s*[,;]\s*[,;]+", ", ", out)
	out = out.strip(" ,;")
	return out or text.strip()


def format_link_code_speech(code):
	"""Format an 8-character pairing code for slow, clear character-by-character speech."""
	clean = re.sub(r"[^A-Za-z0-9]", "", code or "").upper()
	if len(clean) == 8:
		return ", ".join(list(clean[:4])) + ", dash, " + ", ".join(list(clean[4:]))
	return ", ".join(list(clean)) if clean else ""


def _has_link_screen_text(foreground):
	for node, _depth in iter_descendants(foreground, max_depth=12, cap=900):
		combined = (_name(node) + " " + _desc(node) + " " + _value(node)).lower()
		if combined and any(w in combined for w in LINK_SCREEN_WORDS):
			return True
	return False


def find_link_code(foreground):
	"""Detect WhatsApp's 8-character 'Link with phone number' pairing code.

	Supports both:
	- Single text element formatted like 'ABCD-EFGH'
	- 8 consecutive single-character UIA elements (A, B, C, D, E, F, G, H)
	"""
	if foreground is None:
		return ""
	on_link_screen = _has_link_screen_text(foreground)
	single_chars = []
	strict_match = None
	for node, _depth in iter_descendants(foreground, max_depth=12, cap=1000):
		if role_is(node, "EDITABLETEXT"):
			continue
		for raw in (_name(node), _value(node), _desc(node)):
			if not raw:
				continue
			stripped = raw.strip()
			if _SINGLE_CHAR_RE.match(stripped):
				single_chars.append(stripped.upper())
				continue
			if len(stripped) <= 80:
				m = _LINK_CODE_RE.search(stripped)
				if m:
					left, right = m.group(1).upper(), m.group(2).upper()
					code = f"{left}-{right}"
					if on_link_screen:
						return code
					# Outside confirmed link screen, require both letters & digits to avoid false matches.
					joined = left + right
					if any(c.isdigit() for c in joined) and any(c.isalpha() for c in joined):
						strict_match = code
	if on_link_screen and len(single_chars) >= 8:
		run = "".join(single_chars[:8])
		return f"{run[:4]}-{run[4:]}"
	if strict_match and not find_lists(foreground):
		return strict_match
	return ""


def find_control_by_words_roles(foreground, words, roles=NAV_CONTROL_ROLES, max_depth=10, cap=900):
	"""Find a matching UIA button/tab/link while preferring exact matches."""
	partial = None
	for node, _depth in iter_descendants(foreground, max_depth=max_depth, cap=cap):
		if not role_is(node, *roles):
			continue
		label = (_name(node) + " " + _desc(node)).lower().strip()
		if not label:
			continue
		for w in words:
			if label == w or label.startswith(w + " ") or label.startswith(w + ","):
				return node
			if w in label and partial is None:
				partial = node
	return partial


def iter_descendants(obj, max_depth=4, cap=400):
	stack = [(c, 1) for c in reversed(_children(obj))]
	n = 0
	while stack and n < cap:
		node, depth = stack.pop()
		n += 1
		yield node, depth
		if depth < max_depth:
			for c in reversed(_children(node)):
				stack.append((c, depth + 1))


def is_ancestor_of(ancestor, obj):
	if ancestor is None or obj is None:
		return False
	cur = obj
	for _ in range(50):
		if cur is None:
			return False
		if same_element(cur, ancestor):
			return True
		cur = _parent(cur)
	return False


def in_popup_or_dialog(obj):
	cur = obj
	for _ in range(14):
		if cur is None:
			return False
		parent = _parent(cur)
		if parent is None or role_is(parent, "DESKTOP"):
			return False
		if role_is(cur, *POPUP_ROLES):
			return True
		cur = parent
	return False


def name_matches(obj, words):
	n = (_name(obj) + " " + _desc(obj)).lower().strip()
	if not n:
		return False
	return any(w in n for w in words)


def avg_name_len(kids):
	names = [_name(k) for k in kids]
	return sum(len(x) for x in names) / float(max(1, len(names)))


def _list_role_label(node):
	return (_name(node) + " " + _desc(node)).lower().strip()


def _is_filter_bar(node, kids):
	"""Return True for WhatsApp's chat filter strip (All / Unread / Favorites / Groups)."""
	label = _list_role_label(node)
	if label and any(w in label for w in FILTER_BAR_WORDS):
		return True
	if not kids:
		return False
	# If almost every item is a short filter pill word, it is NOT the chat list.
	sample = kids[:8]
	pill_hits = 0
	for k in sample:
		kn = _name(k).lower().strip()
		if kn in FILTER_PILL_EXACT or any(kn == w for w in ("all", "unread", "favorites", "groups")):
			pill_hits += 1
	if len(sample) >= 2 and pill_hits >= max(2, (len(sample) + 1) // 2):
		return True
	return False


def _match_list_kind(node):
	"""Classify a list node solely by explicit semantic name/description."""
	label = _list_role_label(node)
	if not label:
		return None
	if any(w in label for w in FILTER_BAR_WORDS):
		return "filter"
	if any(w in label for w in ("message list", "messages", "संदेश सूची", "संदेश")):
		return "messages"
	if any(w in label for w in ("chat list", "chats", "conversations", "recent chats", "चैट सूची", "चैट")):
		return "chats"
	return None


def find_lists(foreground, max_depth=14, cap=900, fast_stop=False):
	"""Find non-empty list containers with bounded UIA traversal."""
	out = []
	found_msg = False
	found_chat = False
	for node, _depth in iter_descendants(foreground, max_depth=max_depth, cap=cap):
		if not role_is(node, *LIST_ROLES):
			continue
		kids = _children(node)
		if not kids:
			continue
		out.append((node, kids))
		if fast_stop:
			kind = _match_list_kind(node)
			if kind == "messages":
				found_msg = True
			elif kind == "chats" and not _is_filter_bar(node, kids):
				found_chat = True
			if found_msg and found_chat:
				break
	return out


def classify_lists(foreground, max_depth=14, cap=900):
	"""Return ((message_list, message_items), (chat_list, chat_items)).

	Strict classification: matches explicit semantic list labels and rejects
	chat filter strips (All / Unread / Favorites / Groups). Never guesses using
	avg_name_len or arbitrary first-two-lists fallbacks so a filter bar or wrong
	container can never be mistaken for the chat list or message list.
	"""
	lists = find_lists(foreground, max_depth=max_depth, cap=cap, fast_stop=True)
	if not lists:
		return (None, []), (None, [])
	msg_match = None
	chat_match = None
	for pair in lists:
		node, kids = pair
		if _is_filter_bar(node, kids):
			continue
		kind = _match_list_kind(node)
		if kind == "messages" and msg_match is None:
			msg_match = pair
		elif kind == "chats" and chat_match is None:
			chat_match = pair
		if msg_match is not None and chat_match is not None:
			break
	return (msg_match if msg_match is not None else (None, [])), (
		chat_match if chat_match is not None else (None, [])
	)


def is_selected(obj):
	selected = getattr(controlTypes.State, "SELECTED", None)
	if selected is None or obj is None:
		return False
	try:
		return selected in obj.states
	except Exception:
		return False


def is_focusable(obj):
	"""Return True when obj advertises FOCUSABLE state (or is a known focusable control)."""
	if obj is None:
		return False
	focusable = getattr(controlTypes.State, "FOCUSABLE", None)
	try:
		states = obj.states
		if focusable is not None and states:
			return focusable in states
	except Exception:
		pass
	return role_is(obj, *CONTROL_ROLES, *EDIT_ROLES)


def selected_child(kids):
	for k in kids:
		if is_selected(k):
			return k
	return None


def is_context_menu_trigger(obj):
	"""Return True for WhatsApp's per-row 'Open context menu' / 'More options' button."""
	if obj is None or not role_is(obj, "BUTTON", "TOGGLEBUTTON", "MENUBUTTON", "SPLITBUTTON"):
		return False
	label = (_name(obj) + " " + _desc(obj)).lower().strip()
	if not label:
		return False
	return any(w in label for w in CONTEXT_MENU_BTN_WORDS)


def _direct_child_containing(parent, target):
	if parent is None or target is None:
		return None
	for child in _children(parent):
		if same_element(child, target) or is_ancestor_of(child, target):
			return child
	return None


def _in_left_pane(fg, obj):
	fg_loc = _location(fg)
	obj_loc = _location(obj)
	if not fg_loc or not obj_loc or len(fg_loc) < 4 or len(obj_loc) < 4:
		return False
	fg_left, _fg_top, fg_w, _fg_h = fg_loc[:4]
	if fg_w <= 0:
		return False
	# Handle both (left, top, width, height) and (left, top, right, bottom) gracefully.
	width = fg_w if fg_w > fg_left else (fg_w - fg_left)
	if width <= 0:
		return False
	center_x = obj_loc[0]
	return center_x < (fg_left + width * 0.45)


def _has_chat_row_context_menu_cue(obj):
	if obj is None:
		return False
	label = (_name(obj) + " " + _desc(obj)).lower()
	if any(w in label for w in ("open context menu", "for more options", "press right arrow", "अधिक विकल्पों के लिए")):
		return True
	for node, _depth in iter_descendants(obj, max_depth=3, cap=40):
		if is_context_menu_trigger(node):
			return True
	return False


def _is_filter_pill_obj(obj):
	if obj is None:
		return False
	if not role_is(obj, "BUTTON", "TOGGLEBUTTON", "RADIOBUTTON", "TAB", "LISTITEM"):
		return False
	label = (_name(obj) + " " + _desc(obj)).lower().strip()
	if not label:
		return False
	if label in FILTER_PILL_EXACT:
		return True
	return any(w in label for w in ("unread filter", "chat filter", "filter by"))


def find_chat_row_for(fg, focus, msg_info=None, chat_info=None):
	"""Return the chat-list row containing focus (never a filter pill or message row)."""
	if fg is None or focus is None:
		return None
	if role_is(focus, *EDIT_ROLES) or in_popup_or_dialog(focus):
		return None
	if _is_filter_pill_obj(focus):
		return None
	if msg_info is None or chat_info is None:
		msg_info, chat_info = classify_lists(fg)
	msg_node, msg_kids = msg_info
	chat_node, chat_kids = chat_info
	if msg_node is not None and msg_kids and is_ancestor_of(msg_node, focus):
		return None
	if chat_node is not None and chat_kids and is_ancestor_of(chat_node, focus):
		row = _direct_child_containing(chat_node, focus)
		return row if row is not None else focus
	# Strict fallback for WebView2 layouts where the chat list lacks a standard LIST role:
	# require a row role in the left pane with an explicit context-menu cue (never a filter pill).
	cur = focus
	if is_context_menu_trigger(cur):
		cur = _parent(cur)
	for _ in range(4):
		if cur is None or role_is(cur, "DESKTOP", "WINDOW"):
			break
		if role_is(cur, *MESSAGE_ROLES):
			if _in_left_pane(fg, cur) and not _is_filter_pill_obj(cur) and _has_chat_row_context_menu_cue(cur):
				return cur
			break
		cur = _parent(cur)
	return None


def find_first_unread_message(kids):
	"""Return (target_message, is_unread). Skips short unread divider banners."""
	if not kids:
		return None, False
	for i, item in enumerate(kids):
		combined = (_name(item) + " " + _desc(item)).lower()
		if any(w in combined for w in UNREAD_WORDS):
			if i + 1 < len(kids) and len(_name(item)) <= 45:
				return kids[i + 1], True
			return item, True
	return kids[-1], False


def find_editable(foreground):
	fallback = None
	for node, _depth in iter_descendants(foreground, max_depth=12, cap=1200):
		if not role_is(node, "EDITABLETEXT"):
			continue
		if name_matches(node, MESSAGE_FIELD_WORDS):
			return node
		if fallback is None:
			fallback = node
	return fallback


def find_button_by_words(obj, words, max_depth=5, cap=500):
	for node, _depth in iter_descendants(obj, max_depth=max_depth, cap=cap):
		if name_matches(node, words) and role_is(node, *CONTROL_ROLES):
			return node
	return None


def is_checked(obj):
	checked = getattr(controlTypes.State, "CHECKED", None)
	if checked is None or obj is None:
		return False
	try:
		return checked in obj.states
	except Exception:
		return False


def find_checkbox(obj, max_depth=4, cap=300):
	for node, _depth in iter_descendants(obj, max_depth=max_depth, cap=cap):
		if role_is(node, "CHECKBOX"):
			return node
	return None


def find_select_button(obj, max_depth=6, cap=600, prefer_menu=False):
	"""Find 'Select' / 'Select messages' / 'Unselect' control without matching 'Select all'."""
	fallback = None
	for node, _depth in iter_descendants(obj, max_depth=max_depth, cap=cap):
		if not role_is(node, *CONTROL_ROLES):
			continue
		label = (_name(node) + " " + _desc(node)).lower().strip()
		if not label or "select all" in label or "सभी चुनें" in label:
			continue
		if not any(w in label for w in SELECT_WORDS):
			continue
		if prefer_menu and not role_is(node, "MENUITEM"):
			if fallback is None:
				fallback = node
			continue
		return node
	return fallback


def collect_controls(message, cap=16, include_unnamed=False):
	"""Collect interactive controls inside one message, properly deduplicated."""
	out = []
	seen = set()
	for node, _depth in iter_descendants(message, max_depth=4, cap=400):
		if not role_is(node, *CONTROL_ROLES):
			continue
		if not (_name(node) or _desc(node)):
			if not include_unnamed:
				continue
			if not role_is(node, *UNNAMED_KEEP_ROLES):
				continue
		key = element_key(node)
		if key in seen:
			continue
		seen.add(key)
		out.append(node)
		if len(out) >= cap:
			break
	return out


def looks_like_message(obj):
	if obj is None:
		return False
	if role_is(obj, *MESSAGE_ROLES):
		return True
	if _name(obj) and collect_controls(obj, cap=1):
		return True
	return False


def find_message_container(focus):
	cur = focus
	for _ in range(14):
		if cur is None:
			return None
		if role_is(cur, "DESKTOP", "WINDOW"):
			return None
		if looks_like_message(cur):
			return cur
		cur = _parent(cur)
	return None


def next_message_after(container, forward=True):
	cur = container
	for _ in range(25):
		cur = _next(cur) if forward else _prev(cur)
		if cur is None:
			return None
		if _name(cur) or collect_controls(cur, cap=1):
			return cur
	return None


def message_text(message, limit=4000, clean_hints=False, clean_phones=False):
	parts = []
	seen = set()
	first = _name(message)
	if clean_hints and first:
		first = strip_usage_hints(first)
	if clean_phones and first:
		first = strip_phone_numbers(first)
	if first:
		parts.append(first)
		seen.add(first)
	for node, _depth in iter_descendants(message, max_depth=3, cap=80):
		if role_is(node, *CONTROL_ROLES):
			continue
		t = _name(node)
		if clean_hints and t:
			t = strip_usage_hints(t)
		if clean_phones and t:
			t = strip_phone_numbers(t)
		if not t or t in seen:
			continue
		seen.add(t)
		parts.append(t)
	return "\n".join(parts)[:limit]


def clean_window_title(title):
	t = (title or "").strip()
	low = t.lower()
	for suffix in (" - whatsapp", " | whatsapp", " – whatsapp", " — whatsapp"):
		if low.endswith(suffix):
			t = t[: -len(suffix)].strip()
			break
	if t.lower() in ("whatsapp", ""):
		return ""
	return t


def sender_prefix(message_name):
	if ":" in message_name:
		head = message_name.split(":", 1)[0].strip()
		if 0 < len(head) <= 40:
			return head
	return ""


def header_candidates(fg, msg_node, msg_kids):
	cands = []
	t = clean_window_title(_name(fg))
	if t:
		cands.append(t)
	for m in list(msg_kids)[-8:]:
		s = sender_prefix(_name(m))
		if s:
			cands.append(s)
	parent = _parent(msg_node) if msg_node is not None else None
	if parent is not None:
		for sib in _children(parent):
			if same_element(sib, msg_node):
				break
			n = _name(sib)
			if n and 2 <= len(n) <= 60:
				cands.append(n)
	out = []
	seen = set()
	for c in cands:
		key = c.lower()
		if key not in seen:
			seen.add(key)
			out.append(c)
	return out


def match_chat_item(chat_kids, candidates):
	for cand in candidates:
		cl = cand.lower()
		for k in chat_kids:
			kn = _name(k).lower()
			if not kn:
				continue
			if kn == cl or kn.startswith(cl):
				return k
	return None


def describe_control_label(obj, controls=None):
	"""Return a helpful label even for unnamed WebView2 icon buttons."""
	raw = _name(obj) or _desc(obj)
	if raw:
		return raw
	if role_is(obj, "SLIDER"):
		return "Seek slider"
	if controls:
		has_slider = any(role_is(c, "SLIDER") for c in controls)
		if has_slider and role_is(obj, "BUTTON", "TOGGLEBUTTON"):
			try:
				idx = controls.index(obj)
				if idx == 0:
					return "Play or Pause button"
			except Exception:
				pass
		if controls and same_element(obj, controls[-1]) and role_is(obj, "BUTTON", "MENUBUTTON", "TOGGLEBUTTON"):
			return "Message menu button"
	return "Icon button"


def format_object_speech(obj, prefix="", controls=None, clean_hints=True, clean_phones=False):
	parts = []
	if prefix:
		parts.append(prefix)
	name = _name(obj) or _desc(obj)
	if clean_hints and name:
		name = strip_usage_hints(name)
	if clean_phones and name:
		name = strip_phone_numbers(name)
	if not name and role_is(obj, *CONTROL_ROLES):
		name = describe_control_label(obj, controls=controls)
	rt = role_text(obj)
	if name:
		parts.append(name)
	if rt and rt.lower() not in (name or "").lower():
		parts.append(rt)
	val = _value(obj)
	if val and val != name:
		parts.append(val)
	return ", ".join(p for p in parts if p) or "Empty element"


def speak_now(text, cancel=False):
	if cancel and speech is not None:
		try:
			speech.cancelSpeech()
		except Exception:
			pass
	try:
		ui.message(text)
	except Exception:
		pass


def speak_object(obj, prefix="", controls=None, clean_hints=True, clean_phones=False):
	text = format_object_speech(
		obj,
		prefix=prefix,
		controls=controls,
		clean_hints=clean_hints,
		clean_phones=clean_phones,
	)
	speak_now(text)
	return text


def _send_key(key_name):
	if keyboardHandler is None:
		return False
	try:
		gesture = keyboardHandler.KeyboardInputGesture.fromName(key_name)
		gesture.send()
		return True
	except Exception:
		return False


def has_selected_text(obj):
	try:
		info = obj.makeTextInfo("selection")
		return bool(info and (info.text or ""))
	except Exception:
		return False


def gesture_is_browse_mode():
	try:
		focus = api.getFocusObject()
	except Exception:
		return False
	ti = getattr(focus, "treeInterceptor", None)
	if ti is None:
		return False
	# passThrough == False means Browse Mode (virtual buffer) IS active.
	try:
		return not bool(ti.passThrough)
	except Exception:
		return False


def is_whatsapp_object(fg, focus=None):
	"""Return True only for WhatsApp Desktop windows (never browsers/editors)."""
	if fg is None:
		return False
	fg_app = _app_name(fg)
	focus_app = _app_name(focus)
	if fg_app in EXCLUDED_APPS or focus_app in EXCLUDED_APPS:
		return False
	title = _name(fg).lower()
	# Direct process name match (WhatsApp.exe, WhatsApp.Root.exe, etc.).
	for app in (fg_app, focus_app):
		if app == "whatsapp" or app == "whatsapp.root" or app.startswith("whatsapp"):
			return True
	# Microsoft Store WebView2 hosted window.
	if fg_app == "msedgewebview2" or focus_app == "msedgewebview2":
		if "whatsapp" in title:
			return True
	# UWP ApplicationFrameHost wrapper around WhatsApp.
	if fg_app == "applicationframehost" and "whatsapp" in title:
		return True
	# Strict title fallback only for unknown/non-excluded hosts.
	if title == "whatsapp" or title.endswith((" - whatsapp", " | whatsapp", " – whatsapp", " — whatsapp")):
		return True
	return False


# ---------------------------------------------------------------- clipboard


CF_HDROP = 15
GMEM_MOVEABLE = 0x0002


class _POINT32(ctypes.Structure):
	_fields_ = [
		("x", ctypes.c_int32),
		("y", ctypes.c_int32),
	]


class _DROPFILES(ctypes.Structure):
	_fields_ = [
		("pFiles", ctypes.c_uint32),
		("pt", _POINT32),
		("fNC", ctypes.c_int32),
		("fWide", ctypes.c_int32),
	]


def copy_paths_to_clipboard(paths):
	"""Put real files on the Windows clipboard (CF_HDROP) so Ctrl+V pastes files."""
	if not paths:
		return False
	try:
		kernel32 = ctypes.windll.kernel32
		user32 = ctypes.windll.user32
	except Exception:
		return False

	kernel32.GlobalAlloc.argtypes = [wt.UINT, ctypes.c_size_t]
	kernel32.GlobalAlloc.restype = ctypes.c_void_p
	kernel32.GlobalLock.argtypes = [ctypes.c_void_p]
	kernel32.GlobalLock.restype = ctypes.c_void_p
	kernel32.GlobalUnlock.argtypes = [ctypes.c_void_p]
	kernel32.GlobalUnlock.restype = wt.BOOL
	kernel32.GlobalFree.argtypes = [ctypes.c_void_p]
	kernel32.GlobalFree.restype = ctypes.c_void_p
	user32.OpenClipboard.argtypes = [wt.HWND]
	user32.OpenClipboard.restype = wt.BOOL
	user32.EmptyClipboard.restype = wt.BOOL
	user32.CloseClipboard.restype = wt.BOOL
	user32.SetClipboardData.argtypes = [wt.UINT, ctypes.c_void_p]
	user32.SetClipboardData.restype = ctypes.c_void_p

	payload = "\0".join(paths) + "\0\0"
	data = payload.encode("utf-16-le")
	header = _DROPFILES()
	header.pFiles = ctypes.sizeof(_DROPFILES)
	header.fWide = True
	size = ctypes.sizeof(_DROPFILES) + len(data)
	handle = kernel32.GlobalAlloc(GMEM_MOVEABLE, size)
	if not handle:
		return False
	locked = kernel32.GlobalLock(handle)
	if not locked:
		kernel32.GlobalFree(handle)
		return False
	try:
		ctypes.memmove(locked, ctypes.byref(header), ctypes.sizeof(_DROPFILES))
		ctypes.memmove(locked + ctypes.sizeof(_DROPFILES), data, len(data))
	finally:
		kernel32.GlobalUnlock(handle)

	opened = False
	for _ in range(5):
		if user32.OpenClipboard(None):
			opened = True
			break
		time.sleep(0.05)
	if not opened:
		kernel32.GlobalFree(handle)
		return False
	try:
		user32.EmptyClipboard()
		ok = bool(user32.SetClipboardData(CF_HDROP, handle))
	finally:
		user32.CloseClipboard()
	if not ok:
		kernel32.GlobalFree(handle)
		return False
	return True


def downloads_dir():
	try:
		return os.path.join(os.path.expanduser("~"), "Downloads")
	except Exception:
		return None


def snapshot_downloads():
	folder = downloads_dir()
	seen = set()
	if not folder or not os.path.isdir(folder):
		return seen, folder
	try:
		for entry in os.listdir(folder):
			seen.add(entry)
	except Exception:
		pass
	return seen, folder


def find_new_download(before, folder, timeout=12.0, poll=0.3):
	"""Watch Downloads folder until a non-temporary new file appears and finishes writing."""
	deadline = time.time() + timeout
	last_sizes = {}
	while time.time() < deadline:
		time.sleep(poll)
		try:
			names = set(os.listdir(folder))
		except Exception:
			continue
		candidates = [
			n for n in (names - before)
			if not n.lower().endswith(TEMP_DOWNLOAD_SUFFIXES)
		]
		if not candidates:
			continue
		paths = [os.path.join(folder, n) for n in candidates]
		paths = [p for p in paths if os.path.isfile(p)]
		if not paths:
			continue
		paths.sort(key=lambda p: os.path.getmtime(p), reverse=True)
		target = paths[0]
		try:
			sz = os.path.getsize(target)
		except Exception:
			continue
		if sz > 0 and last_sizes.get(target) == sz:
			return target
		last_sizes[target] = sz
	return None


# ---------------------------------------------------------------- updates


def parse_version(version_str):
	"""Parse a version tag like 'v0.9.1-beta' into ((major, minor, patch), is_prerelease)."""
	raw = (version_str or "").strip()
	if raw.lower().startswith("v"):
		raw = raw[1:]
	is_pre = bool(re.search(r"[-+](?:alpha|beta|rc|pre|dev)", raw, re.IGNORECASE))
	nums = [int(p) for p in re.findall(r"\d+", raw.split("-")[0].split("+")[0])[:3]]
	while len(nums) < 3:
		nums.append(0)
	return tuple(nums), is_pre


def is_newer_version(remote_tag, local_version=ADDON_VERSION):
	"""Return True when remote_tag is strictly newer than local_version."""
	r_nums, r_pre = parse_version(remote_tag)
	l_nums, l_pre = parse_version(local_version)
	if r_nums != l_nums:
		return r_nums > l_nums
	return l_pre and not r_pre


def _is_safe_github_url(url):
	if not url or not isinstance(url, str):
		return False
	low = url.strip().lower()
	if not low.startswith("https://"):
		return False
	rest = low[len("https://"):]
	host = rest.split("/", 1)[0].split(":", 1)[0]
	return host in ("api.github.com", "github.com", "objects.githubusercontent.com")


def _update_state_path():
	candidates = []
	if config is not None:
		try:
			cfg_dir = config.getUserDefaultConfigPath()
			if cfg_dir:
				candidates.append(cfg_dir)
		except Exception:
			pass
	appdata = os.environ.get("APPDATA")
	if appdata:
		candidates.append(os.path.join(appdata, "nvda"))
	candidates.append(os.path.join(os.path.expanduser("~"), ".config", "whatsAppFocusWalker"))
	for folder in candidates:
		if folder:
			return os.path.join(folder, "whatsAppFocusWalker-updates.json")
	return None


def load_update_state(path=None):
	target = path or _update_state_path()
	default = {"last_check": 0.0, "skipped_version": "", "auto_check": True}
	if not target or not os.path.isfile(target):
		return default
	try:
		with open(target, "r", encoding="utf-8") as f:
			data = json.load(f)
		if isinstance(data, dict):
			default.update(data)
	except Exception:
		pass
	return default


def save_update_state(data, path=None):
	target = path or _update_state_path()
	if not target:
		return False
	try:
		parent = os.path.dirname(target)
		if parent and not os.path.isdir(parent):
			os.makedirs(parent, exist_ok=True)
		with open(target, "w", encoding="utf-8") as f:
			json.dump(data, f, indent=2)
		return True
	except Exception:
		return False


def parse_release_payload(payload):
	"""Extract release metadata from GitHub Releases API JSON response."""
	release = None
	if isinstance(payload, list):
		for item in payload:
			if isinstance(item, dict) and not item.get("draft"):
				release = item
				break
	elif isinstance(payload, dict) and not payload.get("draft"):
		release = payload
	if not release:
		return None
	tag = str(release.get("tag_name") or "").strip()
	if not tag:
		return None
	html_url = str(release.get("html_url") or GITHUB_RELEASES_PAGE).strip()
	if not _is_safe_github_url(html_url):
		html_url = GITHUB_RELEASES_PAGE
	download_url = html_url
	asset_name = ""
	for asset in (release.get("assets") or []):
		if not isinstance(asset, dict):
			continue
		name = str(asset.get("name") or "")
		url = str(asset.get("browser_download_url") or "")
		if name.lower().endswith(".nvda-addon") and _is_safe_github_url(url):
			download_url = url
			asset_name = os.path.basename(name)
			break
	notes = str(release.get("body") or "").strip()
	if len(notes) > 1500:
		notes = notes[:1500].rstrip() + "..."
	return {
		"version": tag,
		"name": str(release.get("name") or tag).strip(),
		"release_url": html_url,
		"download_url": download_url,
		"asset_name": asset_name,
		"notes": notes,
		"prerelease": bool(release.get("prerelease")),
		"published_at": str(release.get("published_at") or "").strip(),
	}


def fetch_latest_release(api_url=GITHUB_RELEASES_API, timeout=UPDATE_HTTP_TIMEOUT_SEC):
	"""Fetch latest non-draft GitHub release (including public betas)."""
	if not _is_safe_github_url(api_url):
		return None
	req = urllib.request.Request(
		api_url,
		headers={
			"User-Agent": f"whatsAppFocusWalker/{ADDON_VERSION}",
			"Accept": "application/vnd.github+json",
		},
	)
	try:
		with urllib.request.urlopen(req, timeout=timeout) as resp:
			raw = resp.read().decode("utf-8", errors="replace")
		return parse_release_payload(json.loads(raw))
	except Exception:
		return None


def download_addon_file(download_url, asset_name="", dest_dir=None, timeout=30):
	"""Download a .nvda-addon package from GitHub and verify its zip integrity."""
	if not _is_safe_github_url(download_url) or not download_url.lower().endswith(".nvda-addon"):
		return None
	folder = dest_dir or downloads_dir()
	if not folder or not os.path.isdir(folder):
		return None
	safe_name = os.path.basename(asset_name or download_url.rsplit("/", 1)[-1])
	if not safe_name.lower().endswith(".nvda-addon"):
		return None
	dest_path = os.path.join(folder, safe_name)
	tmp_path = dest_path + ".part"
	req = urllib.request.Request(
		download_url,
		headers={"User-Agent": f"whatsAppFocusWalker/{ADDON_VERSION}"},
	)
	try:
		with urllib.request.urlopen(req, timeout=timeout) as resp:
			data = resp.read()
		if not data:
			return None
		with open(tmp_path, "wb") as f:
			f.write(data)
		with zipfile.ZipFile(tmp_path, "r") as zf:
			if zf.testzip() is not None or "manifest.ini" not in zf.namelist():
				raise zipfile.BadZipFile("Invalid add-on archive")
		os.replace(tmp_path, dest_path)
		return dest_path
	except Exception:
		try:
			if os.path.exists(tmp_path):
				os.remove(tmp_path)
		except Exception:
			pass
		return None


# ---------------------------------------------------------------- settings panel

_active_plugin = None
_SETTINGS_PANEL_CLS = None


def _build_settings_panel_class():
	if gui is None or settingsDialogs is None or wx is None:
		return None
	base_cls = getattr(settingsDialogs, "AutoSettingsPanel", None) or getattr(
		settingsDialogs, "SettingsPanel", None
	)
	if base_cls is None:
		return None

	class WhatsAppFocusWalkerSettingsPanel(base_cls):
		title = CATEGORY

		def makeSettings(self, settingsSizer):
			gui_helper = getattr(gui, "guiHelper", None)
			if gui_helper is not None:
				helper = gui_helper.BoxSizerHelper(self, sizer=settingsSizer)
				choices = [label for _val, label in OPEN_ACTION_CHOICES]
				self._openActionChoice = helper.addLabeledControl(
					"When WhatsApp &opens (also after opening a chat):",
					wx.Choice,
					choices=choices,
				)
				self._autoUpdateCheck = helper.addItem(
					wx.CheckBox(self, label="&Automatically check for updates")
				)
				self._checkNowBtn = helper.addItem(
					wx.Button(self, label="&Check for updates now")
				)
				self._showAllChatsCheck = helper.addItem(
					wx.CheckBox(self, label="&Show all chats in the chat list")
				)
			else:
				lbl = wx.StaticText(
					self,
					label="When WhatsApp &opens (also after opening a chat):",
				)
				choices = [label for _val, label in OPEN_ACTION_CHOICES]
				self._openActionChoice = wx.Choice(self, choices=choices)
				self._autoUpdateCheck = wx.CheckBox(
					self, label="&Automatically check for updates"
				)
				self._checkNowBtn = wx.Button(self, label="&Check for updates now")
				self._showAllChatsCheck = wx.CheckBox(
					self, label="&Show all chats in the chat list"
				)
				settingsSizer.Add(lbl, 0, wx.ALL, 4)
				settingsSizer.Add(self._openActionChoice, 0, wx.EXPAND | wx.ALL, 4)
				settingsSizer.Add(self._autoUpdateCheck, 0, wx.ALL, 4)
				settingsSizer.Add(self._checkNowBtn, 0, wx.ALL, 4)
				settingsSizer.Add(self._showAllChatsCheck, 0, wx.ALL, 4)

			cur_action = get_setting("onOpenAction")
			idx = 0
			for i, (val, _label) in enumerate(OPEN_ACTION_CHOICES):
				if val == cur_action:
					idx = i
					break
			self._openActionChoice.SetSelection(idx)
			self._autoUpdateCheck.SetValue(bool(get_setting("autoCheckUpdates")))
			self._showAllChatsCheck.SetValue(bool(get_setting("showAllChats")))
			self._checkNowBtn.Bind(wx.EVT_BUTTON, self._onCheckForUpdates)

		def _onCheckForUpdates(self, evt=None):
			plugin = _active_plugin
			if plugin is not None:
				plugin.start_update_check(manual=True)
			else:
				speak_now("WhatsApp Focus Walker is not active.")

		def onSave(self):
			sel = self._openActionChoice.GetSelection()
			action = OPEN_ACTION_CHOICES[sel][0] if 0 <= sel < len(OPEN_ACTION_CHOICES) else "do_nothing"
			set_setting("onOpenAction", action)
			set_setting("autoCheckUpdates", bool(self._autoUpdateCheck.GetValue()))
			set_setting("showAllChats", bool(self._showAllChatsCheck.GetValue()))

	return WhatsAppFocusWalkerSettingsPanel


_SETTINGS_PANEL_CLS = _build_settings_panel_class()


# ---------------------------------------------------------------- plugin


class GlobalPlugin(globalPluginHandler.GlobalPlugin):
	CACHE_TTL = 5.0
	WIN_CACHE_TTL = 0.5

	def __init__(self):
		global _active_plugin
		super().__init__()
		register_config_spec()
		_active_plugin = self
		self._stops = []
		self._index = -1
		self._container = None
		self._msg_list_node = None
		self._last_chat = None
		self._thread = None
		self._update_thread = None
		self._terminated = False
		self._open_poll_token = 0
		self._internal_focus = False
		self._silence_hints = True
		self._filter_phones = False
		self._last_spoken = ""
		self._was_in_whatsapp = False
		# High-speed caches (invalidated cleanly on foreground/focus/chat change)
		self._fg_cache = None  # (timestamp, fg_obj, focus_obj, is_wa)
		self._lists_cache = None  # (timestamp, cache_key, (msg_tuple, chat_tuple))
		self._cache_gen = 0
		self._chat_row_cache = {}  # focus_key -> (cache_gen, row_or_none)
		self._unfocusable_keys = set()
		# Latency & cache telemetry for F11 dump
		self._timings = deque(maxlen=40)
		self._cache_hits = 0
		self._cache_misses = 0
		self._last_lists_scan_ms = 0.0
		self._update_menu_item = None
		self._update_dialog_open = False
		self._install_tools_menu()
		self._install_settings_panel()
		if wx is not None:
			try:
				core.callLater(UPDATE_STARTUP_DELAY_MS, self._maybe_auto_check_updates)
			except Exception:
				pass

	def _install_settings_panel(self):
		if _SETTINGS_PANEL_CLS is None or settingsDialogs is None:
			return
		try:
			cat_classes = settingsDialogs.NVDASettingsDialog.categoryClasses
			if _SETTINGS_PANEL_CLS not in cat_classes:
				cat_classes.append(_SETTINGS_PANEL_CLS)
		except Exception:
			pass

	def _remove_settings_panel(self):
		if _SETTINGS_PANEL_CLS is None or settingsDialogs is None:
			return
		try:
			cat_classes = settingsDialogs.NVDASettingsDialog.categoryClasses
			if _SETTINGS_PANEL_CLS in cat_classes:
				cat_classes.remove(_SETTINGS_PANEL_CLS)
		except Exception:
			pass

	def _install_tools_menu(self):
		if gui is None or wx is None:
			return
		try:
			tools_menu = gui.mainFrame.sysTrayIcon.toolsMenu
			item = tools_menu.Append(
				wx.ID_ANY,
				"Check for &WhatsApp Focus Walker updates...",
				"Check GitHub for a newer version of WhatsApp Focus Walker",
			)
			gui.mainFrame.sysTrayIcon.Bind(wx.EVT_MENU, self._on_menu_check_updates, item)
			self._update_menu_item = item
		except Exception:
			self._update_menu_item = None

	def _remove_tools_menu(self):
		if self._update_menu_item is None or gui is None:
			return
		try:
			tools_menu = gui.mainFrame.sysTrayIcon.toolsMenu
			tools_menu.Remove(self._update_menu_item)
		except Exception:
			pass
		self._update_menu_item = None

	def _on_menu_check_updates(self, evt=None):
		self.start_update_check(manual=True)

	def terminate(self):
		global _active_plugin
		self._terminated = True
		self._open_poll_token += 1
		self._remove_tools_menu()
		self._remove_settings_panel()
		if _active_plugin is self:
			_active_plugin = None
		self._reset()
		self._invalidate_cache()
		try:
			super().terminate()
		except Exception:
			pass

	# ------------------------------------------------------------ gesture routing

	def getScript(self, gesture):
		# 1. Always honor custom user remappings from NVDA Input Gestures dialog.
		try:
			bound = super().getScript(gesture)
		except Exception:
			bound = None
		if bound is not None:
			return bound

		# 2. Only activate inside WhatsApp Desktop — never touch any other app!
		fg = self._whatsapp_window()
		if fg is None:
			return None

		ids = []
		try:
			ids = [str(i).lower() for i in gesture.identifiers]
		except Exception:
			return None

		# 3. Shortcut keys work in both Focus Mode and Browse Mode inside WhatsApp.
		for gid in ids:
			name = _SHORTCUT_GESTURES.get(gid)
			if name:
				return getattr(self, "script_" + name, None)

		# 4. If NVDA Browse Mode is active, let native browser-style Browse Mode
		#    handle arrows, Enter, Tab, Escape completely untouched.
		if gesture_is_browse_mode():
			return None

		for gid in ids:
			name = _NAV_GESTURES.get(gid)
			if name:
				return getattr(self, "script_" + name, None)

		return None

	# ------------------------------------------------------------ internals

	def _record_timing(self, label, elapsed_ms, cache_hit=None):
		entry = (time.strftime("%H:%M:%S"), label, round(float(elapsed_ms), 2), cache_hit)
		self._timings.append(entry)

	def _win_key(self, obj):
		if obj is None:
			return None
		try:
			hwnd = getattr(obj, "windowHandle", None)
			if hwnd:
				return ("hwnd", hwnd, _name(obj))
		except Exception:
			pass
		return ("obj", element_key(obj), _name(obj))

	def _whatsapp_window(self):
		try:
			fg = api.getForegroundObject()
		except Exception:
			return None
		if fg is None:
			return None
		try:
			focus = api.getFocusObject()
		except Exception:
			focus = None
		now = time.monotonic()
		cached = self._fg_cache
		if (
			cached is not None
			and cached[1] is fg
			and cached[2] is focus
			and (now - cached[0]) < self.WIN_CACHE_TTL
		):
			return fg if cached[3] else None
		is_wa = is_whatsapp_object(fg, focus)
		self._fg_cache = (now, fg, focus, is_wa)
		return fg if is_wa else None

	def _pass_through(self, gesture):
		try:
			gesture.send()
		except Exception:
			pass

	def _say(self, text):
		if text:
			self._last_spoken = text
		speak_now(text)

	def _speak_stop(self, stop, prefix="", controls=None):
		text = speak_object(
			stop,
			prefix=prefix,
			controls=controls,
			clean_hints=self._silence_hints,
			clean_phones=self._filter_phones,
		)
		if text:
			self._last_spoken = text

	def _clean_label(self, text):
		if not text:
			return ""
		if self._silence_hints:
			text = strip_usage_hints(text)
		if self._filter_phones:
			text = strip_phone_numbers(text)
		return text

	def _reset(self):
		self._stops = []
		self._index = -1
		self._container = None
		self._msg_list_node = None

	def _invalidate_cache(self):
		self._fg_cache = None
		self._lists_cache = None
		self._cache_gen += 1
		self._chat_row_cache.clear()

	def _lists(self, fg, force=False):
		cache_key = self._win_key(fg)
		now = time.monotonic()
		if (
			not force
			and self._lists_cache is not None
			and self._lists_cache[1] == cache_key
			and (now - self._lists_cache[0]) < self.CACHE_TTL
		):
			self._cache_hits += 1
			return self._lists_cache[2]
		self._cache_misses += 1
		t0 = time.perf_counter()
		result = classify_lists(fg)
		elapsed_ms = (time.perf_counter() - t0) * 1000.0
		self._last_lists_scan_ms = elapsed_ms
		self._record_timing("lists_scan", elapsed_ms, cache_hit=False)
		self._lists_cache = (now, cache_key, result)
		self._cache_gen += 1
		self._chat_row_cache.clear()
		return result

	def _index_of_focus(self):
		try:
			focus = api.getFocusObject()
		except Exception:
			return -1
		for i, stop in enumerate(self._stops):
			if same_element(stop, focus):
				return i
		return -1

	def _build_stops(self, container):
		stops = [container]
		stops.extend(collect_controls(container, include_unnamed=True))
		return stops

	def _sync_to_stop(self, stop, focus_control=True):
		"""Keep NVDA navigator/braille in sync; use keyboard focus only where focusable."""
		if stop is None:
			return
		try:
			api.setNavigatorObject(stop)
		except Exception:
			pass
		if not focus_control:
			return
		stop_key = element_key(stop)
		if stop_key in self._unfocusable_keys or not is_focusable(stop):
			return
		self._internal_focus = True
		try:
			stop.setFocus()
		except Exception:
			if stop_key is not None:
				self._unfocusable_keys.add(stop_key)
		finally:
			self._internal_focus = False

	def _start_from(self, message, at_end=False, prefix="Message", msg_list_node=None):
		if message is None:
			speak_now("No message found. Open a chat with Enter first.")
			return False
		self._container = message
		if msg_list_node is not None:
			self._msg_list_node = msg_list_node
		self._stops = self._build_stops(message)
		if at_end and len(self._stops) > 1:
			self._index = len(self._stops) - 1
		else:
			self._index = 0
		stop = self._stops[self._index]
		self._sync_to_stop(stop, focus_control=True)
		label = prefix
		if self._index > 0:
			label = "%s, %d of %d" % (prefix, self._index + 1, len(self._stops))
		self._speak_stop(stop, prefix=label, controls=self._stops[1:])
		return True

	def _walking(self):
		return bool(self._stops and self._container is not None)

	def _chat_row_from_focus(self, fg, focus=None):
		if focus is None:
			try:
				focus = api.getFocusObject()
			except Exception:
				return None
		if focus is None or role_is(focus, *EDIT_ROLES) or in_popup_or_dialog(focus):
			return None
		# Fast path: reuse cached result for the current focus + list cache generation.
		fkey = element_key(focus)
		cached = self._chat_row_cache.get(fkey)
		if cached is not None and cached[0] == self._cache_gen:
			return cached[1]
		msg_info, chat_info = self._lists(fg)
		row = find_chat_row_for(fg, focus, msg_info=msg_info, chat_info=chat_info)
		if fkey is not None:
			if len(self._chat_row_cache) > 64:
				self._chat_row_cache.clear()
			self._chat_row_cache[fkey] = (self._cache_gen, row)
		return row

	def _in_chat_list(self, fg, focus=None):
		return self._chat_row_from_focus(fg, focus=focus) is not None

	def _focus_in_message_list(self, fg, focus):
		"""Return True ONLY when focus is verifiably inside the open chat's message list."""
		if focus is None or role_is(focus, *EDIT_ROLES) or in_popup_or_dialog(focus):
			return False
		if self._chat_row_from_focus(fg, focus) is not None:
			return False
		msg_info, _chat_info = self._lists(fg)
		msg_node, msg_kids = msg_info
		if msg_node is None or not msg_kids:
			return False
		return is_ancestor_of(msg_node, focus)

	def _focus_unread_or_latest(self, kids, msg_list_node=None):
		if not kids:
			speak_now("No messages found yet.")
			return False
		target, is_unread = find_first_unread_message(kids)
		prefix = "First unread message" if is_unread else "Message"
		return self._start_from(target, at_end=False, prefix=prefix, msg_list_node=msg_list_node)

	def _apply_open_action(self, fg, token=None):
		"""Apply the user's 'When WhatsApp opens' setting (Do nothing by default)."""
		if self._terminated:
			return False
		if token is not None and token != self._open_poll_token:
			return False
		action = get_setting("onOpenAction")
		if action == "do_nothing":
			return False
		cur_fg = self._whatsapp_window() or fg
		if cur_fg is None:
			return False
		if action == "focus_edit":
			return self._focus_message_field(cur_fg)
		if action == "open_chat":
			return self._open_full_chat_window(cur_fg)
		return False

	def _open_full_chat_window(self, fg):
		(_msg, kids), _chat = self._lists(fg, force=True)
		lines = []
		for m in list(kids)[:400]:
			t = message_text(m, limit=2000, clean_hints=self._silence_hints, clean_phones=self._filter_phones)
			if t:
				lines.append(t)
		if not lines:
			speak_now("Could not find chat messages. Press F11 to create a diagnostic dump.")
			return False
		try:
			ui.browseableMessage("\n\n".join(lines), "WhatsApp chat", isHtml=False)
			return True
		except Exception:
			speak_now("Could not open the chat reading window.")
			return False

	def _poll_opened_chat(self, fg, token, prev_title, prev_last_key, prev_count, attempts_left):
		if self._terminated or token != self._open_poll_token:
			return
		action = get_setting("onOpenAction")
		if action == "do_nothing":
			return
		cur_fg = self._whatsapp_window() or fg
		if cur_fg is None:
			return
		(_msg_node, kids), _chat = self._lists(cur_fg, force=True)
		new_title = clean_window_title(_name(cur_fg))
		new_last_key = element_key(kids[-1]) if kids else None
		changed = bool(kids) and (
			(prev_count == 0)
			or (new_title and new_title != prev_title)
			or (new_last_key != prev_last_key)
			or (len(kids) != prev_count)
		)
		if changed:
			self._apply_open_action(cur_fg, token=token)
			return
		if attempts_left > 1:
			core.callLater(350, self._poll_opened_chat, cur_fg, token, prev_title, prev_last_key, prev_count, attempts_left - 1)
			return
		if kids or action == "focus_edit":
			self._apply_open_action(cur_fg, token=token)

	def _schedule_post_open_action(self, fg):
		"""If configured, watch non-blockingly for an opened chat and apply onOpenAction."""
		if get_setting("onOpenAction") == "do_nothing":
			return False
		self._open_poll_token += 1
		token = self._open_poll_token
		prev_title = clean_window_title(_name(fg))
		(_prev_msg, prev_kids), _chat = self._lists(fg)
		prev_last_key = element_key(prev_kids[-1]) if prev_kids else None
		prev_count = len(prev_kids)
		self._reset()
		self._invalidate_cache()
		core.callLater(350, self._poll_opened_chat, fg, token, prev_title, prev_last_key, prev_count, 8)
		return True

	def _focus_chat_row_verified(self, target, announce_prefix=""):
		"""Move focus to a chat row, read focus back, retry once if needed, never lie."""
		if target is None:
			speak_now("Chat row not found.")
			return False
		actual = None
		landed = False
		for _attempt in range(2):
			self._internal_focus = True
			try:
				target.setFocus()
			except Exception:
				pass
			finally:
				self._internal_focus = False
			try:
				actual = api.getFocusObject()
			except Exception:
				actual = None
			if actual is not None and same_element(actual, target):
				landed = True
				break
		if not landed:
			speak_now("Could not focus that chat row.")
			return False
		self._last_chat = actual
		self._reset()
		self._chat_row_cache.clear()
		name = self._clean_label(_name(actual))
		if announce_prefix:
			speak_now("%s, %s" % (announce_prefix, name or "item"))
		else:
			speak_now(name or "Chat item")
		return True

	def _current_container(self, fg):
		if self._container is not None:
			return self._container
		try:
			focus = api.getFocusObject()
		except Exception:
			focus = None
		if focus is not None:
			# Fast path: walk up from focus without re-scanning the entire UIA tree.
			if self._msg_list_node is not None and is_ancestor_of(self._msg_list_node, focus):
				container = find_message_container(focus)
				if container is not None:
					return container
			if self._chat_row_from_focus(fg, focus) is not None:
				return None
			msg_node, kids = self._lists(fg)[0]
			if msg_node is not None:
				if same_element(focus, msg_node) and kids:
					return kids[-1]
				if is_ancestor_of(msg_node, focus):
					container = find_message_container(focus)
					if container is not None:
						return container
			if role_is(focus, *EDIT_ROLES):
				return kids[-1] if kids else None
		return None

	def _should_step(self, fg, allow_slider=False):
		"""True ONLY when focus is verifiably inside the open chat's message list."""
		try:
			focus = api.getFocusObject()
		except Exception:
			return False
		if focus is None or role_is(focus, *EDIT_ROLES) or in_popup_or_dialog(focus):
			if self._walking():
				self._reset()
			return False
		if not allow_slider and role_is(focus, "SLIDER"):
			return False
		# Chat list ALWAYS wins: clear any stale stepping state and pass arrows through.
		if self._chat_row_from_focus(fg, focus) is not None:
			if self._walking():
				self._reset()
			return False
		# Verify focus is actually inside the open chat's message list.
		if self._focus_in_message_list(fg, focus):
			return True
		# Focus left the message area -> clear stepping state immediately.
		if self._walking():
			self._reset()
		return False

	def _step(self, fg, forward=True, cross_message=True):
		"""Step across parts of the current message, and optionally across messages."""
		if not self._stops:
			container = self._current_container(fg)
			if container is None:
				return self._start_from(None)
			self._container = container
			msg_node = self._lists(fg)[0][0]
			if msg_node is not None:
				self._msg_list_node = msg_node
			self._stops = self._build_stops(container)
			idx = self._index_of_focus()
			if idx < 0:
				return self._start_from(container, at_end=(not forward and not cross_message), msg_list_node=msg_node)
			self._index = idx

		if forward:
			if self._index + 1 < len(self._stops):
				self._index += 1
				stop = self._stops[self._index]
				self._sync_to_stop(stop)
				self._speak_stop(stop, prefix="%d of %d" % (self._index + 1, len(self._stops)), controls=self._stops[1:])
				return True
			if not cross_message:
				speak_now("Last part of this message. Press Down Arrow for the next message.")
				return True
			nxt = next_message_after(self._container, forward=True)
			if nxt is None:
				speak_now("End of chat messages.")
				return True
			return self._start_from(nxt, at_end=False, prefix="Next message")

		# Backward
		if self._index > 0:
			self._index -= 1
			stop = self._stops[self._index]
			self._sync_to_stop(stop)
			prefix = "Message" if self._index == 0 else "%d of %d" % (self._index + 1, len(self._stops))
			self._speak_stop(stop, prefix=prefix, controls=self._stops[1:])
			return True

		if not cross_message:
			return False

		prev = next_message_after(self._container, forward=False)
		if prev is None:
			speak_now("First message in chat.")
			return True
		return self._start_from(prev, at_end=True, prefix="Previous message")

	def _go_to_chat_list(self, fg, announce_prefix="Chat list"):
		self._open_poll_token += 1
		_msg, chat = self._lists(fg)
		chat_node, chat_kids = chat
		if chat_node is None or not chat_kids:
			_msg, chat = self._lists(fg, force=True)
			chat_node, chat_kids = chat
		if chat_node is None or not chat_kids:
			speak_now("Chat list not found.")
			return False
		try:
			focus = api.getFocusObject()
		except Exception:
			focus = None
		if focus is not None and is_ancestor_of(chat_node, focus):
			self._reset()
			name = self._clean_label(_name(focus))
			speak_now("%s, %s" % (announce_prefix, name or "item"))
			return True
		target = selected_child(chat_kids)
		if target is None:
			msg_node, msg_kids = self._lists(fg)[0]
			target = match_chat_item(chat_kids, header_candidates(fg, msg_node, msg_kids))
		if target is None and self._last_chat is not None:
			for k in chat_kids:
				if same_element(k, self._last_chat):
					target = k
					break
		if target is None:
			target = chat_kids[0]
		return self._focus_chat_row_verified(target, announce_prefix=announce_prefix)

	def _enter_messages(self, fg, prefer_unread=True):
		msg_node, kids = self._lists(fg)[0]
		if not kids:
			msg_node, kids = self._lists(fg, force=True)[0]
		if not kids:
			speak_now("Open a chat with Enter first.")
			return False
		if prefer_unread:
			return self._focus_unread_or_latest(kids, msg_list_node=msg_node)
		return self._start_from(kids[-1], at_end=False, prefix="Message", msg_list_node=msg_node)

	def _focus_message_field(self, fg):
		field = find_editable(fg)
		if field is None:
			speak_now("Message input box not found.")
			return False
		try:
			field.setFocus()
			self._reset()
			speak_now("Message box")
			return True
		except Exception:
			speak_now("Could not focus the message input box.")
			return False

	def _open_message_window(self, fg, container):
		text = message_text(container, clean_hints=self._silence_hints, clean_phones=self._filter_phones)
		if not text:
			speak_now("Message text not found. Press F11 to create a diagnostic dump.")
			return
		try:
			ui.browseableMessage(text, "Message", isHtml=False)
		except Exception:
			speak_now(text)

	def _delayed_read_expanded_message(self, fg, idx, speak_only=False, rounds_left=3):
		try:
			_msg, kids = self._lists(fg, force=True)[0]
			container = kids[idx] if 0 <= idx < len(kids) else (kids[-1] if kids else None)
			if container is None:
				self._say("Message text not found.")
				return
			if rounds_left > 0:
				more = find_button_by_words(container, READ_MORE_WORDS, max_depth=3, cap=80)
				if more is not None:
					try:
						more.doAction()
						core.callLater(400, self._delayed_read_expanded_message, fg, idx, speak_only, rounds_left - 1)
						return
					except Exception:
						pass
			if speak_only:
				text = message_text(container, clean_hints=self._silence_hints, clean_phones=self._filter_phones)
				self._say(text or "Message text not found.")
			else:
				self._open_message_window(fg, container)
		except Exception:
			self._say("Could not read the message.")

	def _read_or_expand_message(self, fg, container, speak_only=False):
		"""Expand all 'Read more' sections automatically, then speak or open reading window."""
		if container is None:
			self._say("No message found.")
			return
		_msg, kids = self._lists(fg)[0]
		idx = -1
		for i, k in enumerate(kids):
			if same_element(k, container):
				idx = i
				break
		more = find_button_by_words(container, READ_MORE_WORDS, max_depth=3, cap=80)
		if more is not None:
			try:
				more.doAction()
				core.callLater(400, self._delayed_read_expanded_message, fg, idx, speak_only, 3)
				return
			except Exception:
				pass
		if speak_only:
			text = message_text(container, clean_hints=self._silence_hints, clean_phones=self._filter_phones)
			self._say(text or "Message text not found.")
		else:
			self._open_message_window(fg, container)

	def _delayed_find_and_select(self, attempts_left=3):
		try:
			fg = api.getForegroundObject()
		except Exception:
			fg = None
		button = find_select_button(fg, max_depth=6, cap=600, prefer_menu=True) if fg is not None else None
		if button is None:
			if attempts_left > 1:
				core.callLater(300, self._delayed_find_and_select, attempts_left - 1)
				return
			speak_now("Select option not found. If the menu opened, choose Select manually.")
			return
		self._internal_focus = True
		try:
			button.setFocus()
		except Exception:
			pass
		finally:
			self._internal_focus = False
		try:
			button.doAction()
			speak_now("Selection mode enabled. Use Down/Up Arrow and Shift+Space to select or unselect more messages.")
		except Exception:
			speak_now("Focused Select option. Press Enter.")

	def _delayed_find_and_react(self, attempts_left=3):
		try:
			fg = api.getForegroundObject()
		except Exception:
			fg = None
		button = find_button_by_words(fg, REACT_WORDS, max_depth=6, cap=600) if fg is not None else None
		if button is None:
			if attempts_left > 1:
				core.callLater(300, self._delayed_find_and_react, attempts_left - 1)
				return
			if _send_key("control+alt+r"):
				speak_now("Opened reactions shortcut.")
			else:
				speak_now("Reaction option not found. If the menu opened, choose React manually.")
			return
		self._internal_focus = True
		try:
			button.setFocus()
		except Exception:
			pass
		finally:
			self._internal_focus = False
		try:
			button.doAction()
			speak_now("Opened reactions.")
		except Exception:
			speak_now("Focused reaction button. Press Enter.")

	def _open_context_menu_for(self, target, is_chat=False, gesture=None, allow_shift_f10_fallback=True):
		if target is not None:
			menu_btn = find_button_by_words(target, CONTEXT_MENU_BTN_WORDS, max_depth=4, cap=300)
			if menu_btn is None:
				menu_btn = find_button_by_words(target, MENU_WORDS, max_depth=4, cap=300)
			if menu_btn is None and not is_chat:
				controls = collect_controls(target, include_unnamed=True)
				if controls and role_is(controls[-1], "BUTTON", "MENUBUTTON", "TOGGLEBUTTON"):
					menu_btn = controls[-1]
			if menu_btn is not None:
				self._internal_focus = True
				try:
					menu_btn.setFocus()
				except Exception:
					pass
				finally:
					self._internal_focus = False
				try:
					menu_btn.doAction()
					speak_now("Opened menu.")
					return True
				except Exception:
					pass
			# Focus target before Shift+F10 fallback so Windows opens the right menu.
			self._internal_focus = True
			try:
				target.setFocus()
			except Exception:
				pass
			finally:
				self._internal_focus = False
		if allow_shift_f10_fallback and _send_key("shift+f10"):
			speak_now("Opened menu.")
			return True
		if gesture is not None:
			self._pass_through(gesture)
		return False

	def _delayed_find_and_download(self, before, folder, attempts_left=3):
		try:
			fg = api.getForegroundObject()
		except Exception:
			fg = None
		button = find_button_by_words(fg, DOWNLOAD_WORDS, max_depth=6, cap=600) if fg is not None else None
		if button is None:
			if attempts_left > 1:
				core.callLater(300, self._delayed_find_and_download, before, folder, attempts_left - 1)
				return
			speak_now("Download option not found. If the menu opened, choose Download, or press F11 for a dump.")
			return
		self._trigger_download(button, before, folder)

	def _trigger_download(self, button, before, folder):
		try:
			button.setFocus()
		except Exception:
			pass
		try:
			button.doAction()
		except Exception:
			speak_now("Could not activate the Download button.")
			return
		speak_now("Download started, waiting for the file.")
		self._thread = threading.Thread(target=self._wait_for_file, args=(before, folder), daemon=True)
		self._thread.start()

	def _wait_for_file(self, before, folder):
		found = find_new_download(before, folder, timeout=12.0, poll=0.3)
		if not found:
			core.callLater(
				0,
				ui.message,
				"No new file detected. If WhatsApp opened a Save dialog, choose a location and press Enter.",
			)
			return
		ok = copy_paths_to_clipboard([found])
		name = os.path.basename(found)
		if ok:
			core.callLater(
				0,
				ui.message,
				"Copied %s to the clipboard. Press Ctrl+V in a folder, email, or chat to paste it." % name,
			)
		else:
			core.callLater(
				0,
				ui.message,
				"%s was downloaded to Downloads, but could not be placed on the clipboard." % name,
			)

	def _activate_obj(self, obj, gesture=None, open_text_fallback=False):
		if obj is None:
			speak_now("Move to a message or button first.")
			return
		if not role_is(obj, *CONTROL_ROLES) and open_text_fallback:
			fg = self._whatsapp_window()
			if fg is not None:
				self._open_message_window(fg, obj)
				return
		self._internal_focus = True
		try:
			obj.setFocus()
		except Exception:
			pass
		finally:
			self._internal_focus = False
		try:
			obj.doAction()
			label = describe_control_label(obj, controls=self._stops[1:] if self._stops else None)
			speak_now("Activated %s." % label)
			return
		except Exception:
			pass
		if gesture is not None:
			self._pass_through(gesture)
		else:
			speak_now("Focused %s. Press Enter." % describe_control_label(obj))

	# ------------------------------------------------------------ events

	def event_foreground(self, obj, nextHandler):
		try:
			was_wa = self._was_in_whatsapp
			now_wa = is_whatsapp_object(obj)
			self._was_in_whatsapp = now_wa
			self._open_poll_token += 1
			self._invalidate_cache()
			self._reset()
			if now_wa and not was_wa and get_setting("onOpenAction") != "do_nothing":
				token = self._open_poll_token
				core.callLater(500, self._apply_open_action, obj, token)
		except Exception:
			pass
		finally:
			nextHandler()

	def event_gainFocus(self, obj, nextHandler):
		try:
			if not self._internal_focus:
				self._chat_row_cache.clear()
				if self._stops and self._container is not None:
					keep = same_element(obj, self._container)
					if not keep:
						for stop in self._stops:
							if same_element(stop, obj):
								keep = True
								break
					if not keep and self._msg_list_node is not None:
						keep = is_ancestor_of(self._msg_list_node, obj)
					if not keep:
						self._reset()
		except Exception:
			pass
		finally:
			nextHandler()

	# ------------------------------------------------------------ arrow / browser-like scripts

	@script(
		description="Down arrow: in chat list pass through to reach every chat; in messages step to next part or message",
		category=CATEGORY,
	)
	def script_arrowDown(self, gesture):
		t0 = time.perf_counter()
		try:
			fg = self._whatsapp_window()
			if fg is None or not self._should_step(fg, allow_slider=True):
				return self._pass_through(gesture)
			self._step(fg, forward=True, cross_message=True)
		finally:
			self._record_timing("arrowDown", (time.perf_counter() - t0) * 1000.0)

	@script(
		description="Up arrow: in chat list pass through to reach every chat; in messages step to previous part or message",
		category=CATEGORY,
	)
	def script_arrowUp(self, gesture):
		t0 = time.perf_counter()
		try:
			fg = self._whatsapp_window()
			if fg is None or not self._should_step(fg, allow_slider=True):
				return self._pass_through(gesture)
			self._step(fg, forward=False, cross_message=True)
		finally:
			self._record_timing("arrowUp", (time.perf_counter() - t0) * 1000.0)

	@script(
		description="Right arrow: pass through in chat list (never sends Enter or filter keys); next part inside a message",
		category=CATEGORY,
	)
	def script_arrowRight(self, gesture):
		t0 = time.perf_counter()
		try:
			fg = self._whatsapp_window()
			if fg is None:
				return self._pass_through(gesture)
			try:
				focus = api.getFocusObject()
			except Exception:
				return self._pass_through(gesture)
			if role_is(focus, "SLIDER") or role_is(focus, *EDIT_ROLES) or in_popup_or_dialog(focus):
				return self._pass_through(gesture)
			if self._chat_row_from_focus(fg, focus) is not None:
				if self._walking():
					self._reset()
				return self._pass_through(gesture)
			if self._should_step(fg, allow_slider=False):
				self._step(fg, forward=True, cross_message=False)
				return
			self._pass_through(gesture)
		finally:
			self._record_timing("arrowRight", (time.perf_counter() - t0) * 1000.0)

	@script(
		description="Left arrow: pass through in chat list; previous part or back to chat list from part 1 inside a message",
		category=CATEGORY,
	)
	def script_arrowLeft(self, gesture):
		t0 = time.perf_counter()
		try:
			fg = self._whatsapp_window()
			if fg is None:
				return self._pass_through(gesture)
			try:
				focus = api.getFocusObject()
			except Exception:
				return self._pass_through(gesture)
			if role_is(focus, "SLIDER") or role_is(focus, *EDIT_ROLES) or in_popup_or_dialog(focus):
				return self._pass_through(gesture)
			if self._chat_row_from_focus(fg, focus) is not None:
				if self._walking():
					self._reset()
				return self._pass_through(gesture)
			if self._should_step(fg, allow_slider=False):
				if not self._step(fg, forward=False, cross_message=False):
					self._go_to_chat_list(fg)
				return
			self._pass_through(gesture)
		finally:
			self._record_timing("arrowLeft", (time.perf_counter() - t0) * 1000.0)

	@script(
		description="Enter: pass through unchanged so WhatsApp handles Enter normally (use F3 / Alt+Enter to read full message)",
		category=CATEGORY,
	)
	def script_smartEnter(self, gesture):
		t0 = time.perf_counter()
		try:
			fg = self._whatsapp_window()
			if fg is None:
				return self._pass_through(gesture)
			if get_setting("onOpenAction") != "do_nothing":
				try:
					focus = api.getFocusObject()
				except Exception:
					focus = None
				if focus is not None and not role_is(focus, *EDIT_ROLES) and not in_popup_or_dialog(focus):
					if self._chat_row_from_focus(fg, focus) is not None:
						self._schedule_post_open_action(fg)
			return self._pass_through(gesture)
		finally:
			self._record_timing("smartEnter", (time.perf_counter() - t0) * 1000.0)

	@script(
		description="Space: activate focused message control; pass through in chat list, plain text, and edit boxes",
		category=CATEGORY,
	)
	def script_smartSpace(self, gesture):
		fg = self._whatsapp_window()
		if fg is None:
			return self._pass_through(gesture)
		try:
			focus = api.getFocusObject()
		except Exception:
			return self._pass_through(gesture)
		if role_is(focus, *SPACE_PASSTHROUGH_ROLES) or in_popup_or_dialog(focus):
			return self._pass_through(gesture)
		if self._in_chat_list(fg, focus):
			return self._pass_through(gesture)
		if self._stops and 0 <= self._index < len(self._stops):
			stop = self._stops[self._index]
			if role_is(stop, *CONTROL_ROLES):
				self._activate_obj(stop, gesture=gesture, open_text_fallback=False)
				return
		self._pass_through(gesture)

	@script(
		description="Applications / Shift+F10 / Insert+Space (NVDA+Space) / Shift+Enter: open context menu / More options",
		category=CATEGORY,
	)
	def script_messageMenu(self, gesture):
		fg = self._whatsapp_window()
		if fg is None:
			return self._pass_through(gesture)
		try:
			focus = api.getFocusObject()
		except Exception:
			return self._pass_through(gesture)
		ids = []
		try:
			ids = [str(i).lower() for i in gesture.identifiers]
		except Exception:
			pass
		is_shift_enter = any("shift+enter" in gid or "shift+numpadenter" in gid for gid in ids)
		is_shift_f10 = any("shift+f10" in gid for gid in ids)
		is_apps_key = any("applications" in gid for gid in ids)
		if in_popup_or_dialog(focus):
			return self._pass_through(gesture)
		# Keep Shift+Enter as newline and native Applications/Shift+F10 menu inside edit boxes.
		if (is_shift_enter or is_shift_f10 or is_apps_key) and role_is(focus, *EDIT_ROLES):
			return self._pass_through(gesture)
		chat_row = self._chat_row_from_focus(fg, focus)
		if chat_row is not None:
			self._open_context_menu_for(
				chat_row,
				is_chat=True,
				gesture=gesture,
				allow_shift_f10_fallback=not is_shift_f10,
			)
			return
		container = self._current_container(fg)
		if container is None:
			return self._pass_through(gesture)
		self._open_context_menu_for(
			container,
			is_chat=False,
			gesture=gesture,
			allow_shift_f10_fallback=not is_shift_f10,
		)

	@script(
		description="Ctrl+Space / Ctrl+Shift+Enter: open reaction emoji list for the current message",
		category=CATEGORY,
	)
	def script_reactToMessage(self, gesture):
		fg = self._whatsapp_window()
		if fg is None:
			return self._pass_through(gesture)
		try:
			focus = api.getFocusObject()
		except Exception:
			return self._pass_through(gesture)
		if in_popup_or_dialog(focus):
			return self._pass_through(gesture)
		container = self._current_container(fg)
		if container is None:
			speak_now("No message found.")
			return
		# 1. Direct React button inside the message bubble.
		react_btn = find_button_by_words(container, REACT_WORDS, max_depth=4, cap=300)
		if react_btn is not None:
			self._internal_focus = True
			try:
				react_btn.setFocus()
			except Exception:
				pass
			finally:
				self._internal_focus = False
			try:
				react_btn.doAction()
				speak_now("Opened reactions.")
				return
			except Exception:
				pass
		# 2. Otherwise open message menu and click React non-blockingly.
		menu_btn = find_button_by_words(container, MENU_WORDS, max_depth=4, cap=300)
		if menu_btn is None:
			buttons = collect_controls(container, include_unnamed=True)
			buttons = [b for b in buttons if role_is(b, "BUTTON", "MENUBUTTON", "TOGGLEBUTTON")]
			if buttons:
				menu_btn = buttons[-1]
		if menu_btn is not None:
			self._internal_focus = True
			try:
				menu_btn.setFocus()
			except Exception:
				pass
			finally:
				self._internal_focus = False
			try:
				menu_btn.doAction()
				core.callLater(400, self._delayed_find_and_react, 3)
				return
			except Exception:
				pass
		# 3. Last fallback: WhatsApp Desktop native reaction shortcut.
		self._internal_focus = True
		try:
			container.setFocus()
		except Exception:
			pass
		finally:
			self._internal_focus = False
		if _send_key("control+alt+r"):
			speak_now("Opened reactions shortcut.")
		else:
			speak_now("Reaction option not found.")

	@script(
		description="Shift+Space / Ctrl+Shift+S: select or unselect the current message",
		category=CATEGORY,
	)
	def script_toggleSelectMessage(self, gesture):
		fg = self._whatsapp_window()
		if fg is None:
			return self._pass_through(gesture)
		try:
			focus = api.getFocusObject()
		except Exception:
			return self._pass_through(gesture)
		if role_is(focus, *EDIT_ROLES) or in_popup_or_dialog(focus):
			return self._pass_through(gesture)
		container = self._current_container(fg)
		if container is None:
			speak_now("No message found.")
			return
		# 1. If WhatsApp multi-select mode is already active, toggle this message's checkbox.
		checkbox = find_checkbox(container)
		if checkbox is not None:
			was_checked = is_checked(checkbox)
			self._internal_focus = True
			try:
				checkbox.setFocus()
			except Exception:
				pass
			finally:
				self._internal_focus = False
			try:
				checkbox.doAction()
				speak_now("Message unselected." if was_checked else "Message selected.")
				return
			except Exception:
				self._pass_through(gesture)
				return
		# 2. Direct Select button inside the message, if exposed.
		select_btn = find_select_button(container, max_depth=4, cap=250)
		if select_btn is not None:
			self._internal_focus = True
			try:
				select_btn.setFocus()
			except Exception:
				pass
			finally:
				self._internal_focus = False
			try:
				select_btn.doAction()
				speak_now("Selection mode enabled.")
				return
			except Exception:
				pass
		# 3. Otherwise open message menu and click 'Select' non-blockingly.
		menu_btn = find_button_by_words(container, MENU_WORDS, max_depth=4, cap=300)
		if menu_btn is None:
			buttons = collect_controls(container, include_unnamed=True)
			buttons = [b for b in buttons if role_is(b, "BUTTON", "MENUBUTTON", "TOGGLEBUTTON")]
			if buttons:
				menu_btn = buttons[-1]
		if menu_btn is not None:
			self._internal_focus = True
			try:
				menu_btn.setFocus()
			except Exception:
				pass
			finally:
				self._internal_focus = False
			try:
				menu_btn.doAction()
				core.callLater(400, self._delayed_find_and_select, 3)
				return
			except Exception:
				pass
		# 4. Fallback: open context menu with Shift+F10, then look for Select item.
		self._internal_focus = True
		try:
			container.setFocus()
		except Exception:
			pass
		finally:
			self._internal_focus = False
		if _send_key("shift+f10"):
			core.callLater(400, self._delayed_find_and_select, 3)
		else:
			speak_now("Select option not found.")

	@script(
		description="Tab: move cleanly from chat list to messages to message input box",
		category=CATEGORY,
	)
	def script_smartTab(self, gesture):
		t0 = time.perf_counter()
		try:
			fg = self._whatsapp_window()
			if fg is None:
				return self._pass_through(gesture)
			try:
				focus = api.getFocusObject()
			except Exception:
				return self._pass_through(gesture)
			if role_is(focus, *EDIT_ROLES) or in_popup_or_dialog(focus):
				return self._pass_through(gesture)
			if self._walking() and not is_focusable(self._container):
				if not self._focus_message_field(fg):
					self._pass_through(gesture)
				return
			if self._in_chat_list(fg, focus):
				self._last_chat = focus
				if not self._enter_messages(fg):
					self._pass_through(gesture)
				return
			if self._should_step(fg, allow_slider=True):
				if not self._focus_message_field(fg):
					self._pass_through(gesture)
				return
			self._pass_through(gesture)
		finally:
			self._record_timing("smartTab", (time.perf_counter() - t0) * 1000.0)

	@script(
		description="Shift+Tab: move back from message box to messages, or from messages to chat list",
		category=CATEGORY,
	)
	def script_smartShiftTab(self, gesture):
		t0 = time.perf_counter()
		try:
			fg = self._whatsapp_window()
			if fg is None:
				return self._pass_through(gesture)
			try:
				focus = api.getFocusObject()
			except Exception:
				return self._pass_through(gesture)
			if in_popup_or_dialog(focus):
				return self._pass_through(gesture)
			if role_is(focus, "EDITABLETEXT"):
				if not self._enter_messages(fg):
					self._pass_through(gesture)
				return
			if (self._walking() and not is_focusable(self._container)) or self._should_step(fg, allow_slider=True):
				if not self._go_to_chat_list(fg):
					self._pass_through(gesture)
				return
			self._pass_through(gesture)
		finally:
			self._record_timing("smartShiftTab", (time.perf_counter() - t0) * 1000.0)

	@script(
		description="Escape: close popups normally, or go back to chat list from messages",
		category=CATEGORY,
	)
	def script_smartEscape(self, gesture):
		t0 = time.perf_counter()
		try:
			fg = self._whatsapp_window()
			if fg is None:
				return self._pass_through(gesture)
			try:
				focus = api.getFocusObject()
			except Exception:
				return self._pass_through(gesture)
			if in_popup_or_dialog(focus):
				return self._pass_through(gesture)
			if role_is(focus, *EDIT_ROLES) and not (self._walking() and not is_focusable(self._container)):
				return self._pass_through(gesture)
			if (self._walking() and not is_focusable(self._container)) or self._should_step(fg, allow_slider=True):
				if self._go_to_chat_list(fg):
					return
			self._pass_through(gesture)
		finally:
			self._record_timing("smartEscape", (time.perf_counter() - t0) * 1000.0)

	# ------------------------------------------------------------ shortcut scripts

	@script(
		description="Back to the chat list, focus where you left it (F6 / Alt+1)",
		category=CATEGORY,
	)
	def script_backToChats(self, gesture):
		fg = self._whatsapp_window()
		if fg is None:
			return self._pass_through(gesture)
		self._go_to_chat_list(fg)

	@script(
		description="Previous part of the message, or the previous message (F7)",
		category=CATEGORY,
	)
	def script_previous(self, gesture):
		fg = self._whatsapp_window()
		if fg is None:
			return self._pass_through(gesture)
		if self._in_chat_list(fg):
			speak_now("In chat list. Press Enter to open a chat.")
			return
		self._step(fg, forward=False, cross_message=True)

	@script(
		description="Next part of the message, or the next message (F8 / Alt+2)",
		category=CATEGORY,
	)
	def script_next(self, gesture):
		fg = self._whatsapp_window()
		if fg is None:
			return self._pass_through(gesture)
		if self._in_chat_list(fg):
			self._enter_messages(fg)
			return
		self._step(fg, forward=True, cross_message=True)

	@script(
		description="Act on the part you are on: play, download, open (F9)",
		category=CATEGORY,
	)
	def script_activate(self, gesture):
		fg = self._whatsapp_window()
		if fg is None:
			return self._pass_through(gesture)
		if self._stops and 0 <= self._index < len(self._stops):
			obj = self._stops[self._index]
		else:
			obj = self._current_container(fg)
		if obj is None:
			speak_now("Move to a message with Down Arrow or F8 first.")
			return
		self._activate_obj(obj, gesture=None, open_text_fallback=False)

	@script(
		description="Copy current message text to clipboard when outside edit box (Ctrl+C)",
		category=CATEGORY,
	)
	def script_copyMessageText(self, gesture):
		fg = self._whatsapp_window()
		if fg is None:
			return self._pass_through(gesture)
		try:
			focus = api.getFocusObject()
		except Exception:
			return self._pass_through(gesture)
		if role_is(focus, *EDIT_ROLES) or has_selected_text(focus):
			return self._pass_through(gesture)
		container = self._current_container(fg)
		if container is None:
			return self._pass_through(gesture)
		text = message_text(container, clean_hints=self._silence_hints, clean_phones=self._filter_phones)
		if not text:
			return self._pass_through(gesture)
		try:
			ok = api.copyToClip(text)
		except Exception:
			ok = False
		if ok:
			speak_now("Message text copied.")
		else:
			speak_now("Could not copy message text.")

	@script(
		description="Download and copy the message's file to the clipboard (F10)",
		category=CATEGORY,
	)
	def script_copyFile(self, gesture):
		fg = self._whatsapp_window()
		if fg is None:
			return self._pass_through(gesture)
		container = self._current_container(fg)
		if container is None:
			speak_now("Move to a message first, then press F10.")
			return
		before, folder = snapshot_downloads()
		if not folder:
			speak_now("Downloads folder not found.")
			return
		button = find_button_by_words(container, DOWNLOAD_WORDS)
		if button is not None:
			self._trigger_download(button, before, folder)
			return
		# Look for message menu button and open it without blocking NVDA's main thread.
		menu = find_button_by_words(container, MENU_WORDS, max_depth=4, cap=400)
		if menu is None:
			buttons = collect_controls(container, include_unnamed=True)
			buttons = [b for b in buttons if role_is(b, "BUTTON", "TOGGLEBUTTON", "MENUBUTTON")]
			if buttons:
				menu = buttons[-1]
		if menu is None:
			speak_now("Download button not found. Open the message menu and choose Download, or press F11 for a dump.")
			return
		try:
			menu.setFocus()
			menu.doAction()
		except Exception:
			speak_now("Could not open the message menu.")
			return
		core.callLater(450, self._delayed_find_and_download, before, folder, 3)

	@script(
		description="Go to the message input field (F2 / Alt+D)",
		category=CATEGORY,
	)
	def script_messageField(self, gesture):
		fg = self._whatsapp_window()
		if fg is None:
			return self._pass_through(gesture)
		self._focus_message_field(fg)

	@script(
		description="Expand Read more and read the whole message in a Browse Mode window (F3 / Alt+Enter)",
		category=CATEGORY,
	)
	def script_readMessage(self, gesture):
		fg = self._whatsapp_window()
		if fg is None:
			return self._pass_through(gesture)
		container = self._current_container(fg)
		self._read_or_expand_message(fg, container)

	@script(
		description="Read the whole chat in a Browse Mode window (optional: F4 / Alt+Shift+R)",
		category=CATEGORY,
	)
	def script_readChat(self, gesture):
		fg = self._whatsapp_window()
		if fg is None:
			return self._pass_through(gesture)
		self._open_full_chat_window(fg)

	@script(
		description="Toggle NVDA Browse Mode inside WhatsApp (NVDA+Shift+Space / F5 / Alt+B)",
		category=CATEGORY,
	)
	def script_toggleBrowserMode(self, gesture):
		fg = self._whatsapp_window()
		if fg is None:
			return self._pass_through(gesture)
		try:
			focus = api.getFocusObject()
		except Exception:
			focus = None
		ti = getattr(focus, "treeInterceptor", None) if focus is not None else None
		if ti is None:
			speak_now("Browse Mode is not available in this window. Focus Mode already lets you navigate with Arrows, Enter, Space, and Tab.")
			return
		try:
			ti.passThrough = not bool(ti.passThrough)
			if ti.passThrough:
				speak_now("Focus Mode enabled. Navigate with Arrows, Enter, Space, and Tab.")
			else:
				self._reset()
				speak_now("Browse Mode enabled. Navigate like a standard web page.")
		except Exception:
			speak_now("Press F5 or NVDA+Shift+Space to toggle Browse Mode.")

	@script(
		description="Toggle silencing repetitive WhatsApp usage hints (Ctrl+Shift+H)",
		category=CATEGORY,
	)
	def script_toggleHints(self, gesture):
		self._silence_hints = not self._silence_hints
		if self._silence_hints:
			speak_now("Repetitive usage hints muted.")
		else:
			speak_now("Repetitive usage hints restored.")

	@script(
		description="Open simple help guide in a reading window (Ctrl+F1 / Alt+Shift+H)",
		category=CATEGORY,
	)
	def script_showHelp(self, gesture):
		try:
			ui.browseableMessage(HELP_TEXT, "WhatsApp Focus Walker Help", isHtml=False)
		except Exception:
			speak_now("Could not open the Help window.")

	def _focus_call_control(self, fg, words, label):
		btn = find_control_by_words_roles(fg, words, roles=("BUTTON", "TOGGLEBUTTON", "MENUBUTTON"))
		if btn is None:
			self._say("%s button not found. Open a chat first." % label)
			return
		self._internal_focus = True
		try:
			btn.setFocus()
		except Exception:
			pass
		finally:
			self._internal_focus = False
		self._say("%s button focused. Press Enter to start the call." % label)

	def _open_section(self, fg, section_key, label):
		if section_key == "chats":
			if self._go_to_chat_list(fg, announce_prefix="Chats"):
				return
		words = SECTION_WORDS.get(section_key, ())
		btn = find_control_by_words_roles(fg, words, roles=NAV_CONTROL_ROLES)
		if btn is None:
			self._say("%s section not found." % label)
			return
		self._internal_focus = True
		try:
			btn.setFocus()
		except Exception:
			pass
		finally:
			self._internal_focus = False
		try:
			btn.doAction()
			self._invalidate_cache()
			self._reset()
			self._say("Opened %s." % label)
		except Exception:
			self._say("Focused %s. Press Enter." % label)

	@script(
		description="Read WhatsApp 'Link with phone number' pairing code character-by-character and copy it (F12)",
		category=CATEGORY,
	)
	def script_readLinkCode(self, gesture):
		fg = self._whatsapp_window()
		if fg is None:
			return self._pass_through(gesture)
		code = find_link_code(fg)
		if not code:
			self._say("No WhatsApp phone-link code found on this screen. Open Link with phone number first, then press F12.")
			return
		spoken_code = format_link_code_speech(code)
		copied = False
		try:
			copied = bool(api.copyToClip(code))
		except Exception:
			copied = False
		suffix = " Copied to clipboard." if copied else ""
		self._say("Link code: %s.%s" % (spoken_code, suffix))

	@script(
		description="Read the current open chat title (Alt+T)",
		category=CATEGORY,
	)
	def script_readChatTitle(self, gesture):
		fg = self._whatsapp_window()
		if fg is None:
			return self._pass_through(gesture)
		(msg_node, msg_kids), _chat = self._lists(fg)
		cands = header_candidates(fg, msg_node, msg_kids)
		if cands:
			title = self._clean_label(cands[0])
			self._say("Chat: %s" % title)
			return
		wtitle = clean_window_title(_name(fg))
		if wtitle:
			self._say("Chat: %s" % self._clean_label(wtitle))
			return
		self._say("No open chat title found.")

	@script(
		description="Toggle filtering unsaved international phone numbers from speech (Alt+Shift+P)",
		category=CATEGORY,
	)
	def script_togglePhoneFilter(self, gesture):
		self._filter_phones = not self._filter_phones
		if self._filter_phones:
			self._say("Phone number filter enabled.")
		else:
			self._say("Phone number filter disabled.")

	@script(
		description="Open the last spoken message in a Browse Mode reading window (Alt+Shift+X)",
		category=CATEGORY,
	)
	def script_reviewLastSpoken(self, gesture):
		if not self._last_spoken:
			speak_now("Nothing spoken yet by WhatsApp Focus Walker.")
			return
		try:
			ui.browseableMessage(self._last_spoken, "Last spoken text", isHtml=False)
		except Exception:
			speak_now(self._last_spoken)

	@script(
		description="Focus the Voice Call button in the current chat without dialing (Alt+Shift+C)",
		category=CATEGORY,
	)
	def script_focusVoiceCall(self, gesture):
		fg = self._whatsapp_window()
		if fg is None:
			return self._pass_through(gesture)
		self._focus_call_control(fg, VOICE_CALL_WORDS, "Voice call")

	@script(
		description="Focus the Video Call button in the current chat without dialing (Alt+Shift+V)",
		category=CATEGORY,
	)
	def script_focusVideoCall(self, gesture):
		fg = self._whatsapp_window()
		if fg is None:
			return self._pass_through(gesture)
		self._focus_call_control(fg, VIDEO_CALL_WORDS, "Video call")

	@script(
		description="Jump to Chats (Alt+Shift+1)",
		category=CATEGORY,
	)
	def script_openChatsSection(self, gesture):
		fg = self._whatsapp_window()
		if fg is None:
			return self._pass_through(gesture)
		self._open_section(fg, "chats", "Chats")

	@script(
		description="Jump to Status / Updates (Alt+Shift+2)",
		category=CATEGORY,
	)
	def script_openStatusSection(self, gesture):
		fg = self._whatsapp_window()
		if fg is None:
			return self._pass_through(gesture)
		self._open_section(fg, "status", "Status / Updates")

	@script(
		description="Jump to Communities (Alt+Shift+3)",
		category=CATEGORY,
	)
	def script_openCommunitiesSection(self, gesture):
		fg = self._whatsapp_window()
		if fg is None:
			return self._pass_through(gesture)
		self._open_section(fg, "communities", "Communities")

	@script(
		description="Jump to Channels (Alt+Shift+4)",
		category=CATEGORY,
	)
	def script_openChannelsSection(self, gesture):
		fg = self._whatsapp_window()
		if fg is None:
			return self._pass_through(gesture)
		self._open_section(fg, "channels", "Channels")

	@script(
		description="Jump to Calls (Alt+Shift+5)",
		category=CATEGORY,
	)
	def script_openCallsSection(self, gesture):
		fg = self._whatsapp_window()
		if fg is None:
			return self._pass_through(gesture)
		self._open_section(fg, "calls", "Calls")

	@script(
		description="Jump to Meta AI (Alt+Shift+6)",
		category=CATEGORY,
	)
	def script_openMetaAISection(self, gesture):
		fg = self._whatsapp_window()
		if fg is None:
			return self._pass_through(gesture)
		self._open_section(fg, "meta_ai", "Meta AI")

	@script(
		description="Expand all Read more sections and speak the complete message aloud (Ctrl+R)",
		category=CATEGORY,
	)
	def script_speakCompleteMessage(self, gesture):
		fg = self._whatsapp_window()
		if fg is None:
			return self._pass_through(gesture)
		container = self._current_container(fg)
		self._read_or_expand_message(fg, container, speak_only=True)

	@script(
		description="Repeat the last spoken message aloud (Alt+Shift+L)",
		category=CATEGORY,
	)
	def script_repeatLastSpoken(self, gesture):
		if not self._last_spoken:
			speak_now("Nothing spoken yet by WhatsApp Focus Walker.")
			return
		speak_now(self._last_spoken)

	@script(
		description="Move to the first unread message in the open chat (Alt+3)",
		category=CATEGORY,
	)
	def script_firstUnreadMessage(self, gesture):
		fg = self._whatsapp_window()
		if fg is None:
			return self._pass_through(gesture)
		(_msg, kids), _chat = self._lists(fg, force=True)
		if not kids:
			self._say("No messages found. Open a chat first.")
			return
		target, is_unread = find_first_unread_message(kids)
		if not is_unread or target is None:
			self._say("No unread messages found in this chat.")
			return
		self._start_from(target, at_end=False, prefix="First unread message")

	@script(
		description="Jump to the next unread chat in the chat list (Alt+U)",
		category=CATEGORY,
	)
	def script_nextUnreadChat(self, gesture):
		fg = self._whatsapp_window()
		if fg is None:
			return self._pass_through(gesture)
		_msg, (chat_node, chat_kids) = self._lists(fg, force=True)
		if chat_node is None or not chat_kids:
			self._say("Chat list not found.")
			return
		unread_items = []
		for item in chat_kids:
			combined = (_name(item) + " " + _desc(item)).lower()
			if any(w in combined for w in UNREAD_WORDS):
				unread_items.append(item)
		if not unread_items:
			self._say("No unread chats found.")
			return
		try:
			focus = api.getFocusObject()
		except Exception:
			focus = None
		next_idx = 0
		if focus is not None:
			for i, item in enumerate(unread_items):
				if same_element(item, focus):
					next_idx = (i + 1) % len(unread_items)
					break
		target = unread_items[next_idx]
		self._focus_chat_row_verified(target, announce_prefix="Unread chat")

	@script(
		description="Safely focus the Voice Message / Microphone record button (Alt+M)",
		category=CATEGORY,
	)
	def script_focusRecordVoice(self, gesture):
		fg = self._whatsapp_window()
		if fg is None:
			return self._pass_through(gesture)
		btn = find_control_by_words_roles(fg, RECORD_VOICE_WORDS, roles=("BUTTON", "TOGGLEBUTTON"))
		if btn is None:
			self._say("Voice record button not found. Open a chat first.")
			return
		self._internal_focus = True
		try:
			btn.setFocus()
		except Exception:
			pass
		finally:
			self._internal_focus = False
		self._say("Voice record button focused. Press Enter to start recording.")

	@script(
		description="Close an open audio/video player or dismiss a promo banner (Alt+0)",
		category=CATEGORY,
	)
	def script_closeMediaPlayer(self, gesture):
		fg = self._whatsapp_window()
		if fg is None:
			return self._pass_through(gesture)
		btn = find_control_by_words_roles(fg, CLOSE_PLAYER_WORDS, roles=("BUTTON",))
		if btn is None:
			self._say("No open player or close button found.")
			return
		self._internal_focus = True
		try:
			btn.setFocus()
		except Exception:
			pass
		finally:
			self._internal_focus = False
		try:
			btn.doAction()
			self._say("Closed player.")
		except Exception:
			self._say("Focused close button. Press Enter.")

	# ------------------------------------------------------------ auto-update

	def _maybe_auto_check_updates(self):
		if self._terminated:
			return
		if not get_setting("autoCheckUpdates"):
			return
		state_data = load_update_state()
		last_check = float(state_data.get("last_check") or 0.0)
		if (time.time() - last_check) < UPDATE_CHECK_INTERVAL_SEC:
			return
		self.start_update_check(manual=False)

	def start_update_check(self, manual=False):
		if self._terminated:
			return
		if self._update_thread is not None and self._update_thread.is_alive():
			if manual:
				speak_now("Already checking for updates.")
			return
		if manual:
			speak_now("Checking for WhatsApp Focus Walker updates.")
		self._update_thread = threading.Thread(
			target=self._update_worker,
			args=(manual,),
			daemon=True,
		)
		self._update_thread.start()

	def _update_worker(self, manual=False):
		release = fetch_latest_release()
		if self._terminated:
			return
		state_data = load_update_state()
		state_data["last_check"] = time.time()
		save_update_state(state_data)
		if release is None:
			if manual:
				core.callLater(
					0,
					speak_now,
					"Could not check for updates. Please check your internet connection.",
				)
			return
		remote_ver = release.get("version", "")
		if not is_newer_version(remote_ver, ADDON_VERSION):
			if manual:
				core.callLater(
					0,
					speak_now,
					f"WhatsApp Focus Walker is up to date (version {ADDON_VERSION}).",
				)
			return
		skipped = str(state_data.get("skipped_version") or "").strip()
		if not manual and skipped and skipped == remote_ver:
			return
		core.callLater(0, self._show_update_notification, release)

	def _download_and_open_update(self, release):
		speak_now(f"Downloading WhatsApp Focus Walker {release.get('version', '')}.")

		def _worker():
			path = download_addon_file(
				release.get("download_url", ""),
				asset_name=release.get("asset_name", ""),
			)
			if self._terminated:
				return
			if not path:
				url = release.get("release_url") or GITHUB_RELEASES_PAGE
				try:
					webbrowser.open(url)
				except Exception:
					pass
				core.callLater(
					0,
					speak_now,
					"Direct download failed. Opened the GitHub release page in your browser.",
				)
				return
			opened = False
			try:
				if hasattr(os, "startfile"):
					os.startfile(path)
					opened = True
			except Exception:
				opened = False
			if opened:
				core.callLater(
					0,
					speak_now,
					f"Downloaded {os.path.basename(path)} and opened the NVDA installer. Confirm installation and restart NVDA.",
				)
			else:
				core.callLater(
					0,
					speak_now,
					f"Downloaded update to {path}. Open it in File Explorer to install.",
				)

		threading.Thread(target=_worker, daemon=True).start()

	def _show_update_notification(self, release):
		if self._terminated or self._update_dialog_open:
			return
		ver = release.get("version", "new version")
		notes = release.get("notes") or "See the GitHub release page for full release notes."
		release_url = release.get("release_url") or GITHUB_RELEASES_PAGE
		has_direct = bool(release.get("asset_name")) and str(release.get("download_url", "")).lower().endswith(".nvda-addon")
		speak_now(f"Update available for WhatsApp Focus Walker: {ver}. You have {ADDON_VERSION}.")

		if wx is None or gui is None:
			msg = (
				f"WhatsApp Focus Walker update available!\n\n"
				f"Installed version: {ADDON_VERSION}\n"
				f"New version: {ver}\n"
				f"Download link: {release.get('download_url') or release_url}\n"
				f"Release page: {release_url}\n\n"
				f"{notes}"
			)
			try:
				ui.browseableMessage(msg, f"WhatsApp Focus Walker Update ({ver})", isHtml=False)
			except Exception:
				speak_now(msg)
			return

		self._update_dialog_open = True
		try:
			parent = getattr(gui, "mainFrame", None)
			dlg = wx.Dialog(parent, title=f"WhatsApp Focus Walker Update Available ({ver})")
			sizer = wx.BoxSizer(wx.VERTICAL)
			intro = wx.StaticText(
				dlg,
				label=(
					f"A new version of WhatsApp Focus Walker is available.\n\n"
					f"Installed version: {ADDON_VERSION}\n"
					f"New version: {ver}\n\n"
					f"What's new:"
				),
			)
			sizer.Add(intro, 0, wx.ALL | wx.EXPAND, 12)
			notes_ctrl = wx.TextCtrl(
				dlg,
				value=notes,
				style=wx.TE_MULTILINE | wx.TE_READONLY | wx.TE_RICH2,
				size=(520, 200),
			)
			sizer.Add(notes_ctrl, 1, wx.LEFT | wx.RIGHT | wx.BOTTOM | wx.EXPAND, 12)

			btn_row = wx.BoxSizer(wx.HORIZONTAL)
			dl_label = "&Download && Install" if has_direct else "&Open Download Page"
			btn_download = wx.Button(dlg, wx.ID_YES, dl_label)
			btn_download.SetDefault()
			btn_page = wx.Button(dlg, wx.ID_ANY, "Open &Release Page")
			btn_skip = wx.Button(dlg, wx.ID_NO, "&Skip This Version")
			btn_later = wx.Button(dlg, wx.ID_CANCEL, "&Later")
			btn_row.Add(btn_download, 0, wx.RIGHT, 6)
			btn_row.Add(btn_page, 0, wx.RIGHT, 6)
			btn_row.Add(btn_skip, 0, wx.RIGHT, 6)
			btn_row.Add(btn_later, 0)
			sizer.Add(btn_row, 0, wx.ALL | wx.ALIGN_RIGHT, 12)
			dlg.SetSizerAndFit(sizer)
			dlg.CentreOnScreen()

			def _on_download(evt):
				dlg.EndModal(wx.ID_YES)

			def _on_page(evt):
				try:
					webbrowser.open(release_url)
				except Exception:
					pass

			def _on_skip(evt):
				dlg.EndModal(wx.ID_NO)

			btn_download.Bind(wx.EVT_BUTTON, _on_download)
			btn_page.Bind(wx.EVT_BUTTON, _on_page)
			btn_skip.Bind(wx.EVT_BUTTON, _on_skip)

			try:
				gui.mainFrame.prePopup()
			except Exception:
				pass
			try:
				choice = dlg.ShowModal()
			finally:
				try:
					gui.mainFrame.postPopup()
				except Exception:
					pass
				dlg.Destroy()

			if choice == wx.ID_YES:
				if has_direct:
					self._download_and_open_update(release)
				else:
					try:
						webbrowser.open(release_url)
					except Exception:
						pass
			elif choice == wx.ID_NO:
				data = load_update_state()
				data["skipped_version"] = ver
				save_update_state(data)
				speak_now(f"Skipped version {ver}. You can check again anytime from NVDA Tools menu or Alt+Shift+U.")
		except Exception:
			pass
		finally:
			self._update_dialog_open = False

	@script(
		description="Check GitHub for a newer WhatsApp Focus Walker update (Alt+Shift+U)",
		category=CATEGORY,
	)
	def script_checkForUpdates(self, gesture):
		self.start_update_check(manual=True)

	@script(
		description="Say where you are (F1)",
		category=CATEGORY,
	)
	def script_whereAmI(self, gesture):
		fg = self._whatsapp_window()
		if fg is None:
			return self._pass_through(gesture)
		parts = []
		title = _name(fg)
		if title:
			parts.append(title)
		if gesture_is_browse_mode():
			parts.append("Browser Mode (Browse Mode)")
		elif self._in_chat_list(fg):
			parts.append("chat list")
			try:
				focus = api.getFocusObject()
				name = _name(focus)
				if self._silence_hints and name:
					name = strip_usage_hints(name)
				if name:
					parts.append(name)
			except Exception:
				pass
		elif self._stops and 0 <= self._index < len(self._stops):
			parts.append("%d of %d" % (self._index + 1, len(self._stops)))
			parts.append(
				describe_control_label(self._stops[self._index], controls=self._stops[1:])
				if role_is(self._stops[self._index], *CONTROL_ROLES)
				else strip_usage_hints(_name(self._stops[self._index]))
			)
		else:
			container = self._current_container(fg)
			if container is not None:
				parts.append("message")
				n = _name(container)
				parts.append(strip_usage_hints(n) if self._silence_hints else n)
		link_code = find_link_code(fg)
		if link_code:
			parts.append("Link code visible: %s. Press F12 to repeat and copy" % format_link_code_speech(link_code))
		self._say(", ".join(p for p in parts if p) or "WhatsApp")

	@script(
		description="Write a diagnostic dump to Documents (F11)",
		category=CATEGORY,
	)
	def script_dump(self, gesture):
		fg = self._whatsapp_window()
		lines = []
		lines.append(f"WhatsApp Focus Walker {ADDON_VERSION} diagnostic dump")
		lines.append("NVDA: %s" % (getattr(buildVersion, "version", "unknown") if buildVersion else "unknown"))
		lines.append("Time: %s" % time.strftime("%Y-%m-%d %H:%M:%S"))
		lines.append("Browse Mode active: %s" % gesture_is_browse_mode())
		lines.append("Phone filter active: %s" % self._filter_phones)
		lines.append("Settings: onOpenAction=%s autoCheckUpdates=%s showAllChats=%s" % (
			get_setting("onOpenAction"),
			get_setting("autoCheckUpdates"),
			get_setting("showAllChats"),
		))
		lines.append("List cache: hits=%d misses=%d last_scan_ms=%.2f" % (
			self._cache_hits,
			self._cache_misses,
			self._last_lists_scan_ms,
		))
		link_code = find_link_code(fg) if fg is not None else ""
		lines.append("Phone-link code detected: %s" % bool(link_code))
		if fg is None:
			lines.append("Foreground window is not WhatsApp Desktop.")
		else:
			lines.append("Window: %s" % _name(fg))
			lines.append("App module: %s" % _app_name(fg))
		try:
			focus = api.getFocusObject()
		except Exception:
			focus = None
		lines.append("Focus app module: %s" % _app_name(focus))
		lines.append("Chat row detected: %s" % (self._chat_row_from_focus(fg, focus) is not None if fg is not None else False))
		lines.append("")
		lines.append("== Key & scan timings (ms) ==")
		if self._timings:
			for ts, label, elapsed_ms, cache_hit in self._timings:
				hit_txt = "" if cache_hit is None else (" cache_hit=%s" % cache_hit)
				lines.append("%s %-16s %6.2f ms%s" % (ts, label, elapsed_ms, hit_txt))
		else:
			lines.append("(none recorded yet)")
		lines.append("")
		lines.append("== Focus chain ==")
		cur = focus
		for _ in range(12):
			if cur is None:
				break
			lines.append(self._describe(cur))
			cur = _parent(cur)
		lines.append("")
		lines.append("== Focus subtree ==")
		lines.extend(self._dump_tree(focus, 0, 5))
		lines.append("")
		lines.append("== Lists found ==")
		if fg is not None:
			for node, kids in find_lists(fg):
				lines.append("%s children=%d avg=%0.1f" % (self._describe(node), len(kids), avg_name_len(kids)))
				for k in kids[:6]:
					lines.append("    - %s" % self._describe(k))
		lines.append("")
		lines.append("== Message container guess ==")
		container = find_message_container(focus)
		lines.append(self._describe(container) if container is not None else "none")
		dump_text = "\n".join(lines)
		if link_code:
			dump_text = dump_text.replace(link_code, "[REDACTED-CODE]")
			dump_text = dump_text.replace(link_code.replace("-", ""), "[REDACTED-CODE]")
		path = self._write_dump(dump_text)
		if path:
			speak_now("Diagnostic dump saved to: %s" % path)
		else:
			speak_now("Could not write the diagnostic dump.")

	def _describe(self, obj):
		if obj is None:
			return "None"
		cls = ""
		try:
			cls = obj.windowClassName or ""
		except Exception:
			pass
		return "role=%s name=%r value=%r class=%r app=%r" % (
			role_text(obj),
			_name(obj)[:200],
			_value(obj)[:80],
			cls,
			_app_name(obj),
		)

	def _dump_tree(self, obj, depth, max_depth):
		out = []
		if obj is None or depth > max_depth:
			return out
		out.append("%s%s" % ("  " * depth, self._describe(obj)))
		for c in _children(obj)[:40]:
			out.extend(self._dump_tree(c, depth + 1, max_depth))
		return out

	def _write_dump(self, text):
		candidates = []
		try:
			candidates.append(os.path.join(os.path.expanduser("~"), "Documents"))
		except Exception:
			pass
		try:
			candidates.append(os.environ.get("TEMP") or "")
		except Exception:
			pass
		for folder in candidates:
			if not folder or not os.path.isdir(folder):
				continue
			path = os.path.join(folder, "whatsapp-focus-dump.txt")
			try:
				with open(path, "w", encoding="utf-8") as f:
					f.write(text)
				return path
			except Exception:
				continue
		return None

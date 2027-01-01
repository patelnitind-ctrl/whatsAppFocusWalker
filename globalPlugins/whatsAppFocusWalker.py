# -*- coding: utf-8 -*-
# WhatsApp Focus Walker - NVDA add-on for WhatsApp Desktop
# Copyright (C) 2026 Nitin Bhai Patel
#
# This program is free software; you can redistribute it and/or modify
# it under the terms of the GNU General Public License version 2 as
# published by the Free Software Foundation.
#
# This program is distributed in the hope that it will be useful,
# but WITHOUT ANY WARRANTY; without even the implied warranty of
# MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the
# GNU General Public License for more details.
#
# You should have received a copy of the GNU General Public License
# along with this program; if not, see <https://www.gnu.org/licenses/>.

"""WhatsApp Focus Walker 0.9.16 - an NVDA add-on for WhatsApp Desktop.

Simple, fast, non-intrusive navigation using Arrow keys, Tab, Enter, Space, and Escape:
- Chat list: Down / Up / Left / Right Arrows and Enter pass straight through to
  WhatsApp Desktop so every chat (read and unread, including older scrolled-out chats)
  stays visible and reachable without triggering WhatsApp's unread filter or "Open context menu".
- Editable fields (compose box, search box, any EDITABLETEXT or DOCUMENT focus):
  _pass_through hands keys on via nextHandler() when available (gesture.send() fallback)
  so NVDA caret movement and character echo work normally.
- Message area (only when focus is verifiably inside the open chat's message list):
  Down / Up / Right / Left Arrows step through message parts (text, Play, Download,
  slider, menu, checkbox) and move to the next / previous message.
- Enter: passes through unchanged everywhere (chat list, messages, message box).
  Use F3 or Alt+Enter to expand Read more and open the full message in a reading window.
- F2 / Alt+D: jump straight to the message input box.
- Tab / Shift+Tab: move between Chat List, Messages, and Message Box.
- Applications key / Shift+F10 / Insert+Space (NVDA+Space) / Shift+Enter: open
  context menu / More Options (stays normal inside edit boxes and dialogs).
- Ctrl+Space / Ctrl+Shift+Enter: open Reactions list for the current message.
- Shift+Space / Ctrl+Shift+S: Select or Unselect the current message.
- Escape: close menus/dialogs, or go back to Chat List from messages.
- NVDA Menu > Preferences > Settings > WhatsApp Focus Walker:
  - When WhatsApp opens (also after opening a chat): Do nothing (default),
    Focus the message edit box, Open the full chat, or Open the chat at the
    first unread message.
  - Automatically check for updates (on by default; checks on NVDA startup and
    when WhatsApp opens with a 2-minute safety gap, retries transient network
    errors up to 3 total attempts, and notifies each version once, plus
    "Check for updates now" button, Alt+Shift+U, and NVDA+Ctrl+Shift+U).
  - Show all chats in the chat list (on by default; never filters, hides, or reorders chats).
  - Cache lifetime (seconds): default 5 (range 1-120), applied immediately on save.
  - Optional features (ALL default OFF): announce when a chat is closed, call
    shortcuts (Ctrl+Alt+A accept / Ctrl+Alt+D decline with customizable button names),
    announce total unread chats, read photo album captions, arrow-only chat filter,
    and Store build support (experimental).
- NVDA Menu > Tools > WhatsApp Focus Walker submenu: launch or force close
  WhatsApp Stable / Beta (with confirmation before closing).
- F11 writes structure-only whatsapp-focus-dump.txt and (on a background thread)
  whatsapp-focus-dump-store.txt — no names, descriptions, values, message text,
  or contact names, so both files are safe to share.

Zero interference in any other app (Chrome, Edge, Notepad, Explorer, etc.).
"""

from collections import deque
import ctypes
import ctypes.wintypes as wt
import json
import os
import platform
import re
import threading
import time
import urllib.error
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
	import addonHandler
except Exception:  # pragma: no cover
	addonHandler = None

if addonHandler is not None:
	try:
		addonHandler.initTranslation()
	except Exception:
		pass
if "_" not in globals():
	def _(text):
		return text

try:
	import wx
except Exception:  # pragma: no cover
	wx = None

try:
	from logHandler import log
except Exception:  # pragma: no cover
	log = None

# Translators: Category name shown in NVDA Input Gestures and Settings dialogs.
CATEGORY = _("WhatsApp Focus Walker")
ADDON_VERSION = "0.9.16"
CONFIG_SECTION = "whatsAppFocusWalker"
CACHE_TTL_DEFAULT = 5
CACHE_TTL_MIN = 1
CACHE_TTL_MAX = 120
CALL_ACCEPT_DEFAULT = "Accept, Answer"
CALL_DECLINE_DEFAULT = "Decline, Reject"
UNREAD_ANNOUNCE_GAP_SEC = 2.0
STORE_SCAN_MAX_DEPTH = 15
STORE_SCAN_NODE_CAP = 6000
STORE_LOOKUP_MAX_DEPTH = 15
STORE_LOOKUP_NODE_CAP = 3000
STORE_CONTAINER_ROLES = ("DOCUMENT",)
STORE_CONTAINER_CLASS_HINTS = (
	"webview2",
	"desktopchildsitebridge",
	"chrome_renderwidgethosthwnd",
	"chrome_widgetwin",
)
LABEL_DESCENDANT_ROLES = ("STATICTEXT", "TEXT", "GRAPHIC", "LINK")
SECTION_ORDER = ("chats", "status", "communities", "channels", "calls", "meta_ai")
WHATSAPP_STABLE_PREFIX = "5319275A.WhatsAppDesktop"
WHATSAPP_STABLE_AUMID = "5319275A.WhatsAppDesktop_cv1g1gvanyjgm!App"
WHATSAPP_BETA_PREFIX = "5319275A.51895FA4EA97F"
WHATSAPP_BETA_AUMID = "5319275A.51895FA4EA97F_cv1g1gvanyjgm!App"
OPEN_ACTION_CHOICES = (
	# Translators: Option label in settings for doing nothing when WhatsApp or a chat opens.
	("do_nothing", _("Do nothing")),
	# Translators: Option label in settings for focusing the message edit box when WhatsApp or a chat opens.
	("focus_edit", _("Focus the message edit box")),
	# Translators: Option label in settings for opening the full chat reading window when WhatsApp or a chat opens.
	("open_chat", _("Open the full chat")),
	# Translators: Option label in settings for opening a chat at the first unread message.
	("first_unread", _("Open the chat at the first unread message")),
)
OPEN_ACTION_VALUES = tuple(k for k, _label in OPEN_ACTION_CHOICES)
CHAT_FILTER_CHOICES = (
	# Translators: Chat filter mode label showing all chats during arrow navigation.
	("all", _("All chats")),
	# Translators: Chat filter mode label showing only private chats during arrow navigation.
	("private", _("Private chats only")),
	# Translators: Chat filter mode label showing only group chats during arrow navigation.
	("groups", _("Groups only")),
	# Translators: Chat filter mode label showing only channels during arrow navigation.
	("channels", _("Channels only")),
	# Translators: Chat filter mode label showing only unread chats during arrow navigation.
	("unread", _("Unread only")),
)
CHAT_FILTER_VALUES = tuple(k for k, _label in CHAT_FILTER_CHOICES)
CHAT_FILTER_LABELS = dict(CHAT_FILTER_CHOICES)
_BOOL_SETTINGS = (
	"autoCheckUpdates",
	"showAllChats",
	"announceChatClosed",
	"callShortcuts",
	"announceUnreadCount",
	"readAlbumCaptions",
	"chatFilterEnabled",
	"storeBuildSupport",
)
CONF_SPEC = {
	"onOpenAction": "option('do_nothing', 'focus_edit', 'open_chat', 'first_unread', default='do_nothing')",
	"autoCheckUpdates": "boolean(default=True)",
	"showAllChats": "boolean(default=True)",
	"cacheTtlSeconds": f"integer(min={CACHE_TTL_MIN}, max={CACHE_TTL_MAX}, default={CACHE_TTL_DEFAULT})",
	"announceChatClosed": "boolean(default=False)",
	"callShortcuts": "boolean(default=False)",
	"callAcceptWords": f"string(default='{CALL_ACCEPT_DEFAULT}')",
	"callDeclineWords": f"string(default='{CALL_DECLINE_DEFAULT}')",
	"announceUnreadCount": "boolean(default=False)",
	"readAlbumCaptions": "boolean(default=False)",
	"chatFilterEnabled": "boolean(default=False)",
	"chatFilterMode": "option('all', 'private', 'groups', 'channels', 'unread', default='all')",
	"storeBuildSupport": "boolean(default=False)",
}
DEFAULT_SETTINGS = {
	"onOpenAction": "do_nothing",
	"autoCheckUpdates": True,
	"showAllChats": True,
	"cacheTtlSeconds": CACHE_TTL_DEFAULT,
	"announceChatClosed": False,
	"callShortcuts": False,
	"callAcceptWords": CALL_ACCEPT_DEFAULT,
	"callDeclineWords": CALL_DECLINE_DEFAULT,
	"announceUnreadCount": False,
	"readAlbumCaptions": False,
	"chatFilterEnabled": False,
	"chatFilterMode": "all",
	"storeBuildSupport": False,
}

GITHUB_REPO = "patelnitind-ctrl/whatsAppFocusWalker"
GITHUB_RELEASES_API = f"https://api.github.com/repos/{GITHUB_REPO}/releases?per_page=10"
GITHUB_LATEST_RELEASE_API = f"https://api.github.com/repos/{GITHUB_REPO}/releases/latest"
GITHUB_RELEASES_PAGE = f"https://github.com/{GITHUB_REPO}/releases"
UPDATE_SAFETY_GAP_SEC = 120
UPDATE_RETRY_DELAY_MS = 120 * 1000
UPDATE_MAX_ATTEMPTS = 3
UPDATE_STARTUP_DELAY_MS = 20000
UPDATE_DIALOG_DELAY_MS = 500
UPDATE_HTTP_TIMEOUT_SEC = 8


def clamp_cache_ttl(value):
	"""Parse and clamp cache lifetime (seconds) to [CACHE_TTL_MIN, CACHE_TTL_MAX]."""
	try:
		if isinstance(value, bool):
			return CACHE_TTL_DEFAULT
		num = int(round(float(str(value).strip())))
	except Exception:
		return CACHE_TTL_DEFAULT
	if num < CACHE_TTL_MIN:
		return CACHE_TTL_MIN
	if num > CACHE_TTL_MAX:
		return CACHE_TTL_MAX
	return num


def _parse_word_list(raw, fallback=""):
	"""Split a comma-separated string into lowercase stripped words."""
	text = str(raw if raw is not None else "").strip()
	if not text:
		text = str(fallback or "")
	return tuple(p.strip().lower() for p in text.split(",") if p.strip())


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
	if key == "chatFilterMode":
		return val if val in CHAT_FILTER_VALUES else "all"
	if key == "cacheTtlSeconds":
		return clamp_cache_ttl(val)
	if key in ("callAcceptWords", "callDeclineWords"):
		text = str(val if val is not None else "").strip()
		return text if text else default
	if key in _BOOL_SETTINGS:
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
	if key == "chatFilterMode" and value not in CHAT_FILTER_VALUES:
		value = "all"
	if key == "cacheTtlSeconds":
		value = clamp_cache_ttl(value)
	if key in ("callAcceptWords", "callDeclineWords"):
		text = str(value if value is not None else "").strip()
		value = text if text else DEFAULT_SETTINGS[key]
	if key in _BOOL_SETTINGS:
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
ROW_ROLES = ("ROW", "DATAITEM", "DATA_ITEM", "LISTITEM", "TREEVIEWITEM")
MESSAGE_ROLES = (
	"LISTITEM", "ROW", "DATAITEM", "DATA_ITEM",
	"GROUPING", "GROUP", "TABLECELL", "TABLE_CELL", "TREEVIEWITEM",
)
CONTAINER_WRAPPER_ROLES = ("SECTION", "GROUPING", "GROUP", "PANE", "WINDOW", "CUSTOM", "REGION", "UNKNOWN")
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

# Translators: Full Quick Help guide shown in a Browse Mode reading window when pressing Ctrl+F1 or Alt+Shift+H.
HELP_TEXT = _("""WhatsApp Focus Walker 0.9.16 - Quick Help Guide

=== Simple Controls (no shortcuts required) ===
- Down / Up / Left / Right Arrow:
    In chat list: pass straight through to WhatsApp so every chat (read and unread, including older scrolled-out chats) stays visible and reachable. Never triggers the unread filter or "Open context menu".
    In text boxes (compose box, search box, any editable field or document focus): handed on via nextHandler() so NVDA caret movement and character echo work normally.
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
  - When WhatsApp opens (also after opening a chat): Do nothing (default), Focus the message edit box, Open the full chat, or Open the chat at the first unread message.
  - Automatically check for updates: On by default (checks GitHub on NVDA startup and when WhatsApp opens with a 2-minute safety gap, retries transient network errors up to 3 attempts, and notifies each version once).
  - Check for updates now button: matches Alt+Shift+U, NVDA+Ctrl+Shift+U, and the NVDA Tools menu entry.
  - Show all chats in the chat list: On by default (never filters, hides, or reorders chats).
  - Cache lifetime (seconds): Default 5 (range 1 to 120), applied immediately on save with no restart. The cache remembers the window's structure, and that structure changes when a chat opens or the window changes, so a longer value makes keys faster but leaves the add-on acting on stale structure. When expired, keys serve the previous entry immediately while refreshing in the background.
  - Announce when a chat is closed: Off by default. Says "Chat is now closed" when Escape closes a private chat, group, channel, or community (never on popups/menus).
  - Call shortcuts: Off by default. Enables Ctrl+Alt+A (accept) and Ctrl+Alt+D (decline) using customizable button names (default: Accept, Answer / Decline, Reject).
  - Announce total unread chats: Off by default. Announces changes in the chat list header's unread count (at most once every 2 seconds).
  - Read album captions: Off by default. Prefixes photo album captions with "Caption:".
  - Chat filter (arrow navigation only): Off by default. When enabled, Down/Up skip non-matching chats (All chats, Private chats only, Groups only, Channels only, Unread only) without changing or hiding anything in WhatsApp's own list. Works alongside Alt+Shift+P.
  - Store build support (experimental): Off by default. Adds fallback detection for the Microsoft Store WhatsApp Desktop build (deeper WebView2/DesktopChildSiteBridge scan, structural non-LIST containers, descendant label lookup, six-item rail position fallback with spoken notice, tree-order message/chat fallback when rects/text are missing, and a one-time Browse Mode hint telling you F5 switches mode).
- F11 writes structure-only whatsapp-focus-dump.txt and (in the background) whatsapp-focus-dump-store.txt next to it — no names, descriptions, values, message text, or contact names, so both are safe to share.
- NVDA Menu -> Tools -> WhatsApp Focus Walker submenu:
  - Launch WhatsApp (Stable) / Launch WhatsApp Beta
  - Force close WhatsApp (Stable) / Force close WhatsApp (Beta) (asks for confirmation first)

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
- F9: Act on the focused control or voice message Play button (verifies playback started before saying Playing).
- F10: Download the message file and copy the file itself to the clipboard (paste with Ctrl+V).
- Ctrl+C: Copy the current message text to the clipboard (outside edit box with no selection).
- Ctrl+Shift+Enter: Open Reactions picker (alias for Ctrl+Space).
- Ctrl+Shift+S: Select or Unselect message (alias for Shift+Space).
- Ctrl+Shift+H: Toggle silencing repetitive WhatsApp usage hints.
- Ctrl+F1 / Alt+Shift+H: Open this Help window.
- F11: Write structure-only diagnostic dumps to Documents\\whatsapp-focus-dump.txt and Documents\\whatsapp-focus-dump-store.txt (no message text or contact names — safe to share).

Press Escape to close this window.""")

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
	"kb:nvda+control+shift+u": "checkForUpdates",
	"kb:control+alt+a": "acceptCall",
	"kb:control+alt+d": "declineCall",
	"kb:control+shift+h": "toggleHints",
	"kb:control+f1": "showHelp",
	"kb:alt+shift+h": "showHelp",
}

_ACTIVE_CALL_BUTTON_WORDS = (
	"end call",
	"leave call",
	"hang up",
	"mute microphone",
	"unmute microphone",
	"कॉल समाप्त",
	"कॉल काट",
)
_CHAT_GROUP_WORDS = ("group", "community", "समूह", "समुदाय", "ગ્રુપ", "સમુદાય", "grupo", "groupe", "gruppe")
_CHAT_CHANNEL_WORDS = ("channel", "followers", "चैनल", "ચેનલ", "canal", "chaîne", "kanal")
_ALBUM_CUE_WORDS = ("album", "media group", "एल्बम", "આલ્બમ")
_ALBUM_COUNT_RE = re.compile(r"\b\d+\s+(?:photos?|videos?|images?|media)\b", re.IGNORECASE)
_TIMESTAMP_ONLY_RE = re.compile(
	r"^(?:\d{1,2}:\d{2}(?:\s*[ap]\.?m\.?)?|yesterday|today|\d{1,2}[/-]\d{1,2}(?:[/-]\d{2,4})?)$",
	re.IGNORECASE,
)
_UNREAD_HEADER_RE = re.compile(r"\b(\d+)\s+unread\b|\bunread\s*[:\-]?\s*(\d+)\b", re.IGNORECASE)
_PARENS_COUNT_RE = re.compile(r"\((\d+)\)")


def _parse_unread_chat_count(text):
	"""Extract an integer unread chat count from a chat-list header label, or None."""
	t = (text or "").strip()
	if not t:
		return None
	m = _UNREAD_HEADER_RE.search(t)
	if m:
		val = m.group(1) or m.group(2)
		try:
			return int(val)
		except Exception:
			return None
	low = t.lower()
	if any(w in low for w in ("chats", "चैट", "ચેટ", "unread", "अपठित", "અપઠિત")):
		m2 = _PARENS_COUNT_RE.search(t)
		if m2:
			try:
				return int(m2.group(1))
			except Exception:
				return None
	return None


def matches_chat_filter(row, mode):
	"""Return True if a chat row matches the optional arrow-navigation filter mode."""
	if row is None or not mode or mode == "all":
		return True
	combined = (_name(row) + " " + _desc(row)).lower().strip()
	if not combined:
		return False
	if mode == "unread":
		return any(w in combined for w in UNREAD_WORDS)
	is_channel = any(w in combined for w in _CHAT_CHANNEL_WORDS)
	is_group = (not is_channel) and (
		any(w in combined for w in _CHAT_GROUP_WORDS)
		or ", ~" in combined
		or ": ~" in combined
	)
	if mode == "channels":
		return is_channel
	if mode == "groups":
		return is_group
	if mode == "private":
		return not is_channel and not is_group
	return True


def _whatsapp_variant_info(variant):
	if str(variant).lower() == "beta":
		return (WHATSAPP_BETA_PREFIX, WHATSAPP_BETA_AUMID, "Beta")
	return (WHATSAPP_STABLE_PREFIX, WHATSAPP_STABLE_AUMID, "Stable")


def is_whatsapp_package_installed(variant):
	"""Check whether the requested Microsoft Store WhatsApp package appears installed."""
	prefix, _aumid, _label = _whatsapp_variant_info(variant)
	local_app = os.environ.get("LOCALAPPDATA", "")
	if not local_app:
		return True
	pkg_dir = os.path.join(local_app, "Packages")
	if not os.path.isdir(pkg_dir):
		return True
	try:
		low_prefix = prefix.lower()
		for entry in os.listdir(pkg_dir):
			if entry.lower().startswith(low_prefix):
				return True
		return False
	except Exception:
		return True


def launch_whatsapp_variant(variant):
	"""Launch WhatsApp Stable or Beta via os.startfile without modifying registry/system."""
	_prefix, aumid, label = _whatsapp_variant_info(variant)
	if not is_whatsapp_package_installed(variant):
		return (False, "not_installed", label)
	if not hasattr(os, "startfile"):
		return (False, "unsupported", label)
	try:
		os.startfile(f"shell:AppsFolder\\{aumid}")
		return (True, "launched", label)
	except FileNotFoundError:
		return (False, "not_installed", label)
	except OSError:
		return (False, "not_installed", label)
	except Exception:
		return (False, "error", label)


def _find_whatsapp_pids_for_prefix(prefix):
	"""Find running WhatsApp process IDs matching the given Store package prefix via ctypes."""
	if os.name != "nt":
		return []
	TH32CS_SNAPPROCESS = 0x00000002
	PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
	PROCESS_TERMINATE = 0x0001
	INVALID_HANDLE_VALUE = ctypes.c_void_p(-1).value
	MAX_PATH = 260

	class PROCESSENTRY32W(ctypes.Structure):
		_fields_ = [
			("dwSize", wt.DWORD),
			("cntUsage", wt.DWORD),
			("th32ProcessID", wt.DWORD),
			("th32DefaultHeapID", ctypes.c_size_t),
			("th32ModuleID", wt.DWORD),
			("cntThreads", wt.DWORD),
			("th32ParentProcessID", wt.DWORD),
			("pcPriClassBase", ctypes.c_long),
			("dwFlags", wt.DWORD),
			("szExeFile", wt.WCHAR * MAX_PATH),
		]

	kernel32 = ctypes.windll.kernel32
	snap = kernel32.CreateToolhelp32Snapshot(TH32CS_SNAPPROCESS, 0)
	if not snap or snap == INVALID_HANDLE_VALUE:
		return []
	pids = []
	low_prefix = prefix.lower()
	try:
		entry = PROCESSENTRY32W()
		entry.dwSize = ctypes.sizeof(PROCESSENTRY32W)
		ok = kernel32.Process32FirstW(snap, ctypes.byref(entry))
		while ok:
			exe = (entry.szExeFile or "").lower()
			if exe in ("whatsapp.exe", "whatsapp.root.exe"):
				pid = int(entry.th32ProcessID)
				proc = kernel32.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION | PROCESS_TERMINATE, False, pid)
				if proc:
					try:
						buf = ctypes.create_unicode_buffer(1024)
						size = wt.DWORD(len(buf))
						if kernel32.QueryFullProcessImageNameW(proc, 0, buf, ctypes.byref(size)):
							img = (buf.value or "").lower()
							if low_prefix in img:
								pids.append(pid)
					finally:
						kernel32.CloseHandle(proc)
			ok = kernel32.Process32NextW(snap, ctypes.byref(entry))
	finally:
		kernel32.CloseHandle(snap)
	return pids


def force_close_whatsapp_variant(variant):
	"""Force close running processes for WhatsApp Stable or Beta via ctypes."""
	prefix, _aumid, label = _whatsapp_variant_info(variant)
	if os.name != "nt":
		return (0, "unsupported", label)
	PROCESS_TERMINATE = 0x0001
	try:
		pids = _find_whatsapp_pids_for_prefix(prefix)
		if not pids:
			status = "not_installed" if not is_whatsapp_package_installed(variant) else "not_running"
			return (0, status, label)
		closed = 0
		kernel32 = ctypes.windll.kernel32
		for pid in pids:
			proc = kernel32.OpenProcess(PROCESS_TERMINATE, False, int(pid))
			if not proc:
				continue
			try:
				if kernel32.TerminateProcess(proc, 1):
					closed += 1
			finally:
				kernel32.CloseHandle(proc)
		return (closed, "closed" if closed > 0 else "error", label)
	except Exception:
		return (0, "error", label)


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


_key_memo = None  # Active dict during a single key press to avoid repeated UIA reads.


class _KeyMemoScope:
	"""Memoise element_key/_runtime_id by object id for the length of one key press."""

	def __enter__(self):
		global _key_memo
		self._prev = _key_memo
		if _key_memo is None:
			_key_memo = {}
		return self

	def __exit__(self, *exc):
		global _key_memo
		_key_memo = self._prev
		return False


def _runtime_id(obj):
	"""Return UIA RuntimeId as a tuple if available (memoised within a key press)."""
	if obj is None:
		return None
	memo = _key_memo
	mkey = ("rid", id(obj)) if memo is not None else None
	if memo is not None:
		cached = memo.get(mkey)
		if cached is not None and cached[0] is obj:
			return cached[1]
	rid_tuple = None
	try:
		uia = getattr(obj, "UIAElement", None)
		if uia is not None:
			raw = uia.GetRuntimeId()
			if raw:
				rid_tuple = tuple(raw)
	except Exception:
		rid_tuple = None
	if memo is not None:
		memo[mkey] = (obj, rid_tuple)
	return rid_tuple


def element_key(obj):
	"""Stable identity key across distinct Python/COM wrappers for the same UIA node."""
	if obj is None:
		return None
	memo = _key_memo
	mkey = ("ekey", id(obj)) if memo is not None else None
	if memo is not None:
		cached = memo.get(mkey)
		if cached is not None and cached[0] is obj:
			return cached[1]
	rid_tuple = _runtime_id(obj)
	if rid_tuple is not None:
		key = ("rid", rid_tuple)
	else:
		try:
			r = obj.role
		except Exception:
			r = None
		key = ("geom", r, _name(obj), _desc(obj), _location(obj))
	if memo is not None:
		memo[mkey] = (obj, key)
	return key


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


def best_node_label(node, max_depth=3, cap=25):
	"""Return best label: name, then description, then first named descendant (StaticText/TEXT/GRAPHIC/LINK)."""
	if node is None:
		return ""
	nm = (_name(node) or "").strip()
	if nm:
		return nm
	ds = (_desc(node) or "").strip()
	if ds:
		return ds
	for sub, _depth in iter_descendants(node, max_depth=max_depth, cap=cap):
		if role_is(sub, *LABEL_DESCENDANT_ROLES):
			sn = (_name(sub) or "").strip()
			if sn:
				return sn
			sd = (_desc(sub) or "").strip()
			if sd:
				return sd
	return ""


def _label_matches_word(label, word):
	"""Match label case-insensitively, tolerating appended counts/states like 'Chats 12' or 'Chats, 12 unread'.

	Returns 'exact' for exact/prefix match, 'partial' for substring match, or '' if no match.
	"""
	low = (label or "").lower().strip()
	w = (word or "").lower().strip()
	if not low or not w:
		return ""
	if low == w:
		return "exact"
	for sep in (" ", ",", "(", ":", "-", "–", "—"):
		if low.startswith(w + sep):
			return "exact"
	if w in low:
		return "partial"
	return ""


def _node_class_name(node):
	try:
		return str(getattr(node, "windowClassName", "") or "")
	except Exception:
		return ""


def _find_store_scan_root(foreground):
	"""Locate a deeper WebView2 / DesktopChildSiteBridge / DOCUMENT root inside the window.

	Hypothesis fallback (gated behind storeBuildSupport) for Microsoft Store builds where
	controls sit deeper inside an embedded web or bridge container.
	"""
	if foreground is None:
		return (None, "none")
	best = None
	best_reason = "window"
	best_depth = -1
	for node, depth in iter_descendants(foreground, max_depth=6, cap=120):
		cls = _node_class_name(node).lower()
		is_doc = role_is(node, *STORE_CONTAINER_ROLES)
		is_cls = any(h in cls for h in STORE_CONTAINER_CLASS_HINTS)
		if is_doc or is_cls:
			kids = _children(node)
			if kids and depth >= best_depth:
				best = node
				best_depth = depth
				if is_doc:
					best_reason = f"DOCUMENT(depth={depth})"
				else:
					best_reason = f"class={_node_class_name(node)}(depth={depth})"
	if best is not None:
		return (best, best_reason)
	return (foreground, "window")


def find_control_lookup_diagnostic(foreground, words, roles=NAV_CONTROL_ROLES, max_depth=10, cap=900):
	"""Mirror find_control_by_words_roles and explain why no match was found (for F11 Store dump)."""
	if foreground is None:
		return (None, "no foreground window")
	visited = 0
	role_matches = 0
	labeled_role_matches = 0
	partial = None
	for node, _depth in iter_descendants(foreground, max_depth=max_depth, cap=cap):
		visited += 1
		if not role_is(node, *roles):
			continue
		role_matches += 1
		label = (_name(node) + " " + _desc(node)).lower().strip()
		if not label:
			continue
		labeled_role_matches += 1
		for w in words:
			if label == w or label.startswith(w + " ") or label.startswith(w + ","):
				return (node, f"matched exact/prefix {w!r} (visited={visited}, role_matches={role_matches})")
			if w in label and partial is None:
				partial = node
	if partial is not None:
		return (partial, f"matched partial (visited={visited}, role_matches={role_matches})")
	if role_matches == 0:
		return (None, f"no node with a matching role inside cap (visited={visited}/{cap}, max_depth={max_depth})")
	return (
		None,
		f"no matching label (visited={visited}/{cap}, max_depth={max_depth}, role_matches={role_matches}, labeled={labeled_role_matches})",
	)


def find_control_by_words_store(
	foreground,
	words,
	roles=NAV_CONTROL_ROLES,
	max_depth=STORE_LOOKUP_MAX_DEPTH,
	cap=STORE_LOOKUP_NODE_CAP,
):
	"""Fallback control lookup for Store build using deeper root and best_node_label.

	Used ONLY when storeBuildSupport is enabled and the classic lookup returns None.
	"""
	if foreground is None or not words:
		return None
	root, _reason = _find_store_scan_root(foreground)
	roots = [root] if root is not foreground else [foreground]
	if root is not foreground:
		roots.append(foreground)
	for pass_any_role in (False, True):
		partial = None
		for search_root in roots:
			for node, _depth in iter_descendants(search_root, max_depth=max_depth, cap=cap):
				if not pass_any_role and not role_is(node, *roles):
					continue
				if pass_any_role and role_is(node, "DESKTOP", "WINDOW", *EDIT_ROLES, *LIST_ROLES):
					continue
				label = best_node_label(node)
				if not label:
					continue
				for w in words:
					kind = _label_matches_word(label, w)
					if kind == "exact":
						return node
					if kind == "partial" and partial is None:
						partial = node
			if partial is not None:
				return partial
	return None


def _is_six_item_rail(node, kids, fg_rect=None):
	"""Return True if node looks like WhatsApp's fixed 6-item vertical navigation rail."""
	if len(kids) != 6:
		return False
	if role_is(node, "MENU", "POPUPMENU", "MENUBAR", "COMBOBOX"):
		return False
	roles = [role_text(k) for k in kids]
	if len(set(roles)) != 1:
		return False
	# If items carry long chat-preview text or multiple interactive message controls, it is not the rail.
	for k in kids:
		lbl = best_node_label(k)
		if len(lbl) > 45:
			return False
		if _has_sender_and_time(_name(k), _desc(k)):
			return False
	# If rects are usable, require vertical stacking (non-decreasing y) and narrow rail width if fg_rect exists.
	rects = [_norm_rect(k, fg_rect) for k in kids]
	usable = [r for r in rects if r is not None]
	if len(usable) >= 4:
		ys = [r[1] for r in usable]
		if ys != sorted(ys):
			return False
	nr = _norm_rect(node, fg_rect)
	if nr is not None and fg_rect is not None and fg_rect[2] > 0:
		if nr[2] / fg_rect[2] > 0.35:
			return False
	return True


def find_section_by_position(foreground, section_key):
	"""Hypothesis positional fallback for the 6-item vertical navigation rail in the Store build.

	Maps top-to-bottom order to: Chats, Status, Communities, Channels, Calls, Meta AI.
	Only called when storeBuildSupport is enabled and label matching found nothing.
	"""
	if foreground is None or section_key not in SECTION_ORDER:
		return None
	idx = SECTION_ORDER.index(section_key)
	fg_rect = _fg_norm_rect(foreground)
	root, _reason = _find_store_scan_root(foreground)
	roots = [root] if root is not foreground else [foreground]
	if root is not foreground:
		roots.append(foreground)
	for search_root in roots:
		for node, _depth in iter_descendants(search_root, max_depth=STORE_LOOKUP_MAX_DEPTH, cap=STORE_LOOKUP_NODE_CAP):
			kids = _children(node)
			if not _is_six_item_rail(node, kids, fg_rect=fg_rect):
				continue
			# Order top-to-bottom by rect y when usable, otherwise keep tree order.
			rects = [_norm_rect(k, fg_rect) for k in kids]
			if all(r is not None for r in rects):
				ordered = [k for k, _r in sorted(zip(kids, rects), key=lambda pair: (pair[1][1], pair[1][0]))]
			else:
				ordered = list(kids)
			if 0 <= idx < len(ordered):
				return ordered[idx]
	return None


def _is_store_fallback_list_candidate(node, kids, fg_rect=None):
	"""Store-build hypothesis fallback: treat a container as a list candidate when it has
	>= 2 same-role sibling children carrying a name or description (without widening LIST_ROLES).
	"""
	if node is None or not kids or len(kids) < 2:
		return False
	if role_is(node, "DESKTOP", "WINDOW", "POPUPMENU", "MENU", "MENUBAR", "COMBOBOX", "TOOLBAR", "TABCONTROL", "EDITABLETEXT"):
		return False
	if _is_filter_bar(node, kids, fg_rect=fg_rect):
		return False
	if _is_six_item_rail(node, kids, fg_rect=fg_rect):
		return False
	sample = kids[:12]
	roles = [role_text(k) for k in sample]
	if len(set(roles)) != 1:
		return False
	if roles[0] in ("menuitem", "tab", "togglebutton", "radiobutton", "statictext", "text", "graphic"):
		return False
	labeled = 0
	for k in sample:
		if (_name(k) or "").strip() or (_desc(k) or "").strip():
			labeled += 1
			if labeled >= 2:
				return True
	return False


def _count_non_button_named_descendants(kids):
	"""Count named descendants that are NOT buttons across sampled rows (Store tree-order fallback)."""
	total = 0
	for raw_k in kids[:12]:
		k = _effective_list_item(raw_k)
		if k is None:
			continue
		for sub, _sd in iter_descendants(k, max_depth=3, cap=30):
			if role_is(sub, "BUTTON", "TOGGLEBUTTON", "SPLITBUTTON", "MENUBUTTON"):
				continue
			if (_name(sub) or "").strip():
				total += 1
	return total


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


def is_ancestor_of(ancestor, obj, max_hops=50):
	if ancestor is None or obj is None:
		return False
	with _KeyMemoScope():
		anc_rid = _runtime_id(ancestor)
		anc_key = None if anc_rid is not None else element_key(ancestor)
		cur = obj
		for _ in range(max_hops):
			if cur is None:
				return False
			if cur is ancestor:
				return True
			if anc_rid is not None:
				if _runtime_id(cur) == anc_rid:
					return True
			elif anc_key is not None and element_key(cur) == anc_key:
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


def _norm_rect(obj, fg_rect=None):
	"""Return (left, top, width, height) supporting both NVDA LTWH and mock LTRB rects."""
	loc = _location(obj)
	if not loc or len(loc) < 4:
		return None
	try:
		l, t, a, b = float(loc[0]), float(loc[1]), float(loc[2]), float(loc[3])
	except Exception:
		return None
	if a <= 0 or b <= 0:
		return None
	# If third/fourth values are smaller than left/top, coords are definitely LTWH.
	if a < l or b < t:
		return (l, t, a, b)
	if fg_rect is not None:
		fl, ft, fw, fh = fg_rect
		fg_r = fl + fw
		fg_b = ft + fh
		ltwh_ok = (l + a <= fg_r + 20.0) and (t + b <= fg_b + 20.0)
		ltrb_ok = (a <= fg_r + 20.0) and (b <= fg_b + 20.0)
		if ltrb_ok and not ltwh_ok:
			return (l, t, a - l, b - t)
	return (l, t, a, b)


def _fg_norm_rect(fg):
	"""Normalize the foreground window rect as (left, top, width, height)."""
	if fg is None:
		return None
	loc = _location(fg)
	if not loc or len(loc) < 4:
		return None
	try:
		l, t, a, b = float(loc[0]), float(loc[1]), float(loc[2]), float(loc[3])
	except Exception:
		return None
	if a <= 0 or b <= 0:
		return None
	return (l, t, a, b)


def _rects_overlap_x(r1, r2, min_ratio=0.2):
	"""True when two rects share horizontal span (independent of LTR/RTL direction)."""
	if r1 is None or r2 is None:
		return False
	l1, _t1, w1, _h1 = r1
	l2, _t2, w2, _h2 = r2
	if w1 <= 0 or w2 <= 0:
		return False
	overlap = min(l1 + w1, l2 + w2) - max(l1, l2)
	return overlap >= min(w1, w2) * min_ratio


def _rect_above(r_top, r_bot, tolerance=30.0):
	"""True when r_top sits vertically above r_bot."""
	if r_top is None or r_bot is None:
		return False
	_l1, t1, _w1, h1 = r_top
	_l2, t2, _w2, h2 = r_bot
	if (t1 + h1) <= (t2 + tolerance):
		return True
	return (t1 + h1 * 0.5) < (t2 + h2 * 0.5)


def _item_has_name_and_desc(item):
	return bool(_name(item) and _desc(item))


def _item_is_toggle_or_tab(item):
	"""True for toggle buttons, tabs, radio buttons, or wrappers around just one."""
	if item is None:
		return False
	if _item_has_name_and_desc(item):
		return False
	if role_is(item, "TOGGLEBUTTON", "TAB", "RADIOBUTTON"):
		return True
	if role_is(item, "BUTTON") and len(_name(item)) <= 30:
		return True
	if role_is(item, *MESSAGE_ROLES):
		if len(_name(item)) > 30:
			return False
		kids = _children(item)
		if 1 <= len(kids) <= 2 and all(
			role_is(c, "TOGGLEBUTTON", "TAB", "RADIOBUTTON") for c in kids
		):
			return True
	return False


def _is_horizontal_strip(node, kids, fg_rect=None):
	"""Language- and direction-independent test for a short horizontal strip."""
	n_rect = _norm_rect(node, fg_rect)
	if n_rect is not None:
		_l, _t, w, h = n_rect
		if h > 0 and h <= 100.0 and w >= h * 2.5:
			return True
	# Require items to share the same horizontal row band (y_span <= 15) so
	# vertically stacked incoming/outgoing chat bubbles are never flagged.
	xs = []
	ys = []
	for k in kids[:8]:
		loc = _location(k)
		if loc and len(loc) >= 2:
			try:
				xs.append(float(loc[0]))
				ys.append(float(loc[1]))
			except Exception:
				pass
	if len(xs) >= 2:
		x_span = max(xs) - min(xs)
		y_span = max(ys) - min(ys)
		if y_span <= 15.0 and x_span > 15.0:
			return True
	return False


def _is_filter_bar(node, kids, fg_rect=None):
	"""Return True for WhatsApp's chat filter strip (short row of toggle buttons/tabs).

	Checks structure first so rejection works in every language and text direction:
	- Tab controls / toolbars, or short lists of toggle buttons / tabs without descriptions.
	- Short horizontal strips whose items lack name+description pairs.
	- Rich lists whose items carry both name and description are protected from false rejection.
	"""
	if role_is(node, "TABCONTROL", "TOOLBAR"):
		return True
	if not kids:
		label = _list_role_label(node)
		return bool(label and any(w in label for w in FILTER_BAR_WORDS))
	sample = kids[:10]
	n_sample = len(sample)
	half = max(1, (n_sample + 1) // 2)
	toggle_hits = sum(1 for k in sample if _item_is_toggle_or_tab(k))
	rich_pair_hits = sum(1 for k in sample if _item_has_name_and_desc(k))
	# Structural rejection: short row of toggle buttons / tabs without name+description items.
	if len(kids) <= 10 and toggle_hits >= half and rich_pair_hits < half:
		return True
	# Protect real lists whose items each carry both a name and a description.
	if len(kids) >= 2 and rich_pair_hits >= half and toggle_hits == 0:
		return False
	# Structural rejection: short horizontal strip (flat bar or side-by-side items).
	if len(kids) <= 10 and _is_horizontal_strip(node, kids, fg_rect=fg_rect) and rich_pair_hits < half:
		return True
	# Weak label-based fallback for filter bars lacking geometry or toggle roles.
	label = _list_role_label(node)
	if label and any(w in label for w in FILTER_BAR_WORDS):
		return True
	pill_hits = 0
	for k in sample[:8]:
		kn = _name(k).lower().strip()
		if kn in FILTER_PILL_EXACT or kn in ("all", "unread", "favorites", "groups"):
			pill_hits += 1
	if n_sample >= 2 and pill_hits >= max(2, (n_sample + 1) // 2) and rich_pair_hits < half:
		return True
	return False


def _match_list_kind(node):
	"""Weak localized name/description hint ONLY; never used as the sole signal."""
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


def _ancestor_chain(obj, max_hops=16):
	"""Return ordered list of ancestor identity keys from obj up to the window."""
	chain = []
	cur = obj
	for _ in range(max_hops):
		if cur is None:
			break
		chain.append(element_key(cur))
		if role_is(cur, "DESKTOP", "WINDOW"):
			break
		cur = _parent(cur)
	return chain


def _shared_ancestor_depth(chain_a, chain_b):
	"""Higher score means closer shared parent container (0 if disjoint)."""
	if not chain_a or not chain_b:
		return 0
	set_b = set(chain_b)
	for dist, key in enumerate(chain_a):
		if key in set_b:
			return max(1, 20 - dist)
	return 0


def _strict_ancestor_of(ancestor, obj, max_hops=50):
	"""Return True if ancestor strictly contains obj (never matches two distinct windows by geometry)."""
	if ancestor is None or obj is None:
		return False
	anc_rid = None
	try:
		uia = getattr(ancestor, "UIAElement", None)
		if uia is not None:
			rid = uia.GetRuntimeId()
			if rid:
				anc_rid = tuple(rid)
	except Exception:
		pass
	anc_hwnd = getattr(ancestor, "windowHandle", None)
	obj_hwnd = getattr(obj, "windowHandle", None)
	if anc_hwnd and obj_hwnd and anc_hwnd != obj_hwnd:
		return False
	cur = obj
	for _ in range(max_hops):
		if cur is None:
			return False
		if cur is ancestor:
			return True
		if anc_rid is not None:
			try:
				uia = getattr(cur, "UIAElement", None)
				if uia is not None:
					rid = uia.GetRuntimeId()
					if rid and tuple(rid) == anc_rid:
						return True
			except Exception:
				pass
		cur = _parent(cur)
	return False


def owning_list_for(focus, fg=None, max_hops=12):
	"""Walk up from focus to its owning non-empty, non-filter list container."""
	if focus is None:
		return None
	fg_rect = _fg_norm_rect(fg)
	cur = focus
	for _ in range(max_hops):
		if cur is None or role_is(cur, "DESKTOP", "WINDOW"):
			break
		if role_is(cur, *LIST_ROLES):
			kids = _children(cur)
			if kids and not _is_filter_bar(cur, kids, fg_rect=fg_rect):
				if fg is None or _strict_ancestor_of(fg, cur):
					return cur
				return None
		cur = _parent(cur)
	return None


def _is_header_like(node, fg_rect=None):
	"""Language-independent check for a compact chat-header region."""
	if node is None or role_is(node, *LIST_ROLES, *EDIT_ROLES, *MESSAGE_ROLES):
		return False
	if role_is(node, "HEADER", "BANNER"):
		return True
	n_rect = _norm_rect(node, fg_rect)
	if n_rect is not None:
		_l, _t, w, h = n_rect
		if not (20.0 <= h <= 130.0 and w >= 120.0):
			return False
		if role_is(node, "TOOLBAR", "GROUPING", "GROUP"):
			kids = _children(node)
			if any(role_is(c, "STATICTEXT", "BUTTON", "TOGGLEBUTTON", "MENUBUTTON", "HEADING") for c in kids):
				return True
	return False


def _find_header_for_msg_list(fg, msg_node, fg_rect=None):
	"""Return the chat header node directly preceding msg_node under its parent (O(siblings))."""
	if msg_node is None:
		return None
	parent = _parent(msg_node)
	if parent is None:
		return None
	msg_rect = _norm_rect(msg_node, fg_rect)
	prev_header = None
	for sib in _children(parent):
		if same_element(sib, msg_node):
			break
		if _is_header_like(sib, fg_rect=fg_rect):
			sib_rect = _norm_rect(sib, fg_rect)
			if sib_rect is None or msg_rect is None or (
				_rects_overlap_x(sib_rect, msg_rect) and _rect_above(sib_rect, msg_rect)
			):
				prev_header = sib
	return prev_header


def _chat_header_title(fg, header_node=None):
	"""Read (window_chat_title, header_node_text) cheaply without re-walking the tree.

	Returns None if the cached header_node became stale/unreadable so callers invalidate.
	"""
	win_title = clean_window_title(_name(fg))
	hdr_text = ""
	if header_node is not None:
		try:
			_ = header_node.role
			hdr_text = (header_node.name or "").strip()
		except Exception:
			return None
	return (win_title, hdr_text)


def _cached_list_valid(fg, node, cached_rid=None):
	"""True if a cached list node is still alive and belongs to fg.

	Fast path: on a cache hit with a stored UIA runtime ID, perform one runtime-id
	comparison and return immediately. Only fall back to listing children and walking
	parents when that check fails (or when the UIA element has no runtime ID).
	"""
	if node is None:
		return True
	if cached_rid is not None:
		cur_rid = _runtime_id(node)
		if cur_rid == cached_rid:
			return True
	try:
		if node.role is None:
			return False
		# Prefer O(1) firstChild when exposed on real NVDA objects; fall back to children.
		fc = getattr(node, "firstChild", None)
		if fc is None and not list(node.children):
			return False
	except Exception:
		return False
	try:
		fg_hwnd = getattr(fg, "windowHandle", None)
		node_hwnd = getattr(node, "windowHandle", None)
		if fg_hwnd and node_hwnd and fg_hwnd != node_hwnd:
			return False
	except Exception:
		pass
	return _strict_ancestor_of(fg, node)


def _sender_colon_like(text):
	"""Language-independent 'Sender: message' check (non-digit prefix before colon)."""
	if ":" not in text:
		return False
	head, rest = text.split(":", 1)
	head = head.strip()
	if not head or len(head) > 40 or not rest.strip():
		return False
	# Exclude pure clock times like "10:15" where head is digits.
	return not head.isdigit()


_ROW_TIME_RE = re.compile(r"\b\d{1,2}[:.]\d{2}\b|\b(?:am|pm)\b|[٠-٩०-९૦-૯]{1,2}[:.][٠-٩०-९૦-૯]{2}", re.IGNORECASE)


def _is_bridge_wrapper(obj):
	"""True for Microsoft.UI.Content.DesktopChildSiteBridge or unnamed generic wrappers."""
	if obj is None:
		return False
	try:
		cls = (obj.windowClassName or "").lower()
		if "desktopchildsitebridge" in cls or "childsitebridge" in cls:
			return True
	except Exception:
		pass
	if role_is(obj, *ROW_ROLES, *LIST_ROLES, *EDIT_ROLES, *CONTROL_ROLES):
		return False
	if role_is(obj, *CONTAINER_WRAPPER_ROLES) and not _name(obj) and not _desc(obj):
		return True
	return False


def _has_sender_and_time(text, desc=""):
	"""True when text/description contains both a timestamp and sender/message label."""
	combined = " ".join(p.strip() for p in (text or "", desc or "") if p and p.strip())
	if len(combined) < 4 or not _ROW_TIME_RE.search(combined):
		return False
	stripped = _ROW_TIME_RE.sub(" ", combined)
	stripped = re.sub(r"[\s,.:;\-–—|]+", " ", stripped).strip()
	return len(stripped) >= 2


def _looks_like_row_text(text, desc=""):
	"""Language-independent check for structured row text (sender, preview, time)."""
	combined = (text or "").strip()
	d = (desc or "").strip()
	if combined and d:
		return True
	if not combined and d:
		combined = d
	if len(combined) < 4:
		return False
	if _has_sender_and_time(text, desc):
		return True
	if _ROW_TIME_RE.search(combined):
		return True
	if _sender_colon_like(combined):
		return True
	if "," in combined and len(combined) >= 10:
		return True
	return False


def _unwrap_to_row(node, max_depth=3, cap=20):
	"""Walk down through DesktopChildSiteBridge or unnamed containers to the real row."""
	if node is None:
		return None
	if role_is(node, *ROW_ROLES) and not _is_bridge_wrapper(node):
		if _name(node) or _desc(node):
			return node
		# Unnamed ROW wrapping a named inner row: prefer an inner named ROW if present.
		for sub, _d in iter_descendants(node, max_depth=2, cap=12):
			if _is_bridge_wrapper(sub):
				continue
			if role_is(sub, *ROW_ROLES) and (_name(sub) or _desc(sub)):
				return sub
		return node
	fallback = None
	for sub, _d in iter_descendants(node, max_depth=max_depth, cap=cap):
		if _is_bridge_wrapper(sub):
			continue
		if role_is(sub, *ROW_ROLES):
			if _name(sub) or _desc(sub):
				return sub
			if fallback is None:
				fallback = sub
		elif _has_sender_and_time(_name(sub), _desc(sub)) or _looks_like_row_text(_name(sub), _desc(sub)):
			if fallback is None or _has_sender_and_time(_name(sub), _desc(sub)):
				fallback = sub
	return fallback if fallback is not None else node


def _effective_list_item(item):
	"""Return the real row node inside a bridge/unnamed wrapper (reads 1-2 levels down)."""
	if item is None:
		return None
	if _is_bridge_wrapper(item) or (not _name(item) and not _desc(item)):
		return _unwrap_to_row(item, max_depth=2, cap=12)
	return item


def _extract_item_text(k):
	"""Return (name, desc) for k, looking 1-2 levels down when k is an unnamed row/wrapper."""
	kn = _name(k)
	kd = _desc(k)
	if kn or kd:
		return kn, kd
	fallback_n = ""
	fallback_d = ""
	for sub, _sd in iter_descendants(k, max_depth=2, cap=12):
		if _is_bridge_wrapper(sub):
			continue
		sn = _name(sub)
		sd = _desc(sub)
		if not sn and not sd:
			continue
		if _has_sender_and_time(sn, sd) or _looks_like_row_text(sn, sd):
			return sn, sd
		if not fallback_n and not fallback_d:
			fallback_n, fallback_d = sn, sd
	return fallback_n, fallback_d


def _analyze_list_candidate(node, kids, tree_index, depth, fg_rect, include_non_btn_desc=False):
	"""Compute structural features for one non-filter list container.

	Reads through DesktopChildSiteBridge / unnamed wrapper children so a TABLE of
	bridge-wrapped rows scores the real rows underneath.
	"""
	sample = kids[:12]
	rich_ctrl_count = 0
	single_btn_count = 0
	desc_count = 0
	sender_colon_count = 0
	row_text_count = 0
	row_role_count = 0
	for raw_k in sample:
		k = _effective_list_item(raw_k)
		if k is None:
			continue
		if role_is(k, *ROW_ROLES):
			row_role_count += 1
		kn, kd = _extract_item_text(k)
		if kd:
			desc_count += 1
		if kn and _sender_colon_like(kn):
			sender_colon_count += 1
		if _looks_like_row_text(kn, kd):
			row_text_count += 1
		btns = 0
		has_media_or_rich = False
		for sub, _sd in iter_descendants(k, max_depth=3, cap=30):
			if role_is(sub, "SLIDER", "CHECKBOX", "LINK"):
				has_media_or_rich = True
				break
			if role_is(sub, "BUTTON", "TOGGLEBUTTON", "SPLITBUTTON", "MENUBUTTON"):
				btns += 1
				if btns >= 2:
					has_media_or_rich = True
					break
				if not is_context_menu_trigger(sub):
					lbl = (_name(sub) + " " + _desc(sub)).lower()
					if any(w in lbl for w in ("play", "pause", "download", "save", "read more", "react")):
						has_media_or_rich = True
						break
		if has_media_or_rich:
			rich_ctrl_count += 1
		elif btns == 1:
			single_btn_count += 1
	return {
		"node": node,
		"kids": kids,
		"tree_index": tree_index,
		"depth": depth,
		"count": len(kids),
		"rect": _norm_rect(node, fg_rect),
		"ancestors": _ancestor_chain(node),
		"rich_ctrl_count": rich_ctrl_count,
		"single_btn_count": single_btn_count,
		"desc_count": desc_count,
		"sender_colon_count": sender_colon_count,
		"row_text_count": row_text_count,
		"row_role_count": row_role_count,
		"non_btn_desc_count": _count_non_button_named_descendants(kids) if include_non_btn_desc else 0,
		"name_hint": _match_list_kind(node),
		"contains_focus": False,
		"key": element_key(node),
		"header_node": None,
	}


SCAN_MAX_DEPTH = 10
SCAN_NODE_CAP = 300
SCAN_SLICE_BUDGET_MS = 18.0
SCAN_SLICE_NODE_LIMIT = 24


def find_lists_with_stats(foreground, max_depth=SCAN_MAX_DEPTH, cap=SCAN_NODE_CAP, fast_stop=False):
	"""Find non-empty list containers and return diagnostic traversal stats for F11 Store dump."""
	out = []
	stats = {
		"lists": out,
		"visited": 0,
		"deepest_depth": 0,
		"list_role_count": 0,
		"hit_depth": False,
		"hit_cap": False,
	}
	if foreground is None:
		return stats
	found_msg = False
	found_chat = False
	fg_rect = _fg_norm_rect(foreground)
	stack = []
	try:
		for c in reversed(_children(foreground)):
			stack.append((c, 1))
	except Exception:
		return stats
	visited = 0
	while stack and visited < cap:
		node, depth = stack.pop()
		visited += 1
		if depth > stats["deepest_depth"]:
			stats["deepest_depth"] = depth
		if role_is(node, *LIST_ROLES):
			stats["list_role_count"] += 1
			kids = _children(node)
			if kids:
				out.append((node, kids))
				if fast_stop:
					kind = _match_list_kind(node)
					if kind == "messages":
						found_msg = True
					elif kind == "chats" and not _is_filter_bar(node, kids, fg_rect=fg_rect):
						found_chat = True
					if found_msg and found_chat:
						break
				if not any(role_is(k, *LIST_ROLES) for k in kids[:3]):
					continue
			else:
				continue
		if depth + 1 <= max_depth:
			for c in reversed(_children(node)):
				stack.append((c, depth + 1))
		else:
			if _children(node):
				stats["hit_depth"] = True
	stats["visited"] = visited
	if stack and visited >= cap:
		stats["hit_cap"] = True
	return stats


def find_lists(foreground, max_depth=SCAN_MAX_DEPTH, cap=SCAN_NODE_CAP, fast_stop=False):
	"""Find non-empty list containers with bounded UIA traversal (skipping list row subtrees)."""
	return find_lists_with_stats(
		foreground, max_depth=max_depth, cap=cap, fast_stop=fast_stop
	)["lists"]


def _score_list_candidates(foreground, fg_rect, candidates, edit_boxes, headers, store_fallback=False):
	"""Score structurally collected list candidates and return ((msg_pair, chat_pair), hdr_node)."""
	empty = ((None, []), (None, []))
	if not candidates:
		return empty, None

	# Separate composer edit box (lower / later in tree) from search box (upper).
	msg_edit = None
	search_edit = None
	fg_h = fg_rect[3] if fg_rect is not None else 0.0
	if edit_boxes:
		def _edit_y(e):
			r = e["rect"]
			return (r[1] + r[3] * 0.5) if r is not None else -1.0

		sorted_edits = sorted(edit_boxes, key=lambda e: (_edit_y(e), e["tree_index"]))
		top_edit = sorted_edits[0]
		bot_edit = sorted_edits[-1]
		if len(sorted_edits) >= 2:
			search_edit = top_edit
			msg_edit = bot_edit
		else:
			only = bot_edit
			only_r = only["rect"]
			if only_r is not None and fg_h > 0 and (only_r[1] + only_r[3] * 0.5) < fg_h * 0.30:
				search_edit = only
			else:
				msg_edit = only

	# Score each candidate structurally for message-list vs chat-list roles.
	scores = []
	for c in candidates:
		msg_score = 0
		chat_score = 0
		paired_with_msg_edit = False
		has_structural_signal = False
		r = c["rect"]

		# 1. Relationship to the message edit box (composer).
		if msg_edit is not None:
			er = msg_edit["rect"]
			if r is not None and er is not None:
				if _rects_overlap_x(r, er) and _rect_above(r, er):
					msg_score += 5
					paired_with_msg_edit = True
					has_structural_signal = True
				elif not _rects_overlap_x(r, er):
					chat_score += 3
					has_structural_signal = True
			else:
				shared = _shared_ancestor_depth(c["ancestors"], msg_edit["ancestors"])
				if msg_edit["tree_index"] > c["tree_index"] and (
					shared >= 18 or (len(candidates) == 1 and msg_edit["name_hint"])
				):
					msg_score += 4
					paired_with_msg_edit = True
					has_structural_signal = True

		# 2. Relationship to the search box (upper edit field above chat list).
		if search_edit is not None:
			sr = search_edit["rect"]
			if r is not None and sr is not None:
				if _rects_overlap_x(r, sr) and _rect_above(sr, r):
					chat_score += 4
					has_structural_signal = True

		# 3. Relationship to compact chat headers directly above the list.
		best_hdr = None
		for h in headers:
			hr = h["rect"]
			if r is not None and hr is not None:
				if _rects_overlap_x(r, hr) and _rect_above(hr, r):
					msg_score += 3
					best_hdr = h["node"]
					has_structural_signal = True
					break
			elif _shared_ancestor_depth(c["ancestors"], h["ancestors"]) >= 18 and h["tree_index"] < c["tree_index"]:
				msg_score += 2
				best_hdr = h["node"]
				has_structural_signal = True
				break
		if best_hdr is None:
			best_hdr = _find_header_for_msg_list(foreground, c["node"], fg_rect=fg_rect)
			if best_hdr is not None:
				msg_score += 2
				has_structural_signal = True
		c["header_node"] = best_hdr

		# 4. Rich interactive message controls vs uniform chat rows.
		if c["rich_ctrl_count"] >= 1:
			msg_score += 4
			has_structural_signal = True
		elif c["single_btn_count"] >= 1 and len(candidates) >= 2:
			chat_score += 1
			has_structural_signal = True

		# 5. Pane width proportion (direction-independent: works identically in LTR and RTL).
		if r is not None and fg_rect is not None and fg_rect[2] > 0:
			w_ratio = r[2] / fg_rect[2]
			h_ratio = r[3] / fg_rect[3] if fg_rect[3] > 0 else 0.0
			if w_ratio >= 0.50 and h_ratio >= 0.35:
				msg_score += 2
				has_structural_signal = True
			elif w_ratio <= 0.45 and h_ratio >= 0.40:
				chat_score += 2
				has_structural_signal = True

		# 6. Descriptive item density, structured row text (sender/preview/time), and sender-colon pattern.
		if c["desc_count"] >= 2 and c["rich_ctrl_count"] == 0 and len(candidates) >= 2:
			chat_score += 1
			has_structural_signal = True
		if c["row_text_count"] >= 2 and c["rich_ctrl_count"] == 0 and not paired_with_msg_edit:
			chat_score += 2
			has_structural_signal = True
		elif c["row_text_count"] >= 2 and paired_with_msg_edit:
			msg_score += 1
			has_structural_signal = True
		if c["sender_colon_count"] >= 1 and len(candidates) == 1 and has_structural_signal:
			msg_score += 1

		# 7. Weak tie-breaker from localized names ONLY when structural evidence exists.
		if has_structural_signal:
			if c["name_hint"] == "messages" and msg_score > 0:
				msg_score += 1
			elif c["name_hint"] == "chats" and chat_score > 0:
				chat_score += 1

		scores.append({
			"cand": c,
			"msg_score": msg_score,
			"chat_score": chat_score,
			"paired_with_msg_edit": paired_with_msg_edit,
			"has_structural_signal": has_structural_signal,
		})

	if len(scores) >= 2:
		any_struct = any(s["has_structural_signal"] for s in scores)
		if any_struct:
			ordered = sorted(scores, key=lambda s: s["cand"]["tree_index"])
			for i, s_early in enumerate(ordered):
				r1 = s_early["cand"]["rect"]
				for s_late in ordered[i + 1 :]:
					r2 = s_late["cand"]["rect"]
					if r1 is not None and r2 is not None and not _rects_overlap_x(r1, r2):
						if r1[2] > r2[2] * 1.15:
							s_early["msg_score"] += 2
							s_late["chat_score"] += 2
						elif r2[2] > r1[2] * 1.15:
							s_late["msg_score"] += 2
							s_early["chat_score"] += 2
						else:
							s_early["chat_score"] += 1
							s_late["msg_score"] += 1
					if s_early["cand"]["count"] >= 2 and s_late["cand"]["count"] == 1:
						s_early["chat_score"] += 1 if not s_early["paired_with_msg_edit"] else 0
					elif s_late["cand"]["count"] >= 2 and s_early["cand"]["count"] == 1:
						s_late["chat_score"] += 1 if not s_late["paired_with_msg_edit"] else 0

	def _valid_msg(s):
		return s["has_structural_signal"] and s["msg_score"] >= 3

	def _valid_chat(s):
		return (
			s["has_structural_signal"]
			and s["chat_score"] >= 3
			and not s["paired_with_msg_edit"]
			and s["cand"]["rich_ctrl_count"] == 0
		)

	best_msg = None
	best_chat = None
	best_total = -1

	if len(scores) >= 2:
		for sm in scores:
			if not _valid_msg(sm):
				continue
			for sc in scores:
				if sc is sm or not _valid_chat(sc):
					continue
				total = sm["msg_score"] + sc["chat_score"]
				if total > best_total:
					best_total = total
					best_msg = sm["cand"]
					best_chat = sc["cand"]

	if best_msg is None and best_chat is None:
		msg_cands = [s for s in scores if _valid_msg(s)]
		chat_cands = [s for s in scores if _valid_chat(s)]
		if msg_cands:
			best_msg = max(msg_cands, key=lambda s: (s["msg_score"], s["cand"]["count"]))["cand"]
		if chat_cands:
			avail = [s for s in chat_cands if s["cand"] is not best_msg]
			if avail:
				best_chat = max(avail, key=lambda s: (s["chat_score"], s["cand"]["count"]))["cand"]

	# Store-build hypothesis fallback: when existing rules could not pick the pair
	# (e.g. missing rects or empty row text), use tree order + non-button named descendants.
	if store_fallback and (best_msg is None or best_chat is None):
		if best_msg is None and best_chat is None:
			if len(candidates) >= 2:
				best_msg = max(
					candidates,
					key=lambda c: (c.get("non_btn_desc_count", 0), c["tree_index"], c["count"]),
				)
				others = [c for c in candidates if c is not best_msg]
				best_chat = max(
					others,
					key=lambda c: (
						_shared_ancestor_depth(best_msg["ancestors"], c["ancestors"]),
						c["count"],
						-c["tree_index"],
					),
				)
			elif len(candidates) == 1:
				only_c = candidates[0]
				if only_c.get("non_btn_desc_count", 0) >= 1 or (
					msg_edit is not None and msg_edit["tree_index"] > only_c["tree_index"]
				):
					best_msg = only_c
		elif best_msg is not None and best_chat is None and len(candidates) >= 2:
			others = [c for c in candidates if c is not best_msg]
			best_chat = max(
				others,
				key=lambda c: (
					_shared_ancestor_depth(best_msg["ancestors"], c["ancestors"]),
					c["count"],
					-c["tree_index"],
				),
			)
		elif best_chat is not None and best_msg is None and len(candidates) >= 2:
			others = [c for c in candidates if c is not best_chat]
			best_msg = max(
				others,
				key=lambda c: (c.get("non_btn_desc_count", 0), c["tree_index"], c["count"]),
			)

	msg_pair = (best_msg["node"], best_msg["kids"]) if best_msg is not None else (None, [])
	chat_pair = (best_chat["node"], best_chat["kids"]) if best_chat is not None else (None, [])
	hdr_node = best_msg["header_node"] if best_msg is not None else None
	return (msg_pair, chat_pair), hdr_node


class _IncrementalListClassifier:
	"""Bounded, time-sliced structural UIA list classifier keeping main-thread slices <= ~18 ms."""

	def __init__(
		self,
		foreground,
		max_depth=SCAN_MAX_DEPTH,
		cap=SCAN_NODE_CAP,
		focus=None,
		store_fallback=False,
	):
		self.fg = foreground
		self.max_depth = max_depth
		self.cap = cap
		self.focus = focus
		self.store_fallback = bool(store_fallback)
		self.fg_rect = _fg_norm_rect(foreground) if foreground is not None else None
		self.candidates = []
		self._raw_store_candidates = []
		self.seen_keys = set()
		self.edit_boxes = []
		self.headers = []
		self.tree_index = 0
		self.visited = 0
		self.stack = []
		self.done = foreground is None
		self.result = (((None, []), (None, [])), None)
		self.total_scan_ms = 0.0
		self.max_slice_ms = 0.0
		self._store_root = None
		self._tried_store_root = False
		if self.store_fallback and foreground is not None:
			sroot, _sreason = _find_store_scan_root(foreground)
			if sroot is not None and sroot is not foreground:
				self._store_root = sroot
		if not self.done:
			try:
				for c in reversed(_children(foreground)):
					self.stack.append((c, 1))
			except Exception:
				self.stack = []
			if not self.stack:
				self.done = True

	def _finalize(self):
		# If classic scan found no LIST_ROLES and storeBuildSupport is ON,
		# retry once from the deeper WebView2 / DesktopChildSiteBridge / DOCUMENT root.
		if (
			self.store_fallback
			and not self.candidates
			and self._store_root is not None
			and not self._tried_store_root
		):
			self._tried_store_root = True
			try:
				new_stack = [(c, 1) for c in reversed(_children(self._store_root))]
			except Exception:
				new_stack = []
			if new_stack:
				self.stack = new_stack
				self.max_depth = STORE_SCAN_MAX_DEPTH
				self.cap = STORE_SCAN_NODE_CAP
				self.visited = 0
				self.tree_index = 0
				self.edit_boxes = []
				self.headers = []
				self._raw_store_candidates = []
				return False

		focus = self.focus
		if focus is None:
			try:
				focus = api.getFocusObject()
			except Exception:
				focus = None
		if focus is not None and _strict_ancestor_of(self.fg, focus):
			owned = owning_list_for(focus, fg=self.fg)
			if owned is not None:
				owned_key = element_key(owned)
				matched = None
				for c in self.candidates:
					if c["key"] == owned_key or same_element(c["node"], owned):
						matched = c
						break
				if matched is None:
					kids = _children(owned)
					if kids and not _is_filter_bar(owned, kids, fg_rect=self.fg_rect):
						matched = _analyze_list_candidate(
							owned,
							kids,
							self.tree_index + 1,
							0,
							self.fg_rect,
							include_non_btn_desc=self.store_fallback,
						)
						self.candidates.append(matched)
				if matched is not None:
					matched["contains_focus"] = True

		score_cands = self.candidates
		if self.store_fallback and not score_cands and self._raw_store_candidates:
			# Prefer deeper / non-wrapper fallback candidates that do not enclose another candidate.
			built = []
			for raw_node, raw_kids, raw_idx, raw_depth in self._raw_store_candidates:
				built.append(
					_analyze_list_candidate(
						raw_node,
						raw_kids,
						raw_idx,
						raw_depth,
						self.fg_rect,
						include_non_btn_desc=True,
					)
				)
			if len(built) >= 2:
				cand_nodes = {id(c["node"]) for c in built}
				# Drop outer layout wrappers whose immediate children contain another candidate.
				non_wrappers = []
				for c in built:
					wraps_other = False
					for k in c["kids"][:10]:
						if id(k) in cand_nodes:
							wraps_other = True
							break
						for sub in _children(k)[:6]:
							if id(sub) in cand_nodes:
								wraps_other = True
								break
						if wraps_other:
							break
					if not wraps_other:
						non_wrappers.append(c)
				if non_wrappers:
					built = non_wrappers
			score_cands = built

		self.result = _score_list_candidates(
			self.fg,
			self.fg_rect,
			score_cands,
			self.edit_boxes,
			self.headers,
			store_fallback=self.store_fallback,
		)
		self.done = True
		return True

	def step(self, slice_budget_ms=SCAN_SLICE_BUDGET_MS, slice_node_limit=SCAN_SLICE_NODE_LIMIT):
		if self.done:
			return True, 0.0
		t0 = time.perf_counter()
		nodes_in_slice = 0
		while self.stack and self.visited < self.cap:
			node, depth = self.stack.pop()
			self.visited += 1
			nodes_in_slice += 1
			self.tree_index += 1
			skip_children = False
			kids = None
			if role_is(node, *LIST_ROLES):
				kids = _children(node)
				if not kids:
					skip_children = True
				elif not _is_filter_bar(node, kids, fg_rect=self.fg_rect):
					cand = _analyze_list_candidate(
						node,
						kids,
						self.tree_index,
						depth,
						self.fg_rect,
						include_non_btn_desc=self.store_fallback,
					)
					self.candidates.append(cand)
					if cand["key"] is not None:
						self.seen_keys.add(cand["key"])
					# Never walk 200+ row subtrees inside an already-analyzed list.
					if not any(role_is(k, *LIST_ROLES) for k in kids[:3]):
						skip_children = True
			elif role_is(node, "EDITABLETEXT"):
				if self.store_fallback:
					edit_lbl = best_node_label(node)
					hint = any(_label_matches_word(edit_lbl, w) for w in MESSAGE_FIELD_WORDS)
				else:
					hint = name_matches(node, MESSAGE_FIELD_WORDS)
				self.edit_boxes.append({
					"node": node,
					"rect": _norm_rect(node, self.fg_rect),
					"tree_index": self.tree_index,
					"ancestors": _ancestor_chain(node),
					"name_hint": hint,
				})
			elif _is_header_like(node, fg_rect=self.fg_rect):
				self.headers.append({
					"node": node,
					"rect": _norm_rect(node, self.fg_rect),
					"tree_index": self.tree_index,
					"ancestors": _ancestor_chain(node),
				})
			elif self.store_fallback and not self.candidates:
				kids = _children(node)
				if _is_store_fallback_list_candidate(node, kids, fg_rect=self.fg_rect):
					self._raw_store_candidates.append((node, kids, self.tree_index, depth))
			if not skip_children and depth + 1 <= self.max_depth:
				if kids is None:
					kids = _children(node)
				for c in reversed(kids):
					self.stack.append((c, depth + 1))
			if not self.stack or self.visited >= self.cap:
				if self._finalize():
					break
			elapsed_ms = (time.perf_counter() - t0) * 1000.0
			if (slice_budget_ms > 0 and elapsed_ms >= slice_budget_ms) or (
				slice_node_limit > 0 and nodes_in_slice >= slice_node_limit
			):
				self.total_scan_ms += elapsed_ms
				if elapsed_ms > self.max_slice_ms:
					self.max_slice_ms = elapsed_ms
				return False, elapsed_ms
		if not self.done:
			if not self._finalize():
				elapsed_ms = (time.perf_counter() - t0) * 1000.0
				self.total_scan_ms += elapsed_ms
				if elapsed_ms > self.max_slice_ms:
					self.max_slice_ms = elapsed_ms
				return False, elapsed_ms
		elapsed_ms = (time.perf_counter() - t0) * 1000.0
		self.total_scan_ms += elapsed_ms
		if elapsed_ms > self.max_slice_ms:
			self.max_slice_ms = elapsed_ms
		return True, elapsed_ms

	def run_all(self):
		while not self.done:
			self.step(slice_budget_ms=0, slice_node_limit=0)
		return self.result


def _classify_lists_with_meta(
	foreground,
	max_depth=SCAN_MAX_DEPTH,
	cap=SCAN_NODE_CAP,
	focus=None,
	store_fallback=False,
):
	"""Return (((msg_node, msg_kids), (chat_node, chat_kids)), header_node)."""
	if foreground is None:
		return ((None, []), (None, [])), None
	scanner = _IncrementalListClassifier(
		foreground, max_depth=max_depth, cap=cap, focus=focus, store_fallback=store_fallback
	)
	return scanner.run_all()


def classify_lists(
	foreground,
	max_depth=SCAN_MAX_DEPTH,
	cap=SCAN_NODE_CAP,
	focus=None,
	store_fallback=False,
):
	"""Return ((message_list, message_items), (chat_list, chat_items)).

	Uses language- and direction-independent structural detection; see
	_score_list_candidates for details.
	"""
	result, _hdr = _classify_lists_with_meta(
		foreground, max_depth=max_depth, cap=cap, focus=focus, store_fallback=store_fallback
	)
	return result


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


def _direct_child_containing(parent, target, max_hops=12):
	"""Single walk up from target to the real row under parent, capped at max_hops.

	Skips intermediate bridge/unnamed wrappers (e.g. Microsoft.UI.Content.DesktopChildSiteBridge)
	between a TABLE/LIST and its row/DataItem/ListItem.
	"""
	if parent is None or target is None:
		return None
	with _KeyMemoScope():
		parent_rid = _runtime_id(parent)
		parent_key = None if parent_rid is not None else element_key(parent)
		prev = None
		nearest_row = None
		cur = target
		for _ in range(max_hops):
			if cur is None:
				return None
			if cur is parent:
				if nearest_row is not None:
					return nearest_row
				return _unwrap_to_row(prev) if prev is not None else None
			if parent_rid is not None:
				if _runtime_id(cur) == parent_rid:
					if nearest_row is not None:
						return nearest_row
					return _unwrap_to_row(prev) if prev is not None else None
			elif parent_key is not None and element_key(cur) == parent_key:
				if nearest_row is not None:
					return nearest_row
				return _unwrap_to_row(prev) if prev is not None else None
			if nearest_row is None and role_is(cur, *ROW_ROLES):
				nearest_row = cur
			prev = cur
			cur = _parent(cur)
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


def _in_side_pane(fg, obj):
	"""True when obj sits in the narrow outer pane on either side (LTR and RTL safe)."""
	fg_rect = _fg_norm_rect(fg)
	obj_rect = _norm_rect(obj, fg_rect)
	if fg_rect is None or obj_rect is None or fg_rect[2] <= 0:
		return False
	fl, _ft, fw, _fh = fg_rect
	center_x = obj_rect[0] + obj_rect[2] * 0.5
	return center_x < (fl + fw * 0.45) or center_x > (fl + fw * 0.55)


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


def _has_message_controls(obj):
	"""True when obj contains interactive message-only controls (play, download, slider, checkbox, links)."""
	if obj is None:
		return False
	btns = 0
	for sub, _sd in iter_descendants(obj, max_depth=3, cap=30):
		if role_is(sub, "SLIDER", "CHECKBOX", "LINK"):
			return True
		if role_is(sub, "BUTTON", "TOGGLEBUTTON", "SPLITBUTTON", "MENUBUTTON"):
			if is_context_menu_trigger(sub):
				continue
			btns += 1
			if btns >= 2:
				return True
			lbl = (_name(sub) + " " + _desc(sub)).lower()
			if any(w in lbl for w in PLAY_WORDS + DOWNLOAD_WORDS + READ_MORE_WORDS + REACT_WORDS):
				return True
	return False


def _in_chat_side_pane(fg, obj):
	"""True when obj sits in the chat list column without matching wide/outgoing LTR message rows."""
	fg_rect = _fg_norm_rect(fg)
	obj_rect = _norm_rect(obj, fg_rect)
	if fg_rect is None or obj_rect is None or fg_rect[2] <= 0:
		return False
	fl, _ft, fw, _fh = fg_rect
	if obj_rect[2] > fw * 0.55:
		return False
	center_x = obj_rect[0] + obj_rect[2] * 0.5
	if center_x < (fl + fw * 0.45):
		return True
	# Right-side match only when the row has an explicit chat-row context menu cue (RTL chat pane).
	return center_x > (fl + fw * 0.55) and _has_chat_row_context_menu_cue(obj)


def find_chat_row_for(fg, focus, msg_info=None, chat_info=None):
	"""Return the chat-list row containing focus (never a filter pill or message row)."""
	if fg is None or focus is None:
		return None
	if role_is(focus, *EDIT_ROLES) or in_popup_or_dialog(focus):
		return None
	if _is_filter_pill_obj(focus):
		return None
	if msg_info is None or chat_info is None:
		msg_info, chat_info = classify_lists(fg, focus=focus)
	msg_node, msg_kids = msg_info
	chat_node, chat_kids = chat_info
	if msg_node is not None and msg_kids and is_ancestor_of(msg_node, focus, max_hops=16):
		return None
	if chat_node is not None and chat_kids:
		row = _direct_child_containing(chat_node, focus)
		if row is not None:
			return row
		if focus is chat_node or same_element(chat_node, focus):
			return focus
	# Fallback for WebView2 / WinUI layouts where the chat list is not yet cached or lacks a standard LIST role:
	# walk through unnamed/bridge containers to find a row/DataItem/ListItem or named child with sender+time
	# in the chat side pane (never matching message rows with media/message controls).
	cur = focus
	if _is_bridge_wrapper(cur):
		unwrapped = _unwrap_to_row(cur, max_depth=3, cap=16)
		if unwrapped is not None and unwrapped is not cur:
			cur = unwrapped
	if is_context_menu_trigger(cur):
		cur = _parent(cur)
	for _ in range(8):
		if cur is None or role_is(cur, "DESKTOP", "WINDOW", *LIST_ROLES):
			break
		if _is_bridge_wrapper(cur):
			cur = _parent(cur)
			continue
		if role_is(cur, *ROW_ROLES) or (
			not role_is(cur, *MESSAGE_ROLES, *EDIT_ROLES, *CONTROL_ROLES)
			and (_has_sender_and_time(_name(cur), _desc(cur)) or _has_chat_row_context_menu_cue(cur))
		):
			if _is_filter_pill_obj(cur):
				return None
			if _has_message_controls(cur):
				return None
			if _in_chat_side_pane(fg, cur) or _has_chat_row_context_menu_cue(cur):
				kn, kd = _extract_item_text(cur)
				if _has_chat_row_context_menu_cue(cur) or _has_sender_and_time(kn, kd) or _looks_like_row_text(kn, kd):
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


def _is_editable_focus(focus):
	"""Return True for any EDITABLETEXT or DOCUMENT focus, or a child inside EDITABLETEXT.

	Does not treat an ancestor DOCUMENT root as editable because WebView2 wraps
	the entire WhatsApp UI inside a DOCUMENT node.
	"""
	if focus is None:
		return False
	if role_is(focus, *EDIT_ROLES):
		return True
	cur = _parent(focus)
	for _ in range(4):
		if cur is None:
			break
		if role_is(cur, "EDITABLETEXT"):
			return True
		if role_is(cur, *LIST_ROLES, "WINDOW", "DESKTOP", "DOCUMENT"):
			break
		cur = _parent(cur)
	return False


def find_editable(foreground, store_fallback=False):
	fallback = None
	for node, _depth in iter_descendants(foreground, max_depth=12, cap=1200):
		if not role_is(node, "EDITABLETEXT"):
			continue
		if name_matches(node, MESSAGE_FIELD_WORDS):
			return node
		if fallback is None:
			fallback = node
	if fallback is not None or not store_fallback:
		return fallback
	root, _reason = _find_store_scan_root(foreground)
	roots = [root] if root is not foreground else [foreground]
	if root is not foreground:
		roots.append(foreground)
	for search_root in roots:
		for node, _depth in iter_descendants(
			search_root, max_depth=STORE_LOOKUP_MAX_DEPTH, cap=STORE_LOOKUP_NODE_CAP
		):
			if not role_is(node, "EDITABLETEXT"):
				continue
			lbl = best_node_label(node)
			if any(_label_matches_word(lbl, w) for w in MESSAGE_FIELD_WORDS):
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
	# Skip DesktopChildSiteBridge shells so callers resolve through to the real row.
	if _is_bridge_wrapper(obj):
		return False
	if role_is(obj, *ROW_ROLES):
		return True
	if role_is(obj, *MESSAGE_ROLES) and (_name(obj) or _desc(obj) or collect_controls(obj, cap=1)):
		return True
	name = _name(obj)
	desc = _desc(obj)
	if (name or desc) and collect_controls(obj, cap=1):
		return True
	if (_has_sender_and_time(name, desc) or _looks_like_row_text(name, desc)) and not role_is(obj, *LIST_ROLES, *EDIT_ROLES, *CONTROL_ROLES):
		return True
	return False


def _find_message_descendant(obj, max_depth=4, cap=40):
	"""Find the real message row (or named child with sender and time) beneath a wrapper."""
	if obj is None:
		return None
	fallback = None
	for sub, _depth in iter_descendants(obj, max_depth=max_depth, cap=cap):
		if _is_bridge_wrapper(sub) or role_is(sub, *LIST_ROLES, *EDIT_ROLES):
			continue
		if role_is(sub, *ROW_ROLES):
			if _name(sub) or _desc(sub) or collect_controls(sub, cap=1):
				return sub
			if fallback is None:
				fallback = sub
		elif _has_sender_and_time(_name(sub), _desc(sub)) and not role_is(sub, *LIST_ROLES, *EDIT_ROLES, *CONTROL_ROLES):
			if fallback is None:
				fallback = sub
		elif fallback is None and looks_like_message(sub):
			fallback = sub
	return fallback


def _nearest_message_row(obj, max_siblings=6):
	"""Find the nearest adjacent message row sibling (prefers previous/latest)."""
	if obj is None:
		return None
	for step_fn in (_prev, _next):
		cur = obj
		for _ in range(max_siblings):
			cur = step_fn(cur)
			if cur is None:
				break
			if role_is(cur, *ROW_ROLES) and not _is_bridge_wrapper(cur):
				return cur
			sub = _find_message_descendant(cur, max_depth=3, cap=16)
			if sub is not None:
				return sub
			if looks_like_message(cur):
				return cur
	return None


def find_message_container(focus):
	if focus is None:
		return None
	# 1. Walk upward up to 14 hops looking for a carrying row role (ROW/DATAITEM/LISTITEM)
	#    first, while recording the closest non-row message-like node on the chain.
	msg_candidate = None
	cur = focus
	for _ in range(14):
		if cur is None or role_is(cur, "DESKTOP", "WINDOW", *LIST_ROLES):
			break
		if role_is(cur, *ROW_ROLES) and not _is_bridge_wrapper(cur):
			return cur
		if msg_candidate is None and looks_like_message(cur):
			msg_candidate = cur
		cur = _parent(cur)
	# 2. If focus sits on a section, DesktopChildSiteBridge, or unnamed wrapper with no ROW ancestor,
	#    accept a descendant carrying a row role or a named child with sender and time (even UNKNOWN role).
	if not role_is(focus, *LIST_ROLES, *EDIT_ROLES, "DESKTOP", "WINDOW"):
		if _is_bridge_wrapper(focus) or role_is(focus, "SECTION") or (
			role_is(focus, *CONTAINER_WRAPPER_ROLES) and not _name(focus)
		):
			inner = _find_message_descendant(focus)
			if inner is not None:
				return inner
	if msg_candidate is not None:
		return msg_candidate
	# 3. Last resort: walk up wrapper/section ancestors and check nearest row siblings at each hop.
	cur = focus
	for _ in range(4):
		if cur is None or role_is(cur, "DESKTOP", "WINDOW", *LIST_ROLES):
			break
		near = _nearest_message_row(cur)
		if near is not None:
			return near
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


def _is_album_message(message, parts):
	"""Return True when a message container represents a photo/video album."""
	joined = " ".join(parts).lower()
	if any(w in joined for w in _ALBUM_CUE_WORDS) or _ALBUM_COUNT_RE.search(joined):
		return True
	media_count = 0
	for node, _depth in iter_descendants(message, max_depth=3, cap=60):
		if role_is(node, "GRAPHIC"):
			media_count += 1
		else:
			nm = (_name(node) + " " + _desc(node)).lower()
			if any(w in nm for w in ("photo", "image", "picture")):
				media_count += 1
		if media_count >= 2:
			return True
	return False


def _find_album_caption(message, header_text="", clean_hints=False, clean_phones=False):
	"""Locate a caption text node inside an album message container, or return empty string."""
	hdr_low = (header_text or "").strip().lower()
	for node, _depth in iter_descendants(message, max_depth=4, cap=80):
		if role_is(node, *CONTROL_ROLES) or role_is(node, "GRAPHIC"):
			continue
		t = (_name(node) or "").strip()
		if clean_hints and t:
			t = strip_usage_hints(t)
		if clean_phones and t:
			t = strip_phone_numbers(t)
		if not t:
			continue
		if _TIMESTAMP_ONLY_RE.match(t):
			continue
		low = t.lower()
		if hdr_low and low == hdr_low:
			continue
		if low in ("photo", "image", "video", "album", "photos", "videos"):
			continue
		if _ALBUM_COUNT_RE.fullmatch(low):
			continue
		if low.startswith("caption:"):
			return t[len("caption:"):].strip()
		return t
	return ""


def message_text(message, limit=4000, clean_hints=False, clean_phones=False, read_album_captions=False):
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
	if read_album_captions and _is_album_message(message, parts):
		cap = _find_album_caption(
			message,
			header_text=first,
			clean_hints=clean_hints,
			clean_phones=clean_phones,
		)
		if cap:
			# Translators: Prefix spoken before a photo album caption when "Read album captions" is enabled.
			labeled = _("Caption: {text}").format(text=cap)
			if labeled not in seen:
				# Replace plain duplicate line if present so the caption is read once with "Caption:" prefix.
				parts = [p for p in parts if p != cap]
				parts.append(labeled)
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
		# Translators: Spoken label for an unnamed audio/video seek slider.
		return _("Seek slider")
	if controls:
		has_slider = any(role_is(c, "SLIDER") for c in controls)
		if has_slider and role_is(obj, "BUTTON", "TOGGLEBUTTON"):
			try:
				idx = controls.index(obj)
				if idx == 0:
					# Translators: Spoken label for an unnamed voice message Play or Pause button.
					return _("Play or Pause button")
			except Exception:
				pass
		if controls and same_element(obj, controls[-1]) and role_is(obj, "BUTTON", "MENUBUTTON", "TOGGLEBUTTON"):
			# Translators: Spoken label for an unnamed message options menu button.
			return _("Message menu button")
	# Translators: Generic spoken label for an unnamed icon button.
	return _("Icon button")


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
	# Translators: Spoken when a focused UI element has no name, description, role, or value.
	return ", ".join(p for p in parts if p) or _("Empty element")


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


def _click_object_screen_center(obj):
	"""Click the screen center of a UIA control when UIA doAction() has no effect."""
	if obj is None:
		return False
	hook = getattr(obj, "click", None)
	if callable(hook):
		try:
			hook()
			return True
		except Exception:
			pass
	loc = _location(obj)
	if not loc or len(loc) < 4:
		return False
	try:
		left, top, width, height = (float(loc[0]), float(loc[1]), float(loc[2]), float(loc[3]))
	except Exception:
		return False
	if width <= 0 or height <= 0:
		return False
	cx = int(round(left + width * 0.5))
	cy = int(round(top + height * 0.5))
	try:
		user32 = ctypes.windll.user32
		user32.SetCursorPos(cx, cy)
		user32.mouse_event(0x0002, 0, 0, 0, 0)
		user32.mouse_event(0x0004, 0, 0, 0, 0)
		return True
	except Exception:
		return False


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
	default = {"last_check": 0.0, "skipped_version": "", "notified_version": "", "auto_check": True}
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


def is_retryable_update_error(err):
	"""Return True for transient network errors (URLError, timeout, HTTP 5xx)."""
	text = str(err or "").strip()
	if not text:
		return False
	m = re.match(r"^HTTP (\d{3})$", text)
	if m:
		code = int(m.group(1))
		return 500 <= code < 600
	return text in (
		"URLError",
		"TimeoutError",
		"timeout",
		"ConnectionError",
		"ConnectionResetError",
		"ConnectionAbortedError",
		"ConnectionRefusedError",
		"RemoteDisconnected",
		"SSLError",
	)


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


def _log_update_module_info(message):
	if log is None:
		return
	try:
		log.info(f"whatsAppFocusWalker update: {message}")
	except Exception:
		pass


def _find_addon_asset(release):
	"""Return (asset_name, download_url) for the first safe GitHub .nvda-addon asset, or ('', '')."""
	if not isinstance(release, dict):
		return "", ""
	for asset in (release.get("assets") or []):
		if not isinstance(asset, dict):
			continue
		name = str(asset.get("name") or "")
		url = str(asset.get("browser_download_url") or "")
		if (
			name.lower().endswith(".nvda-addon")
			and url.lower().endswith(".nvda-addon")
			and _is_safe_github_url(url)
		):
			return os.path.basename(name), url
	return "", ""


def _has_direct_addon_asset(release):
	"""Return True only when release carries a safe GitHub .nvda-addon asset."""
	if not isinstance(release, dict):
		return False
	asset_name = str(release.get("asset_name") or "").strip()
	download_url = str(release.get("download_url") or "").strip()
	return (
		bool(asset_name)
		and asset_name.lower().endswith(".nvda-addon")
		and download_url.lower().endswith(".nvda-addon")
		and _is_safe_github_url(download_url)
	)


def parse_release_payload(payload):
	"""Extract release metadata from GitHub Releases API JSON response.

	Skips drafts and any release whose assets do not yet include a .nvda-addon
	file with a safe GitHub download URL so updates are never offered during
	the CI gap before the package is attached.
	"""
	release = None
	asset_name = ""
	download_url = ""
	if isinstance(payload, list):
		best_ver = None
		for item in payload:
			if not isinstance(item, dict) or item.get("draft"):
				continue
			tag = str(item.get("tag_name") or item.get("name") or "").strip()
			if not tag:
				continue
			cand_name, cand_url = _find_addon_asset(item)
			if not cand_name or not cand_url:
				_log_update_module_info(
					f"skipping release {tag}: no .nvda-addon asset with safe GitHub download URL yet"
				)
				continue
			ver = parse_version(tag)
			if release is None:
				release = item
				best_ver = ver
				asset_name = cand_name
				download_url = cand_url
			elif ver is not None and (best_ver is None or ver > best_ver):
				release = item
				best_ver = ver
				asset_name = cand_name
				download_url = cand_url
	elif isinstance(payload, dict) and not payload.get("draft"):
		tag = str(payload.get("tag_name") or "").strip()
		if tag:
			cand_name, cand_url = _find_addon_asset(payload)
			if not cand_name or not cand_url:
				_log_update_module_info(
					f"skipping release {tag}: no .nvda-addon asset with safe GitHub download URL yet"
				)
				return None
			release = payload
			asset_name = cand_name
			download_url = cand_url
	if not release:
		return None
	tag = str(release.get("tag_name") or "").strip()
	if not tag:
		return None
	html_url = str(release.get("html_url") or GITHUB_RELEASES_PAGE).strip()
	if not _is_safe_github_url(html_url):
		html_url = GITHUB_RELEASES_PAGE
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


def _fetch_release_json(api_url, timeout=UPDATE_HTTP_TIMEOUT_SEC):
	if not _is_safe_github_url(api_url):
		return None, "Unsafe URL"
	req = urllib.request.Request(
		api_url,
		headers={
			"User-Agent": f"whatsAppFocusWalker/{ADDON_VERSION}",
			"Accept": "application/vnd.github+json",
		},
	)
	with urllib.request.urlopen(req, timeout=timeout) as resp:
		raw = resp.read().decode("utf-8", errors="replace")
	return parse_release_payload(json.loads(raw)), ""


def fetch_latest_release_detailed(
	api_url=GITHUB_RELEASES_API,
	fallback_url=GITHUB_LATEST_RELEASE_API,
	timeout=UPDATE_HTTP_TIMEOUT_SEC,
	retry_delay=2.0,
):
	"""Fetch latest non-draft GitHub release with retry, fallback, and error detail."""
	urls = [api_url]
	if api_url == GITHUB_RELEASES_API and fallback_url and fallback_url != api_url:
		urls.append(fallback_url)
	last_error = ""
	for url in urls:
		if not _is_safe_github_url(url):
			last_error = "Unsafe URL"
			continue
		for attempt in range(2):
			try:
				release, err = _fetch_release_json(url, timeout=timeout)
				if release is not None:
					return release, ""
				if err:
					last_error = err
				else:
					last_error = "No published release found"
				break
			except urllib.error.HTTPError as e:
				code = getattr(e, "code", None)
				last_error = f"HTTP {code}" if code is not None else "HTTPError"
				if code is not None and 500 <= int(code) < 600 and attempt == 0:
					if retry_delay > 0:
						time.sleep(retry_delay)
					continue
				break
			except Exception as e:
				last_error = type(e).__name__ or "Error"
				if attempt == 0:
					if retry_delay > 0:
						time.sleep(retry_delay)
					continue
				break
	return None, last_error


def fetch_latest_release(api_url=GITHUB_RELEASES_API, timeout=UPDATE_HTTP_TIMEOUT_SEC):
	"""Fetch latest non-draft GitHub release (including public betas)."""
	release, _err = fetch_latest_release_detailed(
		api_url=api_url,
		fallback_url=(GITHUB_LATEST_RELEASE_API if api_url == GITHUB_RELEASES_API else ""),
		timeout=timeout,
		retry_delay=2.0,
	)
	return release


_ORIG_FETCH_LATEST_RELEASE = fetch_latest_release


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
			# Translators: Help text in settings explaining the cache lifetime tradeoff.
			ttl_help = _(
				"The cache remembers the window's structure, and that structure changes "
				"when a chat opens or the window changes, so a longer value makes keys "
				"faster but leaves the add-on acting on stale structure."
			)
			cur_ttl = get_setting("cacheTtlSeconds")
			gui_helper = getattr(gui, "guiHelper", None)
			if gui_helper is not None:
				helper = gui_helper.BoxSizerHelper(self, sizer=settingsSizer)
				choices = [label for _val, label in OPEN_ACTION_CHOICES]
				self._openActionChoice = helper.addLabeledControl(
					# Translators: Label for the setting controlling focus after WhatsApp or a chat opens.
					_("When WhatsApp &opens (also after opening a chat):"),
					wx.Choice,
					choices=choices,
				)
				self._autoUpdateCheck = helper.addItem(
					# Translators: Checkbox label in settings to enable automatic update checks on startup and when WhatsApp opens.
					wx.CheckBox(self, label=_("&Automatically check for updates"))
				)
				self._checkNowBtn = helper.addItem(
					# Translators: Button label in settings to trigger an immediate update check.
					wx.Button(self, label=_("&Check for updates now"))
				)
				self._showAllChatsCheck = helper.addItem(
					# Translators: Checkbox label in settings ensuring all chats remain visible in the chat list.
					wx.CheckBox(self, label=_("&Show all chats in the chat list"))
				)
				self._cacheTtlSpin = helper.addLabeledControl(
					# Translators: Label for the spin control setting cache lifetime in seconds.
					_("Cache &lifetime (seconds):"),
					wx.SpinCtrl,
					min=CACHE_TTL_MIN,
					max=CACHE_TTL_MAX,
					initial=cur_ttl,
				)
				self._cacheTtlHelp = helper.addItem(wx.StaticText(self, label=ttl_help))
				self._announceChatClosedCheck = helper.addItem(
					# Translators: Checkbox label to announce "Chat is now closed" when Escape closes a chat.
					wx.CheckBox(self, label=_("Announce when a &chat is closed"))
				)
				self._callShortcutsCheck = helper.addItem(
					# Translators: Checkbox label to enable Ctrl+Alt+A accept and Ctrl+Alt+D decline call shortcuts.
					wx.CheckBox(self, label=_("Call &shortcuts (Ctrl+Alt+A accept, Ctrl+Alt+D decline)"))
				)
				self._callAcceptCtrl = helper.addLabeledControl(
					# Translators: Label for comma-separated button names used to accept an incoming call.
					_("Call accept button names (comma-separated):"),
					wx.TextCtrl,
				)
				self._callDeclineCtrl = helper.addLabeledControl(
					# Translators: Label for comma-separated button names used to decline an incoming call.
					_("Call decline button names (comma-separated):"),
					wx.TextCtrl,
				)
				self._announceUnreadCheck = helper.addItem(
					# Translators: Checkbox label to announce changes in the total unread chats count.
					wx.CheckBox(self, label=_("Announce total &unread chats"))
				)
				self._readAlbumCaptionsCheck = helper.addItem(
					# Translators: Checkbox label to read photo album captions prefixed with "Caption:".
					wx.CheckBox(self, label=_("Read album c&aptions"))
				)
				self._chatFilterCheck = helper.addItem(
					# Translators: Checkbox label to enable optional arrow-navigation-only chat filtering.
					wx.CheckBox(self, label=_("Chat &filter (arrow navigation only)"))
				)
				filter_choices = [label for _val, label in CHAT_FILTER_CHOICES]
				self._chatFilterModeChoice = helper.addLabeledControl(
					# Translators: Label for the choice control selecting which chats Down/Up visit when Chat filter is on.
					_("Chat filter &mode:"),
					wx.Choice,
					choices=filter_choices,
				)
				self._storeBuildCheck = helper.addItem(
					# Translators: Checkbox label to enable experimental fallback detection for the Microsoft Store WhatsApp Desktop build.
					wx.CheckBox(self, label=_("Store build support (experimental)"))
				)
			else:
				lbl = wx.StaticText(
					self,
					# Translators: Label for the setting controlling focus after WhatsApp or a chat opens.
					label=_("When WhatsApp &opens (also after opening a chat):"),
				)
				choices = [label for _val, label in OPEN_ACTION_CHOICES]
				self._openActionChoice = wx.Choice(self, choices=choices)
				self._autoUpdateCheck = wx.CheckBox(
					# Translators: Checkbox label in settings to enable automatic update checks on startup and when WhatsApp opens.
					self, label=_("&Automatically check for updates")
				)
				# Translators: Button label in settings to trigger an immediate update check.
				self._checkNowBtn = wx.Button(self, label=_("&Check for updates now"))
				self._showAllChatsCheck = wx.CheckBox(
					# Translators: Checkbox label in settings ensuring all chats remain visible in the chat list.
					self, label=_("&Show all chats in the chat list")
				)
				# Translators: Label for the spin control setting cache lifetime in seconds.
				ttl_lbl = wx.StaticText(self, label=_("Cache &lifetime (seconds):"))
				self._cacheTtlSpin = wx.SpinCtrl(
					self,
					min=CACHE_TTL_MIN,
					max=CACHE_TTL_MAX,
					initial=cur_ttl,
				)
				self._cacheTtlHelp = wx.StaticText(self, label=ttl_help)
				self._announceChatClosedCheck = wx.CheckBox(
					# Translators: Checkbox label to announce "Chat is now closed" when Escape closes a chat.
					self, label=_("Announce when a &chat is closed")
				)
				self._callShortcutsCheck = wx.CheckBox(
					# Translators: Checkbox label to enable Ctrl+Alt+A accept and Ctrl+Alt+D decline call shortcuts.
					self, label=_("Call &shortcuts (Ctrl+Alt+A accept, Ctrl+Alt+D decline)")
				)
				# Translators: Label for comma-separated button names used to accept an incoming call.
				accept_lbl = wx.StaticText(self, label=_("Call accept button names (comma-separated):"))
				self._callAcceptCtrl = wx.TextCtrl(self)
				# Translators: Label for comma-separated button names used to decline an incoming call.
				decline_lbl = wx.StaticText(self, label=_("Call decline button names (comma-separated):"))
				self._callDeclineCtrl = wx.TextCtrl(self)
				self._announceUnreadCheck = wx.CheckBox(
					# Translators: Checkbox label to announce changes in the total unread chats count.
					self, label=_("Announce total &unread chats")
				)
				self._readAlbumCaptionsCheck = wx.CheckBox(
					# Translators: Checkbox label to read photo album captions prefixed with "Caption:".
					self, label=_("Read album c&aptions")
				)
				self._chatFilterCheck = wx.CheckBox(
					# Translators: Checkbox label to enable optional arrow-navigation-only chat filtering.
					self, label=_("Chat &filter (arrow navigation only)")
				)
				# Translators: Label for the choice control selecting which chats Down/Up visit when Chat filter is on.
				filter_lbl = wx.StaticText(self, label=_("Chat filter &mode:"))
				filter_choices = [label for _val, label in CHAT_FILTER_CHOICES]
				self._chatFilterModeChoice = wx.Choice(self, choices=filter_choices)
				self._storeBuildCheck = wx.CheckBox(
					# Translators: Checkbox label to enable experimental fallback detection for the Microsoft Store WhatsApp Desktop build.
					self, label=_("Store build support (experimental)")
				)
				settingsSizer.Add(lbl, 0, wx.ALL, 4)
				settingsSizer.Add(self._openActionChoice, 0, wx.EXPAND | wx.ALL, 4)
				settingsSizer.Add(self._autoUpdateCheck, 0, wx.ALL, 4)
				settingsSizer.Add(self._checkNowBtn, 0, wx.ALL, 4)
				settingsSizer.Add(self._showAllChatsCheck, 0, wx.ALL, 4)
				settingsSizer.Add(ttl_lbl, 0, wx.ALL, 4)
				settingsSizer.Add(self._cacheTtlSpin, 0, wx.ALL, 4)
				settingsSizer.Add(self._cacheTtlHelp, 0, wx.ALL, 4)
				settingsSizer.Add(self._announceChatClosedCheck, 0, wx.ALL, 4)
				settingsSizer.Add(self._callShortcutsCheck, 0, wx.ALL, 4)
				settingsSizer.Add(accept_lbl, 0, wx.ALL, 4)
				settingsSizer.Add(self._callAcceptCtrl, 0, wx.EXPAND | wx.ALL, 4)
				settingsSizer.Add(decline_lbl, 0, wx.ALL, 4)
				settingsSizer.Add(self._callDeclineCtrl, 0, wx.EXPAND | wx.ALL, 4)
				settingsSizer.Add(self._announceUnreadCheck, 0, wx.ALL, 4)
				settingsSizer.Add(self._readAlbumCaptionsCheck, 0, wx.ALL, 4)
				settingsSizer.Add(self._chatFilterCheck, 0, wx.ALL, 4)
				settingsSizer.Add(filter_lbl, 0, wx.ALL, 4)
				settingsSizer.Add(self._chatFilterModeChoice, 0, wx.EXPAND | wx.ALL, 4)
				settingsSizer.Add(self._storeBuildCheck, 0, wx.ALL, 4)

			cur_action = get_setting("onOpenAction")
			idx = 0
			for i, (val, _label) in enumerate(OPEN_ACTION_CHOICES):
				if val == cur_action:
					idx = i
					break
			self._openActionChoice.SetSelection(idx)
			self._autoUpdateCheck.SetValue(bool(get_setting("autoCheckUpdates")))
			self._showAllChatsCheck.SetValue(bool(get_setting("showAllChats")))
			self._cacheTtlSpin.SetValue(cur_ttl)
			self._announceChatClosedCheck.SetValue(bool(get_setting("announceChatClosed")))
			self._callShortcutsCheck.SetValue(bool(get_setting("callShortcuts")))
			self._callAcceptCtrl.SetValue(str(get_setting("callAcceptWords")))
			self._callDeclineCtrl.SetValue(str(get_setting("callDeclineWords")))
			self._announceUnreadCheck.SetValue(bool(get_setting("announceUnreadCount")))
			self._readAlbumCaptionsCheck.SetValue(bool(get_setting("readAlbumCaptions")))
			self._chatFilterCheck.SetValue(bool(get_setting("chatFilterEnabled")))
			cur_filter = get_setting("chatFilterMode")
			fidx = 0
			for i, (val, _label) in enumerate(CHAT_FILTER_CHOICES):
				if val == cur_filter:
					fidx = i
					break
			self._chatFilterModeChoice.SetSelection(fidx)
			self._storeBuildCheck.SetValue(bool(get_setting("storeBuildSupport")))
			self._checkNowBtn.Bind(wx.EVT_BUTTON, self._onCheckForUpdates)

		def _onCheckForUpdates(self, evt=None):
			plugin = _active_plugin
			if plugin is not None:
				plugin.start_update_check(manual=True)
			else:
				# Translators: Spoken when Check for updates is clicked while the add-on is inactive.
				speak_now(_("WhatsApp Focus Walker is not active."))

		def onSave(self):
			sel = self._openActionChoice.GetSelection()
			action = OPEN_ACTION_CHOICES[sel][0] if 0 <= sel < len(OPEN_ACTION_CHOICES) else "do_nothing"
			set_setting("onOpenAction", action)
			set_setting("autoCheckUpdates", bool(self._autoUpdateCheck.GetValue()))
			set_setting("showAllChats", bool(self._showAllChatsCheck.GetValue()))
			# Clamp typed values (including out-of-range strings) into [CACHE_TTL_MIN, CACHE_TTL_MAX].
			raw_ttl = self._cacheTtlSpin.GetValue()
			if hasattr(self._cacheTtlSpin, "GetTextValue"):
				try:
					text_val = self._cacheTtlSpin.GetTextValue()
					if isinstance(text_val, str) and text_val.strip():
						raw_ttl = text_val
				except Exception:
					pass
			ttl = clamp_cache_ttl(raw_ttl)
			self._cacheTtlSpin.SetValue(ttl)
			set_setting("cacheTtlSeconds", ttl)
			set_setting("announceChatClosed", bool(self._announceChatClosedCheck.GetValue()))
			set_setting("callShortcuts", bool(self._callShortcutsCheck.GetValue()))
			set_setting("callAcceptWords", str(self._callAcceptCtrl.GetValue() or "").strip() or CALL_ACCEPT_DEFAULT)
			set_setting("callDeclineWords", str(self._callDeclineCtrl.GetValue() or "").strip() or CALL_DECLINE_DEFAULT)
			unread_on = bool(self._announceUnreadCheck.GetValue())
			set_setting("announceUnreadCount", unread_on)
			set_setting("readAlbumCaptions", bool(self._readAlbumCaptionsCheck.GetValue()))
			prev_filter_on = bool(get_setting("chatFilterEnabled"))
			prev_filter_mode = get_setting("chatFilterMode")
			new_filter_on = bool(self._chatFilterCheck.GetValue())
			fsel = self._chatFilterModeChoice.GetSelection()
			new_filter_mode = CHAT_FILTER_CHOICES[fsel][0] if 0 <= fsel < len(CHAT_FILTER_CHOICES) else "all"
			set_setting("chatFilterEnabled", new_filter_on)
			set_setting("chatFilterMode", new_filter_mode)
			prev_store_on = bool(get_setting("storeBuildSupport"))
			new_store_on = bool(self._storeBuildCheck.GetValue())
			set_setting("storeBuildSupport", new_store_on)
			plugin = _active_plugin
			if plugin is not None:
				plugin.apply_cache_ttl(ttl)
				if not unread_on:
					plugin._last_unread_count = None
				if (new_filter_on != prev_filter_on) or (new_filter_mode != prev_filter_mode):
					plugin.apply_chat_filter(new_filter_on, new_filter_mode)
				if new_store_on != prev_store_on:
					plugin.apply_store_build_support(new_store_on)

	return WhatsAppFocusWalkerSettingsPanel


_SETTINGS_PANEL_CLS = _build_settings_panel_class()


# ---------------------------------------------------------------- plugin


class GlobalPlugin(globalPluginHandler.GlobalPlugin):
	CACHE_TTL = float(CACHE_TTL_DEFAULT)
	WIN_CACHE_TTL = 0.5

	def __init__(self):
		global _active_plugin
		super().__init__()
		register_config_spec()
		_active_plugin = self
		self.CACHE_TTL = float(get_setting("cacheTtlSeconds"))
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
		# Per-window list cache keyed by (window_handle_key, self._cache_gen).
		# Value: (timestamp, header_title, header_node, ((msg_node, msg_kids), (chat_node, chat_kids))).
		# Invalidated when:
		#   1. Foreground window changes.
		#   2. Focus leaves WhatsApp.
		#   3. Open chat's header title changes.
		#   4. A cached list node disappears or no longer belongs to that window.
		#   5. The configured cache lifetime (self.CACHE_TTL) expires.
		self._fg_cache = None  # (timestamp, fg_obj, focus_obj, is_wa)
		self._last_fg_hwnd_key = None
		self._lists_cache = {}
		self._cache_gen = 0
		self._chat_row_cache = {}  # focus_key -> (cache_gen, row_or_none)
		self._last_chat_list_key = None
		self._stop_keys = []
		self._stop_focusable = []
		self._stops_cache = {}  # (container_key, cache_gen) -> (stops, focusable_flags, stop_keys)
		self._in_key_press = 0
		self._refresh_pending = set()
		self._refresh_token = 0
		self._unfocusable_keys = set()
		# Latency & cache telemetry for F11 dump
		self._timings = deque(maxlen=40)
		self._cache_hits = 0
		self._cache_misses = 0
		self._last_lists_scan_ms = 0.0
		self._last_lists_max_slice_ms = 0.0
		self._last_update_check_at = ""
		self._last_update_result = "not checked"
		self._last_update_remote_tag = ""
		self._last_update_error = ""
		self._last_auto_check_ts = 0.0
		self._update_retry_token = 0
		self._update_notify_timer = None
		self._update_menu_item = None
		self._tools_submenu_item = None
		self._tools_submenu = None
		self._update_dialog_open = False
		self._update_lock = threading.Lock()
		self._pending_manual_check = False
		self._last_unread_count = None
		self._last_unread_announce_ts = 0.0
		self._browse_mode_hint_given = False
		self._store_dump_thread = None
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
				# Translators: Menu item in NVDA Tools menu to check for add-on updates.
				_("Check for &WhatsApp Focus Walker updates..."),
				# Translators: Status/tooltip description for the update-check menu item in NVDA Tools menu.
				_("Check GitHub for a newer version of WhatsApp Focus Walker"),
			)
			gui.mainFrame.sysTrayIcon.Bind(wx.EVT_MENU, self._on_menu_check_updates, item)
			self._update_menu_item = item
		except Exception:
			self._update_menu_item = None
		try:
			tools_menu = gui.mainFrame.sysTrayIcon.toolsMenu
			submenu = wx.Menu()
			# Translators: Menu item to launch Microsoft Store WhatsApp Stable.
			m_launch_stable = submenu.Append(wx.ID_ANY, _("Launch WhatsApp (&Stable)"))
			# Translators: Menu item to launch Microsoft Store WhatsApp Beta.
			m_launch_beta = submenu.Append(wx.ID_ANY, _("Launch WhatsApp &Beta"))
			submenu.AppendSeparator()
			# Translators: Menu item to force close WhatsApp Stable after confirmation.
			m_close_stable = submenu.Append(wx.ID_ANY, _("Force close WhatsApp (Stable)"))
			# Translators: Menu item to force close WhatsApp Beta after confirmation.
			m_close_beta = submenu.Append(wx.ID_ANY, _("Force close WhatsApp (Beta)"))
			tray = gui.mainFrame.sysTrayIcon
			tray.Bind(wx.EVT_MENU, lambda evt: self._on_menu_launch_whatsapp("stable"), m_launch_stable)
			tray.Bind(wx.EVT_MENU, lambda evt: self._on_menu_launch_whatsapp("beta"), m_launch_beta)
			tray.Bind(wx.EVT_MENU, lambda evt: self._on_menu_force_close_whatsapp("stable"), m_close_stable)
			tray.Bind(wx.EVT_MENU, lambda evt: self._on_menu_force_close_whatsapp("beta"), m_close_beta)
			# Translators: Submenu title under NVDA Tools menu for WhatsApp Focus Walker actions.
			self._tools_submenu_item = tools_menu.AppendSubMenu(submenu, _("WhatsApp Focus &Walker"))
			self._tools_submenu = submenu
		except Exception:
			self._tools_submenu_item = None
			self._tools_submenu = None

	def _remove_tools_menu(self):
		if gui is None:
			return
		try:
			tools_menu = gui.mainFrame.sysTrayIcon.toolsMenu
			if self._update_menu_item is not None:
				tools_menu.Remove(self._update_menu_item)
		except Exception:
			pass
		try:
			tools_menu = gui.mainFrame.sysTrayIcon.toolsMenu
			if self._tools_submenu_item is not None:
				tools_menu.Remove(self._tools_submenu_item)
		except Exception:
			pass
		self._update_menu_item = None
		self._tools_submenu_item = None
		self._tools_submenu = None

	def _on_menu_check_updates(self, evt=None):
		self.start_update_check(manual=True)

	def _on_menu_launch_whatsapp(self, variant):
		ok, status, label = launch_whatsapp_variant(variant)
		if ok:
			# Translators: Spoken after launching WhatsApp Stable or Beta from the Tools submenu.
			speak_now(_("Launching WhatsApp ({variant}).").format(variant=label))
		elif status == "not_installed":
			# Translators: Spoken when the requested WhatsApp edition is not installed.
			speak_now(_("WhatsApp ({variant}) is not installed.").format(variant=label))
		else:
			# Translators: Spoken when launching WhatsApp fails.
			speak_now(_("Could not launch WhatsApp ({variant}).").format(variant=label))

	def _confirm_force_close(self, label):
		if wx is None or gui is None:
			return False
		dlg = None
		popup_started = False
		parent = None
		try:
			parent = getattr(gui, "mainFrame", None)
			# Translators: Confirmation message before force closing WhatsApp Stable or Beta.
			msg = _("Force close WhatsApp ({variant})? Unsaved drafts may be lost.").format(variant=label)
			# Translators: Title of confirmation dialog before force closing WhatsApp.
			title = _("Confirm Force Close")
			dlg = wx.MessageDialog(parent, msg, title, wx.YES_NO | wx.NO_DEFAULT | wx.ICON_WARNING)
			try:
				if parent is not None and hasattr(parent, "prePopup"):
					parent.prePopup()
					popup_started = True
			except Exception:
				popup_started = False
			return dlg.ShowModal() == wx.ID_YES
		except Exception:
			return False
		finally:
			if popup_started and parent is not None:
				try:
					parent.postPopup()
				except Exception:
					pass
			if dlg is not None:
				try:
					dlg.Destroy()
				except Exception:
					pass

	def _on_menu_force_close_whatsapp(self, variant):
		_prefix, _aumid, label = _whatsapp_variant_info(variant)
		if not self._confirm_force_close(label):
			return
		closed, status, label = force_close_whatsapp_variant(variant)
		if closed > 0:
			# Translators: Spoken after force closing WhatsApp Stable or Beta.
			speak_now(_("Closed WhatsApp ({variant}).").format(variant=label))
		elif status == "not_installed":
			# Translators: Spoken when the requested WhatsApp edition is not installed.
			speak_now(_("WhatsApp ({variant}) is not installed.").format(variant=label))
		elif status == "not_running":
			# Translators: Spoken when trying to force close a WhatsApp edition that is not running.
			speak_now(_("WhatsApp ({variant}) is not running.").format(variant=label))
		else:
			# Translators: Spoken when force closing WhatsApp fails.
			speak_now(_("Could not close WhatsApp ({variant}).").format(variant=label))

	def apply_chat_filter(self, enabled, mode):
		"""Announce immediate chat filter state changes (arrow navigation only)."""
		if enabled and mode and mode != "all":
			mode_label = CHAT_FILTER_LABELS.get(mode, mode)
			# Translators: Spoken when the optional arrow-navigation chat filter is turned on or changed.
			speak_now(_("{mode} filter on.").format(mode=mode_label))
		else:
			# Translators: Spoken when the optional arrow-navigation chat filter is turned off.
			speak_now(_("Filter off, all chats."))

	def terminate(self):
		global _active_plugin
		self._terminated = True
		self._open_poll_token += 1
		self._update_retry_token += 1
		timer = self._update_notify_timer
		self._update_notify_timer = None
		if timer is not None:
			try:
				timer.Stop()
			except Exception:
				pass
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
		"""Stable window handle key independent of mutable window title text."""
		if obj is None:
			return None
		try:
			hwnd = getattr(obj, "windowHandle", None)
			if hwnd:
				return ("hwnd", hwnd)
		except Exception:
			pass
		try:
			rid = getattr(obj, "UIAElement", None)
			if rid is not None:
				runtime_id = rid.GetRuntimeId()
				if runtime_id:
					return ("rid", tuple(runtime_id))
		except Exception:
			pass
		return ("id", id(obj))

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
		win_key = self._win_key(fg)
		# Trigger 1: foreground window changed -> invalidate cached UIA structure.
		if win_key != self._last_fg_hwnd_key:
			self._invalidate_cache()
			self._last_fg_hwnd_key = win_key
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
		if is_wa:
			self._was_in_whatsapp = True
			return fg
		# Trigger 2: focus left WhatsApp -> clear list cache and stepping state.
		if self._was_in_whatsapp or self._lists_cache:
			self._invalidate_cache()
			self._reset()
			self._was_in_whatsapp = False
		return None

	def _pass_through(self, gesture):
		nh = globals().get("nextHandler")
		if callable(nh):
			try:
				return nh()
			except Exception:
				pass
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
		self._stop_keys = []
		self._stop_focusable = []
		self._index = -1
		self._container = None
		self._msg_list_node = None

	def _key_press(self):
		"""Context manager marking a key script so _lists() never blocks on a UIA scan."""
		plugin = self

		class _Scope:
			def __enter__(self):
				plugin._in_key_press += 1
				self._memo = _KeyMemoScope()
				self._memo.__enter__()
				return self

			def __exit__(self, *exc):
				self._memo.__exit__(*exc)
				plugin._in_key_press = max(0, plugin._in_key_press - 1)
				return False

		return _Scope()

	def _invalidate_cache(self):
		"""Clear per-window list, stop-list, and focus caches and advance generation."""
		self._fg_cache = None
		self._lists_cache.clear()
		self._stops_cache.clear()
		self._refresh_pending.clear()
		self._refresh_token += 1
		self._cache_gen += 1
		self._chat_row_cache.clear()
		self._last_chat_list_key = None

	def apply_cache_ttl(self, seconds=None):
		"""Update the live cache lifetime immediately (no restart) and clear the list cache."""
		if seconds is None:
			seconds = get_setting("cacheTtlSeconds")
		ttl = clamp_cache_ttl(seconds)
		self.CACHE_TTL = float(ttl)
		self._invalidate_cache()
		return ttl

	def apply_store_build_support(self, enabled=None):
		"""Invalidate cached lists immediately when Store build support is toggled."""
		self._browse_mode_hint_given = False
		self._invalidate_cache()
		return bool(get_setting("storeBuildSupport") if enabled is None else enabled)

	def _maybe_announce_browse_mode_hint(self):
		"""Speak a one-time hint when Store build support is ON and Browse Mode blocks a shortcut."""
		if not bool(get_setting("storeBuildSupport")):
			return False
		if not gesture_is_browse_mode():
			self._browse_mode_hint_given = False
			return False
		if self._browse_mode_hint_given:
			return False
		self._browse_mode_hint_given = True
		# Translators: One-time hint spoken when Store build support is on and a shortcut fails while Browse Mode is active.
		speak_now(_("Browse Mode is active in WhatsApp. Press F5 to switch mode."))
		return True

	def _schedule_lists_refresh(self, fg, win_key):
		"""Queue at most one time-sliced deferred list scan per window via core.callLater."""
		if self._terminated or win_key is None or win_key in self._refresh_pending:
			return False
		self._refresh_pending.add(win_key)
		token = self._refresh_token
		try:
			core.callLater(0, self._refresh_lists_async, fg, win_key, token)
			return True
		except Exception:
			self._refresh_pending.discard(win_key)
			return False

	def _finalize_lists_scan(self, fg, win_key, result, header_node, elapsed_ms, max_slice_ms=None):
		now = time.monotonic()
		self._last_lists_scan_ms = elapsed_ms
		self._last_lists_max_slice_ms = elapsed_ms if max_slice_ms is None else max_slice_ms
		self._record_timing("lists_scan", elapsed_ms, cache_hit=False)
		cur_header = _chat_header_title(fg, header_node)
		msg_node, chat_node = result[0][0], result[1][0]
		msg_rid = _runtime_id(msg_node)
		chat_rid = _runtime_id(chat_node)
		new_chat_key = (
			("rid", chat_rid)
			if chat_rid is not None
			else (element_key(chat_node) if chat_node is not None else None)
		)
		# Build the complete tuple first, then swap in a single assignment so
		# readers never observe a half-built entry; bump _cache_gen once swapped.
		new_entry = (now, cur_header, header_node, result, msg_rid, chat_rid)
		self._lists_cache[win_key] = new_entry
		if self._last_fg_hwnd_key is None:
			self._last_fg_hwnd_key = win_key
		if new_chat_key != self._last_chat_list_key:
			self._chat_row_cache.clear()
			self._last_chat_list_key = new_chat_key
		self._stops_cache.clear()
		self._cache_gen += 1
		return result

	def _scan_and_swap_lists(self, fg, win_key):
		"""Run _classify_lists_with_meta and atomically swap the complete entry in."""
		self._cache_misses += 1
		t0 = time.perf_counter()
		result, header_node = _classify_lists_with_meta(
			fg, store_fallback=bool(get_setting("storeBuildSupport"))
		)
		elapsed_ms = (time.perf_counter() - t0) * 1000.0
		return self._finalize_lists_scan(
			fg, win_key, result, header_node, elapsed_ms, max_slice_ms=elapsed_ms
		)

	def _refresh_lists_async(
		self,
		fg,
		win_key,
		token,
		scanner=None,
		slice_budget_ms=SCAN_SLICE_BUDGET_MS,
		slice_node_limit=SCAN_SLICE_NODE_LIMIT,
	):
		"""Time-sliced deferred list refresh via core.callLater (~18 ms slices, <= 50 ms cap)."""
		if self._terminated or token != self._refresh_token:
			self._refresh_pending.discard(win_key)
			return
		cur_fg = self._whatsapp_window()
		target_fg = cur_fg if (cur_fg is not None and self._win_key(cur_fg) == win_key) else fg
		if target_fg is None or self._win_key(target_fg) != win_key:
			self._refresh_pending.discard(win_key)
			return
		if cur_fg is not None and self._win_key(cur_fg) != win_key:
			self._refresh_pending.discard(win_key)
			return
		if scanner is None:
			self._cache_misses += 1
			try:
				focus = api.getFocusObject()
			except Exception:
				focus = None
			scanner = _IncrementalListClassifier(
				target_fg,
				max_depth=SCAN_MAX_DEPTH,
				cap=SCAN_NODE_CAP,
				focus=focus,
				store_fallback=bool(get_setting("storeBuildSupport")),
			)
		done, _slice_ms = scanner.step(
			slice_budget_ms=slice_budget_ms,
			slice_node_limit=slice_node_limit,
		)
		if not done:
			try:
				self._refresh_pending.add(win_key)
				core.callLater(
					1,
					self._refresh_lists_async,
					target_fg,
					win_key,
					token,
					scanner,
					slice_budget_ms,
					slice_node_limit,
				)
				return
			except Exception:
				scanner.run_all()
		self._refresh_pending.discard(win_key)
		result, header_node = scanner.result
		self._finalize_lists_scan(
			target_fg,
			win_key,
			result,
			header_node,
			scanner.total_scan_ms,
			max_slice_ms=scanner.max_slice_ms,
		)

	def _lists(self, fg, force=False):
		"""Return ((msg_node, msg_kids), (chat_node, chat_kids)) from per-window cache.

		Cache key is window_handle_key with entries replaced in one atomic assignment.
		On a key press (self._in_key_press > 0), never block for a UIA scan: serve the
		fresh or stale entry immediately (or empty on cold cache) and queue a deferred
		refresh via core.callLater so lists_scan always lands after the key's timing.
		"""
		win_key = self._win_key(fg)
		now = time.monotonic()
		entry = None if force else self._lists_cache.get(win_key)
		if entry is not None:
			ts, cached_header, header_node, result, msg_rid, chat_rid = entry
			(msg_node, _msg_kids), (chat_node, _chat_kids) = result
			expired = (now - ts) >= self.CACHE_TTL
			# Trigger 3: open chat's header title changed.
			cur_header = None if expired else _chat_header_title(fg, header_node)
			header_changed = (not expired) and (cur_header is None or cur_header != cached_header)
			# Trigger 4: cached list node disappeared or moved to another window.
			nodes_ok = (
				(not expired)
				and (not header_changed)
				and _cached_list_valid(fg, msg_node, cached_rid=msg_rid)
				and _cached_list_valid(fg, chat_node, cached_rid=chat_rid)
			)
			# Trigger 5: cache lifetime (self.CACHE_TTL) expired.
			if not expired and not header_changed and nodes_ok:
				self._cache_hits += 1
				return result
			if self._in_key_press > 0 and not force:
				# Serve stale entry immediately and refresh asynchronously after this key!
				self._schedule_lists_refresh(fg, win_key)
				return result
			self._invalidate_cache()
			return self._scan_and_swap_lists(fg, win_key)
		if self._in_key_press > 0 and not force:
			# Cold cache on a key press: return immediately without blocking and warm asynchronously.
			self._schedule_lists_refresh(fg, win_key)
			return ((None, []), (None, []))
		return self._scan_and_swap_lists(fg, win_key)

	def _index_of_focus(self):
		try:
			focus = api.getFocusObject()
		except Exception:
			return -1
		if focus is None:
			return -1
		fkey = element_key(focus) if self._stop_keys else None
		for i, stop in enumerate(self._stops):
			if stop is focus:
				return i
			if fkey is not None and i < len(self._stop_keys) and self._stop_keys[i] == fkey:
				return i
			if not self._stop_keys and same_element(stop, focus):
				return i
		return -1

	def _build_stops(self, container):
		stops = [container]
		stops.extend(collect_controls(container, include_unnamed=True))
		return stops

	def _get_stops(self, container):
		"""Return cached (stops, focusable_flags, stop_keys) for (container, _cache_gen)."""
		if container is None:
			return [], [], []
		ckey = element_key(container)
		cache_key = (ckey, self._cache_gen) if ckey is not None else None
		if cache_key is not None:
			cached = self._stops_cache.get(cache_key)
			if cached is not None:
				return cached
		stops = self._build_stops(container)
		stop_keys = [element_key(s) for s in stops]
		stop_focusable = [is_focusable(s) for s in stops]
		entry = (stops, stop_focusable, stop_keys)
		if cache_key is not None:
			if len(self._stops_cache) > 64:
				self._stops_cache.clear()
			self._stops_cache[cache_key] = entry
		return entry

	def _sync_to_stop(self, stop, focus_control=True, stop_key=None, known_focusable=None, stop_idx=None):
		"""Keep NVDA navigator/braille in sync; use keyboard focus only where focusable."""
		if stop is None:
			return
		try:
			api.setNavigatorObject(stop)
		except Exception:
			pass
		if not focus_control:
			return
		if stop_key is None:
			stop_key = element_key(stop)
		if stop_key in self._unfocusable_keys:
			return
		focusable = is_focusable(stop) if known_focusable is None else known_focusable
		if not focusable:
			return
		self._internal_focus = True
		try:
			stop.setFocus()
		except Exception:
			if stop_key is not None:
				self._unfocusable_keys.add(stop_key)
			if stop_idx is not None and 0 <= stop_idx < len(self._stop_focusable):
				self._stop_focusable[stop_idx] = False
		finally:
			self._internal_focus = False

	def _start_from(self, message, at_end=False, prefix=None, msg_list_node=None):
		if prefix is None:
			# Translators: Default announcement prefix when moving to a message.
			prefix = _("Message")
		if message is None:
			# Translators: Spoken when no message is available because no chat is open.
			speak_now(_("No message found. Open a chat with Enter first."))
			return False
		self._container = message
		if msg_list_node is not None:
			self._msg_list_node = msg_list_node
		self._stops, self._stop_focusable, self._stop_keys = self._get_stops(message)
		if at_end and len(self._stops) > 1:
			self._index = len(self._stops) - 1
		else:
			self._index = 0
		stop = self._stops[self._index]
		skey = self._stop_keys[self._index] if self._index < len(self._stop_keys) else None
		sfocus = self._stop_focusable[self._index] if self._index < len(self._stop_focusable) else None
		self._sync_to_stop(stop, focus_control=True, stop_key=skey, known_focusable=sfocus, stop_idx=self._index)
		label = prefix
		if self._index > 0:
			# Translators: Position announcement for a part inside a message (e.g. "Message, 2 of 4").
			label = _("{prefix}, {current} of {total}").format(
				prefix=prefix, current=self._index + 1, total=len(self._stops)
			)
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
		if focus is None or _is_editable_focus(focus) or in_popup_or_dialog(focus):
			return None
		# Fast path: reuse cached row as long as the window and chat list node are unchanged.
		fkey = element_key(focus)
		win_key = self._win_key(fg)
		cached = self._chat_row_cache.get(fkey)
		if cached is not None and cached[0] == self._last_chat_list_key and cached[1] == win_key:
			return cached[2]
		msg_info, chat_info = self._lists(fg)
		row = find_chat_row_for(fg, focus, msg_info=msg_info, chat_info=chat_info)
		if fkey is not None and win_key in self._lists_cache:
			if len(self._chat_row_cache) > 64:
				self._chat_row_cache.clear()
			self._chat_row_cache[fkey] = (self._last_chat_list_key, win_key, row)
		return row

	def _in_chat_list(self, fg, focus=None):
		return self._chat_row_from_focus(fg, focus=focus) is not None

	def _focus_in_message_list(self, fg, focus):
		"""Return True ONLY when focus is verifiably inside the open chat's message list."""
		if focus is None or _is_editable_focus(focus) or in_popup_or_dialog(focus):
			return False
		if self._chat_row_from_focus(fg, focus) is not None:
			return False
		msg_info, _chat_info = self._lists(fg)
		msg_node, msg_kids = msg_info
		if msg_node is None or not msg_kids:
			return False
		return is_ancestor_of(msg_node, focus, max_hops=16)

	def _focus_unread_or_latest(self, kids, msg_list_node=None):
		if not kids:
			# Translators: Spoken when entering an open chat that has no visible messages yet.
			speak_now(_("No messages found yet."))
			return False
		target, is_unread = find_first_unread_message(kids)
		if is_unread:
			# Translators: Announcement prefix when focusing the first unread message.
			prefix = _("First unread message")
		else:
			# Translators: Announcement prefix when focusing a message.
			prefix = _("Message")
		return self._start_from(target, at_end=False, prefix=prefix, msg_list_node=msg_list_node)

	def _focus_first_unread_or_edit(self, fg):
		"""Focus the first unread message when opening a chat, or silently focus the message box."""
		(_msg_node, kids), _chat = self._lists(fg, force=True)
		target, is_unread = find_first_unread_message(kids)
		if is_unread and target is not None:
			# Translators: Announcement prefix when opening a chat directly at the first unread message.
			return self._start_from(target, at_end=False, prefix=_("First unread message"), msg_list_node=_msg_node)
		return self._focus_message_field(fg, silent=True)

	def _apply_open_action(self, fg, token=None, user_initiated=False):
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
			return self._open_full_chat_window(cur_fg, user_initiated=user_initiated, token=token, retries_left=10)
		if action == "first_unread":
			return self._focus_first_unread_or_edit(cur_fg)
		return False

	def _open_full_chat_window(self, fg, user_initiated=False, token=None, retries_left=10):
		if not user_initiated:
			if self._terminated:
				return False
			if token is not None and token != self._open_poll_token:
				return False
			cur_fg = self._whatsapp_window() or fg
			if cur_fg is None:
				return False
			fg = cur_fg
		(_msg, kids), _chat = self._lists(fg, force=True)
		read_caps = bool(get_setting("readAlbumCaptions"))
		lines = []
		for m in list(kids)[:400]:
			t = message_text(
				m,
				limit=2000,
				clean_hints=self._silence_hints,
				clean_phones=self._filter_phones,
				read_album_captions=read_caps,
			)
			if t:
				lines.append(t)
		if not lines:
			if user_initiated:
				# Translators: Spoken when the full chat reading window cannot find any messages.
				speak_now(_("Could not find chat messages. Press F11 to create a diagnostic dump."))
			elif retries_left > 0:
				try:
					core.callLater(
						500,
						self._open_full_chat_window,
						fg,
						False,
						token,
						retries_left - 1,
					)
				except Exception:
					pass
			return False
		try:
			# Translators: Title of the Browse Mode reading window showing the full visible chat.
			ui.browseableMessage("\n\n".join(lines), _("WhatsApp chat"), isHtml=False)
			return True
		except Exception:
			if user_initiated:
				# Translators: Spoken when opening the chat reading window fails.
				speak_now(_("Could not open the chat reading window."))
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
			self._apply_open_action(cur_fg, token=token, user_initiated=False)
			return
		if attempts_left > 1:
			core.callLater(350, self._poll_opened_chat, cur_fg, token, prev_title, prev_last_key, prev_count, attempts_left - 1)
			return
		if kids or action in ("focus_edit", "first_unread"):
			self._apply_open_action(cur_fg, token=token, user_initiated=False)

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
			# Translators: Spoken when the target chat row cannot be located.
			speak_now(_("Chat row not found."))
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
			# Translators: Spoken when keyboard focus fails to land on the intended chat row after retry.
			speak_now(_("Could not focus that chat row."))
			return False
		self._last_chat = actual
		self._reset()
		self._chat_row_cache.clear()
		name = self._clean_label(_name(actual))
		if announce_prefix:
			# Translators: Fallback label for an unnamed item in the chat list.
			item_name = name or _("item")
			# Translators: Spoken when a chat row is focused with a prefix (e.g. "Chat list, Rahul").
			speak_now(_("{prefix}, {name}").format(prefix=announce_prefix, name=item_name))
		else:
			# Translators: Fallback spoken text for an unnamed chat list entry.
			speak_now(name or _("Chat item"))
		return True

	def _current_container(self, fg):
		if self._container is not None:
			return self._container
		try:
			focus = api.getFocusObject()
		except Exception:
			focus = None
		if focus is not None:
			# Fast path: walk up/down from focus without re-scanning the entire UIA tree.
			if self._msg_list_node is not None and is_ancestor_of(self._msg_list_node, focus, max_hops=16):
				container = find_message_container(focus)
				if container is not None:
					return container
			(msg_node, kids), (chat_node, chat_kids) = self._lists(fg)
			if msg_node is not None:
				if same_element(focus, msg_node) and kids:
					return _unwrap_to_row(kids[-1])
				if is_ancestor_of(msg_node, focus, max_hops=16):
					container = find_message_container(focus)
					if container is not None:
						return container
					if kids:
						return _unwrap_to_row(kids[-1])
			if chat_node is not None and chat_kids:
				if same_element(focus, chat_node) or is_ancestor_of(chat_node, focus, max_hops=12):
					return None
			if role_is(focus, *EDIT_ROLES):
				return _unwrap_to_row(kids[-1]) if kids else None
			if self._chat_row_from_focus(fg, focus) is not None:
				return None
			# Cold-cache / WebView2 section fallback: resolve the message under the focused
			# section or unnamed container, or the nearest message row sibling.
			if not role_is(focus, *LIST_ROLES, "DESKTOP", "WINDOW") and not in_popup_or_dialog(focus):
				container = find_message_container(focus)
				if container is not None:
					return container
		return None

	def _should_step(self, fg, allow_slider=False):
		"""True ONLY when focus is verifiably inside the open chat's message list."""
		try:
			focus = api.getFocusObject()
		except Exception:
			return False
		if focus is None or _is_editable_focus(focus) or in_popup_or_dialog(focus):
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
			self._stops, self._stop_focusable, self._stop_keys = self._get_stops(container)
			idx = self._index_of_focus()
			if idx < 0:
				return self._start_from(container, at_end=(not forward and not cross_message), msg_list_node=msg_node)
			self._index = idx

		if forward:
			if self._index + 1 < len(self._stops):
				self._index += 1
				stop = self._stops[self._index]
				skey = self._stop_keys[self._index] if self._index < len(self._stop_keys) else None
				sfocus = self._stop_focusable[self._index] if self._index < len(self._stop_focusable) else None
				self._sync_to_stop(stop, stop_key=skey, known_focusable=sfocus, stop_idx=self._index)
				# Translators: Position announcement when stepping through parts of a message.
				pos_prefix = _("{current} of {total}").format(current=self._index + 1, total=len(self._stops))
				self._speak_stop(stop, prefix=pos_prefix, controls=self._stops[1:])
				return True
			if not cross_message:
				# Translators: Spoken when pressing Right Arrow on the last part of a message.
				speak_now(_("Last part of this message. Press Down Arrow for the next message."))
				return True
			nxt = next_message_after(self._container, forward=True)
			if nxt is None:
				# Translators: Spoken when stepping past the last message in a chat.
				speak_now(_("End of chat messages."))
				return True
			# Translators: Announcement prefix when moving forward to the next message.
			return self._start_from(nxt, at_end=False, prefix=_("Next message"))

		# Backward
		if self._index > 0:
			self._index -= 1
			stop = self._stops[self._index]
			skey = self._stop_keys[self._index] if self._index < len(self._stop_keys) else None
			sfocus = self._stop_focusable[self._index] if self._index < len(self._stop_focusable) else None
			self._sync_to_stop(stop, stop_key=skey, known_focusable=sfocus, stop_idx=self._index)
			if self._index == 0:
				# Translators: Announcement prefix when returning to the main body of a message.
				prefix = _("Message")
			else:
				# Translators: Position announcement when stepping backward through parts of a message.
				prefix = _("{current} of {total}").format(current=self._index + 1, total=len(self._stops))
			self._speak_stop(stop, prefix=prefix, controls=self._stops[1:])
			return True

		if not cross_message:
			return False

		prev = next_message_after(self._container, forward=False)
		if prev is None:
			# Translators: Spoken when stepping before the first visible message in a chat.
			speak_now(_("First message in chat."))
			return True
		# Translators: Announcement prefix when moving backward to the previous message.
		return self._start_from(prev, at_end=True, prefix=_("Previous message"))

	def _go_to_chat_list(self, fg, announce_prefix=None, silent_if_missing=False):
		if announce_prefix is None:
			# Translators: Announcement prefix when moving focus back to the chat list.
			announce_prefix = _("Chat list")
		self._open_poll_token += 1
		_msg, chat = self._lists(fg)
		chat_node, chat_kids = chat
		if chat_node is None or not chat_kids:
			if not silent_if_missing:
				# Translators: Spoken when the chat list cannot be found.
				speak_now(_("Chat list not found."))
				self._maybe_announce_browse_mode_hint()
			return False
		try:
			focus = api.getFocusObject()
		except Exception:
			focus = None
		if focus is not None and is_ancestor_of(chat_node, focus, max_hops=16):
			self._reset()
			name = self._clean_label(_name(focus))
			# Translators: Fallback label for an unnamed item in the chat list.
			item_name = name or _("item")
			# Translators: Spoken when focus is already in the chat list.
			speak_now(_("{prefix}, {name}").format(prefix=announce_prefix, name=item_name))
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
			# Translators: Spoken when trying to enter messages with no chat open.
			speak_now(_("Open a chat with Enter first."))
			self._maybe_announce_browse_mode_hint()
			return False
		if prefer_unread:
			return self._focus_unread_or_latest(kids, msg_list_node=msg_node)
		# Translators: Announcement prefix when entering a chat at the latest message.
		return self._start_from(kids[-1], at_end=False, prefix=_("Message"), msg_list_node=msg_node)

	def _focus_message_field(self, fg, silent=False):
		field = find_editable(fg, store_fallback=bool(get_setting("storeBuildSupport")))
		if field is None:
			if not silent:
				# Translators: Spoken when the message input edit box cannot be found.
				speak_now(_("Message input box not found."))
				self._maybe_announce_browse_mode_hint()
			return False
		try:
			field.setFocus()
			self._reset()
			if not silent:
				# Translators: Spoken when focus moves to the chat message input box.
				speak_now(_("Message box"))
			return True
		except Exception:
			if not silent:
				# Translators: Spoken when focusing the message input box raises an error.
				speak_now(_("Could not focus the message input box."))
			return False

	def _open_message_window(self, fg, container):
		text = message_text(
			container,
			clean_hints=self._silence_hints,
			clean_phones=self._filter_phones,
			read_album_captions=bool(get_setting("readAlbumCaptions")),
		)
		if not text:
			# Translators: Spoken when no text could be extracted from a message.
			speak_now(_("Message text not found. Press F11 to create a diagnostic dump."))
			return
		try:
			# Translators: Title of the Browse Mode reading window showing a single message.
			ui.browseableMessage(text, _("Message"), isHtml=False)
		except Exception:
			speak_now(text)

	def _find_container_by_key(self, fg, target_key, container_hint=None):
		_msg, kids = self._lists(fg)[0]
		if target_key is not None:
			for k in kids:
				if element_key(k) == target_key:
					return k
		if container_hint is not None:
			for k in kids:
				if same_element(k, container_hint):
					return k
		# Check live focus/container in case the list cache hasn't refreshed yet
		cur = self._current_container(fg)
		if cur is not None:
			if target_key is not None and element_key(cur) == target_key:
				return cur
			if container_hint is not None and same_element(cur, container_hint):
				return cur
		if container_hint is not None:
			try:
				if message_text(container_hint, clean_hints=self._silence_hints, clean_phones=self._filter_phones):
					return container_hint
			except Exception:
				pass
		return None

	def _delayed_read_expanded_message(
		self,
		fg,
		target_key,
		initial_text="",
		speak_only=False,
		rounds_left=3,
		container_hint=None,
	):
		try:
			container = self._find_container_by_key(fg, target_key, container_hint=container_hint)
			if container is None:
				if rounds_left > 0:
					core.callLater(
						400,
						self._delayed_read_expanded_message,
						fg,
						target_key,
						initial_text,
						speak_only,
						rounds_left - 1,
						container_hint,
					)
					return
				if speak_only:
					if initial_text:
						# Translators: Spoken when Read more could not expand; reads the visible preview text.
						self._say(_("{text}. Could not expand. Reading what is shown.").format(text=initial_text))
					else:
						# Translators: Spoken when Read more could not expand and no preview text is available.
						self._say(_("Could not expand. Reading what is shown."))
				elif container_hint is not None:
					self._open_message_window(fg, container_hint)
				else:
					# Translators: Spoken when Read more could not expand.
					self._say(_("Could not expand. Reading what is shown."))
				return

			cur_text = message_text(container, clean_hints=self._silence_hints, clean_phones=self._filter_phones, read_album_captions=bool(get_setting("readAlbumCaptions")))
			more = find_button_by_words(container, READ_MORE_WORDS, max_depth=3, cap=80)
			if more is not None and rounds_left > 0:
				try:
					more.doAction()
				except Exception:
					_click_object_screen_center(more)
				core.callLater(
					400,
					self._delayed_read_expanded_message,
					fg,
					target_key,
					initial_text,
					speak_only,
					rounds_left - 1,
					container,
				)
				return
			if speak_only and rounds_left > 0 and (not cur_text or len(cur_text) <= len(initial_text)):
				core.callLater(
					400,
					self._delayed_read_expanded_message,
					fg,
					target_key,
					initial_text,
					speak_only,
					rounds_left - 1,
					container,
				)
				return
			if not cur_text and rounds_left > 0:
				core.callLater(
					400,
					self._delayed_read_expanded_message,
					fg,
					target_key,
					initial_text,
					speak_only,
					rounds_left - 1,
					container,
				)
				return

			if speak_only:
				unexpanded = (not cur_text) or (len(cur_text) <= len(initial_text))
			else:
				unexpanded = (more is not None and len(cur_text) <= len(initial_text)) or (not cur_text)
			best_text = cur_text if len(cur_text) > len(initial_text) else (cur_text or initial_text)
			if unexpanded:
				if speak_only:
					if best_text:
						# Translators: Spoken when Read more could not expand; reads the visible message text.
						self._say(_("{text}. Could not expand. Reading what is shown.").format(text=best_text))
					else:
						# Translators: Spoken when Read more could not expand and no text was found.
						self._say(_("Could not expand. Reading what is shown."))
				else:
					self._open_message_window(fg, container)
				return

			if speak_only:
				# Translators: Spoken when no text could be read from the expanded message.
				self._say(best_text or _("Message text not found."))
			else:
				self._open_message_window(fg, container)
		except Exception as e:
			if initial_text and speak_only:
				# Translators: Spoken when an error occurs while expanding a message; reads what was already shown.
				self._say(_("{text}. Could not expand. Reading what is shown.").format(text=initial_text))
			else:
				# Translators: Spoken when reading a message raises an unexpected error.
				self._say(_("Could not read the message: {error}.").format(error=type(e).__name__))

	def _read_or_expand_message(self, fg, container, speak_only=False):
		"""Expand all 'Read more' sections automatically, then speak or open reading window."""
		try:
			if container is None:
				# Translators: Spoken when trying to read or expand a message with none found.
				self._say(_("No message found."))
				return
			initial_text = message_text(container, clean_hints=self._silence_hints, clean_phones=self._filter_phones, read_album_captions=bool(get_setting("readAlbumCaptions")))
			target_key = element_key(container)
			more = find_button_by_words(container, READ_MORE_WORDS, max_depth=3, cap=80)
			if more is not None:
				try:
					more.doAction()
				except Exception:
					_click_object_screen_center(more)
				core.callLater(
					400,
					self._delayed_read_expanded_message,
					fg,
					target_key,
					initial_text,
					speak_only,
					3,
					container,
				)
				return
			if speak_only:
				# Translators: Spoken when the focused message has no readable text.
				self._say(initial_text or _("Message text not found."))
			else:
				self._open_message_window(fg, container)
		except Exception as e:
			# Translators: Spoken when reading or expanding a message raises an error.
			self._say(_("Could not read the message: {error}.").format(error=type(e).__name__))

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
			# Translators: Spoken when the Select option cannot be found in the opened message menu.
			speak_now(_("Select option not found. If the menu opened, choose Select manually."))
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
			# Translators: Spoken when multi-select mode for messages is turned on.
			speak_now(_("Selection mode enabled. Use Down/Up Arrow and Shift+Space to select or unselect more messages."))
		except Exception:
			# Translators: Spoken when the Select menu item is focused but could not be activated automatically.
			speak_now(_("Focused Select option. Press Enter."))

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
				# Translators: Spoken after falling back to WhatsApp's native reactions shortcut.
				speak_now(_("Opened reactions shortcut."))
			else:
				# Translators: Spoken when the React option cannot be found in the opened message menu.
				speak_now(_("Reaction option not found. If the menu opened, choose React manually."))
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
			# Translators: Spoken when the emoji reactions picker opens.
			speak_now(_("Opened reactions."))
		except Exception:
			# Translators: Spoken when the React button is focused but could not be activated automatically.
			speak_now(_("Focused reaction button. Press Enter."))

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
					# Translators: Spoken when a chat or message context menu is opened.
					speak_now(_("Opened menu."))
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
			# Translators: Spoken when a context menu is opened via Shift+F10 fallback.
			speak_now(_("Opened menu."))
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
			# Translators: Spoken when the Download menu option cannot be found.
			speak_now(_("Download option not found. If the menu opened, choose Download, or press F11 for a dump."))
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
			# Translators: Spoken when clicking the Download button fails.
			speak_now(_("Could not activate the Download button."))
			return
		# Translators: Spoken when a file download has been triggered.
		speak_now(_("Download started, waiting for the file."))
		self._thread = threading.Thread(target=self._wait_for_file, args=(before, folder), daemon=True)
		self._thread.start()

	def _wait_for_file(self, before, folder):
		found = find_new_download(before, folder, timeout=12.0, poll=0.3)
		if not found:
			core.callLater(
				0,
				ui.message,
				# Translators: Spoken when no newly downloaded file appeared in the Downloads folder.
				_("No new file detected. If WhatsApp opened a Save dialog, choose a location and press Enter."),
			)
			return
		ok = copy_paths_to_clipboard([found])
		name = os.path.basename(found)
		if ok:
			core.callLater(
				0,
				ui.message,
				# Translators: Spoken when a downloaded file is copied to the Windows clipboard.
				_("Copied {name} to the clipboard. Press Ctrl+V in a folder, email, or chat to paste it.").format(name=name),
			)
		else:
			core.callLater(
				0,
				ui.message,
				# Translators: Spoken when a file downloaded successfully but copying it to the clipboard failed.
				_("{name} was downloaded to Downloads, but could not be placed on the clipboard.").format(name=name),
			)

	def _is_play_control(self, obj):
		if obj is None or role_is(obj, "LINK"):
			return False
		if not role_is(obj, "BUTTON", "TOGGLEBUTTON", "SLIDER"):
			return False
		combined = (_name(obj) + " " + _desc(obj)).lower()
		if not combined.strip():
			return False
		if any(w in combined for w in DOWNLOAD_WORDS):
			return False
		if "play or pause" in combined:
			return True
		return any(w in combined for w in PLAY_WORDS)

	def _find_play_control(self, container, max_depth=4, cap=80):
		"""Find a play/pause button or audio-play slider inside a message container."""
		if container is None:
			return None
		if self._is_play_control(container):
			return container
		fallback = None
		for node, _depth in iter_descendants(container, max_depth=max_depth, cap=cap):
			if not role_is(node, "BUTTON", "TOGGLEBUTTON"):
				continue
			combined = (_name(node) + " " + _desc(node)).lower()
			if not combined.strip() or any(w in combined for w in DOWNLOAD_WORDS):
				continue
			if "play" in combined or "play or pause" in combined:
				return node
			if fallback is None and any(w in combined for w in PLAY_WORDS):
				fallback = node
		return fallback

	def _playback_snapshot(self, obj, container=None):
		name_val = ""
		desc_val = ""
		val_str = ""
		try:
			name_val = _name(obj)
			desc_val = _desc(obj)
			val_str = _value(obj)
		except Exception:
			pass
		scope = container
		if scope is None:
			try:
				scope = find_message_container(obj) or _parent(obj) or obj
			except Exception:
				scope = obj
		sliders = []
		play_controls = []
		if scope is not None:
			try:
				for node, _depth in iter_descendants(scope, max_depth=4, cap=50):
					if role_is(node, "SLIDER"):
						sliders.append((_name(node), _value(node)))
					elif role_is(node, "BUTTON", "TOGGLEBUTTON"):
						txt = (_name(node) + " " + _desc(node)).lower()
						if "play or pause" in txt or any(w in txt for w in PLAY_WORDS):
							play_controls.append((_name(node), _desc(node), _value(node)))
			except Exception:
				pass
		return (name_val, desc_val, val_str, bool(sliders), tuple(sliders[:2]), tuple(play_controls[:4]))

	def _verify_playback_step(self, obj, container, before, step):
		if self._terminated:
			return
		try:
			after = self._playback_snapshot(obj, container)
			if after != before:
				# Translators: Spoken only after a voice message control's state confirms playback started.
				speak_now(_("Playing."))
				return
			if step == 1:
				core.callLater(800, self._verify_playback_step, obj, container, before, 2)
				return
			if step == 2:
				_click_object_screen_center(obj)
				core.callLater(400, self._verify_playback_step, obj, container, before, 3)
				return
			# Translators: Spoken when voice message playback did not start after activation and screen click fallback.
			speak_now(_("Could not start playback. Press Enter on the Play button, or open the message menu and choose Play."))
		except Exception:
			# Translators: Spoken when checking voice message playback state raises an error.
			speak_now(_("Could not start playback. Press Enter on the Play button, or open the message menu and choose Play."))

	def _activate_obj(self, obj, gesture=None, open_text_fallback=False, container=None):
		if obj is None:
			# Translators: Spoken when trying to activate with no message or control focused.
			speak_now(_("Move to a message or button first."))
			return
		if not role_is(obj, *CONTROL_ROLES) and open_text_fallback:
			fg = self._whatsapp_window()
			if fg is not None:
				self._open_message_window(fg, obj)
				return
		is_play = self._is_play_control(obj)
		snap_container = container if container is not None else (find_message_container(obj) or self._container if is_play else None)
		before = self._playback_snapshot(obj, snap_container) if is_play else None
		self._internal_focus = True
		try:
			obj.setFocus()
		except Exception:
			pass
		finally:
			self._internal_focus = False
		if is_play:
			try:
				obj.doAction()
			except Exception:
				pass
			core.callLater(400, self._verify_playback_step, obj, snap_container, before, 1)
			return
		try:
			obj.doAction()
			label = describe_control_label(obj, controls=self._stops[1:] if self._stops else None)
			# Translators: Spoken after pressing a non-playback control such as Download or a link.
			speak_now(_("Pressed {label}.").format(label=label))
			return
		except Exception:
			pass
		if gesture is not None:
			self._pass_through(gesture)
		else:
			# Translators: Spoken when a control was focused but could not be activated automatically.
			speak_now(_("Focused {label}. Press Enter.").format(label=describe_control_label(obj)))

	# ------------------------------------------------------------ events

	def event_foreground(self, obj, nextHandler):
		try:
			was_wa = self._was_in_whatsapp
			now_wa = is_whatsapp_object(obj)
			self._was_in_whatsapp = now_wa
			self._last_fg_hwnd_key = self._win_key(obj)
			self._open_poll_token += 1
			self._invalidate_cache()
			self._reset()
			if now_wa:
				# Pre-warm the per-window list cache asynchronously after foreground switch.
				self._schedule_lists_refresh(obj, self._last_fg_hwnd_key)
			if now_wa and not was_wa:
				self._maybe_auto_check_updates()
				if get_setting("onOpenAction") != "do_nothing":
					token = self._open_poll_token
					core.callLater(500, self._apply_open_action, obj, token, False)
		except Exception:
			pass
		finally:
			nextHandler()

	def event_gainFocus(self, obj, nextHandler):
		try:
			if not self._internal_focus:
				try:
					fg = api.getForegroundObject()
				except Exception:
					fg = None
				if (self._was_in_whatsapp or self._lists_cache) and (
					fg is None or not is_whatsapp_object(fg, obj)
				):
					self._invalidate_cache()
					self._reset()
					self._was_in_whatsapp = False
					return
				# Keep _chat_row_cache valid unless the window or chat list node changed.
				win_key = self._win_key(fg) if fg is not None else None
				if win_key != self._last_fg_hwnd_key:
					self._invalidate_cache()
					self._last_fg_hwnd_key = win_key
				elif win_key is not None:
					entry = self._lists_cache.get(win_key)
					if entry is not None:
						_ts, _hdr, _hdr_node, result, _msg_rid, chat_rid = entry
						chat_node = result[1][0]
						if chat_node is not None and chat_rid is not None:
							if _runtime_id(chat_node) != chat_rid:
								self._invalidate_cache()
						elif chat_node is None and self._last_chat_list_key is not None:
							self._chat_row_cache.clear()
							self._last_chat_list_key = None
				if self._stops and self._container is not None:
					keep = (obj is self._container)
					if not keep:
						for stop in self._stops:
							if stop is obj:
								keep = True
								break
					if not keep and self._stop_keys:
						okey = element_key(obj)
						if okey is not None and okey in self._stop_keys:
							keep = True
					if not keep and not self._stop_keys:
						keep = same_element(obj, self._container) or any(
							same_element(stop, obj) for stop in self._stops
						)
					if not keep and self._msg_list_node is not None:
						keep = is_ancestor_of(self._msg_list_node, obj, max_hops=16)
					if not keep:
						self._reset()
		except Exception:
			pass
		finally:
			nextHandler()

	def _is_chat_list_header_obj(self, obj):
		if obj is None:
			return False
		if role_is(obj, "HEADER", "HEADING", "BANNER", "LIST", "TABLE", "TAB", "TOGGLEBUTTON", "GROUPING"):
			nm = (_name(obj) or "").lower()
			if any(w in nm for w in ("unread", "chats", "चैट", "अपठित", "ચેટ", "અપઠિત")):
				return True
		return False

	def event_nameChange(self, obj, nextHandler):
		try:
			if not self._terminated and get_setting("announceUnreadCount") and is_whatsapp_object(obj):
				if self._is_chat_list_header_obj(obj):
					count = _parse_unread_chat_count(_name(obj))
					if count is not None and count != self._last_unread_count:
						now = time.time()
						if (now - float(self._last_unread_announce_ts or 0.0)) >= UNREAD_ANNOUNCE_GAP_SEC:
							self._last_unread_count = count
							self._last_unread_announce_ts = now
							if count == 1:
								# Translators: Spoken when total unread chats count changes to 1.
								speak_now(_("1 unread chat"))
							else:
								# Translators: Spoken when total unread chats count changes (e.g. "3 unread chats").
								speak_now(_("{count} unread chats").format(count=count))
		except Exception:
			pass
		finally:
			nextHandler()

	def _step_chat_list_filtered(self, fg, forward=True):
		"""When optional chat filter is enabled, skip non-matching rows on Down/Up without altering WhatsApp."""
		if not get_setting("chatFilterEnabled"):
			return False
		mode = get_setting("chatFilterMode")
		if not mode or mode == "all":
			return False
		try:
			focus = api.getFocusObject()
		except Exception:
			return False
		row = self._chat_row_from_focus(fg, focus)
		if row is None:
			return False
		_msg_info, (chat_node, chat_kids) = self._lists(fg)
		if chat_node is None or not chat_kids:
			return False
		cur_idx = -1
		for i, item in enumerate(chat_kids):
			if same_element(item, row) or same_element(item, focus):
				cur_idx = i
				break
		if cur_idx < 0:
			return False
		step = 1 if forward else -1
		idx = cur_idx + step
		while 0 <= idx < len(chat_kids):
			cand = chat_kids[idx]
			if matches_chat_filter(cand, mode):
				self._focus_chat_row_verified(cand)
				return True
			idx += step
		# Translators: Spoken when the optional chat filter finds no more matching chats in the pressed direction.
		speak_now(_("No more matching chats."))
		return True

	# ------------------------------------------------------------ arrow / browser-like scripts

	@script(
		# Translators: Description shown in NVDA's Input Gestures dialog.
		description=_("Down arrow: in chat list pass through to reach every chat; in messages step to next part or message"),
		category=CATEGORY,
	)
	def script_arrowDown(self, gesture):
		t0 = time.perf_counter()
		try:
			with self._key_press():
				fg = self._whatsapp_window()
				if fg is None:
					return self._pass_through(gesture)
				if self._step_chat_list_filtered(fg, forward=True):
					return
				if not self._should_step(fg, allow_slider=True):
					return self._pass_through(gesture)
				self._step(fg, forward=True, cross_message=True)
		finally:
			self._record_timing("arrowDown", (time.perf_counter() - t0) * 1000.0)

	@script(
		# Translators: Description shown in NVDA's Input Gestures dialog.
		description=_("Up arrow: in chat list pass through to reach every chat; in messages step to previous part or message"),
		category=CATEGORY,
	)
	def script_arrowUp(self, gesture):
		t0 = time.perf_counter()
		try:
			with self._key_press():
				fg = self._whatsapp_window()
				if fg is None:
					return self._pass_through(gesture)
				if self._step_chat_list_filtered(fg, forward=False):
					return
				if not self._should_step(fg, allow_slider=True):
					return self._pass_through(gesture)
				self._step(fg, forward=False, cross_message=True)
		finally:
			self._record_timing("arrowUp", (time.perf_counter() - t0) * 1000.0)

	@script(
		# Translators: Description shown in NVDA's Input Gestures dialog.
		description=_("Right arrow: pass through in chat list (never sends Enter or filter keys); next part inside a message"),
		category=CATEGORY,
	)
	def script_arrowRight(self, gesture):
		t0 = time.perf_counter()
		try:
			with self._key_press():
				fg = self._whatsapp_window()
				if fg is None:
					return self._pass_through(gesture)
				try:
					focus = api.getFocusObject()
				except Exception:
					return self._pass_through(gesture)
				if role_is(focus, "SLIDER") or _is_editable_focus(focus) or in_popup_or_dialog(focus):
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
		# Translators: Description shown in NVDA's Input Gestures dialog.
		description=_("Left arrow: pass through in chat list; previous part or back to chat list from part 1 inside a message"),
		category=CATEGORY,
	)
	def script_arrowLeft(self, gesture):
		t0 = time.perf_counter()
		try:
			with self._key_press():
				fg = self._whatsapp_window()
				if fg is None:
					return self._pass_through(gesture)
				try:
					focus = api.getFocusObject()
				except Exception:
					return self._pass_through(gesture)
				if role_is(focus, "SLIDER") or _is_editable_focus(focus) or in_popup_or_dialog(focus):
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
		# Translators: Description shown in NVDA's Input Gestures dialog.
		description=_("Enter: pass through unchanged so WhatsApp handles Enter normally (use F3 / Alt+Enter to read full message)"),
		category=CATEGORY,
	)
	def script_smartEnter(self, gesture):
		t0 = time.perf_counter()
		try:
			with self._key_press():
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
		# Translators: Description shown in NVDA's Input Gestures dialog.
		description=_("Space: activate focused message control; pass through in chat list, plain text, and edit boxes"),
		category=CATEGORY,
	)
	def script_smartSpace(self, gesture):
		with self._key_press():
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
		# Translators: Description shown in NVDA's Input Gestures dialog.
		description=_("Applications / Shift+F10 / Insert+Space (NVDA+Space) / Shift+Enter: open context menu / More options"),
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
		# Translators: Description shown in NVDA's Input Gestures dialog.
		description=_("Ctrl+Space / Ctrl+Shift+Enter: open reaction emoji list for the current message"),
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
			# Translators: Spoken when trying to open reactions with no message found.
			speak_now(_("No message found."))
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
				# Translators: Spoken when the emoji reactions picker opens.
				speak_now(_("Opened reactions."))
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
			# Translators: Spoken after falling back to WhatsApp's native reactions shortcut.
			speak_now(_("Opened reactions shortcut."))
		else:
			# Translators: Spoken when no reactions option could be found.
			speak_now(_("Reaction option not found."))

	@script(
		# Translators: Description shown in NVDA's Input Gestures dialog.
		description=_("Shift+Space / Ctrl+Shift+S: select or unselect the current message"),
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
			# Translators: Spoken when trying to select a message with none found.
			speak_now(_("No message found."))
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
				if was_checked:
					# Translators: Spoken after unselecting a message in multi-select mode.
					speak_now(_("Message unselected."))
				else:
					# Translators: Spoken after selecting a message in multi-select mode.
					speak_now(_("Message selected."))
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
				# Translators: Spoken when message multi-select mode is enabled.
				speak_now(_("Selection mode enabled."))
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
			# Translators: Spoken when the Select option cannot be found.
			speak_now(_("Select option not found."))

	@script(
		# Translators: Description shown in NVDA's Input Gestures dialog.
		description=_("Tab: move cleanly from chat list to messages to message input box"),
		category=CATEGORY,
	)
	def script_smartTab(self, gesture):
		t0 = time.perf_counter()
		try:
			with self._key_press():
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
		# Translators: Description shown in NVDA's Input Gestures dialog.
		description=_("Shift+Tab: move back from message box to messages, or from messages to chat list"),
		category=CATEGORY,
	)
	def script_smartShiftTab(self, gesture):
		t0 = time.perf_counter()
		try:
			with self._key_press():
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

	def _check_chat_closed_after_escape(self, fg, prev_title, prev_msg_count):
		"""Speak 'Chat is now closed' only if Escape actually closed an open chat (not a menu/popup)."""
		if self._terminated or not get_setting("announceChatClosed"):
			return
		cur_fg = self._whatsapp_window() or fg
		if cur_fg is None:
			return
		try:
			focus = api.getFocusObject()
		except Exception:
			focus = None
		if focus is not None and in_popup_or_dialog(focus):
			return
		(_msg_node, kids), _chat = self._lists(cur_fg, force=True)
		new_title = clean_window_title(_name(cur_fg))
		closed = (prev_msg_count > 0 and len(kids or ()) == 0) or (
			bool(prev_title) and not new_title and len(kids or ()) == 0
		)
		if closed:
			# Translators: Spoken when Escape closes a private chat, group, channel, or community.
			speak_now(_("Chat is now closed"))

	@script(
		# Translators: Description shown in NVDA's Input Gestures dialog.
		description=_("Escape: close popups normally, or go back to chat list from messages"),
		category=CATEGORY,
	)
	def script_smartEscape(self, gesture):
		t0 = time.perf_counter()
		try:
			with self._key_press():
				fg = self._whatsapp_window()
				if fg is None:
					return self._pass_through(gesture)
				try:
					focus = api.getFocusObject()
				except Exception:
					return self._pass_through(gesture)
				if in_popup_or_dialog(focus):
					return self._pass_through(gesture)
				announce_close = bool(get_setting("announceChatClosed"))
				prev_title = ""
				prev_msg_count = 0
				if announce_close:
					prev_title = clean_window_title(_name(fg))
					(_msg_node, kids), _chat = self._lists(fg)
					prev_msg_count = len(kids or ())
				if role_is(focus, *EDIT_ROLES) and not (self._walking() and not is_focusable(self._container)):
					self._pass_through(gesture)
					if announce_close and (prev_msg_count > 0 or prev_title):
						try:
							core.callLater(300, self._check_chat_closed_after_escape, fg, prev_title, prev_msg_count)
						except Exception:
							pass
					return
				if (self._walking() and not is_focusable(self._container)) or self._should_step(fg, allow_slider=True):
					if self._go_to_chat_list(fg):
						if announce_close:
							# Translators: Spoken when Escape closes a private chat, group, channel, or community.
							speak_now(_("Chat is now closed"))
						return
				self._pass_through(gesture)
				if announce_close and (prev_msg_count > 0 or prev_title):
					try:
						core.callLater(300, self._check_chat_closed_after_escape, fg, prev_title, prev_msg_count)
					except Exception:
						pass
		finally:
			self._record_timing("smartEscape", (time.perf_counter() - t0) * 1000.0)

	# ------------------------------------------------------------ shortcut scripts

	@script(
		# Translators: Description shown in NVDA's Input Gestures dialog.
		description=_("Back to the chat list, focus where you left it (F6 / Alt+1)"),
		category=CATEGORY,
	)
	def script_backToChats(self, gesture):
		fg = self._whatsapp_window()
		if fg is None:
			return self._pass_through(gesture)
		self._go_to_chat_list(fg)

	@script(
		# Translators: Description shown in NVDA's Input Gestures dialog.
		description=_("Previous part of the message, or the previous message (F7)"),
		category=CATEGORY,
	)
	def script_previous(self, gesture):
		fg = self._whatsapp_window()
		if fg is None:
			return self._pass_through(gesture)
		if self._in_chat_list(fg):
			# Translators: Spoken when pressing F7 while focus is in the chat list.
			speak_now(_("In chat list. Press Enter to open a chat."))
			return
		self._step(fg, forward=False, cross_message=True)

	@script(
		# Translators: Description shown in NVDA's Input Gestures dialog.
		description=_("Next part of the message, or the next message (F8 / Alt+2)"),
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
		# Translators: Description shown in NVDA's Input Gestures dialog.
		description=_("Act on the part you are on: play, download, open (F9)"),
		category=CATEGORY,
	)
	def script_activate(self, gesture):
		fg = self._whatsapp_window()
		if fg is None:
			return self._pass_through(gesture)
		try:
			focus = api.getFocusObject()
		except Exception:
			focus = None
		obj = None
		container = None
		if focus is not None:
			if role_is(focus, "BUTTON", "TOGGLEBUTTON", "SLIDER") and self._is_play_control(focus):
				obj = focus
				container = find_message_container(focus) or _parent(focus) or focus
			elif role_is(focus, "SLIDER"):
				container = find_message_container(focus) or _parent(focus)
				obj = self._find_play_control(container) or focus
			elif role_is(focus, *CONTROL_ROLES):
				obj = focus
				container = find_message_container(focus)
			else:
				container = find_message_container(focus) or focus
				play_btn = self._find_play_control(container)
				obj = play_btn if play_btn is not None else container
		else:
			if self._stops and 0 <= self._index < len(self._stops):
				obj = self._stops[self._index]
				container = self._container
			else:
				obj = self._current_container(fg)
				container = obj
		if obj is None:
			# Translators: Spoken when pressing F9 without a focused message or control.
			speak_now(_("Move to a message with Down Arrow or F8 first."))
			return
		self._activate_obj(obj, gesture=None, open_text_fallback=False, container=container)

	@script(
		# Translators: Description shown in NVDA's Input Gestures dialog.
		description=_("Copy current message text to clipboard when outside edit box (Ctrl+C)"),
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
		text = message_text(container, clean_hints=self._silence_hints, clean_phones=self._filter_phones, read_album_captions=bool(get_setting("readAlbumCaptions")))
		if not text:
			return self._pass_through(gesture)
		try:
			ok = api.copyToClip(text)
		except Exception:
			ok = False
		if ok:
			# Translators: Spoken after copying the current message text to the clipboard.
			speak_now(_("Message text copied."))
		else:
			# Translators: Spoken when copying message text to the clipboard fails.
			speak_now(_("Could not copy message text."))

	@script(
		# Translators: Description shown in NVDA's Input Gestures dialog.
		description=_("Download and copy the message's file to the clipboard (F10)"),
		category=CATEGORY,
	)
	def script_copyFile(self, gesture):
		with self._key_press():
			fg = self._whatsapp_window()
			if fg is None:
				return self._pass_through(gesture)
			container = self._current_container(fg)
			if container is None:
				# Translators: Spoken when F10 is pressed with no message focused.
				speak_now(_("Move to a message first, then press F10."))
				return
			before, folder = snapshot_downloads()
			if not folder:
				# Translators: Spoken when the Windows Downloads folder cannot be located.
				speak_now(_("Downloads folder not found."))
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
				# Translators: Spoken when no Download button or message menu button can be found.
				speak_now(_("Download button not found. Open the message menu and choose Download, or press F11 for a dump."))
				return
			try:
				menu.setFocus()
				menu.doAction()
			except Exception:
				# Translators: Spoken when opening the message menu to find Download fails.
				speak_now(_("Could not open the message menu."))
				return
			core.callLater(450, self._delayed_find_and_download, before, folder, 3)

	@script(
		# Translators: Description shown in NVDA's Input Gestures dialog.
		description=_("Go to the message input field (F2 / Alt+D)"),
		category=CATEGORY,
	)
	def script_messageField(self, gesture):
		fg = self._whatsapp_window()
		if fg is None:
			return self._pass_through(gesture)
		self._focus_message_field(fg)

	@script(
		# Translators: Description shown in NVDA's Input Gestures dialog.
		description=_("Expand Read more and read the whole message in a Browse Mode window (F3 / Alt+Enter)"),
		category=CATEGORY,
	)
	def script_readMessage(self, gesture):
		fg = self._whatsapp_window()
		if fg is None:
			return self._pass_through(gesture)
		container = self._current_container(fg)
		self._read_or_expand_message(fg, container)

	@script(
		# Translators: Description shown in NVDA's Input Gestures dialog.
		description=_("Read the whole chat in a Browse Mode window (optional: F4 / Alt+Shift+R)"),
		category=CATEGORY,
	)
	def script_readChat(self, gesture):
		fg = self._whatsapp_window()
		if fg is None:
			return self._pass_through(gesture)
		self._open_full_chat_window(fg, user_initiated=True)

	@script(
		# Translators: Description shown in NVDA's Input Gestures dialog.
		description=_("Toggle NVDA Browse Mode inside WhatsApp (NVDA+Shift+Space / F5 / Alt+B)"),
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
			# Translators: Spoken when Browse Mode is unavailable in the current WhatsApp window.
			speak_now(_("Browse Mode is not available in this window. Focus Mode already lets you navigate with Arrows, Enter, Space, and Tab."))
			return
		try:
			ti.passThrough = not bool(ti.passThrough)
			if ti.passThrough:
				# Translators: Spoken after switching from Browse Mode to Focus Mode.
				speak_now(_("Focus Mode enabled. Navigate with Arrows, Enter, Space, and Tab."))
			else:
				self._reset()
				# Translators: Spoken after switching from Focus Mode to Browse Mode.
				speak_now(_("Browse Mode enabled. Navigate like a standard web page."))
		except Exception:
			# Translators: Spoken when toggling Browse Mode fails.
			speak_now(_("Press F5 or NVDA+Shift+Space to toggle Browse Mode."))

	@script(
		# Translators: Description shown in NVDA's Input Gestures dialog.
		description=_("Toggle silencing repetitive WhatsApp usage hints (Ctrl+Shift+H)"),
		category=CATEGORY,
	)
	def script_toggleHints(self, gesture):
		self._silence_hints = not self._silence_hints
		if self._silence_hints:
			# Translators: Spoken when silencing repetitive WhatsApp usage hints is turned on.
			speak_now(_("Repetitive usage hints muted."))
		else:
			# Translators: Spoken when silencing repetitive WhatsApp usage hints is turned off.
			speak_now(_("Repetitive usage hints restored."))

	@script(
		# Translators: Description shown in NVDA's Input Gestures dialog.
		description=_("Open simple help guide in a reading window (Ctrl+F1 / Alt+Shift+H)"),
		category=CATEGORY,
	)
	def script_showHelp(self, gesture):
		try:
			# Translators: Title of the built-in help guide reading window.
			ui.browseableMessage(HELP_TEXT, _("WhatsApp Focus Walker Help"), isHtml=False)
		except Exception:
			# Translators: Spoken when opening the help reading window fails.
			speak_now(_("Could not open the Help window."))

	def _focus_call_control(self, fg, words, label):
		btn = find_control_by_words_roles(fg, words, roles=("BUTTON", "TOGGLEBUTTON", "MENUBUTTON"))
		if btn is None and bool(get_setting("storeBuildSupport")):
			btn = find_control_by_words_store(fg, words, roles=("BUTTON", "TOGGLEBUTTON", "MENUBUTTON"))
		if btn is None:
			# Translators: Spoken when the voice or video call button cannot be found.
			self._say(_("{label} button not found. Open a chat first.").format(label=label))
			self._maybe_announce_browse_mode_hint()
			return
		self._internal_focus = True
		try:
			btn.setFocus()
		except Exception:
			pass
		finally:
			self._internal_focus = False
		# Translators: Spoken after safely focusing the voice or video call button without dialing.
		self._say(_("{label} button focused. Press Enter to start the call.").format(label=label))

	def _open_section(self, fg, section_key, label):
		store_on = bool(get_setting("storeBuildSupport"))
		if section_key == "chats":
			# Translators: Announcement prefix for the Chats section.
			if self._go_to_chat_list(fg, announce_prefix=_("Chats"), silent_if_missing=store_on):
				return
		words = SECTION_WORDS.get(section_key, ())
		btn = find_control_by_words_roles(fg, words, roles=NAV_CONTROL_ROLES)
		used_position = False
		if btn is None and store_on:
			btn = find_control_by_words_store(fg, words, roles=NAV_CONTROL_ROLES)
			if btn is None:
				btn = find_section_by_position(fg, section_key)
				if btn is not None:
					used_position = True
		if btn is None:
			# Translators: Spoken when a WhatsApp navigation section button cannot be found.
			self._say(_("{label} section not found.").format(label=label))
			self._maybe_announce_browse_mode_hint()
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
			if used_position:
				# Translators: Spoken after opening a WhatsApp section guessed by its position in the 6-item rail.
				self._say(_("Opened {label} by position.").format(label=label))
			else:
				# Translators: Spoken after opening a WhatsApp section such as Status or Calls.
				self._say(_("Opened {label}.").format(label=label))
		except Exception:
			if used_position:
				# Translators: Spoken when a position-guessed section button was focused but could not be opened automatically.
				self._say(_("Focused {label} by position. Press Enter.").format(label=label))
			else:
				# Translators: Spoken when a WhatsApp section button was focused but could not be opened automatically.
				self._say(_("Focused {label}. Press Enter.").format(label=label))

	@script(
		# Translators: Description shown in NVDA's Input Gestures dialog.
		description=_("Read WhatsApp 'Link with phone number' pairing code character-by-character and copy it (F12)"),
		category=CATEGORY,
	)
	def script_readLinkCode(self, gesture):
		fg = self._whatsapp_window()
		if fg is None:
			return self._pass_through(gesture)
		code = find_link_code(fg)
		if not code:
			# Translators: Spoken when F12 is pressed and no phone-number login pairing code is visible.
			self._say(_("No WhatsApp phone-link code found on this screen. Open Link with phone number first, then press F12."))
			return
		spoken_code = format_link_code_speech(code)
		copied = False
		try:
			copied = bool(api.copyToClip(code))
		except Exception:
			copied = False
		if copied:
			# Translators: Spoken after reading and copying the phone-number login pairing code.
			self._say(_("Link code: {code}. Copied to clipboard.").format(code=spoken_code))
		else:
			# Translators: Spoken after reading the phone-number login pairing code without copying.
			self._say(_("Link code: {code}.").format(code=spoken_code))

	@script(
		# Translators: Description shown in NVDA's Input Gestures dialog.
		description=_("Read the current open chat title (Alt+T)"),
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
			# Translators: Spoken when announcing the title of the open chat.
			self._say(_("Chat: {title}").format(title=title))
			return
		wtitle = clean_window_title(_name(fg))
		if wtitle:
			# Translators: Spoken when announcing the title of the open chat from the window title.
			self._say(_("Chat: {title}").format(title=self._clean_label(wtitle)))
			return
		# Translators: Spoken when no open chat title can be detected.
		self._say(_("No open chat title found."))

	@script(
		# Translators: Description shown in NVDA's Input Gestures dialog.
		description=_("Toggle filtering unsaved international phone numbers from speech (Alt+Shift+P)"),
		category=CATEGORY,
	)
	def script_togglePhoneFilter(self, gesture):
		self._filter_phones = not self._filter_phones
		if self._filter_phones:
			# Translators: Spoken when filtering phone numbers from speech is enabled.
			self._say(_("Phone number filter enabled."))
		else:
			# Translators: Spoken when filtering phone numbers from speech is disabled.
			self._say(_("Phone number filter disabled."))

	@script(
		# Translators: Description shown in NVDA's Input Gestures dialog.
		description=_("Open the last spoken message in a Browse Mode reading window (Alt+Shift+X)"),
		category=CATEGORY,
	)
	def script_reviewLastSpoken(self, gesture):
		if not self._last_spoken:
			# Translators: Spoken when requesting to review or repeat text before anything has been spoken.
			speak_now(_("Nothing spoken yet by WhatsApp Focus Walker."))
			return
		try:
			# Translators: Title of the reading window showing the last spoken message.
			ui.browseableMessage(self._last_spoken, _("Last spoken text"), isHtml=False)
		except Exception:
			speak_now(self._last_spoken)

	@script(
		# Translators: Description shown in NVDA's Input Gestures dialog.
		description=_("Focus the Voice Call button in the current chat without dialing (Alt+Shift+C)"),
		category=CATEGORY,
	)
	def script_focusVoiceCall(self, gesture):
		fg = self._whatsapp_window()
		if fg is None:
			return self._pass_through(gesture)
		# Translators: Label for the Voice Call button in a chat.
		self._focus_call_control(fg, VOICE_CALL_WORDS, _("Voice call"))

	@script(
		# Translators: Description shown in NVDA's Input Gestures dialog.
		description=_("Focus the Video Call button in the current chat without dialing (Alt+Shift+V)"),
		category=CATEGORY,
	)
	def script_focusVideoCall(self, gesture):
		fg = self._whatsapp_window()
		if fg is None:
			return self._pass_through(gesture)
		# Translators: Label for the Video Call button in a chat.
		self._focus_call_control(fg, VIDEO_CALL_WORDS, _("Video call"))

	def _invoke_call_control(self, fg, action):
		if action == "accept":
			# Check active-call state first so we never try to accept while already in a call.
			active_btn = find_control_by_words_roles(
				fg, _ACTIVE_CALL_BUTTON_WORDS, roles=("BUTTON", "TOGGLEBUTTON")
			)
			if active_btn is not None:
				# Translators: Spoken when pressing the accept-call shortcut while a call is already active.
				speak_now(_("A call is already in progress."))
				return False
			words = _parse_word_list(get_setting("callAcceptWords"), CALL_ACCEPT_DEFAULT)
		else:
			words = _parse_word_list(get_setting("callDeclineWords"), CALL_DECLINE_DEFAULT)
		btn = find_control_by_words_roles(fg, words, roles=("BUTTON", "TOGGLEBUTTON"))
		if btn is None and bool(get_setting("storeBuildSupport")):
			btn = find_control_by_words_store(fg, words, roles=("BUTTON", "TOGGLEBUTTON"))
		if btn is None:
			# Translators: Spoken when no incoming call accept or decline button is found.
			speak_now(_("No incoming call found."))
			self._maybe_announce_browse_mode_hint()
			return False
		self._internal_focus = True
		try:
			btn.setFocus()
		except Exception:
			pass
		finally:
			self._internal_focus = False
		try:
			btn.doAction()
		except Exception:
			if not _click_object_screen_center(btn):
				# Translators: Spoken when the call button was found and focused but could not be pressed automatically.
				speak_now(_("Focused {label}. Press Enter.").format(label=describe_control_label(btn)))
				return False
		if action == "accept":
			# Translators: Spoken after pressing the incoming call Accept button.
			speak_now(_("Accepted call."))
		else:
			# Translators: Spoken after pressing the incoming call Decline button.
			speak_now(_("Declined call."))
		return True

	@script(
		# Translators: Description shown in NVDA's Input Gestures dialog.
		description=_("Accept an incoming WhatsApp call when Call shortcuts is enabled (Ctrl+Alt+A)"),
		category=CATEGORY,
	)
	def script_acceptCall(self, gesture):
		fg = self._whatsapp_window()
		if fg is None or not get_setting("callShortcuts"):
			return self._pass_through(gesture)
		self._invoke_call_control(fg, "accept")

	@script(
		# Translators: Description shown in NVDA's Input Gestures dialog.
		description=_("Decline an incoming WhatsApp call when Call shortcuts is enabled (Ctrl+Alt+D)"),
		category=CATEGORY,
	)
	def script_declineCall(self, gesture):
		fg = self._whatsapp_window()
		if fg is None or not get_setting("callShortcuts"):
			return self._pass_through(gesture)
		self._invoke_call_control(fg, "decline")

	@script(
		# Translators: Description shown in NVDA's Input Gestures dialog.
		description=_("Jump to Chats (Alt+Shift+1)"),
		category=CATEGORY,
	)
	def script_openChatsSection(self, gesture):
		fg = self._whatsapp_window()
		if fg is None:
			return self._pass_through(gesture)
		# Translators: Name of the Chats section in WhatsApp.
		self._open_section(fg, "chats", _("Chats"))

	@script(
		# Translators: Description shown in NVDA's Input Gestures dialog.
		description=_("Jump to Status / Updates (Alt+Shift+2)"),
		category=CATEGORY,
	)
	def script_openStatusSection(self, gesture):
		fg = self._whatsapp_window()
		if fg is None:
			return self._pass_through(gesture)
		# Translators: Name of the Status / Updates section in WhatsApp.
		self._open_section(fg, "status", _("Status / Updates"))

	@script(
		# Translators: Description shown in NVDA's Input Gestures dialog.
		description=_("Jump to Communities (Alt+Shift+3)"),
		category=CATEGORY,
	)
	def script_openCommunitiesSection(self, gesture):
		fg = self._whatsapp_window()
		if fg is None:
			return self._pass_through(gesture)
		# Translators: Name of the Communities section in WhatsApp.
		self._open_section(fg, "communities", _("Communities"))

	@script(
		# Translators: Description shown in NVDA's Input Gestures dialog.
		description=_("Jump to Channels (Alt+Shift+4)"),
		category=CATEGORY,
	)
	def script_openChannelsSection(self, gesture):
		fg = self._whatsapp_window()
		if fg is None:
			return self._pass_through(gesture)
		# Translators: Name of the Channels section in WhatsApp.
		self._open_section(fg, "channels", _("Channels"))

	@script(
		# Translators: Description shown in NVDA's Input Gestures dialog.
		description=_("Jump to Calls (Alt+Shift+5)"),
		category=CATEGORY,
	)
	def script_openCallsSection(self, gesture):
		fg = self._whatsapp_window()
		if fg is None:
			return self._pass_through(gesture)
		# Translators: Name of the Calls section in WhatsApp.
		self._open_section(fg, "calls", _("Calls"))

	@script(
		# Translators: Description shown in NVDA's Input Gestures dialog.
		description=_("Jump to Meta AI (Alt+Shift+6)"),
		category=CATEGORY,
	)
	def script_openMetaAISection(self, gesture):
		fg = self._whatsapp_window()
		if fg is None:
			return self._pass_through(gesture)
		# Translators: Name of the Meta AI section in WhatsApp.
		self._open_section(fg, "meta_ai", _("Meta AI"))

	@script(
		# Translators: Description shown in NVDA's Input Gestures dialog.
		description=_("Expand all Read more sections and speak the complete message aloud (Ctrl+R)"),
		category=CATEGORY,
	)
	def script_speakCompleteMessage(self, gesture):
		try:
			fg = self._whatsapp_window()
			if fg is None:
				return self._pass_through(gesture)
			container = self._current_container(fg)
			self._read_or_expand_message(fg, container, speak_only=True)
		except Exception as e:
			# Translators: Spoken when reading the complete message raises an error.
			speak_now(_("Could not read the message: {error}.").format(error=type(e).__name__))

	@script(
		# Translators: Description shown in NVDA's Input Gestures dialog.
		description=_("Repeat the last spoken message aloud (Alt+Shift+L)"),
		category=CATEGORY,
	)
	def script_repeatLastSpoken(self, gesture):
		if not self._last_spoken:
			# Translators: Spoken when repeating text before anything has been spoken.
			speak_now(_("Nothing spoken yet by WhatsApp Focus Walker."))
			return
		speak_now(self._last_spoken)

	@script(
		# Translators: Description shown in NVDA's Input Gestures dialog.
		description=_("Move to the first unread message in the open chat (Alt+3)"),
		category=CATEGORY,
	)
	def script_firstUnreadMessage(self, gesture):
		fg = self._whatsapp_window()
		if fg is None:
			return self._pass_through(gesture)
		(_msg, kids), _chat = self._lists(fg)
		if not kids:
			# Translators: Spoken when jumping to unread messages with no chat open.
			self._say(_("No messages found. Open a chat first."))
			self._maybe_announce_browse_mode_hint()
			return
		target, is_unread = find_first_unread_message(kids)
		if not is_unread or target is None:
			# Translators: Spoken when the open chat contains no unread messages.
			self._say(_("No unread messages found in this chat."))
			return
		# Translators: Announcement prefix when jumping to the first unread message.
		self._start_from(target, at_end=False, prefix=_("First unread message"))

	@script(
		# Translators: Description shown in NVDA's Input Gestures dialog.
		description=_("Jump to the next unread chat in the chat list (Alt+U)"),
		category=CATEGORY,
	)
	def script_nextUnreadChat(self, gesture):
		fg = self._whatsapp_window()
		if fg is None:
			return self._pass_through(gesture)
		_msg, (chat_node, chat_kids) = self._lists(fg)
		if chat_node is None or not chat_kids:
			# Translators: Spoken when the chat list cannot be found.
			self._say(_("Chat list not found."))
			self._maybe_announce_browse_mode_hint()
			return
		store_on = bool(get_setting("storeBuildSupport"))
		unread_items = []
		for item in chat_kids:
			combined = (_name(item) + " " + _desc(item)).lower()
			if store_on and not combined.strip():
				combined = best_node_label(item).lower()
			if any(w in combined for w in UNREAD_WORDS):
				unread_items.append(item)
		if not unread_items:
			# Translators: Spoken when no unread chats are found in the chat list.
			self._say(_("No unread chats found."))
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
		# Translators: Announcement prefix when jumping to the next unread chat.
		self._focus_chat_row_verified(target, announce_prefix=_("Unread chat"))

	@script(
		# Translators: Description shown in NVDA's Input Gestures dialog.
		description=_("Safely focus the Voice Message / Microphone record button (Alt+M)"),
		category=CATEGORY,
	)
	def script_focusRecordVoice(self, gesture):
		fg = self._whatsapp_window()
		if fg is None:
			return self._pass_through(gesture)
		btn = find_control_by_words_roles(fg, RECORD_VOICE_WORDS, roles=("BUTTON", "TOGGLEBUTTON"))
		if btn is None:
			# Translators: Spoken when the voice message record button cannot be found.
			self._say(_("Voice record button not found. Open a chat first."))
			return
		self._internal_focus = True
		try:
			btn.setFocus()
		except Exception:
			pass
		finally:
			self._internal_focus = False
		# Translators: Spoken after focusing the voice message record button without starting recording.
		self._say(_("Voice record button focused. Press Enter to start recording."))

	@script(
		# Translators: Description shown in NVDA's Input Gestures dialog.
		description=_("Close an open audio/video player or dismiss a promo banner (Alt+0)"),
		category=CATEGORY,
	)
	def script_closeMediaPlayer(self, gesture):
		fg = self._whatsapp_window()
		if fg is None:
			return self._pass_through(gesture)
		btn = find_control_by_words_roles(fg, CLOSE_PLAYER_WORDS, roles=("BUTTON",))
		if btn is None:
			# Translators: Spoken when no open media player close button is found.
			self._say(_("No open player or close button found."))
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
			# Translators: Spoken after closing an open audio or video player.
			self._say(_("Closed player."))
		except Exception:
			# Translators: Spoken when the close player button is focused but not activated automatically.
			self._say(_("Focused close button. Press Enter."))

	# ------------------------------------------------------------ auto-update

	def _maybe_auto_check_updates(self):
		if self._terminated:
			return
		if not get_setting("autoCheckUpdates"):
			return
		now = time.time()
		state_data = load_update_state()
		last_check = max(float(state_data.get("last_check") or 0.0), float(self._last_auto_check_ts or 0.0))
		if last_check > 0.0 and (now - last_check) < UPDATE_SAFETY_GAP_SEC:
			return
		self._last_auto_check_ts = now
		self.start_update_check(manual=False)

	def _run_scheduled_update_retry(self, token, attempt):
		if self._terminated or token != self._update_retry_token:
			return
		if not get_setting("autoCheckUpdates"):
			return
		self._last_auto_check_ts = time.time()
		self.start_update_check(manual=False, attempt=attempt)

	def _log_update_info(self, message):
		if log is None:
			return
		try:
			log.info(f"whatsAppFocusWalker update: {message}")
		except Exception:
			pass

	def start_update_check(self, manual=False, attempt=1):
		if self._terminated:
			return
		with self._update_lock:
			if manual:
				# Cancel any pending auto-retry; manual checks run immediately with no gap.
				self._update_retry_token += 1
				self._log_update_info(f"manual check started (current={ADDON_VERSION}, attempt={attempt})")
			if self._update_thread is not None and self._update_thread.is_alive():
				if manual:
					self._pending_manual_check = True
					self._log_update_info("manual check joined running check thread")
					# Translators: Spoken when the user starts a manual update check while one is already running.
					speak_now(_("Checking for updates."))
				return
			self._pending_manual_check = False
			if manual:
				# Translators: Spoken immediately when a manual update check starts.
				speak_now(_("Checking for updates."))
			self._update_thread = threading.Thread(
				target=self._update_worker,
				args=(manual, attempt),
				daemon=True,
			)
			self._update_thread.start()

	def _consume_manual_flag(self, manual):
		with self._update_lock:
			is_manual = bool(manual or self._pending_manual_check)
			self._pending_manual_check = False
			return is_manual

	def _update_worker(self, manual=False, attempt=1):
		try:
			now = time.time()
			err = ""
			if fetch_latest_release is _ORIG_FETCH_LATEST_RELEASE:
				release, err = fetch_latest_release_detailed()
			else:
				try:
					release = fetch_latest_release()
					if release is None:
						err = "No published release found"
				except Exception as e:
					release = None
					err = type(e).__name__ or "Error"
			if self._terminated:
				return
			is_manual = self._consume_manual_flag(manual)
			self._last_update_check_at = time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(now))
			if release is None:
				self._last_update_result = "error"
				self._last_update_remote_tag = ""
				self._last_update_error = err or "Unknown error"
				if is_manual:
					self._log_update_info(f"result received: error ({self._last_update_error})")
					reason = str(self._last_update_error).strip().rstrip(".") or "Unknown error"
					# Translators: Spoken when checking for updates fails; followed by the short reason (HTTP status or exception name).
					msg = _("Could not check for updates. {reason}.").format(reason=reason)
					core.callLater(0, speak_now, msg)
				elif (
					attempt < UPDATE_MAX_ATTEMPTS
					and is_retryable_update_error(self._last_update_error)
					and get_setting("autoCheckUpdates")
				):
					self._update_retry_token += 1
					retry_token = self._update_retry_token
					try:
						core.callLater(
							UPDATE_RETRY_DELAY_MS,
							self._run_scheduled_update_retry,
							retry_token,
							attempt + 1,
						)
					except Exception:
						pass
				return
			self._update_retry_token += 1
			state_data = load_update_state()
			state_data["last_check"] = now
			save_update_state(state_data)
			remote_ver = str(release.get("version") or "").strip()
			remote_tag = str(release.get("tag_name") or remote_ver or "").strip()
			self._last_update_error = ""
			if not _has_direct_addon_asset(release):
				if is_newer_version(remote_ver, ADDON_VERSION):
					self._log_update_info(
						f"skipping release {remote_tag}: no .nvda-addon asset with safe GitHub download URL yet"
					)
				self._last_update_result = "up_to_date"
				self._last_update_remote_tag = "" if is_newer_version(remote_ver, ADDON_VERSION) else remote_tag
				if is_manual:
					self._log_update_info(f"result received: up_to_date (current={ADDON_VERSION})")
					core.callLater(
						0,
						speak_now,
						# Translators: Spoken when the installed add-on version is already the latest release.
						_("You have the latest version, {current}.").format(current=ADDON_VERSION),
					)
				return
			self._last_update_remote_tag = remote_tag
			if not is_newer_version(remote_ver, ADDON_VERSION):
				self._last_update_result = "up_to_date"
				if is_manual:
					self._log_update_info(f"result received: up_to_date (remote={remote_tag}, current={ADDON_VERSION})")
					core.callLater(
						0,
						speak_now,
						# Translators: Spoken when the installed add-on version is already the latest release.
						_("You have the latest version, {current}.").format(current=ADDON_VERSION),
					)
				return
			self._last_update_result = "update_available"
			if is_manual:
				self._log_update_info(f"result received: update_available (remote={remote_tag}, current={ADDON_VERSION})")
			skipped = str(state_data.get("skipped_version") or "").strip()
			notified = str(state_data.get("notified_version") or "").strip()
			if not is_manual:
				if skipped and skipped == remote_ver:
					return
				if notified and notified == remote_ver:
					return
			# Speak exactly one clear result line via core.callLater(0, speak_now, ...)
			# and pass announce=False so the update dialog does not repeat it.
			core.callLater(
				0,
				speak_now,
				# Translators: Spoken when an update check finds a newer add-on version on GitHub.
				_("New update available: {version}.").format(version=remote_ver),
			)
			core.callLater(0, self._schedule_update_notification, release, is_manual, False)
		except Exception as e:
			if self._terminated:
				return
			is_manual = self._consume_manual_flag(manual)
			reason = (type(e).__name__ or "Error").rstrip(".")
			self._last_update_result = "error"
			self._last_update_remote_tag = ""
			self._last_update_error = reason
			self._log_update_info(f"unexpected update check error: {reason}: {e}")
			if is_manual:
				# Translators: Spoken when checking for updates fails; followed by the short reason (HTTP status or exception name).
				msg = _("Could not check for updates. {reason}.").format(reason=reason)
				core.callLater(0, speak_now, msg)

	def _download_and_open_update(self, release):
		# Translators: Spoken when starting download of a newer add-on version.
		speak_now(_("Downloading WhatsApp Focus Walker {version}.").format(version=release.get("version", "")))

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
					# Translators: Spoken when downloading the update fails and the browser release page is opened.
					_("Direct download failed. Opened the GitHub release page in your browser."),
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
					# Translators: Spoken after downloading an update and launching NVDA's installer.
					_("Downloaded {filename} and opened the NVDA installer. Confirm installation and restart NVDA.").format(
						filename=os.path.basename(path)
					),
				)
			else:
				core.callLater(
					0,
					speak_now,
					# Translators: Spoken when the update downloaded successfully but could not be opened automatically.
					_("Downloaded update to {path}. Open it in File Explorer to install.").format(path=path),
				)

		threading.Thread(target=_worker, daemon=True).start()

	def _has_open_modal_window(self):
		"""Return True when an NVDA popup, message box, or wx modal dialog appears active."""
		if gui is not None:
			try:
				if bool(getattr(gui, "isInMessageBox", False)):
					return True
			except Exception:
				pass
			try:
				main_frame = getattr(gui, "mainFrame", None)
				if main_frame is not None and int(getattr(main_frame, "_popupCount", 0) or 0) > 0:
					return True
			except Exception:
				pass
		else:
			main_frame = None
		if wx is not None:
			try:
				active = wx.GetActiveWindow() if hasattr(wx, "GetActiveWindow") else None
				if active is not None and active is not main_frame:
					is_modal_fn = getattr(active, "IsModal", None)
					if callable(is_modal_fn) and is_modal_fn():
						return True
					dlg_cls = getattr(wx, "Dialog", None)
					if isinstance(dlg_cls, type) and isinstance(active, dlg_cls):
						return True
			except Exception:
				pass
			try:
				get_tlw = getattr(wx, "GetTopLevelWindows", None)
				if callable(get_tlw):
					for win in get_tlw():
						if win is None or win is main_frame:
							continue
						shown_fn = getattr(win, "IsShown", None)
						if callable(shown_fn) and not shown_fn():
							continue
						is_modal_fn = getattr(win, "IsModal", None)
						if callable(is_modal_fn) and is_modal_fn():
							return True
			except Exception:
				pass
		return False

	def _show_update_browseable(self, ver, release, notes, release_url, announce=True, manual=False):
		if announce:
			# Translators: Spoken when a newer add-on version is found on GitHub.
			ui.message(_("New update available: {version}.").format(version=ver))
		# Translators: Text shown in a browseable message when an update is available without a modal wx dialog.
		msg = _(
			"WhatsApp Focus Walker update available!\n\n"
			"Installed version: {current_version}\n"
			"New version: {new_version}\n"
			"Download link: {download_url}\n"
			"Release page: {release_url}\n\n"
			"{notes}"
		).format(
			current_version=ADDON_VERSION,
			new_version=ver,
			download_url=release.get("download_url") or release_url,
			release_url=release_url,
			notes=notes,
		)
		try:
			# Translators: Title of the fallback browseable message showing an available update.
			ui.browseableMessage(msg, _("WhatsApp Focus Walker Update ({version})").format(version=ver), isHtml=False)
			if manual:
				self._log_update_info(f"browseableMessage opened for {ver}")
		except Exception as e:
			if manual:
				self._log_update_info(f"browseableMessage failed for {ver}: {type(e).__name__}: {e}")
			ui.message(msg)

	def _schedule_update_notification(self, release, manual=False, announce=True):
		if self._terminated:
			return
		old_timer = self._update_notify_timer
		if old_timer is not None:
			try:
				old_timer.Stop()
			except Exception:
				pass
			self._update_notify_timer = None
		if manual:
			self._log_update_info(f"scheduling update notification in {UPDATE_DIALOG_DELAY_MS} ms")
		if wx is not None and hasattr(wx, "CallLater"):
			try:
				self._update_notify_timer = wx.CallLater(
					UPDATE_DIALOG_DELAY_MS,
					self._show_update_notification,
					release,
					manual,
					announce,
				)
				return
			except Exception as e:
				if manual:
					self._log_update_info(f"wx.CallLater failed ({type(e).__name__}: {e}), falling back to core.callLater")
		try:
			core.callLater(UPDATE_DIALOG_DELAY_MS, self._show_update_notification, release, manual, announce)
		except Exception as e:
			if manual:
				self._log_update_info(f"core.callLater failed for notification: {type(e).__name__}: {e}")

	def _show_update_notification(self, release, manual=False, announce=True):
		self._update_notify_timer = None
		if self._terminated:
			return
		# Translators: Fallback label when a new release version string is missing.
		ver = release.get("version", _("new version"))
		if not _has_direct_addon_asset(release):
			self._log_update_info(f"skipping update notification for {ver}: no .nvda-addon asset attached yet")
			return
		if manual:
			self._log_update_info(f"attempting to open update dialog for {ver}")
		if self._update_dialog_open:
			if manual:
				self._log_update_info("update dialog already open; skipping duplicate modal dialog")
				if announce:
					# Translators: Spoken when a manual check finds a newer version while the update dialog is already open.
					speak_now(_("New update available: {version}.").format(version=ver))
			return
		raw_ver = str(release.get("version") or "").strip()
		if raw_ver:
			state_data = load_update_state()
			notified = str(state_data.get("notified_version") or "").strip()
			if not manual and notified == raw_ver:
				return
			if notified != raw_ver:
				state_data["notified_version"] = raw_ver
				save_update_state(state_data)
		# Translators: Fallback release notes text shown when GitHub release notes are empty.
		notes = release.get("notes") or _("See the GitHub release page for full release notes.")
		release_url = release.get("release_url") or GITHUB_RELEASES_PAGE
		has_direct = _has_direct_addon_asset(release)

		if wx is None or gui is None:
			if manual:
				self._log_update_info("wx/gui unavailable; using browseableMessage fallback")
			self._show_update_browseable(ver, release, notes, release_url, announce=announce, manual=manual)
			return

		if self._has_open_modal_window():
			if manual:
				self._log_update_info("modal window or popup detected; skipping modal dialog and using browseableMessage")
			self._show_update_browseable(ver, release, notes, release_url, announce=announce, manual=manual)
			return

		if announce:
			# Translators: Spoken when a newer add-on version is found on GitHub.
			speak_now(_("New update available: {version}.").format(version=ver))

		self._update_dialog_open = True
		dlg = None
		popup_started = False
		parent = None
		try:
			parent = getattr(gui, "mainFrame", None)
			# Translators: Title of the dialog announcing a newer add-on release.
			dlg = wx.Dialog(parent, title=_("WhatsApp Focus Walker Update Available ({version})").format(version=ver))
			sizer = wx.BoxSizer(wx.VERTICAL)
			intro = wx.StaticText(
				dlg,
				# Translators: Introductory text inside the update available dialog.
				label=_(
					"A new version of WhatsApp Focus Walker is available.\n\n"
					"Installed version: {current_version}\n"
					"New version: {new_version}\n\n"
					"What's new:"
				).format(current_version=ADDON_VERSION, new_version=ver),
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
			if has_direct:
				# Translators: Primary button in update dialog to download and install the .nvda-addon file.
				dl_label = _("&Download && Install")
			else:
				# Translators: Primary button in update dialog to open the download page when no direct asset exists.
				dl_label = _("&Open Download Page")
			btn_download = wx.Button(dlg, wx.ID_YES, dl_label)
			btn_download.SetDefault()
			# Translators: Button in update dialog to open the GitHub release page.
			btn_page = wx.Button(dlg, wx.ID_ANY, _("Open &Release Page"))
			# Translators: Button in update dialog to skip automatic notifications for this version.
			btn_skip = wx.Button(dlg, wx.ID_NO, _("&Skip This Version"))
			# Translators: Button in update dialog to dismiss the dialog until later.
			btn_later = wx.Button(dlg, wx.ID_CANCEL, _("&Later"))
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
				if parent is not None and hasattr(parent, "prePopup"):
					parent.prePopup()
					popup_started = True
			except Exception:
				popup_started = False

			if manual:
				self._log_update_info(f"update dialog opened for {ver}")
			try:
				choice = dlg.ShowModal()
			finally:
				if popup_started:
					try:
						parent.postPopup()
					except Exception:
						pass
					popup_started = False
			if manual:
				self._log_update_info(f"update dialog closed for {ver} (choice={choice})")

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
				# Translators: Spoken after the user skips notifications for an update version.
				speak_now(_("Skipped version {version}. You can check again anytime from NVDA Tools menu, Alt+Shift+U, or NVDA+Ctrl+Shift+U.").format(version=ver))
		except Exception as e:
			if manual:
				self._log_update_info(f"update dialog failed for {ver}: {type(e).__name__}: {e}; using browseableMessage fallback")
			self._show_update_browseable(ver, release, notes, release_url, announce=False, manual=manual)
		finally:
			if popup_started and parent is not None:
				try:
					parent.postPopup()
				except Exception:
					pass
			if dlg is not None:
				try:
					dlg.Destroy()
				except Exception:
					pass
			self._update_dialog_open = False

	@script(
		# Translators: Description shown in NVDA's Input Gestures dialog.
		description=_("Check GitHub for a newer WhatsApp Focus Walker update (Alt+Shift+U or NVDA+Ctrl+Shift+U)"),
		category=CATEGORY,
	)
	def script_checkForUpdates(self, gesture):
		self.start_update_check(manual=True)

	@script(
		# Translators: Description shown in NVDA's Input Gestures dialog.
		description=_("Say where you are (F1)"),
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
			# Translators: Part of F1 location report when NVDA Browse Mode is active.
			parts.append(_("Browser Mode (Browse Mode)"))
		elif self._in_chat_list(fg):
			# Translators: Part of F1 location report when focus is in the chat list.
			parts.append(_("chat list"))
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
			# Translators: Position announcement inside a message for F1 location report.
			parts.append(_("{current} of {total}").format(current=self._index + 1, total=len(self._stops)))
			parts.append(
				describe_control_label(self._stops[self._index], controls=self._stops[1:])
				if role_is(self._stops[self._index], *CONTROL_ROLES)
				else strip_usage_hints(_name(self._stops[self._index]))
			)
		else:
			container = self._current_container(fg)
			if container is not None:
				# Translators: Part of F1 location report when focus is on a message.
				parts.append(_("message"))
				n = _name(container)
				parts.append(strip_usage_hints(n) if self._silence_hints else n)
		link_code = find_link_code(fg)
		if link_code:
			# Translators: Part of F1 location report when a WhatsApp phone-link code is visible.
			parts.append(_("Link code visible: {code}. Press F12 to repeat and copy").format(
				code=format_link_code_speech(link_code)
			))
		self._say(", ".join(p for p in parts if p) or "WhatsApp")

	@script(
		# Translators: Description shown in NVDA's Input Gestures dialog.
		description=_("Write a diagnostic dump to Documents (F11)"),
		category=CATEGORY,
	)
	def script_dump(self, gesture):
		fg = self._whatsapp_window()
		fg_rect = _fg_norm_rect(fg) if fg is not None else None
		lines = []
		lines.append(f"WhatsApp Focus Walker {ADDON_VERSION} diagnostic dump (structure only - no message text or contact names)")
		lines.append("NVDA: %s" % (getattr(buildVersion, "version", "unknown") if buildVersion else "unknown"))
		lines.append("Time: %s" % time.strftime("%Y-%m-%d %H:%M:%S"))
		browse_active = gesture_is_browse_mode()
		lines.append("Browse Mode active: %s" % browse_active)
		lines.append("Phone filter active: %s" % self._filter_phones)
		lines.append("Settings: onOpenAction=%s autoCheckUpdates=%s showAllChats=%s cacheTtlSeconds=%d storeBuildSupport=%s" % (
			get_setting("onOpenAction"),
			get_setting("autoCheckUpdates"),
			get_setting("showAllChats"),
			int(round(self.CACHE_TTL)),
			bool(get_setting("storeBuildSupport")),
		))
		lines.append("List cache: hits=%d misses=%d last_scan_ms=%.2f max_slice_ms=%.2f" % (
			self._cache_hits,
			self._cache_misses,
			self._last_lists_scan_ms,
			self._last_lists_max_slice_ms,
		))
		lines.append("Update check: time=%s result=%s remote_tag=%s error=%s" % (
			self._last_update_check_at or "never",
			self._last_update_result or "not checked",
			self._last_update_remote_tag or "none",
			self._last_update_error or "none",
		))
		link_code = find_link_code(fg) if fg is not None else ""
		lines.append("Phone-link code detected: %s" % bool(link_code))
		if fg is None:
			lines.append("Foreground window is not WhatsApp Desktop.")
		else:
			lines.append("Window: %s" % self._describe(fg, fg_rect=fg_rect))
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
		for depth_i in range(12):
			if cur is None:
				break
			lines.append("depth=%d %s" % (depth_i, self._describe(cur, fg_rect=fg_rect)))
			cur = _parent(cur)
		lines.append("")
		lines.append("== Focus subtree ==")
		lines.extend(self._dump_tree(focus, 0, 5, fg_rect=fg_rect))
		lines.append("")
		lines.append("== Lists found ==")
		if fg is not None:
			found_lists = find_lists(fg)
			lines.append("list_count=%d" % len(found_lists))
			for node, kids in found_lists:
				lines.append("%s child_count=%d avg=%0.1f" % (self._describe(node, fg_rect=fg_rect), len(kids), avg_name_len(kids)))
				for k in kids[:6]:
					lines.append("    - %s" % self._describe(k, fg_rect=fg_rect))
		lines.append("")
		lines.append("== Message container guess ==")
		container = find_message_container(focus)
		lines.append(self._describe(container, fg_rect=fg_rect) if container is not None else "none")
		dump_text = "\n".join(lines)
		if link_code:
			dump_text = dump_text.replace(link_code, "[REDACTED-CODE]")
			dump_text = dump_text.replace(link_code.replace("-", ""), "[REDACTED-CODE]")
		path = self._write_dump(dump_text)
		if not path:
			# Translators: Spoken when writing the diagnostic dump file fails.
			speak_now(_("Could not write the diagnostic dump."))
			return
		# Snapshot non-sensitive metadata on the main thread, then build and write the fuller
		# structure-only Store-build diagnostic dump on a background thread so F11 never freezes NVDA.
		settings_snapshot = {k: get_setting(k) for k in DEFAULT_SETTINGS}
		header_snapshot = {
			"addon_version": ADDON_VERSION,
			"nvda_version": getattr(buildVersion, "version", "unknown") if buildVersion else "unknown",
			"windows_version": self._windows_version_text(),
			"time": time.strftime("%Y-%m-%d %H:%M:%S"),
			"browse_mode": browse_active,
			"settings": settings_snapshot,
			"window_app": _app_name(fg),
			"focus_app": _app_name(focus),
			"process_name": self._process_name(fg or focus),
		}
		target_dir = os.path.dirname(path)
		t = threading.Thread(
			target=self._write_store_dump_worker,
			args=(fg, focus, link_code, path, target_dir, header_snapshot),
			daemon=True,
		)
		self._store_dump_thread = t
		t.start()

	def _windows_version_text(self):
		try:
			return platform.platform()
		except Exception:
			return "unknown"

	def _process_name(self, obj):
		if obj is None:
			return ""
		try:
			pn = getattr(obj, "processName", None)
			if pn:
				return str(pn)
		except Exception:
			pass
		try:
			am = getattr(obj, "appModule", None)
			if am is not None:
				for attr in ("processName", "appName"):
					val = getattr(am, attr, None)
					if val:
						return str(val)
		except Exception:
			pass
		return ""

	def _describe_store_node(self, obj, depth, path_str, fg_rect, kids_count):
		"""Describe a UIA node using structure only (no name, description, value, or coordinates)."""
		if obj is None:
			return f"depth={depth} path={path_str} None"
		cls = _node_class_name(obj)
		has_rect = _norm_rect(obj, fg_rect) is not None
		return (
			"depth=%d path=%s role=%s class=%r app=%r has_rect=%s children=%d"
			% (depth, path_str, role_text(obj), cls, _app_name(obj), has_rect, kids_count)
		)

	def _build_store_dump_text(
		self,
		fg,
		focus,
		link_code="",
		header_snapshot=None,
		max_depth=STORE_SCAN_MAX_DEPTH,
		cap=STORE_SCAN_NODE_CAP,
	):
		"""Build the structure-only full-window diagnostic text and stats for whatsapp-focus-dump-store.txt."""
		if header_snapshot is None:
			header_snapshot = {
				"addon_version": ADDON_VERSION,
				"nvda_version": getattr(buildVersion, "version", "unknown") if buildVersion else "unknown",
				"windows_version": self._windows_version_text(),
				"time": time.strftime("%Y-%m-%d %H:%M:%S"),
				"browse_mode": gesture_is_browse_mode(),
				"settings": {k: get_setting(k) for k in DEFAULT_SETTINGS},
				"window_app": _app_name(fg),
				"focus_app": _app_name(focus),
				"process_name": self._process_name(fg or focus),
			}
		lines = []
		lines.append(f"WhatsApp Focus Walker {header_snapshot['addon_version']} Store build diagnostic dump (structure only - no message text or contact names)")
		lines.append(f"NVDA: {header_snapshot['nvda_version']}")
		lines.append(f"Windows: {header_snapshot['windows_version']}")
		lines.append(f"Time: {header_snapshot['time']}")
		lines.append(f"Window appModule.appName: {header_snapshot['window_app'] or '(none)'}")
		lines.append(f"Focus appModule.appName: {header_snapshot['focus_app'] or '(none)'}")
		lines.append(f"Process name: {header_snapshot['process_name'] or '(none)'}")
		lines.append(f"Browse Mode active: {header_snapshot['browse_mode']}")
		settings_items = ", ".join(
			f"{k}={v}" for k, v in sorted(header_snapshot["settings"].items())
		)
		lines.append(f"Settings: {settings_items}")
		lines.append(f"Dump limits: max_depth={max_depth} node_cap={cap}")
		lines.append("")

		fg_rect = _fg_norm_rect(fg) if fg is not None else None
		nodes_visited = 0
		deepest_depth = 0
		hit_depth = False
		hit_cap = False
		usable_rects = 0
		none_rects = 0
		list_role_count = 0

		lines.append("== Full window subtree ==")
		if fg is None:
			lines.append("Foreground window is not WhatsApp Desktop.")
		else:
			stack = [(fg, 0, "0")]
			while stack and nodes_visited < cap:
				node, depth, path_str = stack.pop()
				nodes_visited += 1
				if depth > deepest_depth:
					deepest_depth = depth
				if role_is(node, *LIST_ROLES):
					list_role_count += 1
				if _norm_rect(node, fg_rect) is not None:
					usable_rects += 1
				else:
					none_rects += 1
				kids = _children(node)
				lines.append(self._describe_store_node(node, depth, path_str, fg_rect, len(kids)))
				if kids:
					if depth + 1 <= max_depth:
						for idx in range(len(kids) - 1, -1, -1):
							stack.append((kids[idx], depth + 1, f"{path_str}/{idx}"))
					else:
						hit_depth = True
			if stack and nodes_visited >= cap:
				hit_cap = True
		lines.append("")

		lines.append("== Scan results ==")
		if fg is None:
			lines.append("No WhatsApp foreground window.")
		else:
			scan_stats = find_lists_with_stats(fg, max_depth=SCAN_MAX_DEPTH, cap=SCAN_NODE_CAP)
			lines.append(
				"find_lists limits: SCAN_MAX_DEPTH=%d SCAN_NODE_CAP=%d"
				% (SCAN_MAX_DEPTH, SCAN_NODE_CAP)
			)
			lines.append(
				"find_lists stats: visited=%d deepest_depth=%d list_role_nodes=%d hit_depth=%s hit_cap=%s"
				% (
					scan_stats["visited"],
					scan_stats["deepest_depth"],
					scan_stats["list_role_count"],
					scan_stats["hit_depth"],
					scan_stats["hit_cap"],
				)
			)
			sroot, sreason = _find_store_scan_root(fg)
			lines.append(
				"Store fallback scan root: %s (role=%s class=%r); STORE_SCAN_MAX_DEPTH=%d STORE_SCAN_NODE_CAP=%d"
				% (
					sreason,
					role_text(sroot) if sroot is not None else "None",
					_node_class_name(sroot) if sroot is not None else "",
					STORE_SCAN_MAX_DEPTH,
					STORE_SCAN_NODE_CAP,
				)
			)
			if scan_stats["lists"]:
				for node, kids in scan_stats["lists"]:
					has_rect = _norm_rect(node, fg_rect) is not None
					lines.append(
						"  - role=%s class=%r children=%d has_rect=%s"
						% (role_text(node), _node_class_name(node), len(kids), has_rect)
					)
			else:
				lines.append("  (find_lists returned 0 lists)")
		lines.append("")

		lines.append("== Lookups ==")
		if fg is None:
			lines.append("No WhatsApp foreground window.")
		else:
			lookup_specs = []
			for sk in SECTION_ORDER:
				lookup_specs.append((f"section:{sk}", SECTION_WORDS.get(sk, ()), NAV_CONTROL_ROLES))
			lookup_specs.append(("voice_call", VOICE_CALL_WORDS, ("BUTTON", "TOGGLEBUTTON", "MENUBUTTON")))
			lookup_specs.append(("video_call", VIDEO_CALL_WORDS, ("BUTTON", "TOGGLEBUTTON", "MENUBUTTON")))
			for lkey, lwords, lroles in lookup_specs:
				cand, reason = find_control_lookup_diagnostic(fg, lwords, roles=lroles)
				if cand is not None:
					has_rect = _norm_rect(cand, fg_rect) is not None
					lines.append(
						"  %s: FOUND role=%s class=%r has_rect=%s (%s)"
						% (lkey, role_text(cand), _node_class_name(cand), has_rect, reason)
					)
				else:
					lines.append(f"  {lkey}: NONE ({reason})")
		lines.append("")

		lines.append("== Rects ==")
		lines.append(
			"usable_rects=%d none_rects=%d total_nodes=%d"
			% (usable_rects, none_rects, nodes_visited)
		)
		lines.append(
			"Full dump stats: nodes=%d deepest_depth=%d list_role_nodes=%d hit_depth=%s hit_cap=%s"
			% (nodes_visited, deepest_depth, list_role_count, hit_depth, hit_cap)
		)

		dump_text = "\n".join(lines)
		if link_code:
			dump_text = dump_text.replace(link_code, "[REDACTED-CODE]")
			dump_text = dump_text.replace(link_code.replace("-", ""), "[REDACTED-CODE]")
		stats = {
			"nodes": nodes_visited,
			"deepest_depth": deepest_depth,
			"hit_depth": hit_depth,
			"hit_cap": hit_cap,
			"list_role_count": list_role_count,
			"usable_rects": usable_rects,
			"none_rects": none_rects,
		}
		return dump_text, stats

	def _write_store_dump_worker(self, fg, focus, link_code, main_path, target_dir, header_snapshot):
		store_path = None
		stats = None
		try:
			dump_text, stats = self._build_store_dump_text(
				fg, focus, link_code=link_code, header_snapshot=header_snapshot
			)
			store_path = self._write_named_dump(
				dump_text, "whatsapp-focus-dump-store.txt", preferred_dir=target_dir
			)
		except Exception:
			store_path = None
		if store_path and stats is not None:
			if stats["hit_cap"]:
				# Translators: Spoken after writing both structure-only diagnostic dumps when the Store dump hit its node cap.
				msg = _(
					"Diagnostic dump saved to: {path} and {store_path}. "
					"It contains no message text, so it is safe to share. "
					"Store dump summary: {nodes} nodes, deepest depth {depth}, node cap reached, {lists} list nodes."
				).format(
					path=main_path,
					store_path=store_path,
					nodes=stats["nodes"],
					depth=stats["deepest_depth"],
					lists=stats["list_role_count"],
				)
			else:
				# Translators: Spoken after writing both structure-only diagnostic dumps when the Store dump finished below the node cap.
				msg = _(
					"Diagnostic dump saved to: {path} and {store_path}. "
					"It contains no message text, so it is safe to share. "
					"Store dump summary: {nodes} nodes, deepest depth {depth}, cap not reached, {lists} list nodes."
				).format(
					path=main_path,
					store_path=store_path,
					nodes=stats["nodes"],
					depth=stats["deepest_depth"],
					lists=stats["list_role_count"],
				)
		else:
			# Translators: Spoken when the regular structure-only dump succeeded but the extended Store dump could not be written.
			msg = _(
				"Diagnostic dump saved to: {path}. "
				"It contains no message text, so it is safe to share. "
				"Could not write the Store diagnostic dump."
			).format(path=main_path)
		try:
			core.callLater(0, speak_now, msg)
		except Exception:
			speak_now(msg)

	def _describe(self, obj, fg_rect=None):
		"""Describe a UIA node using structure only (no name, description, value, or coordinates)."""
		if obj is None:
			return "None"
		cls = _node_class_name(obj)
		kids_count = len(_children(obj))
		has_rect = _norm_rect(obj, fg_rect) is not None
		return "role=%s class=%r children=%d has_rect=%s app=%r" % (
			role_text(obj),
			cls,
			kids_count,
			has_rect,
			_app_name(obj),
		)

	def _dump_tree(self, obj, depth, max_depth, fg_rect=None):
		out = []
		if obj is None or depth > max_depth:
			return out
		out.append("%sdepth=%d %s" % ("  " * depth, depth, self._describe(obj, fg_rect=fg_rect)))
		for c in _children(obj)[:40]:
			out.extend(self._dump_tree(c, depth + 1, max_depth, fg_rect=fg_rect))
		return out

	def _write_named_dump(self, text, filename, preferred_dir=None):
		candidates = []
		if preferred_dir:
			candidates.append(preferred_dir)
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
			path = os.path.join(folder, filename)
			try:
				with open(path, "w", encoding="utf-8") as f:
					f.write(text)
				return path
			except Exception:
				continue
		return None

	def _write_dump(self, text):
		return self._write_named_dump(text, "whatsapp-focus-dump.txt")

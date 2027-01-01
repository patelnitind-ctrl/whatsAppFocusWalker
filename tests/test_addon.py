# -*- coding: utf-8 -*-
import ctypes
import importlib.util
import os
import sys
import tempfile
import threading
import time
import types
import unittest
from enum import IntEnum


# --- Build lightweight NVDA mocks ---
class FakeRole(IntEnum):
	DESKTOP = 1
	WINDOW = 2
	DIALOG = 3
	LIST = 4
	LISTITEM = 5
	TABLE = 6
	DATAGRID = 7
	ROW = 8
	TABLECELL = 9
	GROUPING = 10
	TREEVIEWITEM = 11
	BUTTON = 12
	TOGGLEBUTTON = 13
	SPLITBUTTON = 14
	MENUBUTTON = 15
	SLIDER = 16
	LINK = 17
	MENU = 18
	MENUBAR = 19
	POPUPMENU = 20
	MENUITEM = 21
	CHECKBOX = 22
	RADIOBUTTON = 23
	COMBOBOX = 24
	EDITABLETEXT = 25
	DOCUMENT = 26
	STATICTEXT = 27
	TREEVIEW = 28
	TAB = 29
	TABCONTROL = 30
	TOOLBAR = 31
	HEADER = 32
	BANNER = 33
	HEADING = 34
	DATAITEM = 35
	SECTION = 36
	GRAPHIC = 37


class FakeState(IntEnum):
	SELECTED = 1
	FOCUSABLE = 2
	CHECKED = 3


class FakeObj:
	def __init__(self, role, name="", desc="", value=None, app="", location=None, states=None, cls=""):
		self.role = role
		self.name = name
		self.description = desc
		self.value = value
		self.appModule = types.SimpleNamespace(appName=app)
		self.location = location
		self.states = set(states or ())
		self.windowClassName = cls
		self.parent = None
		self.children = []
		self.next = None
		self.previous = None
		self.treeInterceptor = None
		self.focused_count = 0
		self.action_count = 0
		self.selected_text = ""

	def add_child(self, child):
		if self.children:
			prev = self.children[-1]
			prev.next = child
			child.previous = prev
		child.parent = self
		self.children.append(child)
		return child

	def setFocus(self):
		self.focused_count += 1
		state["focus"] = self
		if state["plugin"] is not None:
			state["plugin"].event_gainFocus(self, lambda: None)

	def doAction(self):
		self.action_count += 1

	def makeTextInfo(self, pos):
		if pos == "selection" and self.selected_text:
			return types.SimpleNamespace(text=self.selected_text)
		return types.SimpleNamespace(text="")


class FakeGesture:
	def __init__(self, *identifiers):
		self.identifiers = list(identifiers)
		self.sent = 0

	def send(self):
		self.sent += 1


state = {
	"fg": None,
	"focus": None,
	"nav": None,
	"messages": [],
	"browseable": [],
	"copied": None,
	"canceled": 0,
	"call_later": [],
	"sent_keys": [],
	"plugin": None,
}


def install_mocks():
	api = types.ModuleType("api")
	api.getForegroundObject = lambda: state["fg"]
	api.getFocusObject = lambda: state["focus"]
	api.setNavigatorObject = lambda obj: state.__setitem__("nav", obj)
	api.copyToClip = lambda text: (state.__setitem__("copied", text) or True)

	controlTypes = types.ModuleType("controlTypes")
	controlTypes.Role = FakeRole
	controlTypes.State = FakeState
	controlTypes.roleLabels = {r: r.name.lower() for r in FakeRole}

	core = types.ModuleType("core")
	core.callLater = lambda delay_ms, fn, *args, **kwargs: state["call_later"].append((delay_ms, fn, args, kwargs))

	globalPluginHandler = types.ModuleType("globalPluginHandler")

	class _GlobalPlugin:
		def __init__(self):
			self._custom_map = {}

		def getScript(self, gesture):
			for gid in gesture.identifiers:
				if gid.lower() in self._custom_map:
					return self._custom_map[gid.lower()]
			return None

		def terminate(self):
			pass

	globalPluginHandler.GlobalPlugin = _GlobalPlugin

	keyboardHandler = types.ModuleType("keyboardHandler")

	class _KeyboardInputGesture:
		@classmethod
		def fromName(cls, name):
			obj = cls()
			obj.name = name
			return obj

		def send(self):
			state["sent_keys"].append(self.name)

	keyboardHandler.KeyboardInputGesture = _KeyboardInputGesture

	ui = types.ModuleType("ui")
	ui.message = lambda text: state["messages"].append(text)
	ui.browseableMessage = lambda text, title="", isHtml=False: state["browseable"].append((title, text, isHtml))

	speech = types.ModuleType("speech")
	speech.cancelSpeech = lambda: state.__setitem__("canceled", state["canceled"] + 1)

	scriptHandler = types.ModuleType("scriptHandler")

	def script(description="", category="", gesture=None, gestures=None):
		def decorator(fn):
			fn.__doc__ = description
			fn.category = category
			return fn
		return decorator

	scriptHandler.script = script

	buildVersion = types.ModuleType("buildVersion")
	buildVersion.version = "2026.3"

	config = types.ModuleType("config")

	class _FakeConf(dict):
		def __init__(self):
			super().__init__()
			self.spec = {}

	config.conf = _FakeConf()

	sys.modules["api"] = api
	sys.modules["controlTypes"] = controlTypes
	sys.modules["core"] = core
	sys.modules["globalPluginHandler"] = globalPluginHandler
	sys.modules["keyboardHandler"] = keyboardHandler
	sys.modules["ui"] = ui
	sys.modules["speech"] = speech
	sys.modules["scriptHandler"] = scriptHandler
	sys.modules["buildVersion"] = buildVersion
	sys.modules["config"] = config


install_mocks()

PLUGIN_PATH = os.path.abspath(
	os.path.join(os.path.dirname(__file__), "..", "globalPlugins", "whatsAppFocusWalker.py")
)
spec = importlib.util.spec_from_file_location("whatsAppFocusWalker", PLUGIN_PATH)
mod = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mod)


def build_whatsapp_tree(app="whatsapp.root", title="WhatsApp"):
	desktop = FakeObj(FakeRole.DESKTOP, "Desktop", app="explorer")
	fg = desktop.add_child(FakeObj(FakeRole.WINDOW, title, app=app, location=(0, 0, 1200, 800)))

	chat_list = fg.add_child(FakeObj(FakeRole.LIST, "Chats", app=app, location=(0, 0, 350, 800)))
	chat1 = chat_list.add_child(
		FakeObj(
			FakeRole.LISTITEM,
			"Rahul, Hello bhai, 10:15 AM, For more options, press right arrow to open menu.",
			app=app,
			location=(0, 50, 350, 110),
			states={FakeState.SELECTED},
		)
	)
	chat2 = chat_list.add_child(
		FakeObj(
			FakeRole.LISTITEM,
			"Priya, Good morning, 09:00 AM",
			app=app,
			location=(0, 110, 350, 170),
		)
	)

	msg_list = fg.add_child(FakeObj(FakeRole.LIST, "Messages", app=app, location=(350, 0, 1200, 720)))

	# Message 1: voice note with Play, Slider, Download
	m1 = msg_list.add_child(
		FakeObj(
			FakeRole.LISTITEM,
			"Rahul: Voice message 0:15, 10:10 AM, Delivered",
			app=app,
			location=(360, 100, 900, 180),
		)
	)
	m1_play = m1.add_child(FakeObj(FakeRole.BUTTON, "Play", app=app, location=(370, 120, 410, 160)))
	m1_slider = m1.add_child(FakeObj(FakeRole.SLIDER, "Seek", value="0:05", app=app, location=(420, 120, 700, 160)))
	m1_dl = m1.add_child(FakeObj(FakeRole.BUTTON, "Download", app=app, location=(710, 120, 760, 160)))
	# Duplicate COM wrapper with same role/name/location (different Python id!)
	m1_dl_dup = m1.add_child(FakeObj(FakeRole.BUTTON, "Download", app=app, location=(710, 120, 760, 160)))

	# Message 2: plain text message with unnamed menu button
	m2 = msg_list.add_child(
		FakeObj(
			FakeRole.LISTITEM,
			"You: Yeh ek lamba message hai jo line by line padha ja sakta hai, 10:12 AM, Read",
			app=app,
			location=(360, 200, 900, 280),
		)
	)
	m2_menu = m2.add_child(FakeObj(FakeRole.BUTTON, "", app=app, location=(850, 210, 880, 240)))

	# Message 3: long text with Read more + React button
	m3 = msg_list.add_child(
		FakeObj(
			FakeRole.LISTITEM,
			"Rahul: Bahut zaroori update hai aapke liye dhyan se padhiye, 10:15 AM",
			app=app,
			location=(360, 300, 900, 380),
		)
	)
	m3_more = m3.add_child(FakeObj(FakeRole.BUTTON, "Read more", app=app, location=(400, 340, 490, 370)))
	m3_react = m3.add_child(FakeObj(FakeRole.BUTTON, "Add reaction", app=app, location=(500, 340, 540, 370)))

	edit = fg.add_child(FakeObj(FakeRole.EDITABLETEXT, "Type a message", app=app, location=(360, 730, 1100, 790)))

	return types.SimpleNamespace(
		desktop=desktop,
		fg=fg,
		chat_list=chat_list,
		chat1=chat1,
		chat2=chat2,
		msg_list=msg_list,
		m1=m1,
		m1_play=m1_play,
		m1_slider=m1_slider,
		m1_dl=m1_dl,
		m1_dl_dup=m1_dl_dup,
		m2=m2,
		m2_menu=m2_menu,
		m3=m3,
		m3_more=m3_more,
		m3_react=m3_react,
		edit=edit,
	)


class TestWhatsAppFocusWalker(unittest.TestCase):
	def setUp(self):
		state["messages"].clear()
		state["browseable"].clear()
		state["call_later"].clear()
		state["sent_keys"].clear()
		state["copied"] = None
		state["canceled"] = 0
		state["nav"] = None
		sys.modules["config"].conf.clear()
		self.plugin = mod.GlobalPlugin()
		state["plugin"] = self.plugin
		self.tree = build_whatsapp_tree()
		state["fg"] = self.tree.fg
		state["focus"] = self.tree.m1

	def tearDown(self):
		self.plugin.terminate()
		state["plugin"] = None

	def test_dropfiles_struct_size_is_20_bytes(self):
		self.assertEqual(ctypes.sizeof(mod._DROPFILES), 20)

	def test_no_hijack_in_other_apps(self):
		for app, title in (
			("chrome", "WhatsApp - Google Chrome"),
			("msedge", "(3) WhatsApp - Microsoft Edge"),
			("firefox", "WhatsApp Web — Mozilla Firefox"),
			("notepad", "whatsapp notes.txt - Notepad"),
			("explorer", "WhatsApp"),
			("code", "whatsAppFocusWalker.py - Visual Studio Code"),
		):
			state["fg"] = FakeObj(FakeRole.WINDOW, title, app=app)
			state["focus"] = FakeObj(FakeRole.DOCUMENT, title, app=app)
			for key in (
				"kb:downArrow",
				"kb:upArrow",
				"kb:leftArrow",
				"kb:rightArrow",
				"kb:enter",
				"kb:space",
				"kb:tab",
				"kb:escape",
				"kb:nvda+space",
				"kb:control+space",
				"kb:shift+space",
				"kb:f1",
				"kb:f6",
				"kb:f11",
				"kb:f12",
				"kb:alt+t",
				"kb:alt+shift+p",
				"kb:alt+shift+x",
				"kb:alt+shift+c",
				"kb:alt+shift+v",
				"kb:alt+shift+2",
				"kb:alt+shift+6",
				"kb:alt+3",
				"kb:alt+u",
				"kb:alt+m",
				"kb:alt+0",
				"kb:alt+shift+l",
				"kb:alt+shift+u",
				"kb:applications",
				"kb:shift+f10",
				"kb:control+c",
			):
				self.assertIsNone(self.plugin.getScript(FakeGesture(key)), f"Hijacked {key} in {app} ({title})")

	def test_recognizes_all_whatsapp_desktop_hosts(self):
		for fg_app, focus_app, title in (
			("whatsapp", "whatsapp", "WhatsApp"),
			("whatsapp.root", "whatsapp.root", "WhatsApp"),
			("whatsapp.root", "msedgewebview2", "WhatsApp"),
			("applicationframehost", "whatsapp", "WhatsApp"),
			("msedgewebview2", "msedgewebview2", "WhatsApp"),
		):
			state["fg"] = FakeObj(FakeRole.WINDOW, title, app=fg_app)
			state["focus"] = FakeObj(FakeRole.LISTITEM, "msg", app=focus_app)
			self.assertIsNotNone(self.plugin.getScript(FakeGesture("kb:downArrow")), f"Missed {fg_app}/{focus_app}")
			self.assertIsNotNone(self.plugin.getScript(FakeGesture("kb:nvda+space")), f"Missed NVDA+Space in {fg_app}/{focus_app}")
			self.assertIsNotNone(self.plugin.getScript(FakeGesture("kb:control+space")), f"Missed Ctrl+Space in {fg_app}/{focus_app}")

	def test_browse_mode_lets_native_arrows_enter_tab_pass_through(self):
		self.tree.m1.treeInterceptor = types.SimpleNamespace(passThrough=False)
		for key in ("kb:downArrow", "kb:upArrow", "kb:leftArrow", "kb:rightArrow", "kb:enter", "kb:space", "kb:tab", "kb:escape", "kb:control+c"):
			self.assertIsNone(self.plugin.getScript(FakeGesture(key)), f"Blocked Browse Mode key {key}")
		# Requested combos & shortcuts still work inside WhatsApp even in Browse Mode
		self.assertIsNotNone(self.plugin.getScript(FakeGesture("kb:nvda+space")))
		self.assertIsNotNone(self.plugin.getScript(FakeGesture("kb:control+space")))
		self.assertIsNotNone(self.plugin.getScript(FakeGesture("kb:nvda+shift+space")))
		self.assertIsNotNone(self.plugin.getScript(FakeGesture("kb:f5")))

	def test_deduplication_ignores_com_wrapper_id_differences(self):
		controls = mod.collect_controls(self.tree.m1, include_unnamed=True)
		self.assertEqual(len(controls), 3)
		self.assertEqual([mod._name(c) for c in controls], ["Play", "Seek", "Download"])

	def test_down_and_up_arrow_walk_without_off_by_one(self):
		self.plugin._lists(self.tree.fg)
		self.plugin.script_arrowDown(FakeGesture("kb:downArrow"))  # idx 1 -> Play
		self.assertEqual(self.plugin._index, 1)
		self.assertIs(state["nav"], self.tree.m1_play)
		self.assertIs(state["focus"], self.tree.m1_play)
		self.plugin.script_arrowDown(FakeGesture("kb:downArrow"))  # idx 2 -> Seek
		self.assertEqual(self.plugin._index, 2)
		self.plugin.script_arrowDown(FakeGesture("kb:downArrow"))  # idx 3 -> Download
		self.assertEqual(self.plugin._index, 3)
		self.plugin.script_arrowDown(FakeGesture("kb:downArrow"))  # next msg -> m2 idx 0
		self.assertIs(self.plugin._container, self.tree.m2)
		self.assertEqual(self.plugin._index, 0)

		# Up Arrow at start of m2 MUST land on last valid stop of m1 (idx 3)
		self.plugin.script_arrowUp(FakeGesture("kb:upArrow"))
		self.assertIs(self.plugin._container, self.tree.m1)
		self.assertEqual(self.plugin._index, 3)
		self.assertEqual(self.plugin._index, len(self.plugin._stops) - 1)
		self.assertIs(state["nav"], self.tree.m1_dl)
		self.assertIn("Previous message", state["messages"][-1])

		self.plugin.script_activate(FakeGesture("kb:f9"))
		self.assertEqual(self.tree.m1_dl.action_count, 1)

	def test_left_right_arrows_and_slider_passthrough(self):
		self.plugin._lists(self.tree.fg)
		# In chat list, Right/Left pass through without touching stepping state.
		state["focus"] = self.tree.chat1
		g_chat_right = FakeGesture("kb:rightArrow")
		self.plugin.script_arrowRight(g_chat_right)
		self.assertEqual(g_chat_right.sent, 1)
		self.assertFalse(self.plugin._walking())

		# Inside message list, Right/Left step through parts and Left on part 1 returns to chat list.
		state["focus"] = self.tree.m3
		self.plugin.script_arrowRight(FakeGesture("kb:rightArrow"))
		self.assertIs(self.plugin._container, self.tree.m3)
		self.assertEqual(self.plugin._index, 1)
		self.assertIs(state["nav"], self.tree.m3_more)

		self.plugin.script_arrowRight(FakeGesture("kb:rightArrow"))
		self.assertEqual(self.plugin._index, 2)
		self.assertIs(state["nav"], self.tree.m3_react)

		self.plugin.script_arrowRight(FakeGesture("kb:rightArrow"))
		self.assertEqual(self.plugin._index, 2)
		self.assertIn("last part", state["messages"][-1].lower())

		self.plugin.script_arrowLeft(FakeGesture("kb:leftArrow"))
		self.assertEqual(self.plugin._index, 1)
		self.plugin.script_arrowLeft(FakeGesture("kb:leftArrow"))
		self.assertEqual(self.plugin._index, 0)

		self.plugin.script_arrowLeft(FakeGesture("kb:leftArrow"))
		self.assertIs(state["focus"], self.tree.chat1)
		self.assertIn("Chat list", state["messages"][-1])

		state["focus"] = self.tree.m1_slider
		g_right = FakeGesture("kb:rightArrow")
		self.plugin.script_arrowRight(g_right)
		self.assertEqual(g_right.sent, 1)
		g_left = FakeGesture("kb:leftArrow")
		self.plugin.script_arrowLeft(g_left)
		self.assertEqual(g_left.sent, 1)

	def test_enter_passes_through_and_f3_alt_enter_expand_and_space_activates_control(self):
		# Enter passes through unchanged in chat list, message area, and edit box!
		for target in (self.tree.chat1, self.tree.m2, self.tree.m3, self.tree.edit):
			self.plugin._reset()
			state["browseable"].clear()
			state["call_later"].clear()
			state["focus"] = target
			g_enter = FakeGesture("kb:enter")
			self.plugin.script_smartEnter(g_enter)
			self.assertEqual(g_enter.sent, 1)
			self.assertEqual(len(state["browseable"]), 0)
			self.assertEqual(len(state["call_later"]), 0)
			self.assertEqual(self.tree.m3_more.action_count, 0)

		# F3 and Alt+Enter expand Read more & open full message reading window!
		state["focus"] = self.tree.m2
		self.plugin.script_readMessage(FakeGesture("kb:f3"))
		self.assertEqual(len(state["browseable"]), 1)
		self.assertIn("lamba message", state["browseable"][0][1])

		self.plugin._reset()
		state["focus"] = self.tree.m3
		alt_enter_script = self.plugin.getScript(FakeGesture("kb:alt+enter"))
		self.assertEqual(alt_enter_script.__name__, "script_readMessage")
		alt_enter_script(FakeGesture("kb:alt+enter"))
		self.assertEqual(self.tree.m3_more.action_count, 1)
		self.assertEqual(len(state["call_later"]), 1)

		# Space on Play button activates Play!
		self.plugin._reset()
		state["focus"] = self.tree.m1
		self.plugin.script_arrowDown(FakeGesture("kb:downArrow"))  # idx 1 -> Play
		self.plugin.script_smartSpace(FakeGesture("kb:space"))
		self.assertEqual(self.tree.m1_play.action_count, 1)

		# Space passes through on plain text, chat list, and edit box
		for target in (self.tree.chat1, self.tree.m2, self.tree.edit):
			self.plugin._reset()
			state["focus"] = target
			g_space = FakeGesture("kb:space")
			self.plugin.script_smartSpace(g_space)
			self.assertEqual(g_space.sent, 1)

	def test_insert_space_opens_context_menu_on_message_and_chat(self):
		# On message m2 (has unnamed menu button) -> clicks m2_menu!
		state["focus"] = self.tree.m2
		script = self.plugin.getScript(FakeGesture("kb:nvda+space"))
		self.assertEqual(script.__name__, "script_messageMenu")
		script(FakeGesture("kb:nvda+space"))
		self.assertEqual(self.tree.m2_menu.action_count, 1)

		# On chat list item (no button inside) -> falls back to Shift+F10!
		self.plugin._reset()
		state["focus"] = self.tree.chat1
		self.plugin.script_messageMenu(FakeGesture("kb:nvda+space"))
		self.assertEqual(state["sent_keys"][-1], "shift+f10")

		# Shift+Enter in edit box stays a newline (passes through)!
		state["focus"] = self.tree.edit
		g_se = FakeGesture("kb:shift+enter")
		self.plugin.script_messageMenu(g_se)
		self.assertEqual(g_se.sent, 1)

	def test_ctrl_space_opens_reactions_direct_and_via_menu(self):
		# m3 has a direct "Add reaction" button -> clicks it directly!
		state["focus"] = self.tree.m3
		script = self.plugin.getScript(FakeGesture("kb:control+space"))
		self.assertEqual(script.__name__, "script_reactToMessage")
		script(FakeGesture("kb:control+space"))
		self.assertEqual(self.tree.m3_react.action_count, 1)

		# m2 has no direct React button -> opens m2_menu and schedules delayed React search!
		self.plugin._reset()
		state["call_later"].clear()
		state["focus"] = self.tree.m2
		self.plugin.script_reactToMessage(FakeGesture("kb:control+space"))
		self.assertEqual(self.tree.m2_menu.action_count, 1)
		self.assertEqual(len(state["call_later"]), 1)

	def test_tab_shift_tab_and_escape_flow(self):
		self.plugin._lists(self.tree.fg)
		state["focus"] = self.tree.chat1
		self.plugin.script_smartTab(FakeGesture("kb:tab"))
		self.assertIs(self.plugin._container, self.tree.m3)

		self.plugin.script_smartTab(FakeGesture("kb:tab"))
		self.assertIs(state["focus"], self.tree.edit)

		self.plugin.script_smartShiftTab(FakeGesture("kb:shift+tab"))
		self.assertIs(self.plugin._container, self.tree.m3)

		self.plugin.script_smartEscape(FakeGesture("kb:escape"))
		self.assertIs(state["focus"], self.tree.chat1)

	def test_tab_and_escape_pass_through_in_popup_dialog(self):
		dialog = self.tree.fg.add_child(FakeObj(FakeRole.DIALOG, "Settings", app="whatsapp.root"))
		btn = dialog.add_child(FakeObj(FakeRole.BUTTON, "Close", app="whatsapp.root"))
		state["focus"] = btn
		g_tab = FakeGesture("kb:tab")
		g_esc = FakeGesture("kb:escape")
		self.plugin.script_smartTab(g_tab)
		self.plugin.script_smartEscape(g_esc)
		self.assertEqual(g_tab.sent, 1)
		self.assertEqual(g_esc.sent, 1)

	def test_in_chat_list_handles_empty_list(self):
		fg = FakeObj(FakeRole.WINDOW, "WhatsApp", app="whatsapp.root")
		state["fg"] = fg
		state["focus"] = fg
		self.plugin._invalidate_cache()
		self.assertFalse(self.plugin._in_chat_list(fg))

	def test_usage_hint_stripping_keeps_metadata(self):
		raw = "Rahul, Hello bhai, 10:15 AM, Unread, For more options, press right arrow to open menu."
		cleaned = mod.strip_usage_hints(raw)
		self.assertIn("Rahul", cleaned)
		self.assertIn("Hello bhai", cleaned)
		self.assertIn("10:15 AM", cleaned)
		self.assertIn("Unread", cleaned)
		self.assertNotIn("for more options", cleaned.lower())

	def test_read_message_expands_read_more_non_blocking(self):
		state["focus"] = self.tree.m3
		t0 = time.time()
		self.plugin.script_readMessage(FakeGesture("kb:f3"))
		elapsed = time.time() - t0
		self.assertLess(elapsed, 0.2)
		self.assertEqual(self.tree.m3_more.action_count, 1)
		self.assertEqual(len(state["call_later"]), 1)
		delay_ms, fn, args, kwargs = state["call_later"].pop(0)
		self.assertEqual(delay_ms, 400)
		# Remove Read more button to simulate real expansion finishing
		self.tree.m3.children.remove(self.tree.m3_more)
		fn(*args, **kwargs)
		self.assertEqual(len(state["browseable"]), 1)

	def test_copy_message_text_respects_edit_box_and_selection(self):
		state["focus"] = self.tree.m2
		self.plugin.script_copyMessageText(FakeGesture("kb:control+c"))
		self.assertIn("lamba message", state["copied"])

		state["focus"] = self.tree.edit
		g = FakeGesture("kb:control+c")
		self.plugin.script_copyMessageText(g)
		self.assertEqual(g.sent, 1)

		self.tree.m2.selected_text = "lamba"
		state["focus"] = self.tree.m2
		g2 = FakeGesture("kb:control+c")
		self.plugin.script_copyMessageText(g2)
		self.assertEqual(g2.sent, 1)

	def test_copy_file_uses_non_blocking_menu_timer(self):
		self.plugin._lists(self.tree.fg)
		state["focus"] = self.tree.m2
		t0 = time.time()
		self.plugin.script_copyFile(FakeGesture("kb:f10"))
		self.assertLess(time.time() - t0, 0.2)
		self.assertEqual(self.tree.m2_menu.action_count, 1)
		self.assertEqual(len(state["call_later"]), 1)

	def test_find_new_download_ignores_temp_and_waits_for_stability(self):
		with tempfile.TemporaryDirectory() as tmp:
			before = set()
			def writer():
				part = os.path.join(tmp, "video.mp4.crdownload")
				with open(part, "wb") as f:
					f.write(b"12345")
				time.sleep(0.15)
				final = os.path.join(tmp, "video.mp4")
				os.replace(part, final)
				time.sleep(0.1)
				with open(final, "ab") as f:
					f.write(b"67890")
			th = threading.Thread(target=writer, daemon=True)
			th.start()
			found = mod.find_new_download(before, tmp, timeout=3.0, poll=0.1)
			th.join(timeout=2.0)
			self.assertIsNotNone(found)
			self.assertTrue(found.endswith("video.mp4"))
			self.assertEqual(os.path.getsize(found), 10)

	def test_toggle_browser_mode_and_hints_and_help(self):
		ti = types.SimpleNamespace(passThrough=True)
		self.tree.m1.treeInterceptor = ti
		state["focus"] = self.tree.m1
		script = self.plugin.getScript(FakeGesture("kb:nvda+shift+space"))
		self.assertEqual(script.__name__, "script_toggleBrowserMode")
		script(FakeGesture("kb:nvda+shift+space"))
		self.assertFalse(ti.passThrough)
		self.assertIn("Browse Mode", state["messages"][-1])
		script(FakeGesture("kb:f5"))
		self.assertTrue(ti.passThrough)

		self.assertTrue(self.plugin._silence_hints)
		self.plugin.script_toggleHints(FakeGesture("kb:control+shift+h"))
		self.assertFalse(self.plugin._silence_hints)

		self.plugin.script_showHelp(FakeGesture("kb:control+f1"))
		self.assertEqual(state["browseable"][-1][0], "WhatsApp Focus Walker Help")

	def test_navigation_works_when_message_container_not_focusable(self):
		self.plugin._lists(self.tree.fg)
		def refuse_focus():
			raise RuntimeError("not focusable")
		self.tree.m3.setFocus = refuse_focus
		# Inside message list, navigator stepping works even if container refuses setFocus().
		state["focus"] = self.tree.m3
		self.plugin.script_arrowRight(FakeGesture("kb:rightArrow"))
		self.assertIs(self.plugin._container, self.tree.m3)
		self.assertEqual(self.plugin._index, 1)
		self.assertIs(state["nav"], self.tree.m3_more)
		self.plugin.script_arrowLeft(FakeGesture("kb:leftArrow"))
		self.assertEqual(self.plugin._index, 0)
		self.plugin.script_arrowLeft(FakeGesture("kb:leftArrow"))
		self.assertIs(state["focus"], self.tree.chat1)
		self.assertFalse(self.plugin._walking())

	def test_shift_space_select_and_unselect_message(self):
		# 1. Message with checkbox (unchecked -> select, checked -> unselect)
		cb = self.tree.m1.add_child(FakeObj(FakeRole.CHECKBOX, "Select", app="whatsapp.root", location=(362, 120, 380, 140)))
		state["focus"] = self.tree.m1
		script = self.plugin.getScript(FakeGesture("kb:shift+space"))
		self.assertEqual(script.__name__, "script_toggleSelectMessage")
		script(FakeGesture("kb:shift+space"))
		self.assertEqual(cb.action_count, 1)
		self.assertIn("message selected", state["messages"][-1].lower())

		cb.states.add(FakeState.CHECKED)
		self.plugin.script_toggleSelectMessage(FakeGesture("kb:shift+space"))
		self.assertEqual(cb.action_count, 2)
		self.assertIn("message unselected", state["messages"][-1].lower())

		# 2. Message without checkbox -> opens menu and schedules delayed Select search (skipping "Select all"!)
		self.plugin._reset()
		state["call_later"].clear()
		state["focus"] = self.tree.m2
		self.plugin.script_toggleSelectMessage(FakeGesture("kb:shift+space"))
		self.assertEqual(self.tree.m2_menu.action_count, 1)
		self.assertEqual(len(state["call_later"]), 1)
		# Simulate menu popping up with both "Select all" and "Select messages"
		menu = self.tree.fg.add_child(FakeObj(FakeRole.POPUPMENU, "Menu", app="whatsapp.root"))
		select_all = menu.add_child(FakeObj(FakeRole.MENUITEM, "Select all", app="whatsapp.root"))
		select_msg = menu.add_child(FakeObj(FakeRole.MENUITEM, "Select messages", app="whatsapp.root"))
		_delay, fn, args, kwargs = state["call_later"][0]
		fn(*args, **kwargs)
		self.assertEqual(select_all.action_count, 0)
		self.assertEqual(select_msg.action_count, 1)

		# 3. Passes through inside edit box
		state["focus"] = self.tree.edit
		g = FakeGesture("kb:shift+space")
		self.plugin.script_toggleSelectMessage(g)
		self.assertEqual(g.sent, 1)

		# 4. Ctrl+Shift+S optional alias also maps to toggleSelectMessage
		self.assertEqual(self.plugin.getScript(FakeGesture("kb:control+shift+s")).__name__, "script_toggleSelectMessage")

	def test_dump_writes_diagnostic_file(self):
		self.plugin.script_arrowDown(FakeGesture("kb:downArrow"))
		with tempfile.TemporaryDirectory() as tmp:
			old_temp = os.environ.get("TEMP")
			old_home = os.environ.get("HOME")
			old_userprofile = os.environ.get("USERPROFILE")
			os.environ["TEMP"] = tmp
			os.environ["HOME"] = tmp
			os.environ["USERPROFILE"] = tmp
			try:
				self.plugin.script_dump(FakeGesture("kb:f11"))
				if self.plugin._store_dump_thread is not None:
					self.plugin._store_dump_thread.join(timeout=5)
				dump_path = os.path.join(tmp, "whatsapp-focus-dump.txt")
				self.assertTrue(os.path.isfile(dump_path))
				with open(dump_path, encoding="utf-8") as f:
					text = f.read()
				self.assertIn("WhatsApp Focus Walker 0.9.16", text)
				self.assertIn("whatsapp.root", text)
				self.assertIn("Chat row detected:", text)
				self.assertIn("Settings: onOpenAction=do_nothing autoCheckUpdates=True showAllChats=True cacheTtlSeconds=5", text)
				self.assertIn("storeBuildSupport=False", text)
				self.assertIn("List cache:", text)
				self.assertIn("max_slice_ms=", text)
				self.assertIn("Update check:", text)
				self.assertIn("== Key & scan timings (ms) ==", text)
				self.assertIn("arrowDown", text)
				self.assertLess(text.find("arrowDown"), text.find("lists_scan"))
			finally:
				for k, v in (("TEMP", old_temp), ("HOME", old_home), ("USERPROFILE", old_userprofile)):
					if v is not None:
						os.environ[k] = v
					else:
						os.environ.pop(k, None)


	def test_link_code_reader_formatted_and_split_boxes_and_no_false_positive(self):
		# 1. Formatted ABCD-EFGH code on login screen
		fg = FakeObj(FakeRole.WINDOW, "WhatsApp", app="whatsapp.root")
		fg.add_child(FakeObj(FakeRole.STATICTEXT, "Link with phone number", app="whatsapp.root"))
		fg.add_child(FakeObj(FakeRole.STATICTEXT, "Enter code on phone:", app="whatsapp.root"))
		fg.add_child(FakeObj(FakeRole.STATICTEXT, "A7K9-M2P4", app="whatsapp.root"))
		state["fg"] = fg
		state["focus"] = fg
		self.plugin.script_readLinkCode(FakeGesture("kb:f12"))
		self.assertEqual(state["copied"], "A7K9-M2P4")
		self.assertIn("A, 7, K, 9, dash, M, 2, P, 4", state["messages"][-1])

		# F1 also mentions visible code
		self.plugin.script_whereAmI(FakeGesture("kb:f1"))
		self.assertIn("A, 7, K, 9, dash, M, 2, P, 4", state["messages"][-1])

		# F11 dump MUST record detection boolean WITHOUT leaking the raw code!
		with tempfile.TemporaryDirectory() as tmp:
			old = {k: os.environ.get(k) for k in ("TEMP", "HOME", "USERPROFILE")}
			os.environ["TEMP"] = os.environ["HOME"] = os.environ["USERPROFILE"] = tmp
			try:
				self.plugin.script_dump(FakeGesture("kb:f11"))
				if self.plugin._store_dump_thread is not None:
					self.plugin._store_dump_thread.join(timeout=5)
				with open(os.path.join(tmp, "whatsapp-focus-dump.txt"), encoding="utf-8") as f:
					dump_txt = f.read()
				self.assertIn("Phone-link code detected: True", dump_txt)
				self.assertNotIn("A7K9-M2P4", dump_txt)
				self.assertNotIn("A7K9M2P4", dump_txt)
				self.assertNotIn("name=", dump_txt)
				self.assertNotIn("desc=", dump_txt)
				self.assertNotIn("value=", dump_txt)
				with open(os.path.join(tmp, "whatsapp-focus-dump-store.txt"), encoding="utf-8") as f:
					store_txt = f.read()
				self.assertNotIn("A7K9-M2P4", store_txt)
				self.assertNotIn("A7K9M2P4", store_txt)
				self.assertNotIn("name=", store_txt)
				self.assertNotIn("desc=", store_txt)
				self.assertNotIn("value=", store_txt)
			finally:
				for k, v in old.items():
					if v is not None:
						os.environ[k] = v
					else:
						os.environ.pop(k, None)

		# 2. 8 separate single-character UIA boxes
		fg2 = FakeObj(FakeRole.WINDOW, "WhatsApp", app="whatsapp.root")
		fg2.add_child(FakeObj(FakeRole.STATICTEXT, "Enter this code on your phone", app="whatsapp.root"))
		for ch in "W3X8Q5R2":
			fg2.add_child(FakeObj(FakeRole.STATICTEXT, ch, app="whatsapp.root"))
		state["fg"] = fg2
		state["focus"] = fg2
		state["copied"] = None
		self.plugin.script_readLinkCode(FakeGesture("kb:f12"))
		self.assertEqual(state["copied"], "W3X8-Q5R2")

		# 3. Normal chat window with hyphenated word must NOT false-trigger!
		fg3 = FakeObj(FakeRole.WINDOW, "WhatsApp", app="whatsapp.root")
		ml = fg3.add_child(FakeObj(FakeRole.LIST, "Messages", app="whatsapp.root"))
		ml.add_child(FakeObj(FakeRole.LISTITEM, "Rahul: GOOD-LUCK with your exam tomorrow!", app="whatsapp.root"))
		state["fg"] = fg3
		state["focus"] = ml
		self.assertEqual(mod.find_link_code(fg3), "")

	def test_phone_filter_and_last_spoken_review_and_chat_title(self):
		raw = "+91 98765 43210: Hello everyone, 10:15 AM, Read"
		cleaned = mod.strip_phone_numbers(raw)
		self.assertNotIn("98765", cleaned)
		self.assertIn("Hello everyone", cleaned)
		self.assertIn("10:15 AM", cleaned)

		self.assertFalse(self.plugin._filter_phones)
		self.plugin.script_togglePhoneFilter(FakeGesture("kb:alt+shift+p"))
		self.assertTrue(self.plugin._filter_phones)
		self.plugin.script_readChatTitle(FakeGesture("kb:alt+t"))
		self.assertIn("Chat:", state["messages"][-1])

		# Review last spoken opens Browse Mode window
		self.plugin.script_reviewLastSpoken(FakeGesture("kb:alt+shift+x"))
		self.assertEqual(state["browseable"][-1][0], "Last spoken text")

	def test_call_buttons_focus_safely_without_dialing_and_section_jumps(self):
		voice_btn = self.tree.fg.add_child(FakeObj(FakeRole.BUTTON, "Voice call", app="whatsapp.root", location=(950, 10, 990, 50)))
		video_btn = self.tree.fg.add_child(FakeObj(FakeRole.BUTTON, "Video call", app="whatsapp.root", location=(1000, 10, 1040, 50)))
		status_btn = self.tree.fg.add_child(FakeObj(FakeRole.BUTTON, "Updates", app="whatsapp.root", location=(10, 100, 50, 140)))
		comm_btn = self.tree.fg.add_child(FakeObj(FakeRole.BUTTON, "Communities", app="whatsapp.root", location=(10, 150, 50, 190)))
		chan_btn = self.tree.fg.add_child(FakeObj(FakeRole.BUTTON, "Channels", app="whatsapp.root", location=(10, 200, 50, 240)))
		calls_btn = self.tree.fg.add_child(FakeObj(FakeRole.BUTTON, "Calls", app="whatsapp.root", location=(10, 250, 50, 290)))

		# Call shortcuts MUST focus, NEVER auto-dial (action_count stays 0)!
		self.plugin.script_focusVoiceCall(FakeGesture("kb:alt+shift+c"))
		self.assertIs(state["focus"], voice_btn)
		self.assertEqual(voice_btn.action_count, 0)

		self.plugin.script_focusVideoCall(FakeGesture("kb:alt+shift+v"))
		self.assertIs(state["focus"], video_btn)
		self.assertEqual(video_btn.action_count, 0)

		# Section jumps click the matching navigation button
		self.plugin.script_openStatusSection(FakeGesture("kb:alt+shift+2"))
		self.assertEqual(status_btn.action_count, 1)
		self.plugin.script_openCommunitiesSection(FakeGesture("kb:alt+shift+3"))
		self.assertEqual(comm_btn.action_count, 1)
		self.plugin.script_openChannelsSection(FakeGesture("kb:alt+shift+4"))
		self.assertEqual(chan_btn.action_count, 1)
		self.plugin.script_openCallsSection(FakeGesture("kb:alt+shift+5"))
		self.assertEqual(calls_btn.action_count, 1)


	def test_unread_message_and_next_unread_chat_and_ctrl_r_speak(self):
		# 1. First unread message jumps past unread divider banner
		divider = self.tree.msg_list.add_child(FakeObj(FakeRole.LISTITEM, "1 unread message", app="whatsapp.root"))
		unread_msg = self.tree.msg_list.add_child(FakeObj(FakeRole.LISTITEM, "Rahul: New unread message!", app="whatsapp.root"))
		self.plugin.script_firstUnreadMessage(FakeGesture("kb:alt+3"))
		self.assertIs(self.plugin._container, unread_msg)
		self.assertIn("First unread message", state["messages"][-1])

		# 2. Next unread chat cycles across unread chats
		self.tree.chat1.name = "Rahul, Hello, 10:15 AM, 2 unread messages"
		self.tree.chat2.name = "Priya, Hi, 09:00 AM, 1 unread message"
		state["focus"] = self.tree.chat1
		self.plugin._reset()
		self.plugin.script_nextUnreadChat(FakeGesture("kb:alt+u"))
		self.assertIs(state["focus"], self.tree.chat2)
		self.plugin.script_nextUnreadChat(FakeGesture("kb:alt+u"))
		self.assertIs(state["focus"], self.tree.chat1)

		# 3. Ctrl+R speaks complete message aloud (after expanding Read more), does NOT open window!
		self.assertEqual(self.plugin.getScript(FakeGesture("kb:control+r")).__name__, "script_speakCompleteMessage")
		state["browseable"].clear()
		state["call_later"].clear()
		state["focus"] = self.tree.m2
		self.plugin._reset()
		self.plugin.script_speakCompleteMessage(FakeGesture("kb:control+r"))
		self.assertEqual(len(state["browseable"]), 0)
		self.assertIn("lamba message", state["messages"][-1])

		# Repeat last spoken aloud (Alt+Shift+L)
		prev = state["messages"][-1]
		state["messages"].clear()
		self.plugin.script_repeatLastSpoken(FakeGesture("kb:alt+shift+l"))
		self.assertEqual(state["messages"][-1], prev)

		# Cleanup divider for other tests isn't needed (new tree per test)
		_ = divider

	def test_voice_record_focus_close_player_and_meta_ai(self):
		rec_btn = self.tree.fg.add_child(FakeObj(FakeRole.BUTTON, "Record voice message", app="whatsapp.root"))
		close_btn = self.tree.fg.add_child(FakeObj(FakeRole.BUTTON, "Close player", app="whatsapp.root"))
		meta_btn = self.tree.fg.add_child(FakeObj(FakeRole.BUTTON, "Meta AI", app="whatsapp.root"))

		# Alt+M focuses record button WITHOUT starting recording!
		self.plugin.script_focusRecordVoice(FakeGesture("kb:alt+m"))
		self.assertIs(state["focus"], rec_btn)
		self.assertEqual(rec_btn.action_count, 0)

		# Alt+0 closes open media player
		self.plugin.script_closeMediaPlayer(FakeGesture("kb:alt+0"))
		self.assertEqual(close_btn.action_count, 1)

		# Alt+Shift+6 opens Meta AI
		self.plugin.script_openMetaAISection(FakeGesture("kb:alt+shift+6"))
		self.assertEqual(meta_btn.action_count, 1)

	def test_chat_list_arrows_and_enter_pass_through_and_clear_stepping_state(self):
		# Seed stale message-stepping state (simulating the exact v0.9.0 false first/last message bug!)
		self.plugin._container = self.tree.m3
		self.plugin._stops = [self.tree.m3]
		self.plugin._index = 0
		self.plugin._msg_list_node = self.tree.msg_list

		chat2_ctx = self.tree.chat2.add_child(
			FakeObj(FakeRole.BUTTON, "Open context menu", app="whatsapp.root", location=(310, 120, 340, 150))
		)
		state["focus"] = self.tree.chat2
		state["messages"].clear()
		state["sent_keys"].clear()

		# ALL four arrows in the chat list MUST pass through unchanged, clear stepping state,
		# send NO Right/Enter/filter keys, and NEVER say "First message" / "End of chat messages"!
		for key, fn in (
			("kb:downArrow", self.plugin.script_arrowDown),
			("kb:upArrow", self.plugin.script_arrowUp),
			("kb:rightArrow", self.plugin.script_arrowRight),
			("kb:leftArrow", self.plugin.script_arrowLeft),
		):
			# Re-seed stale state before each arrow check to prove every arrow is gated cleanly.
			self.plugin._container = self.tree.m3
			self.plugin._stops = [self.tree.m3]
			self.plugin._index = 0
			g = FakeGesture(key)
			fn(g)
			self.assertEqual(g.sent, 1, f"{key} did not pass through in chat list")
			self.assertFalse(self.plugin._walking(), f"{key} left stale stepping state")
			self.assertEqual(chat2_ctx.action_count, 0)
			self.assertEqual(self.tree.chat2.action_count, 0)
			self.assertEqual(state["sent_keys"], [])
		joined = " ".join(state["messages"]).lower()
		self.assertNotIn("end of chat messages", joined)
		self.assertNotIn("first message in chat", joined)

		# Enter in chat list passes through unchanged (with default onOpenAction='do_nothing', no poll scheduled).
		state["call_later"].clear()
		g_enter = FakeGesture("kb:enter")
		self.plugin.script_smartEnter(g_enter)
		self.assertEqual(g_enter.sent, 1)
		self.assertEqual(len(state["call_later"]), 0)

	def test_applications_key_opens_chat_context_menu_and_preserves_edit_box(self):
		chat2_ctx = self.tree.chat2.add_child(
			FakeObj(FakeRole.BUTTON, "Open context menu", app="whatsapp.root", location=(310, 120, 340, 150))
		)
		state["focus"] = self.tree.chat2
		script = self.plugin.getScript(FakeGesture("kb:applications"))
		self.assertEqual(script.__name__, "script_messageMenu")
		script(FakeGesture("kb:applications"))
		self.assertEqual(chat2_ctx.action_count, 1)

		# Shift+F10 also works and does not loop infinitely when no button is present
		state["focus"] = self.tree.chat1
		state["sent_keys"].clear()
		g_sf10 = FakeGesture("kb:shift+f10")
		self.plugin.script_messageMenu(g_sf10)
		self.assertEqual(state["sent_keys"], [])
		self.assertEqual(g_sf10.sent, 1)

		# Inside edit box, Applications key passes through untouched
		state["focus"] = self.tree.edit
		g_apps = FakeGesture("kb:applications")
		self.plugin.script_messageMenu(g_apps)
		self.assertEqual(g_apps.sent, 1)

	def test_fallback_chat_row_detection_without_list_role(self):
		fg = FakeObj(FakeRole.WINDOW, "WhatsApp", app="whatsapp.root", location=(0, 0, 1200, 800))
		wrapper = fg.add_child(FakeObj(FakeRole.GROUPING, "Sidebar", app="whatsapp.root", location=(0, 0, 380, 800)))
		row = wrapper.add_child(FakeObj(FakeRole.ROW, "Amit, Hi, 11:00 AM", app="whatsapp.root", location=(10, 100, 360, 160)))
		ctx = row.add_child(FakeObj(FakeRole.BUTTON, "Open context menu", app="whatsapp.root", location=(320, 115, 350, 145)))
		self.assertIs(mod.find_chat_row_for(fg, row), row)
		self.assertIs(mod.find_chat_row_for(fg, ctx), row)

		# Filter pill in left pane must NEVER be mistaken for a chat row!
		unread_pill = wrapper.add_child(FakeObj(FakeRole.LISTITEM, "Unread", app="whatsapp.root", location=(10, 40, 80, 70)))
		self.assertIsNone(mod.find_chat_row_for(fg, unread_pill))

		# Pressing Right Arrow on fallback row passes through (never clicks context menu or calls doAction)
		state["fg"] = fg
		state["focus"] = row
		self.plugin._invalidate_cache()
		g = FakeGesture("kb:rightArrow")
		self.plugin.script_arrowRight(g)
		self.assertEqual(g.sent, 1)
		self.assertEqual(ctx.action_count, 0)
		self.assertEqual(row.action_count, 0)

	def test_strict_classify_lists_rejects_filter_bars_and_no_avg_fallback(self):
		fg = FakeObj(FakeRole.WINDOW, "WhatsApp", app="whatsapp.root", location=(0, 0, 1200, 800))
		filter_bar = fg.add_child(FakeObj(FakeRole.LIST, "Chat filters", app="whatsapp.root", location=(0, 40, 350, 80)))
		for label in ("All", "Unread", "Favorites", "Groups"):
			filter_bar.add_child(FakeObj(FakeRole.LISTITEM, label, app="whatsapp.root"))
		msg_list = fg.add_child(FakeObj(FakeRole.LIST, "Messages", app="whatsapp.root", location=(350, 0, 1200, 720)))
		msg_list.add_child(FakeObj(FakeRole.LISTITEM, "Alice: Hello there, 10:00 AM", app="whatsapp.root"))

		# Must NOT pick the filter bar as chat_list!
		(m_node, _m_kids), (c_node, _c_kids) = mod.classify_lists(fg)
		self.assertIs(m_node, msg_list)
		self.assertIsNone(c_node)

		# Unnamed lists must NOT be guessed by avg_name_len or first-two-lists fallbacks!
		fg2 = FakeObj(FakeRole.WINDOW, "WhatsApp", app="whatsapp.root", location=(0, 0, 1200, 800))
		l1 = fg2.add_child(FakeObj(FakeRole.LIST, "", app="whatsapp.root"))
		l1.add_child(FakeObj(FakeRole.LISTITEM, "Short item", app="whatsapp.root"))
		l2 = fg2.add_child(FakeObj(FakeRole.LIST, "", app="whatsapp.root"))
		l2.add_child(FakeObj(FakeRole.LISTITEM, "A much longer unnamed item entry inside some container", app="whatsapp.root"))
		(m2, _), (c2, _) = mod.classify_lists(fg2)
		self.assertIsNone(m2)
		self.assertIsNone(c2)

		# Also reject an unnamed pill strip (All / Unread / Groups)
		fg3 = FakeObj(FakeRole.WINDOW, "WhatsApp", app="whatsapp.root")
		pills = fg3.add_child(FakeObj(FakeRole.LIST, "Chats", app="whatsapp.root"))
		for label in ("All", "Unread", "Groups"):
			pills.add_child(FakeObj(FakeRole.LISTITEM, label, app="whatsapp.root"))
		(_, _), (c3, _) = mod.classify_lists(fg3)
		self.assertIsNone(c3)

	def test_settings_defaults_spec_and_on_open_action_and_auto_update_gate(self):
		# Defaults work even when no config section is saved!
		conf = sys.modules["config"].conf
		conf.clear()
		self.assertEqual(mod.get_setting("onOpenAction"), "do_nothing")
		self.assertIs(mod.get_setting("autoCheckUpdates"), True)
		self.assertIs(mod.get_setting("showAllChats"), True)
		# Spec registered properly
		mod.register_config_spec()
		self.assertIn(mod.CONFIG_SECTION, conf.spec)
		for key in ("onOpenAction", "autoCheckUpdates", "showAllChats"):
			self.assertIn(key, conf.spec[mod.CONFIG_SECTION])

		# Persisting settings via set_setting / get_setting
		self.assertTrue(mod.set_setting("onOpenAction", "focus_edit"))
		self.assertEqual(mod.get_setting("onOpenAction"), "focus_edit")
		# Invalid value safely falls back to do_nothing
		conf[mod.CONFIG_SECTION]["onOpenAction"] = "bogus"
		self.assertEqual(mod.get_setting("onOpenAction"), "do_nothing")

		# When autoCheckUpdates is False, _maybe_auto_check_updates does NOT start a thread!
		mod.set_setting("autoCheckUpdates", False)
		started = []
		orig_start = self.plugin.start_update_check
		self.plugin.start_update_check = lambda manual=False: started.append(manual)
		try:
			self.plugin._maybe_auto_check_updates()
			self.assertEqual(started, [])
			# When autoCheckUpdates is True, auto-check fires (with manual=False)
			mod.set_setting("autoCheckUpdates", True)
			self.plugin._maybe_auto_check_updates()
			self.assertEqual(started, [False])
		finally:
			self.plugin.start_update_check = orig_start

		# onOpenAction='focus_edit' focuses message edit box when Enter opens a chat
		self.plugin._lists(self.tree.fg)
		mod.set_setting("onOpenAction", "focus_edit")
		state["call_later"].clear()
		state["focus"] = self.tree.chat2
		g_enter = FakeGesture("kb:enter")
		self.plugin.script_smartEnter(g_enter)
		self.assertEqual(g_enter.sent, 1)  # Enter STILL passes through!
		self.assertEqual(len(state["call_later"]), 1)
		self.tree.fg.name = "Priya - WhatsApp"
		_delay, fn, args, kwargs = state["call_later"].pop(0)
		fn(*args, **kwargs)
		self.assertIs(state["focus"], self.tree.edit)

		# onOpenAction='open_chat' opens full chat reading window
		mod.set_setting("onOpenAction", "open_chat")
		state["browseable"].clear()
		self.plugin._apply_open_action(self.tree.fg)
		self.assertEqual(len(state["browseable"]), 1)
		self.assertEqual(state["browseable"][0][0], "WhatsApp chat")

	def test_caching_avoids_rewalk_and_no_speech_cancel(self):
		self.plugin._invalidate_cache()
		self.plugin._cache_hits = 0
		self.plugin._cache_misses = 0
		state["call_later"].clear()

		# Cold-cache arrowDown must NOT scan synchronously; it queues a deferred refresh.
		state["focus"] = self.tree.chat1
		self.plugin.script_arrowDown(FakeGesture("kb:downArrow"))
		self.assertEqual(self.plugin._cache_misses, 0)
		self.assertEqual(len(state["call_later"]), 1)
		_delay, refresh_fn, r_args, r_kwargs = state["call_later"].pop(0)
		refresh_fn(*r_args, **r_kwargs)
		self.assertEqual(self.plugin._cache_misses, 1)
		self.plugin.script_arrowDown(FakeGesture("kb:downArrow"))
		# Moving focus to chat2 checks _lists_cache (cache hit, still only 1 UIA scan!)
		state["focus"] = self.tree.chat2
		self.plugin.script_arrowUp(FakeGesture("kb:upArrow"))
		self.assertEqual(self.plugin._cache_misses, 1)
		self.assertGreaterEqual(self.plugin._cache_hits, 1)

		# speak_now must NOT cancel speech by default!
		state["canceled"] = 0
		mod.speak_now("Hello without cancel")
		self.assertEqual(state["canceled"], 0)
		self.assertEqual(state["messages"][-1], "Hello without cancel")

		# Timings recorded and fast (< 150 ms in test harness)
		self.assertTrue(self.plugin._timings)
		for _ts, _label, elapsed_ms, _hit in self.plugin._timings:
			self.assertLess(elapsed_ms, 150.0)

	def test_focus_chat_row_verified_retries_once_and_never_lies(self):
		# 1. Fails first attempt, succeeds on retry -> announces ACTUAL focused row
		attempts = {"n": 0}
		def flaky_focus():
			attempts["n"] += 1
			if attempts["n"] == 1:
				raise RuntimeError("transient WebView2 focus miss")
			state["focus"] = self.tree.chat2
		self.tree.chat2.setFocus = flaky_focus
		state["messages"].clear()
		ok = self.plugin._focus_chat_row_verified(self.tree.chat2, announce_prefix="Chat list")
		self.assertTrue(ok)
		self.assertEqual(attempts["n"], 2)
		self.assertIn("Priya", state["messages"][-1])

		# 2. Fails BOTH attempts -> does NOT announce row name, reports failure honestly!
		state["focus"] = self.tree.chat1
		attempts2 = {"n": 0}
		def stuck_focus():
			attempts2["n"] += 1
			# Leaves focus on chat1 instead of moving to chat2
		self.tree.chat2.setFocus = stuck_focus
		state["messages"].clear()
		ok2 = self.plugin._focus_chat_row_verified(self.tree.chat2, announce_prefix="Chat list")
		self.assertFalse(ok2)
		self.assertEqual(attempts2["n"], 2)
		self.assertNotIn("Priya", state["messages"][-1])
		self.assertIn("could not focus", state["messages"][-1].lower())

	def test_long_chat_list_down_up_pass_through_reaches_all_chats(self):
		# Build a long list of 120 chats including old read chats (zero filtering!)
		fg = FakeObj(FakeRole.WINDOW, "WhatsApp", app="whatsapp.root", location=(0, 0, 1200, 800))
		cl = fg.add_child(FakeObj(FakeRole.LIST, "Chats", app="whatsapp.root", location=(0, 0, 350, 800)))
		rows = []
		for i in range(120):
			rows.append(cl.add_child(FakeObj(FakeRole.LISTITEM, f"Contact {i:03d}, older message", app="whatsapp.root")))
		state["fg"] = fg
		state["focus"] = rows[0]
		self.plugin._invalidate_cache()
		for _i in range(5):
			g_down = FakeGesture("kb:downArrow")
			self.plugin.script_arrowDown(g_down)
			self.assertEqual(g_down.sent, 1)
		state["focus"] = rows[-1]  # Oldest chat scrolled into view
		g_up = FakeGesture("kb:upArrow")
		self.plugin.script_arrowUp(g_up)
		self.assertEqual(g_up.sent, 1)
		self.assertFalse(self.plugin._walking())

	def test_auto_update_version_compare_payload_and_notification(self):
		self.assertTrue(mod.is_newer_version("v0.9.2-beta", "0.9.1"))
		self.assertTrue(mod.is_newer_version("v1.0.0", "0.9.1"))
		self.assertTrue(mod.is_newer_version("0.10.0", "0.9.1"))
		self.assertFalse(mod.is_newer_version("v0.9.1-beta", "0.9.1"))
		self.assertFalse(mod.is_newer_version("v0.9.0-beta", "0.9.1"))
		self.assertTrue(mod.is_newer_version("0.9.1", "0.9.1-beta"))

		self.assertTrue(mod._is_safe_github_url("https://api.github.com/repos/patelnitind-ctrl/whatsAppFocusWalker/releases"))
		self.assertTrue(mod._is_safe_github_url("https://github.com/patelnitind-ctrl/whatsAppFocusWalker/releases/download/v0.9.2-beta/whatsAppFocusWalker-0.9.2.nvda-addon"))
		self.assertFalse(mod._is_safe_github_url("http://github.com/insecure"))
		self.assertFalse(mod._is_safe_github_url("https://evil.example.com/file.nvda-addon"))

		payload = [
			{"draft": True, "tag_name": "v9.9.9"},
			{
				"draft": False,
				"prerelease": True,
				"tag_name": "v0.9.2-beta",
				"name": "Beta 0.9.2",
				"html_url": "https://github.com/patelnitind-ctrl/whatsAppFocusWalker/releases/tag/v0.9.2-beta",
				"body": "Bug fixes and faster unread jump.",
				"assets": [
					{
						"name": "whatsAppFocusWalker-0.9.2.nvda-addon",
						"browser_download_url": "https://github.com/patelnitind-ctrl/whatsAppFocusWalker/releases/download/v0.9.2-beta/whatsAppFocusWalker-0.9.2.nvda-addon",
					}
				],
			},
		]
		parsed = mod.parse_release_payload(payload)
		self.assertIsNotNone(parsed)
		self.assertEqual(parsed["version"], "v0.9.2-beta")
		self.assertEqual(parsed["asset_name"], "whatsAppFocusWalker-0.9.2.nvda-addon")
		self.assertIn("Bug fixes", parsed["notes"])

		# Headless update notification speaks and opens browseableMessage
		with tempfile.TemporaryDirectory() as tmp:
			orig_state_path = mod._update_state_path
			mod._update_state_path = lambda: os.path.join(tmp, "updates.json")
			try:
				state["browseable"].clear()
				state["messages"].clear()
				self.plugin._show_update_notification(parsed)
				self.assertIn("v0.9.2-beta", state["messages"][-1])
				self.assertEqual(len(state["browseable"]), 1)
				self.assertIn("v0.9.2-beta", state["browseable"][0][0])
			finally:
				mod._update_state_path = orig_state_path

		# Alt+Shift+U is bound inside WhatsApp
		state["fg"] = self.tree.fg
		state["focus"] = self.tree.m1
		self.assertEqual(self.plugin.getScript(FakeGesture("kb:alt+shift+u")).__name__, "script_checkForUpdates")

		# Update state JSON save/load round-trip
		with tempfile.TemporaryDirectory() as tmp:
			st_path = os.path.join(tmp, "updates.json")
			self.assertTrue(mod.save_update_state({"last_check": 123.5, "skipped_version": "v0.9.2-beta"}, path=st_path))
			loaded = mod.load_update_state(path=st_path)
			self.assertEqual(loaded["skipped_version"], "v0.9.2-beta")
			self.assertTrue(loaded["auto_check"])

	def test_multilingual_structural_list_detection_gujarati_marathi_arabic(self):
		# 1. Gujarati LTR tree: no English/Hindi names anywhere!
		gu_fg = FakeObj(FakeRole.WINDOW, "WhatsApp", app="whatsapp.root", location=(0, 0, 1200, 800))
		gu_fg.windowHandle = 1001
		gu_side = gu_fg.add_child(FakeObj(FakeRole.GROUPING, "સાઇડબાર", app="whatsapp.root", location=(0, 0, 360, 800)))
		gu_side.add_child(FakeObj(FakeRole.EDITABLETEXT, "શોધો અથવા નવી ચેટ શરૂ કરો", app="whatsapp.root", location=(10, 10, 340, 40)))
		gu_filter = gu_side.add_child(FakeObj(FakeRole.LIST, "ફિલ્ટર્સ", app="whatsapp.root", location=(10, 50, 340, 85)))
		for label in ("બધા", "વાંચેલા નથી", "પસંદગીના", "જૂથો"):
			gu_filter.add_child(FakeObj(FakeRole.TOGGLEBUTTON, label, app="whatsapp.root"))
		gu_chats = gu_side.add_child(FakeObj(FakeRole.DATAGRID, "ચેટ યાદી", app="whatsapp.root", location=(0, 95, 360, 795)))
		gu_c1 = gu_chats.add_child(FakeObj(FakeRole.ROW, "રાહુલ", desc="કેમ છો?, 10:15 AM", app="whatsapp.root", location=(0, 100, 350, 160)))
		gu_chats.add_child(FakeObj(FakeRole.ROW, "પ્રિયા", desc="શુભ સવાર, 09:00 AM", app="whatsapp.root", location=(0, 165, 350, 225)))

		gu_main = gu_fg.add_child(FakeObj(FakeRole.GROUPING, "વાતચીત", app="whatsapp.root", location=(360, 0, 1200, 800)))
		gu_main.add_child(FakeObj(FakeRole.HEADER, "રાહુલ", app="whatsapp.root", location=(360, 0, 1200, 60)))
		gu_msgs = gu_main.add_child(FakeObj(FakeRole.LIST, "સંદેશાઓ", app="whatsapp.root", location=(360, 65, 1200, 720)))
		gu_m1 = gu_msgs.add_child(FakeObj(FakeRole.LISTITEM, "રાહુલ: કેમ છો ભાઈ?, 10:10 AM", app="whatsapp.root", location=(370, 100, 900, 160)))
		gu_m1.add_child(FakeObj(FakeRole.SLIDER, "શોધો", value="0:05", app="whatsapp.root", location=(380, 120, 600, 150)))
		gu_msgs.add_child(FakeObj(FakeRole.LISTITEM, "તમે: મજામાં છું!, 10:12 AM", app="whatsapp.root", location=(500, 180, 1100, 240)))
		gu_main.add_child(FakeObj(FakeRole.EDITABLETEXT, "સંદેશ લખો", app="whatsapp.root", location=(370, 730, 1180, 790)))

		(gu_m_node, _), (gu_c_node, _) = mod.classify_lists(gu_fg, focus=gu_c1)
		self.assertIs(gu_m_node, gu_msgs)
		self.assertIs(gu_c_node, gu_chats)
		self.assertIsNot(gu_c_node, gu_filter)
		self.assertTrue(mod._is_filter_bar(gu_filter, gu_filter.children, fg_rect=(0, 0, 1200, 800)))

		# 2. Marathi tree (TREEVIEW chats + TABLE messages + TAB filter strip) + stepping + open_chat
		mr_fg = FakeObj(FakeRole.WINDOW, "WhatsApp", app="whatsapp.root", location=(0, 0, 1200, 800))
		mr_fg.windowHandle = 1002
		mr_side = mr_fg.add_child(FakeObj(FakeRole.GROUPING, "बाजूची पट्टी", app="whatsapp.root", location=(0, 0, 360, 800)))
		mr_filter = mr_side.add_child(FakeObj(FakeRole.LIST, "गप्पा गाळणी", app="whatsapp.root", location=(10, 45, 340, 80)))
		for label in ("सर्व", "न वाचलेले", "आवडते", "गट"):
			mr_filter.add_child(FakeObj(FakeRole.TAB, label, app="whatsapp.root"))
		mr_chats = mr_side.add_child(FakeObj(FakeRole.TREEVIEW, "गप्पा", app="whatsapp.root", location=(0, 90, 360, 790)))
		mr_chats.add_child(FakeObj(FakeRole.TREEVIEWITEM, "अमित", desc="नमस्कार, 11:00 AM", app="whatsapp.root", location=(0, 95, 350, 155)))
		mr_chats.add_child(FakeObj(FakeRole.TREEVIEWITEM, "स्नेहा", desc="होय नक्की, 10:30 AM", app="whatsapp.root", location=(0, 160, 350, 220)))

		mr_main = mr_fg.add_child(FakeObj(FakeRole.GROUPING, "मुख्य भाग", app="whatsapp.root", location=(360, 0, 1200, 800)))
		mr_hdr = mr_main.add_child(FakeObj(FakeRole.GROUPING, "अमित", app="whatsapp.root", location=(360, 0, 1200, 60)))
		mr_hdr.add_child(FakeObj(FakeRole.STATICTEXT, "अमित", app="whatsapp.root", location=(380, 15, 500, 45)))
		mr_msgs = mr_main.add_child(FakeObj(FakeRole.TABLE, "संदेश यादी", app="whatsapp.root", location=(360, 65, 1200, 720)))
		mr_m1 = mr_msgs.add_child(FakeObj(FakeRole.ROW, "अमित: भेटूया संध्याकाळी, 10:55 AM", app="whatsapp.root", location=(370, 100, 900, 160)))
		mr_m2 = mr_msgs.add_child(FakeObj(FakeRole.ROW, "तुम्ही: चालेल, 10:56 AM", app="whatsapp.root", location=(500, 180, 1100, 240)))
		mr_main.add_child(FakeObj(FakeRole.EDITABLETEXT, "संदेश टाईप करा", app="whatsapp.root", location=(370, 730, 1180, 790)))

		(mr_m_node, _), (mr_c_node, _) = mod.classify_lists(mr_fg, focus=mr_m1)
		self.assertIs(mr_m_node, mr_msgs)
		self.assertIs(mr_c_node, mr_chats)
		self.assertIsNot(mr_c_node, mr_filter)

		# Verify message stepping and "Open the full chat" work on Marathi tree!
		state["fg"] = mr_fg
		state["focus"] = mr_m1
		state["messages"].clear()
		state["browseable"].clear()
		self.plugin._invalidate_cache()
		self.plugin._lists(mr_fg)
		g_down = FakeGesture("kb:downArrow")
		self.plugin.script_arrowDown(g_down)
		self.assertEqual(g_down.sent, 0)
		self.assertIn("तुम्ही", state["messages"][-1])
		self.assertTrue(self.plugin._open_full_chat_window(mr_fg))
		self.assertEqual(len(state["browseable"]), 1)
		self.assertIn("भेटूया संध्याकाळी", state["browseable"][0][1])

		# 3. Arabic RTL tree: chat list on RIGHT (840..1200), message pane on LEFT (0..840)!
		ar_fg = FakeObj(FakeRole.WINDOW, "WhatsApp", app="whatsapp.root", location=(0, 0, 1200, 800))
		ar_fg.windowHandle = 1003
		ar_side = ar_fg.add_child(FakeObj(FakeRole.GROUPING, "الشريط الجانبي", app="whatsapp.root", location=(840, 0, 1200, 800)))
		ar_side.add_child(FakeObj(FakeRole.EDITABLETEXT, "بحث", app="whatsapp.root", location=(850, 10, 1190, 40)))
		ar_filter = ar_side.add_child(FakeObj(FakeRole.LIST, "عوامل التصفية", app="whatsapp.root", location=(850, 50, 1190, 85)))
		for label in ("الكل", "غير مقروءة", "المفضلة", "المجموعات"):
			item = ar_filter.add_child(FakeObj(FakeRole.LISTITEM, "", app="whatsapp.root"))
			item.add_child(FakeObj(FakeRole.TOGGLEBUTTON, label, app="whatsapp.root"))
		ar_chats = ar_side.add_child(FakeObj(FakeRole.LIST, "الدردشات", app="whatsapp.root", location=(840, 95, 1200, 795)))
		ar_c1 = ar_chats.add_child(FakeObj(FakeRole.LISTITEM, "أحمد", desc="مرحبا كيف حالك، 10:15", app="whatsapp.root", location=(850, 100, 1190, 160)))
		ar_chats.add_child(FakeObj(FakeRole.LISTITEM, "سارة", desc="صباح الخير، 09:00", app="whatsapp.root", location=(850, 165, 1190, 225)))

		ar_main = ar_fg.add_child(FakeObj(FakeRole.GROUPING, "المحادثة", app="whatsapp.root", location=(0, 0, 840, 800)))
		ar_main.add_child(FakeObj(FakeRole.HEADER, "أحمد", app="whatsapp.root", location=(0, 0, 840, 60)))
		ar_msgs = ar_main.add_child(FakeObj(FakeRole.LIST, "الرسائل", app="whatsapp.root", location=(0, 65, 840, 720)))
		ar_m1 = ar_msgs.add_child(FakeObj(FakeRole.LISTITEM, "أحمد: السلام عليكم، 10:10", app="whatsapp.root", location=(20, 100, 600, 160)))
		ar_m1.add_child(FakeObj(FakeRole.BUTTON, "Play", app="whatsapp.root", location=(30, 120, 70, 150)))
		ar_m1.add_child(FakeObj(FakeRole.BUTTON, "Download", app="whatsapp.root", location=(80, 120, 120, 150)))
		ar_main.add_child(FakeObj(FakeRole.EDITABLETEXT, "اكتب رسالة", app="whatsapp.root", location=(10, 730, 830, 790)))

		(ar_m_node, _), (ar_c_node, _) = mod.classify_lists(ar_fg, focus=ar_c1)
		self.assertIs(ar_m_node, ar_msgs)
		self.assertIs(ar_c_node, ar_chats)
		self.assertIsNot(ar_c_node, ar_filter)

		# RTL fallback chat row without LIST role (on RIGHT side of window)
		rtl_fg = FakeObj(FakeRole.WINDOW, "WhatsApp", app="whatsapp.root", location=(0, 0, 1200, 800))
		rtl_row = rtl_fg.add_child(FakeObj(FakeRole.ROW, "أحمد، مرحبا", desc="10:15", app="whatsapp.root", location=(860, 100, 1190, 160)))
		rtl_row.add_child(FakeObj(FakeRole.BUTTON, "Open context menu", app="whatsapp.root", location=(870, 115, 900, 145)))
		self.assertIs(mod.find_chat_row_for(rtl_fg, rtl_row), rtl_row)

		# 4. Localized name alone (no structural cues) must NOT classify!
		bare_fg = FakeObj(FakeRole.WINDOW, "WhatsApp", app="whatsapp.root")
		bare_list = bare_fg.add_child(FakeObj(FakeRole.LIST, "Messages", app="whatsapp.root"))
		bare_list.add_child(FakeObj(FakeRole.LISTITEM, "Hello", app="whatsapp.root"))
		(bm, _), (bc, _) = mod.classify_lists(bare_fg)
		self.assertIsNone(bm)
		self.assertIsNone(bc)

		# 5. Filter strip vs real list whose items each carry name + description
		rich_list = FakeObj(FakeRole.LIST, "Groups", app="whatsapp.root", location=(0, 90, 350, 700))
		rich_list.add_child(FakeObj(FakeRole.LISTITEM, "Unread", desc="Last message 10:00 AM", app="whatsapp.root", location=(0, 95, 350, 155)))
		rich_list.add_child(FakeObj(FakeRole.LISTITEM, "Groups", desc="Team update 09:45 AM", app="whatsapp.root", location=(0, 160, 350, 220)))
		self.assertFalse(mod._is_filter_bar(rich_list, rich_list.children, fg_rect=(0, 0, 1200, 800)))

		# 6. Focus ancestry discovers owning list even when deeper than max_depth
		deep_fg = FakeObj(FakeRole.WINDOW, "WhatsApp", app="whatsapp.root", location=(0, 0, 1200, 800))
		cur = deep_fg
		for i in range(6):
			cur = cur.add_child(FakeObj(FakeRole.GROUPING, f"lvl{i}", app="whatsapp.root", location=(360, 0, 1200, 720)))
		deep_list = cur.add_child(FakeObj(FakeRole.LIST, "", app="whatsapp.root", location=(360, 0, 1200, 720)))
		deep_item = deep_list.add_child(FakeObj(FakeRole.LISTITEM, "Item 1", desc="detail", app="whatsapp.root"))
		deep_fg.add_child(FakeObj(FakeRole.EDITABLETEXT, "", app="whatsapp.root", location=(370, 730, 1180, 790)))
		self.assertIs(mod.owning_list_for(deep_item, fg=deep_fg), deep_list)
		(dm, _), (_dc, _) = mod.classify_lists(deep_fg, max_depth=3, focus=deep_item)
		self.assertIs(dm, deep_list)

	def test_per_window_cache_invalidation_triggers(self):
		fg = FakeObj(FakeRole.WINDOW, "WhatsApp", app="whatsapp.root", location=(0, 0, 1200, 800))
		fg.windowHandle = 5001
		chats = fg.add_child(FakeObj(FakeRole.LIST, "", app="whatsapp.root", location=(0, 0, 360, 800)))
		chats.add_child(FakeObj(FakeRole.LISTITEM, "Alice", desc="Hi", app="whatsapp.root", location=(0, 50, 350, 110)))
		main = fg.add_child(FakeObj(FakeRole.GROUPING, "", app="whatsapp.root", location=(360, 0, 1200, 800)))
		hdr = main.add_child(FakeObj(FakeRole.HEADER, "Alice", app="whatsapp.root", location=(360, 0, 1200, 60)))
		msgs = main.add_child(FakeObj(FakeRole.LIST, "", app="whatsapp.root", location=(360, 65, 1200, 720)))
		msgs.add_child(FakeObj(FakeRole.LISTITEM, "Alice: Hello", app="whatsapp.root", location=(370, 100, 900, 160)))
		main.add_child(FakeObj(FakeRole.EDITABLETEXT, "", app="whatsapp.root", location=(370, 730, 1180, 790)))

		state["fg"] = fg
		state["focus"] = chats.children[0]
		self.plugin._invalidate_cache()
		self.plugin._cache_hits = 0
		self.plugin._cache_misses = 0

		# Initial scan populates cache keyed on (hwnd, gen)
		self.plugin._lists(fg)
		self.assertEqual(self.plugin._cache_misses, 1)
		self.plugin._lists(fg)
		self.assertEqual(self.plugin._cache_hits, 1)

		# Trigger: open chat header title changes -> invalidates & rescans
		hdr.name = "Bob"
		self.plugin._lists(fg)
		self.assertEqual(self.plugin._cache_misses, 2)

		# Trigger: cached list node disappears (empty children) -> invalidates & rescans
		orig_kids = list(msgs.children)
		msgs.children.clear()
		self.plugin._lists(fg)
		self.assertEqual(self.plugin._cache_misses, 3)
		msgs.children.extend(orig_kids)
		# Re-populate cache now that msgs exists again (previously cached as msg_node=None).
		self.plugin._lists(fg, force=True)
		self.assertEqual(self.plugin._cache_misses, 4)

		# Trigger: cached list node no longer belongs to that window -> invalidates & rescans
		orig_parent = msgs.parent
		msgs.parent = FakeObj(FakeRole.WINDOW, "Other", app="notepad")
		self.plugin._lists(fg)
		self.assertEqual(self.plugin._cache_misses, 5)
		msgs.parent = orig_parent
		self.plugin._lists(fg, force=True)
		self.assertEqual(self.plugin._cache_misses, 6)

		# Trigger: cache lifetime expires -> invalidates & rescans
		orig_ttl = self.plugin.CACHE_TTL
		self.plugin.CACHE_TTL = 0.0
		try:
			self.plugin._lists(fg)
			self.assertEqual(self.plugin._cache_misses, 7)
		finally:
			self.plugin.CACHE_TTL = orig_ttl

		# Trigger: foreground window changes -> invalidates cache
		fg2 = FakeObj(FakeRole.WINDOW, "WhatsApp", app="whatsapp.root", location=(0, 0, 1200, 800))
		fg2.windowHandle = 5002
		gen_before = self.plugin._cache_gen
		state["fg"] = fg2
		self.plugin._whatsapp_window()
		self.assertGreater(self.plugin._cache_gen, gen_before)

		# Trigger: focus leaves WhatsApp -> invalidates cache and resets stepping
		self.plugin._lists(fg)
		self.plugin._container = msgs.children[0]
		self.plugin._stops = [msgs.children[0]]
		notepad_fg = FakeObj(FakeRole.WINDOW, "Untitled - Notepad", app="notepad")
		notepad_fg.windowHandle = 9999
		state["fg"] = notepad_fg
		self.plugin.event_gainFocus(notepad_fg, lambda: None)
		self.assertFalse(self.plugin._walking())
		self.assertEqual(self.plugin._lists_cache, {})

	def test_cache_lifetime_setting_default_clamping_and_immediate_effect(self):
		conf = sys.modules["config"].conf
		conf.clear()
		mod.register_config_spec()
		self.assertIn("cacheTtlSeconds", conf.spec[mod.CONFIG_SECTION])
		self.assertEqual(mod.get_setting("cacheTtlSeconds"), 5)
		self.assertEqual(self.plugin.CACHE_TTL, 5.0)

		# Clamping edge cases (typed strings, out-of-range ints, bool, garbage)
		self.assertEqual(mod.clamp_cache_ttl(0), 1)
		self.assertEqual(mod.clamp_cache_ttl(-50), 1)
		self.assertEqual(mod.clamp_cache_ttl(121), 120)
		self.assertEqual(mod.clamp_cache_ttl(999), 120)
		self.assertEqual(mod.clamp_cache_ttl("45"), 45)
		self.assertEqual(mod.clamp_cache_ttl("0"), 1)
		self.assertEqual(mod.clamp_cache_ttl("500"), 120)
		self.assertEqual(mod.clamp_cache_ttl("not-a-number"), 5)
		self.assertEqual(mod.clamp_cache_ttl(True), 5)

		self.assertTrue(mod.set_setting("cacheTtlSeconds", 999))
		self.assertIs(type(conf[mod.CONFIG_SECTION]["cacheTtlSeconds"]), int)
		self.assertEqual(mod.get_setting("cacheTtlSeconds"), 120)

		# Immediate effect via Settings panel onSave with mocked wx controls (no restart!)
		class _FakeCtrl:
			def __init__(self, value=None, **kwargs):
				self._value = value
				self.kwargs = kwargs
				self.text = ""
			def SetSelection(self, idx):
				self._value = idx
			def GetSelection(self):
				return self._value if self._value is not None else 0
			def SetValue(self, val):
				self._value = val
			def GetValue(self):
				return self._value
			def GetTextValue(self):
				return self.text
			def Bind(self, *args, **kwargs):
				pass

		class _FakeSizer:
			def __init__(self):
				self.items = []
			def Add(self, item, *args, **kwargs):
				self.items.append(item)

		fake_wx = types.SimpleNamespace(
			Choice=lambda *a, **kw: _FakeCtrl(0, **kw),
			CheckBox=lambda *a, **kw: _FakeCtrl(False, **kw),
			Button=lambda *a, **kw: _FakeCtrl(None, **kw),
			SpinCtrl=lambda *a, **kw: _FakeCtrl(kw.get("initial", 5), **kw),
			StaticText=lambda *a, **kw: _FakeCtrl(kw.get("label", ""), **kw),
			TextCtrl=lambda *a, **kw: _FakeCtrl("", **kw),
			EVT_BUTTON=1,
			ALL=0,
			EXPAND=0,
		)
		fake_gui = types.SimpleNamespace(guiHelper=None)
		fake_sd = types.SimpleNamespace(SettingsPanel=object)
		orig_wx, orig_gui, orig_sd = mod.wx, mod.gui, mod.settingsDialogs
		mod.wx, mod.gui, mod.settingsDialogs = fake_wx, fake_gui, fake_sd
		try:
			panel_cls = mod._build_settings_panel_class()
			panel = panel_cls()
			sizer = _FakeSizer()
			panel.makeSettings(sizer)
			self.assertEqual(panel._cacheTtlSpin.kwargs["min"], 1)
			self.assertEqual(panel._cacheTtlSpin.kwargs["max"], 120)
			help_text = panel._cacheTtlHelp.kwargs["label"].lower()
			self.assertIn("window's structure", help_text)
			self.assertIn("longer", help_text)
			self.assertIn("stale", help_text)

			# Seed cache, then simulate typing an out-of-range value "250" and saving!
			self.plugin._lists(self.tree.fg)
			self.assertTrue(self.plugin._lists_cache)
			gen_before = self.plugin._cache_gen
			panel._cacheTtlSpin.text = "250"
			panel.onSave()
			self.assertEqual(mod.get_setting("cacheTtlSeconds"), 120)
			self.assertEqual(panel._cacheTtlSpin.GetValue(), 120)
			self.assertEqual(self.plugin.CACHE_TTL, 120.0)
			self.assertEqual(self.plugin._lists_cache, {})
			self.assertGreater(self.plugin._cache_gen, gen_before)

			# Save a low out-of-range typed value "0" -> clamped to 1 immediately!
			panel._cacheTtlSpin.text = "0"
			panel.onSave()
			self.assertEqual(mod.get_setting("cacheTtlSeconds"), 1)
			self.assertEqual(self.plugin.CACHE_TTL, 1.0)
		finally:
			mod.wx, mod.gui, mod.settingsDialogs = orig_wx, orig_gui, orig_sd
			self.plugin.apply_cache_ttl(5)

	def test_desktop_child_site_bridge_table_rows_and_section_f10(self):
		# Replicate real NVDA 2026.3.3rc1 layout: TABLE with 19 children, each row nested
		# inside Microsoft.UI.Content.DesktopChildSiteBridge (plus a message SECTION wrapper).
		fg = FakeObj(FakeRole.WINDOW, "WhatsApp", app="whatsapp.root", location=(0, 0, 1200, 800))
		fg.windowHandle = 7001
		table = fg.add_child(FakeObj(FakeRole.TABLE, "", app="whatsapp.root", location=(0, 50, 360, 795)))
		bridges = []
		rows = []
		for i in range(19):
			br = table.add_child(FakeObj(
				FakeRole.GROUPING, "", app="whatsapp.root",
				location=(0, 50 + i * 60, 350, 110 + i * 60),
				cls="Microsoft.UI.Content.DesktopChildSiteBridge",
			))
			role = FakeRole.DATAITEM if i == 1 else FakeRole.ROW
			row = br.add_child(FakeObj(
				role, f"Contact {i:02d}, Hello preview message, 10:{i:02d} AM",
				app="whatsapp.root", location=(0, 50 + i * 60, 350, 110 + i * 60),
			))
			bridges.append(br)
			rows.append(row)
		btn_in_row = rows[3].add_child(FakeObj(FakeRole.BUTTON, "Open context menu", app="whatsapp.root", location=(310, 240, 340, 270)))

		main = fg.add_child(FakeObj(FakeRole.GROUPING, "", app="whatsapp.root", location=(360, 0, 1200, 800)))
		main.add_child(FakeObj(FakeRole.HEADER, "Contact 00", app="whatsapp.root", location=(360, 0, 1200, 60)))
		msg_list = main.add_child(FakeObj(FakeRole.LIST, "", app="whatsapp.root", location=(360, 65, 1200, 720)))
		sec = msg_list.add_child(FakeObj(FakeRole.SECTION, "", app="whatsapp.root", location=(370, 100, 950, 180)))
		msg_row = sec.add_child(FakeObj(FakeRole.ROW, "Contact 00: Report.pdf, 10:05 AM", app="whatsapp.root", location=(370, 100, 950, 180)))
		dl_btn = msg_row.add_child(FakeObj(FakeRole.BUTTON, "Menu", app="whatsapp.root", location=(900, 120, 930, 150)))
		empty_divider = msg_list.add_child(FakeObj(FakeRole.SECTION, "", app="whatsapp.root", location=(370, 190, 950, 210)))
		main.add_child(FakeObj(FakeRole.EDITABLETEXT, "", app="whatsapp.root", location=(370, 730, 1180, 790)))

		# _classify_lists_with_meta must read through DesktopChildSiteBridge shells!
		(m_node, _), (c_node, _) = mod.classify_lists(fg, focus=rows[0])
		self.assertIs(c_node, table)
		self.assertIs(m_node, msg_list)

		# find_chat_row_for must return the real row/DataItem, NEVER the DesktopChildSiteBridge!
		self.assertIs(mod.find_chat_row_for(fg, rows[0], (m_node, msg_list.children), (c_node, table.children)), rows[0])
		self.assertIs(mod.find_chat_row_for(fg, rows[1], (m_node, msg_list.children), (c_node, table.children)), rows[1])
		self.assertIs(mod.find_chat_row_for(fg, bridges[2], (m_node, msg_list.children), (c_node, table.children)), rows[2])
		self.assertIs(mod.find_chat_row_for(fg, btn_in_row, (m_node, msg_list.children), (c_node, table.children)), rows[3])

		# Fallback (no cached chat_node yet) must also recognize bridge-wrapped rows by text structure!
		self.assertIs(mod.find_chat_row_for(fg, rows[0], (None, []), (None, [])), rows[0])
		self.assertIs(mod.find_chat_row_for(fg, bridges[4], (None, []), (None, [])), rows[4])

		# find_message_container resolves beneath a focused SECTION and finds nearest row from empty sibling.
		self.assertIs(mod.find_message_container(sec), msg_row)
		self.assertIs(mod.find_message_container(empty_divider), msg_row)

		# F10 on the focused SECTION (even with a COLD cache!) must act instead of refusing.
		state["fg"] = fg
		state["focus"] = sec
		state["messages"].clear()
		self.plugin._invalidate_cache()
		self.plugin.script_copyFile(FakeGesture("kb:f10"))
		self.assertNotIn("Move to a message first", " ".join(state["messages"]))
		self.assertEqual(dl_btn.action_count, 1)

	def test_async_lists_scan_never_blocks_key_press_and_swaps_atomically(self):
		fg = FakeObj(FakeRole.WINDOW, "WhatsApp", app="whatsapp.root", location=(0, 0, 1200, 800))
		fg.windowHandle = 8001
		chats = fg.add_child(FakeObj(FakeRole.TABLE, "", app="whatsapp.root", location=(0, 50, 360, 795)))
		chat_rows = []
		for i in range(220):
			r = chats.add_child(FakeObj(
				FakeRole.ROW, f"Contact {i:03d}, preview text, 10:15 AM",
				desc="Read", app="whatsapp.root", location=(0, 50 + i * 60, 350, 110 + i * 60),
			))
			chat_rows.append(r)
		main = fg.add_child(FakeObj(FakeRole.GROUPING, "", app="whatsapp.root", location=(360, 0, 1200, 800)))
		main.add_child(FakeObj(FakeRole.HEADER, "Contact 000", app="whatsapp.root", location=(360, 0, 1200, 60)))
		msgs = main.add_child(FakeObj(FakeRole.LIST, "", app="whatsapp.root", location=(360, 65, 1200, 720)))
		msgs.add_child(FakeObj(FakeRole.ROW, "Contact 000: Hi there, 10:10 AM", app="whatsapp.root", location=(370, 100, 900, 160)))
		main.add_child(FakeObj(FakeRole.EDITABLETEXT, "", app="whatsapp.root", location=(370, 730, 1180, 790)))

		state["fg"] = fg
		state["focus"] = chat_rows[0]
		state["call_later"].clear()
		self.plugin._invalidate_cache()
		self.plugin._cache_misses = 0
		self.plugin._timings.clear()

		# Cold cache: arrowDown and smartTab MUST NOT scan synchronously and coalesce to ONE refresh!
		self.plugin.script_arrowDown(FakeGesture("kb:downArrow"))
		self.plugin.script_smartTab(FakeGesture("kb:tab"))
		self.assertEqual(self.plugin._cache_misses, 0)
		self.assertEqual(len(state["call_later"]), 1)

		# Execute the deferred refresh and check ordering + generation bump.
		gen_before = self.plugin._cache_gen
		_delay, fn, args, kwargs = state["call_later"].pop(0)
		fn(*args, **kwargs)
		self.assertEqual(self.plugin._cache_misses, 1)
		self.assertEqual(self.plugin._cache_gen, gen_before + 1)

		labels = [e[1] for e in self.plugin._timings]
		self.assertEqual(labels, ["arrowDown", "smartTab", "lists_scan"])
		self.assertIs(list(self.plugin._timings)[-1][3], False)

		# Populate _chat_row_cache via warm lookup first, THEN make cache entry stale (older than CACHE_TTL).
		win_key = self.plugin._win_key(fg)
		self.plugin._chat_row_from_focus(fg, chat_rows[0])
		self.assertTrue(self.plugin._chat_row_cache)
		old_entry = self.plugin._lists_cache[win_key]
		stale_entry = (time.monotonic() - self.plugin.CACHE_TTL - 2.0,) + old_entry[1:]
		self.plugin._lists_cache[win_key] = stale_entry

		state["focus"] = chat_rows[1]
		self.plugin.script_arrowDown(FakeGesture("kb:downArrow"))
		state["focus"] = chat_rows[2]
		self.plugin.script_arrowUp(FakeGesture("kb:upArrow"))
		self.assertEqual(self.plugin._cache_misses, 1)  # Did NOT block!
		self.assertTrue(self.plugin._chat_row_cache)  # NOT wiped!
		self.assertEqual(len(state["call_later"]), 1)  # Coalesced!

		# Drain refresh -> atomic swap replaces stale entry with fresh one & bumps _cache_gen.
		gen_before2 = self.plugin._cache_gen
		_delay, fn2, args2, kwargs2 = state["call_later"].pop(0)
		fn2(*args2, **kwargs2)
		self.assertEqual(self.plugin._cache_misses, 2)
		self.assertEqual(self.plugin._cache_gen, gen_before2 + 1)
		self.assertGreater(self.plugin._lists_cache[win_key][0], stale_entry[0])
		# Same chat list node -> _chat_row_cache stays intact across TTL refresh!
		self.assertTrue(self.plugin._chat_row_cache)

		# Check F11 dump ordering: lists_scan lands strictly after the keys that triggered it.
		with tempfile.TemporaryDirectory() as tmp:
			old_temp, old_home, old_up = os.environ.get("TEMP"), os.environ.get("HOME"), os.environ.get("USERPROFILE")
			os.environ["TEMP"] = os.environ["HOME"] = os.environ["USERPROFILE"] = tmp
			try:
				self.plugin.script_dump(FakeGesture("kb:f11"))
				if self.plugin._store_dump_thread is not None:
					self.plugin._store_dump_thread.join(timeout=5)
				with open(os.path.join(tmp, "whatsapp-focus-dump.txt"), encoding="utf-8") as f:
					dump = f.read()
			finally:
				for k, v in (("TEMP", old_temp), ("HOME", old_home), ("USERPROFILE", old_up)):
					if v is not None:
						os.environ[k] = v
					else:
						os.environ.pop(k, None)
		sec_start = dump.find("== Key & scan timings (ms) ==")
		sec_end = dump.find("== Focus chain ==")
		lines = [l for l in dump[sec_start:sec_end].splitlines() if "arrow" in l or "lists_scan" in l or "smartTab" in l]
		self.assertTrue(any("lists_scan" in l and "cache_hit=False" in l for l in lines))
		self.assertIn("lists_scan", lines[-1])

	def test_v095_update_check_drafts_highest_tag_fallback_errors_and_dump(self):
		self.assertFalse(mod.is_newer_version("v0.9.4-beta", "0.9.4"))
		self.assertTrue(mod.is_newer_version("v0.9.5-beta", "0.9.4"))
		self.assertTrue(mod.is_newer_version("v0.9.6-beta", "0.9.5"))

		# Top draft + unsorted tags: must skip draft and pick highest parsed tag.
		payload = [
			{"tag_name": "v9.9.9-beta", "draft": True, "prerelease": True, "assets": []},
			{"tag_name": "v0.9.4-beta", "draft": False, "prerelease": True, "assets": []},
			{
				"tag_name": "v0.9.17-beta",
				"draft": False,
				"prerelease": True,
				"html_url": "https://github.com/patelnitind-ctrl/whatsAppFocusWalker/releases/tag/v0.9.17-beta",
				"assets": [{
					"name": "whatsAppFocusWalker-0.9.17.nvda-addon",
					"browser_download_url": "https://github.com/patelnitind-ctrl/whatsAppFocusWalker/releases/download/v0.9.17-beta/whatsAppFocusWalker-0.9.17.nvda-addon",
				}],
			},
		]
		rel = mod.parse_release_payload(payload)
		self.assertIsNotNone(rel)
		self.assertEqual(rel["version"], "v0.9.17-beta")

		# Detailed fetch retries once on network error, falls back to /latest, and reports errors cleanly.
		orig_fetch_json = mod._fetch_release_json
		calls = []
		try:
			def _flaky(url, timeout=8):
				calls.append(url)
				if len(calls) < 3:
					raise mod.urllib.error.URLError("offline")
				return rel, ""

			mod._fetch_release_json = _flaky
			got, err = mod.fetch_latest_release_detailed(retry_delay=0.0)
			self.assertEqual(got["version"], "v0.9.17-beta")
			self.assertEqual(err, "")
			self.assertEqual(calls[0], mod.GITHUB_RELEASES_API)
			self.assertEqual(calls[2], mod.GITHUB_LATEST_RELEASE_API)

			def _http_err(url, timeout=8):
				raise mod.urllib.error.HTTPError(url, 503, "Unavailable", {}, None)

			mod._fetch_release_json = _http_err
			got2, err2 = mod.fetch_latest_release_detailed(retry_delay=0.0)
			self.assertIsNone(got2)
			self.assertEqual(err2, "HTTP 503")
		finally:
			mod._fetch_release_json = orig_fetch_json

		# Worker check: failure must NOT update last_check; up-to-date and open-dialog must still speak.
		with tempfile.TemporaryDirectory() as tmp:
			orig_state_path = mod._update_state_path
			orig_fetch_det = mod.fetch_latest_release_detailed
			state_file = os.path.join(tmp, "state.json")
			try:
				mod._update_state_path = lambda: state_file
				mod.save_update_state({"last_check": 12345.0, "skipped_version": ""})

				# Error case
				mod.fetch_latest_release_detailed = lambda *a, **kw: (None, "HTTP 403")
				state["messages"].clear()
				state["call_later"].clear()
				self.plugin._update_worker(manual=True)
				while state["call_later"]:
					_d, fn, args, kw = state["call_later"].pop(0)
					fn(*args, **kw)
				self.assertEqual(mod.load_update_state()["last_check"], 12345.0)
				self.assertTrue(any("Could not check for updates. HTTP 403." in m for m in state["messages"]))
				self.assertEqual(self.plugin._last_update_result, "error")
				self.assertEqual(self.plugin._last_update_error, "HTTP 403")

				# Up to date case
				mod.fetch_latest_release_detailed = lambda *a, **kw: ({"version": mod.ADDON_VERSION, "tag_name": f"v{mod.ADDON_VERSION}-beta"}, "")
				state["messages"].clear()
				self.plugin._update_worker(manual=True)
				while state["call_later"]:
					_d, fn, args, kw = state["call_later"].pop(0)
					fn(*args, **kw)
				self.assertGreater(mod.load_update_state()["last_check"], 12345.0)
				self.assertTrue(any(f"You have the latest version, {mod.ADDON_VERSION}." in m for m in state["messages"]))
				self.assertEqual(self.plugin._last_update_result, "up_to_date")

				# Update available even when dialog is already open
				mod.fetch_latest_release_detailed = lambda *a, **kw: (rel, "")
				state["messages"].clear()
				self.plugin._update_dialog_open = True
				self.plugin._update_worker(manual=True)
				while state["call_later"]:
					_d, fn, args, kw = state["call_later"].pop(0)
					fn(*args, **kw)
				self.plugin._update_dialog_open = False
				self.assertEqual(state["messages"], ["New update available: v0.9.17-beta."])
				self.assertEqual(self.plugin._last_update_remote_tag, "v0.9.17-beta")
			finally:
				mod._update_state_path = orig_state_path
				mod.fetch_latest_release_detailed = orig_fetch_det

	def test_f9_voice_playback_verification_and_screen_click_fallback(self):
		# 1. Play button ignores doAction(), then starts playback when clicked on screen -> says Playing.
		msg = FakeObj(FakeRole.LISTITEM, "Rahul: Voice message 0:15, 10:10 AM", app="whatsapp.root")
		play_btn = msg.add_child(FakeObj(FakeRole.BUTTON, "Play", app="whatsapp.root", location=(420, 300, 460, 340)))
		slider = msg.add_child(FakeObj(FakeRole.SLIDER, "Seek", value="0:00", app="whatsapp.root", location=(470, 310, 620, 330)))

		clicks = []
		def _on_click():
			clicks.append("clicked")
			play_btn.name = "Pause"
			slider.value = "0:01"

		play_btn.click = _on_click
		self.plugin._container = msg
		state["messages"].clear()
		state["call_later"].clear()
		self.plugin._activate_obj(play_btn)
		# Never announces Activated or Playing prematurely right after doAction()!
		self.assertEqual(state["messages"], [])
		self.assertEqual(len(state["call_later"]), 1)

		# 0.4s check (no change) -> schedules 1.2s check -> still no change -> clicks screen -> 3rd check -> Playing!
		while state["call_later"]:
			_d, fn, args, kw = state["call_later"].pop(0)
			fn(*args, **kw)
		self.assertEqual(clicks, ["clicked"])
		self.assertEqual(state["messages"], ["Playing."])

		# 2. If neither doAction() nor screen click starts playback, report helpful fallback error.
		play_btn2 = FakeObj(FakeRole.BUTTON, "Play", app="whatsapp.root", location=(420, 300, 460, 340))
		state["messages"].clear()
		state["call_later"].clear()
		self.plugin._container = None
		self.plugin._activate_obj(play_btn2)
		while state["call_later"]:
			_d, fn, args, kw = state["call_later"].pop(0)
			fn(*args, **kw)
		self.assertEqual(
			state["messages"],
			["Could not start playback. Press Enter on the Play button, or open the message menu and choose Play."],
		)

		# 3. Non-playback controls never say standalone "Activated".
		dl_btn = FakeObj(FakeRole.BUTTON, "Download", app="whatsapp.root")
		state["messages"].clear()
		self.plugin._activate_obj(dl_btn)
		self.assertEqual(state["messages"], ["Pressed Download."])

	def test_ctrl_r_read_more_key_lookup_retries_and_fallback(self):
		# Message shifts position in msg_list while Read more is clicked, succeeds on 2nd retry!
		m_extra = FakeObj(FakeRole.ROW, "Rahul: Earlier text, 10:09 AM", app="whatsapp.root")
		m_target = FakeObj(
			FakeRole.ROW, "Rahul: Short preview... 10:12 AM",
			app="whatsapp.root", location=(370, 200, 950, 260),
		)
		more_btn = FakeObj(FakeRole.BUTTON, "Read more", app="whatsapp.root")
		expand_calls = [0]

		def _expand_on_second():
			expand_calls[0] += 1
			if expand_calls[0] >= 2:
				m_target.name = "Rahul: Short preview... plus full expanded paragraph here, 10:12 AM"
				m_target.children.remove(more_btn)
				# Shift list index by inserting m_extra ahead of m_target!
				if m_extra not in self.tree.msg_list.children:
					self.tree.msg_list.children.insert(0, m_extra)
					m_extra.parent = self.tree.msg_list
					self.plugin._invalidate_cache()

		more_btn.doAction = _expand_on_second
		m_target.add_child(more_btn)
		self.tree.msg_list.children = [m_target]
		m_target.parent = self.tree.msg_list
		self.plugin._invalidate_cache()

		state["fg"] = self.tree.fg
		state["focus"] = m_target
		state["messages"].clear()
		state["call_later"].clear()
		self.plugin.script_speakCompleteMessage(FakeGesture("kb:control+r"))
		while state["call_later"]:
			_d, fn, args, kw = state["call_later"].pop(0)
			fn(*args, **kw)
		self.assertEqual(expand_calls[0], 2)
		self.assertEqual(len(state["messages"]), 1)
		self.assertIn("plus full expanded paragraph here", state["messages"][0])

		# If Read more fails 3x to expand, speak initial shown text + failure notice.
		m_stubborn = FakeObj(
			FakeRole.ROW, "Rahul: Shown preview line, 10:13 AM",
			app="whatsapp.root", location=(370, 270, 950, 320),
		)
		m_stubborn.add_child(FakeObj(FakeRole.BUTTON, "Read more", app="whatsapp.root"))
		self.tree.msg_list.children = [m_stubborn]
		m_stubborn.parent = self.tree.msg_list
		self.plugin._invalidate_cache()
		state["focus"] = m_stubborn
		state["messages"].clear()
		state["call_later"].clear()
		self.plugin.script_speakCompleteMessage(FakeGesture("kb:control+r"))
		while state["call_later"]:
			_d, fn, args, kw = state["call_later"].pop(0)
			fn(*args, **kw)
		self.assertEqual(len(state["messages"]), 1)
		self.assertIn("Shown preview line", state["messages"][0])
		self.assertIn("Could not expand. Reading what is shown.", state["messages"][0])

	def test_unnamed_row_section_and_unknown_child_detection_plus_f10(self):
		# Unnamed ROW wrapping a focused SECTION and unknown-role named children + outgoing LTR msg on right.
		fg = FakeObj(FakeRole.WINDOW, "WhatsApp", app="whatsapp.root", location=(0, 0, 1200, 800))
		fg.windowHandle = 9100
		chats = fg.add_child(FakeObj(FakeRole.TABLE, "", app="whatsapp.root", location=(0, 50, 360, 795)))
		c_row = chats.add_child(FakeObj(FakeRole.ROW, "", app="whatsapp.root", location=(0, 60, 350, 120)))
		c_sec = c_row.add_child(FakeObj(FakeRole.SECTION, "", app="whatsapp.root"))
		c_unk = c_sec.add_child(FakeObj(0, "Nitin, See you tomorrow, 10:05 AM", app="whatsapp.root"))
		c_row2 = chats.add_child(FakeObj(FakeRole.ROW, "", app="whatsapp.root", location=(0, 125, 350, 185)))
		c_row2.add_child(FakeObj(0, "Priya, Sounds good, 09:40 AM", app="whatsapp.root"))

		main = fg.add_child(FakeObj(FakeRole.GROUPING, "", app="whatsapp.root", location=(360, 0, 1200, 800)))
		main.add_child(FakeObj(FakeRole.HEADER, "Nitin", app="whatsapp.root", location=(360, 0, 1200, 60)))
		msgs = main.add_child(FakeObj(FakeRole.LIST, "", app="whatsapp.root", location=(360, 65, 1200, 720)))
		# Outgoing message sitting on right side (> 55% x) inside an unnamed ROW + SECTION!
		m_row = msgs.add_child(FakeObj(FakeRole.ROW, "", app="whatsapp.root", location=(760, 120, 1180, 190)))
		m_sec = m_row.add_child(FakeObj(FakeRole.SECTION, "", app="whatsapp.root", location=(760, 120, 1180, 190)))
		m_sec.add_child(FakeObj(0, "You: invoice.pdf, 10:15 AM", app="whatsapp.root"))
		m_menu = m_row.add_child(FakeObj(FakeRole.BUTTON, "Menu", app="whatsapp.root"))
		main.add_child(FakeObj(FakeRole.EDITABLETEXT, "", app="whatsapp.root", location=(370, 730, 1180, 790)))

		(m_node, _), (chat_node, _) = mod.classify_lists(fg, focus=m_sec)
		self.assertIs(chat_node, chats)
		self.assertIs(m_node, msgs)
		self.assertIs(mod.find_chat_row_for(fg, c_unk, (m_node, msgs.children), (chat_node, chats.children)), c_row)
		# Even with cold lists, outgoing LTR message SECTION must NOT be misclassified as chat row!
		self.assertIsNone(mod.find_chat_row_for(fg, m_sec, (None, []), (None, [])))
		self.assertIs(mod.find_message_container(m_sec), m_row)

		# Unknown-role child with sender + time (no ROW ancestor) is accepted as message container.
		orphan_wrap = FakeObj(FakeRole.SECTION, "", app="whatsapp.root")
		orphan_unk = orphan_wrap.add_child(FakeObj(0, "Anita: Meeting notes, 11:30 AM", app="whatsapp.root"))
		self.assertIs(mod.find_message_container(orphan_wrap), orphan_unk)

		# F10 on focused m_sec with cold cache must trigger the message menu instead of refusing.
		state["fg"] = fg
		state["focus"] = m_sec
		state["messages"].clear()
		self.plugin._invalidate_cache()
		self.plugin.script_copyFile(FakeGesture("kb:f10"))
		self.assertNotIn("Move to a message first", " ".join(state["messages"]))
		self.assertEqual(m_menu.action_count, 1)

	def test_sliced_list_scan_keeps_slices_bounded_and_serves_cached_lists(self):
		fg = FakeObj(FakeRole.WINDOW, "WhatsApp", app="whatsapp.root", location=(0, 0, 1200, 800))
		fg.windowHandle = 9200
		# Add 35 wrapper panels ahead of chats + messages to force multiple slices when slice_node_limit=8.
		for _ in range(35):
			fg.add_child(FakeObj(FakeRole.GROUPING, "", app="whatsapp.root"))
		chats = fg.add_child(FakeObj(FakeRole.TABLE, "", app="whatsapp.root", location=(0, 50, 360, 795)))
		for i in range(220):
			chats.add_child(FakeObj(FakeRole.ROW, f"Chat {i:03d}, preview, 10:15 AM", desc="Read", app="whatsapp.root", location=(0, 50 + i * 60, 350, 110 + i * 60)))
		main = fg.add_child(FakeObj(FakeRole.GROUPING, "", app="whatsapp.root", location=(360, 0, 1200, 800)))
		main.add_child(FakeObj(FakeRole.HEADER, "Chat 000", app="whatsapp.root", location=(360, 0, 1200, 60)))
		msgs = main.add_child(FakeObj(FakeRole.LIST, "", app="whatsapp.root", location=(360, 65, 1200, 720)))
		msgs.add_child(FakeObj(FakeRole.ROW, "Chat 000: Hello there, 10:16 AM", app="whatsapp.root", location=(370, 100, 900, 160)))
		main.add_child(FakeObj(FakeRole.EDITABLETEXT, "", app="whatsapp.root", location=(370, 730, 1180, 790)))

		state["fg"] = fg
		state["focus"] = chats.children[0]
		self.plugin._whatsapp_window()
		state["call_later"].clear()
		self.plugin._invalidate_cache()
		win_key = self.plugin._win_key(fg)
		self.plugin._refresh_pending.add(win_key)
		self.plugin._refresh_lists_async(
			fg, win_key, self.plugin._refresh_token, slice_budget_ms=0.0, slice_node_limit=8,
		)
		# Multi-slice: should yield after first ~8 nodes and schedule continuation!
		self.assertGreaterEqual(len(state["call_later"]), 1)
		self.assertIn(win_key, self.plugin._refresh_pending)
		slice_count = 1
		while state["call_later"]:
			_d, fn, args, kw = state["call_later"].pop(0)
			fn(*args, **kw)
			slice_count += 1
		self.assertGreaterEqual(slice_count, 3)
		self.assertNotIn(win_key, self.plugin._refresh_pending)
		self.assertIn(win_key, self.plugin._lists_cache)
		self.assertLess(self.plugin._last_lists_max_slice_ms, 50.0)

	def test_playback_snapshot_detects_slider_value_change(self):
		message_row = FakeObj(FakeRole.LISTITEM, "Rahul: Voice message, 10:15 AM", app="whatsapp.root")
		play_button = message_row.add_child(FakeObj(FakeRole.BUTTON, "Play", app="whatsapp.root"))
		slider = message_row.add_child(FakeObj(FakeRole.SLIDER, "Seek", value="0:00", app="whatsapp.root"))

		before = self.plugin._playback_snapshot(play_button, message_row)
		slider.value = "0:03"
		after = self.plugin._playback_snapshot(play_button, message_row)

		self.assertNotEqual(before, after)
		self.assertIn("0:03", repr(after))

	def test_f9_uses_real_focus_and_reports_could_not_start_when_slider_stuck(self):
		# Stale stop list points to message text, NOT the focused "Play voice message" button.
		msg = self.tree.msg_list.add_child(FakeObj(FakeRole.LISTITEM, "Rahul: Voice message 0:15, 10:10 AM", app="whatsapp.root"))
		play_btn = msg.add_child(FakeObj(FakeRole.BUTTON, "Play voice message", app="whatsapp.root", location=(420, 300, 460, 340)))
		slider = msg.add_child(FakeObj(FakeRole.SLIDER, "Seek", value="0:00", app="whatsapp.root"))
		self.plugin._container = msg
		self.plugin._stops = [msg, play_btn, slider]
		self.plugin._index = 0

		state["fg"] = self.tree.fg
		state["focus"] = play_btn
		state["messages"].clear()
		state["call_later"].clear()
		self.plugin.script_activate(FakeGesture("kb:f9"))
		self.assertEqual(play_btn.action_count, 1)
		self.assertEqual(msg.action_count, 0)
		delays = []
		while state["call_later"]:
			d, fn, args, kw = state["call_later"].pop(0)
			delays.append(d)
			fn(*args, **kw)
		self.assertEqual(delays[:2], [400, 800])
		self.assertEqual(len(state["messages"]), 1)
		self.assertIn("Could not start playback", state["messages"][0])
		self.assertIn("Press Enter on the Play button", state["messages"][0])
		self.assertNotIn("Activated", state["messages"][0])

	def test_f9_finds_play_button_in_focused_message_and_says_playing_when_slider_moves(self):
		msg = self.tree.msg_list.add_child(FakeObj(FakeRole.LISTITEM, "Rahul: Voice message 0:15, 10:10 AM", app="whatsapp.root"))
		text_node = msg.add_child(FakeObj(FakeRole.STATICTEXT, "Voice message 0:15", app="whatsapp.root"))
		play_btn = msg.add_child(FakeObj(FakeRole.BUTTON, "Play voice message", app="whatsapp.root"))
		slider = msg.add_child(FakeObj(FakeRole.SLIDER, "Seek", value="0:00", app="whatsapp.root"))

		def _start_audio():
			play_btn.action_count += 1
			slider.value = "0:02"

		play_btn.doAction = _start_audio
		# Stale stop list points elsewhere (to m1) — F9 must ignore it!
		self.plugin._stops = [self.tree.m1]
		self.plugin._index = 0
		state["fg"] = self.tree.fg
		state["focus"] = text_node
		state["messages"].clear()
		state["call_later"].clear()
		self.plugin.script_activate(FakeGesture("kb:f9"))
		self.assertEqual(play_btn.action_count, 1)
		self.assertEqual(self.tree.m1.action_count, 0)
		self.assertEqual(state["messages"], [])
		while state["call_later"]:
			_d, fn, args, kw = state["call_later"].pop(0)
			fn(*args, **kw)
		self.assertEqual(state["messages"], ["Playing."])

	def test_ctrl_r_waits_for_text_growth_even_after_read_more_disappears(self):
		# 1. Read more disappears immediately on click, full text arrives on 2nd poll -> speaks full text.
		m_async = FakeObj(FakeRole.ROW, "Rahul: Short teaser..., 10:12 AM", app="whatsapp.root")
		more_btn = m_async.add_child(FakeObj(FakeRole.BUTTON, "Read more", app="whatsapp.root"))
		def _hide_button():
			if more_btn in m_async.children:
				m_async.children.remove(more_btn)
		more_btn.doAction = _hide_button
		self.tree.msg_list.children = [m_async]
		m_async.parent = self.tree.msg_list
		self.plugin._invalidate_cache()
		state["fg"] = self.tree.fg
		state["focus"] = m_async
		state["messages"].clear()
		state["call_later"].clear()

		self.plugin.script_speakCompleteMessage(FakeGesture("kb:control+r"))
		# Poll 1: button gone, text still unchanged -> must retry instead of reading short teaser!
		_d, fn, args, kw = state["call_later"].pop(0)
		fn(*args, **kw)
		self.assertEqual(state["messages"], [])
		self.assertEqual(len(state["call_later"]), 1)

		# Now expanded text arrives before poll 2 -> speaks full expanded text!
		m_async.name = "Rahul: Short teaser... with complete expanded body text, 10:12 AM"
		while state["call_later"]:
			_d, fn, args, kw = state["call_later"].pop(0)
			fn(*args, **kw)
		self.assertEqual(len(state["messages"]), 1)
		self.assertIn("complete expanded body text", state["messages"][0])

		# 2. If Read more disappears and text NEVER grows after 3 retries -> reads shown text + failure notice.
		m_stuck = FakeObj(FakeRole.ROW, "Rahul: Truncated text only, 10:14 AM", app="whatsapp.root")
		more2 = m_stuck.add_child(FakeObj(FakeRole.BUTTON, "Read more", app="whatsapp.root"))
		more2.doAction = lambda: m_stuck.children.remove(more2) if more2 in m_stuck.children else None
		self.tree.msg_list.children = [m_stuck]
		m_stuck.parent = self.tree.msg_list
		self.plugin._invalidate_cache()
		state["focus"] = m_stuck
		state["messages"].clear()
		state["call_later"].clear()
		self.plugin.script_speakCompleteMessage(FakeGesture("kb:control+r"))
		polls = 0
		while state["call_later"]:
			_d, fn, args, kw = state["call_later"].pop(0)
			fn(*args, **kw)
			polls += 1
		self.assertGreaterEqual(polls, 3)
		self.assertEqual(len(state["messages"]), 1)
		self.assertIn("Truncated text only", state["messages"][0])
		self.assertIn("Could not expand. Reading what is shown.", state["messages"][0])

	def test_startup_open_chat_empty_tree_retries_silently_without_f11(self):
		orig_action = mod.get_setting("onOpenAction")
		empty_fg = FakeObj(FakeRole.WINDOW, "WhatsApp", app="whatsapp.root")
		empty_fg.windowHandle = 9001
		try:
			mod.set_setting("onOpenAction", "open_chat")
			state["fg"] = empty_fg
			state["focus"] = empty_fg
			state["messages"].clear()
			state["browseable"].clear()
			state["call_later"].clear()
			self.plugin._invalidate_cache()
			token = self.plugin._open_poll_token

			self.assertFalse(self.plugin._apply_open_action(empty_fg, token=token))
			retries = 0
			delays = []
			while state["call_later"]:
				delay, fn, args, kw = state["call_later"].pop(0)
				delays.append(delay)
				fn(*args, **kw)
				retries += 1

			self.assertEqual(retries, 10)
			self.assertEqual(delays, [500] * 10)
			self.assertEqual(state["messages"], [])
			self.assertEqual(state["browseable"], [])
			for msg in state["messages"]:
				self.assertNotIn("F11", msg)
				self.assertNotIn("Could not find chat messages", msg)
		finally:
			mod.set_setting("onOpenAction", orig_action)

	def test_f4_read_chat_empty_tree_speaks_f11_message(self):
		empty_fg = FakeObj(FakeRole.WINDOW, "WhatsApp", app="whatsapp.root")
		empty_fg.windowHandle = 9002
		state["fg"] = empty_fg
		state["focus"] = empty_fg
		state["messages"].clear()
		state["browseable"].clear()
		state["call_later"].clear()
		self.plugin._invalidate_cache()

		self.plugin.script_readChat(FakeGesture("kb:f4"))

		self.assertEqual(
			state["messages"],
			["Could not find chat messages. Press F11 to create a diagnostic dump."],
		)
		self.assertEqual(state["browseable"], [])
		self.assertEqual(state["call_later"], [])

	def test_v099_update_safety_gap_whatsapp_open_trigger_and_manual_immediate(self):
		self.assertFalse(hasattr(mod, "UPDATE_CHECK_INTERVAL_SEC"))
		self.assertEqual(mod.UPDATE_SAFETY_GAP_SEC, 120)
		self.assertEqual(mod.UPDATE_STARTUP_DELAY_MS, 20000)

		with tempfile.TemporaryDirectory() as tmp:
			orig_state_path = mod._update_state_path
			orig_start = self.plugin.start_update_check
			orig_auto = mod.get_setting("autoCheckUpdates")
			state_file = os.path.join(tmp, "state.json")
			started = []
			try:
				mod._update_state_path = lambda: state_file
				mod.set_setting("autoCheckUpdates", True)
				self.plugin.start_update_check = lambda manual=False, attempt=1: started.append((manual, attempt))
				self.plugin._last_auto_check_ts = 0.0
				self.plugin._was_in_whatsapp = False

				# Entering WhatsApp triggers an auto-check.
				wa_fg = FakeObj(FakeRole.WINDOW, "WhatsApp", app="whatsapp.root")
				wa_fg.windowHandle = 9101
				self.plugin.event_foreground(wa_fg, lambda: None)
				self.assertEqual(started, [(False, 1)])

				# Immediate second auto-check is blocked by the 120s safety gap.
				self.plugin._was_in_whatsapp = False
				self.plugin.event_foreground(wa_fg, lambda: None)
				self.assertEqual(started, [(False, 1)])

				# Staying inside WhatsApp (already was_wa=True) does not re-trigger even after gap expires.
				self.plugin._last_auto_check_ts = mod.time.time() - 125.0
				self.plugin._was_in_whatsapp = True
				self.plugin.event_foreground(wa_fg, lambda: None)
				self.assertEqual(started, [(False, 1)])

				# Leaving and re-entering WhatsApp after 120s triggers again.
				self.plugin._was_in_whatsapp = False
				self.plugin.event_foreground(wa_fg, lambda: None)
				self.assertEqual(started, [(False, 1), (False, 1)])

				# Manual check always bypasses the safety gap immediately.
				self.plugin.script_checkForUpdates(FakeGesture("kb:alt+shift+u"))
				self.assertEqual(started, [(False, 1), (False, 1), (True, 1)])
			finally:
				mod._update_state_path = orig_state_path
				self.plugin.start_update_check = orig_start
				mod.set_setting("autoCheckUpdates", orig_auto)
				self.plugin._last_auto_check_ts = 0.0

	def test_v099_update_retry_on_network_errors_and_max_attempts(self):
		self.assertEqual(mod.UPDATE_RETRY_DELAY_MS, 120000)
		self.assertEqual(mod.UPDATE_MAX_ATTEMPTS, 3)
		self.assertTrue(mod.is_retryable_update_error("URLError"))
		self.assertTrue(mod.is_retryable_update_error("TimeoutError"))
		self.assertTrue(mod.is_retryable_update_error("HTTP 502"))
		self.assertTrue(mod.is_retryable_update_error("HTTP 503"))
		self.assertFalse(mod.is_retryable_update_error("HTTP 403"))
		self.assertFalse(mod.is_retryable_update_error("HTTP 404"))
		self.assertFalse(mod.is_retryable_update_error("No published release found"))

		with tempfile.TemporaryDirectory() as tmp:
			orig_state_path = mod._update_state_path
			orig_fetch_det = mod.fetch_latest_release_detailed
			orig_start = self.plugin.start_update_check
			orig_auto = mod.get_setting("autoCheckUpdates")
			state_file = os.path.join(tmp, "state.json")
			try:
				mod._update_state_path = lambda: state_file
				mod.set_setting("autoCheckUpdates", True)
				mod.save_update_state({"last_check": 100.0, "skipped_version": "", "notified_version": ""})

				# Transient errors retry after 120000 ms for attempts 1 and 2, stopping at attempt 3.
				for err_text in ("URLError", "TimeoutError", "HTTP 503"):
					mod.fetch_latest_release_detailed = lambda *a, e=err_text, **kw: (None, e)
					calls = []
					self.plugin.start_update_check = lambda manual=False, attempt=1: calls.append((manual, attempt))
					state["call_later"].clear()

					self.plugin._update_worker(manual=False, attempt=1)
					self.assertEqual(len(state["call_later"]), 1)
					delay, fn, args, kw = state["call_later"].pop(0)
					self.assertEqual(delay, 120000)
					fn(*args, **kw)
					self.assertEqual(calls, [(False, 2)])

					self.plugin._update_worker(manual=False, attempt=2)
					self.assertEqual(len(state["call_later"]), 1)
					delay, fn, args, kw = state["call_later"].pop(0)
					self.assertEqual(delay, 120000)
					fn(*args, **kw)
					self.assertEqual(calls, [(False, 2), (False, 3)])

					self.plugin._update_worker(manual=False, attempt=3)
					self.assertEqual(state["call_later"], [])
					self.assertEqual(mod.load_update_state()["last_check"], 100.0)

				# Non-retryable HTTP 403 does not schedule a retry.
				mod.fetch_latest_release_detailed = lambda *a, **kw: (None, "HTTP 403")
				state["call_later"].clear()
				self.plugin._update_worker(manual=False, attempt=1)
				self.assertEqual(state["call_later"], [])
			finally:
				mod._update_state_path = orig_state_path
				mod.fetch_latest_release_detailed = orig_fetch_det
				self.plugin.start_update_check = orig_start
				mod.set_setting("autoCheckUpdates", orig_auto)

	def test_v099_update_notifies_each_version_once_and_preserves_skip(self):
		with tempfile.TemporaryDirectory() as tmp:
			orig_state_path = mod._update_state_path
			orig_fetch_det = mod.fetch_latest_release_detailed
			state_file = os.path.join(tmp, "state.json")
			rel_13 = {
				"version": "v0.9.17-beta",
				"tag_name": "v0.9.17-beta",
				"release_url": "https://github.com/patelnitind-ctrl/whatsAppFocusWalker/releases/tag/v0.9.17-beta",
				"download_url": "https://github.com/patelnitind-ctrl/whatsAppFocusWalker/releases/download/v0.9.17-beta/whatsAppFocusWalker-0.9.17.nvda-addon",
				"asset_name": "whatsAppFocusWalker-0.9.17.nvda-addon",
				"notes": "Test release 13",
			}
			rel_14 = dict(rel_13, version="v0.9.18-beta", tag_name="v0.9.18-beta")
			try:
				mod._update_state_path = lambda: state_file
				mod.save_update_state({"last_check": 0.0, "skipped_version": "", "notified_version": ""})

				# First auto-check announces v0.9.17-beta and persists notified_version.
				mod.fetch_latest_release_detailed = lambda *a, **kw: (rel_13, "")
				state["messages"].clear()
				state["browseable"].clear()
				state["call_later"].clear()
				self.plugin._update_worker(manual=False)
				while state["call_later"]:
					_d, fn, args, kw = state["call_later"].pop(0)
					fn(*args, **kw)
				self.assertEqual(len(state["messages"]), 1)
				self.assertIn("v0.9.17-beta", state["messages"][0])
				self.assertEqual(mod.load_update_state()["notified_version"], "v0.9.17-beta")

				# Second auto-check for the same v0.9.17-beta stays completely silent.
				state["messages"].clear()
				state["browseable"].clear()
				self.plugin._update_worker(manual=False)
				while state["call_later"]:
					_d, fn, args, kw = state["call_later"].pop(0)
					fn(*args, **kw)
				self.assertEqual(state["messages"], [])
				self.assertEqual(state["browseable"], [])

				# Manual check still reports v0.9.17-beta even after it was auto-notified.
				state["messages"].clear()
				self.plugin._update_worker(manual=True)
				while state["call_later"]:
					_d, fn, args, kw = state["call_later"].pop(0)
					fn(*args, **kw)
				self.assertEqual(len(state["messages"]), 1)
				self.assertIn("v0.9.17-beta", state["messages"][0])

				# Skipped version still suppresses auto-check.
				st = mod.load_update_state()
				st["skipped_version"] = "v0.9.18-beta"
				st["notified_version"] = "v0.9.17-beta"
				mod.save_update_state(st)
				mod.fetch_latest_release_detailed = lambda *a, **kw: (rel_14, "")
				state["messages"].clear()
				self.plugin._update_worker(manual=False)
				while state["call_later"]:
					_d, fn, args, kw = state["call_later"].pop(0)
					fn(*args, **kw)
				self.assertEqual(state["messages"], [])

				# Unskipped newer version notifies once.
				st["skipped_version"] = ""
				mod.save_update_state(st)
				state["messages"].clear()
				self.plugin._update_worker(manual=False)
				while state["call_later"]:
					_d, fn, args, kw = state["call_later"].pop(0)
					fn(*args, **kw)
				self.assertEqual(len(state["messages"]), 1)
				self.assertIn("v0.9.18-beta", state["messages"][0])
				self.assertEqual(mod.load_update_state()["notified_version"], "v0.9.18-beta")
			finally:
				mod._update_state_path = orig_state_path
				mod.fetch_latest_release_detailed = orig_fetch_det

	def test_v010_update_dialog_delay_modal_fallback_destroy_logging_and_nvda_ctrl_u(self):
		# Both Alt+Shift+U and NVDA+Ctrl+Shift+U trigger checkForUpdates inside WhatsApp;
		# NVDA+Ctrl+U is left free for NVDA's own Audio settings dialog.
		state["fg"] = self.tree.fg
		state["focus"] = self.tree.m1
		self.assertEqual(self.plugin.getScript(FakeGesture("kb:alt+shift+u")).__name__, "script_checkForUpdates")
		self.assertEqual(self.plugin.getScript(FakeGesture("kb:nvda+control+shift+u")).__name__, "script_checkForUpdates")
		self.assertIsNone(self.plugin.getScript(FakeGesture("kb:nvda+control+u")))
		self.assertEqual(mod.UPDATE_DIALOG_DELAY_MS, 500)

		rel = {
			"version": "v0.9.17-beta",
			"tag_name": "v0.9.17-beta",
			"release_url": "https://github.com/patelnitind-ctrl/whatsAppFocusWalker/releases/tag/v0.9.17-beta",
			"download_url": "https://github.com/patelnitind-ctrl/whatsAppFocusWalker/releases/download/v0.9.17-beta/whatsAppFocusWalker-0.9.17.nvda-addon",
			"asset_name": "whatsAppFocusWalker-0.9.17.nvda-addon",
			"notes": "Fix NVDA crash on update check",
		}
		orig_wx = mod.wx
		orig_gui = mod.gui
		orig_log = mod.log
		orig_state_path = mod._update_state_path
		orig_fetch_det = mod.fetch_latest_release_detailed
		log_lines = []
		wx_timers = []
		created_dialogs = []

		class FakeTimer:
			def __init__(self, delay, fn, *args, **kwargs):
				self.delay = delay
				self.fn = fn
				self.args = args
				self.kwargs = kwargs
				self.stopped = False
				wx_timers.append(self)

			def Stop(self):
				self.stopped = True

		class FakeSizer:
			def __init__(self, *a, **kw):
				pass

			def Add(self, *a, **kw):
				pass

		class FakeWidget:
			def __init__(self, *a, **kw):
				pass

			def SetDefault(self):
				pass

			def Bind(self, *a, **kw):
				pass

		class FakeDialog:
			def __init__(self, parent, title=""):
				self.parent = parent
				self.title = title
				self.destroyed = False
				self.shown = False
				self.modal_raises = False
				created_dialogs.append(self)

			def SetSizerAndFit(self, sizer):
				pass

			def CentreOnScreen(self):
				pass

			def EndModal(self, code):
				pass

			def ShowModal(self):
				self.shown = True
				if self.modal_raises:
					raise RuntimeError("boom in ShowModal")
				return 5101  # wx.ID_CANCEL

			def Destroy(self):
				self.destroyed = True

		class FakeMainFrame:
			def __init__(self):
				self._popupCount = 0
				self.pre_calls = 0
				self.post_calls = 0

			def prePopup(self):
				self.pre_calls += 1
				self._popupCount += 1

			def postPopup(self):
				self.post_calls += 1
				self._popupCount = max(0, self._popupCount - 1)

		fake_wx = types.SimpleNamespace(
			CallLater=FakeTimer,
			Dialog=FakeDialog,
			BoxSizer=FakeSizer,
			StaticText=FakeWidget,
			TextCtrl=FakeWidget,
			Button=FakeWidget,
			VERTICAL=1,
			HORIZONTAL=2,
			ALL=1,
			EXPAND=2,
			LEFT=4,
			RIGHT=8,
			BOTTOM=16,
			ALIGN_RIGHT=32,
			TE_MULTILINE=1,
			TE_READONLY=2,
			TE_RICH2=4,
			ID_YES=5103,
			ID_NO=5104,
			ID_CANCEL=5101,
			ID_ANY=-1,
			EVT_BUTTON=1,
			GetActiveWindow=lambda: None,
			GetTopLevelWindows=lambda: [],
		)
		fake_main = FakeMainFrame()
		fake_gui = types.SimpleNamespace(mainFrame=fake_main, isInMessageBox=False)
		fake_log = types.SimpleNamespace(info=lambda m: log_lines.append(m))

		with tempfile.TemporaryDirectory() as tmp:
			state_file = os.path.join(tmp, "state.json")
			try:
				mod.wx = fake_wx
				mod.gui = fake_gui
				mod.log = fake_log
				mod._update_state_path = lambda: state_file
				mod.save_update_state({"last_check": 0.0, "skipped_version": "", "notified_version": ""})
				mod.fetch_latest_release_detailed = lambda *a, **kw: (rel, "")

				# 1. Worker schedules via main-thread _schedule_update_notification -> wx.CallLater(500 ms).
				state["call_later"].clear()
				state["messages"].clear()
				state["browseable"].clear()
				self.plugin._update_worker(manual=True)
				self.assertEqual(len(state["call_later"]), 2)
				while state["call_later"]:
					_d, cb_fn, cb_args, cb_kw = state["call_later"].pop(0)
					cb_fn(*cb_args, **cb_kw)
				self.assertEqual(len(wx_timers), 1)
				self.assertEqual(wx_timers[0].delay, 500)

				# 2. When a modal dialog/popup is active (_popupCount > 0), skip modal dialog & use browseableMessage.
				fake_main._popupCount = 1
				wx_timers[0].fn(*wx_timers[0].args, **wx_timers[0].kwargs)
				self.assertEqual(len(created_dialogs), 0)
				self.assertEqual(len(state["messages"]), 1)
				self.assertIn("v0.9.17-beta", state["messages"][0])
				self.assertEqual(len(state["browseable"]), 1)
				self.assertIn("Fix NVDA crash on update check", state["browseable"][0][1])
				self.assertIn(rel["download_url"], state["browseable"][0][1])

				# 3. Also detect active wx.Dialog via wx.GetActiveWindow() even if _popupCount == 0.
				fake_main._popupCount = 0
				other_modal = FakeDialog(fake_main, title="Settings")
				other_modal.IsModal = lambda: True
				fake_wx.GetActiveWindow = lambda: other_modal
				created_dialogs.clear()
				state["browseable"].clear()
				self.plugin._show_update_notification(rel, manual=True)
				self.assertEqual(len(created_dialogs), 0)
				self.assertEqual(len(state["browseable"]), 1)

				# 4. Normal dialog uses gui.mainFrame parent, opens/closes cleanly, logs steps, and destroys.
				fake_wx.GetActiveWindow = lambda: None
				created_dialogs.clear()
				state["browseable"].clear()
				log_lines.clear()
				self.plugin._show_update_notification(rel, manual=True)
				self.assertEqual(len(created_dialogs), 1)
				self.assertIs(created_dialogs[0].parent, fake_main)
				self.assertTrue(created_dialogs[0].shown)
				self.assertTrue(created_dialogs[0].destroyed)
				self.assertEqual(fake_main.pre_calls, 1)
				self.assertEqual(fake_main.post_calls, 1)
				self.assertTrue(any("attempting to open update dialog" in line for line in log_lines))
				self.assertTrue(any("update dialog opened" in line for line in log_lines))
				self.assertTrue(any("update dialog closed" in line for line in log_lines))

				# 5. Exception in ShowModal still destroys dialog, calls postPopup, and falls back to browseableMessage.
				orig_dialog_cls = fake_wx.Dialog

				class BoomDialog(FakeDialog):
					def __init__(self, parent, title=""):
						super().__init__(parent, title=title)
						self.modal_raises = True

				fake_wx.Dialog = BoomDialog
				created_dialogs.clear()
				state["browseable"].clear()
				self.plugin._show_update_notification(rel, manual=True)
				fake_wx.Dialog = orig_dialog_cls
				self.assertEqual(len(created_dialogs), 1)
				self.assertTrue(created_dialogs[0].destroyed)
				self.assertEqual(fake_main.post_calls, 2)
				self.assertFalse(self.plugin._update_dialog_open)
				self.assertEqual(len(state["browseable"]), 1)
				self.assertIn("Fix NVDA crash on update check", state["browseable"][0][1])
			finally:
				mod.wx = orig_wx
				mod.gui = orig_gui
				mod.log = orig_log
				mod._update_state_path = orig_state_path
				mod.fetch_latest_release_detailed = orig_fetch_det

	def test_v012_all_new_settings_default_off(self):
		conf = sys.modules["config"].conf
		conf.clear()
		self.assertEqual(mod.get_setting("onOpenAction"), "do_nothing")
		self.assertIn("first_unread", mod.OPEN_ACTION_VALUES)
		self.assertIs(mod.get_setting("announceChatClosed"), False)
		self.assertIs(mod.get_setting("callShortcuts"), False)
		self.assertEqual(mod.get_setting("callAcceptWords"), "Accept, Answer")
		self.assertEqual(mod.get_setting("callDeclineWords"), "Decline, Reject")
		self.assertIs(mod.get_setting("announceUnreadCount"), False)
		self.assertIs(mod.get_setting("readAlbumCaptions"), False)
		self.assertIs(mod.get_setting("chatFilterEnabled"), False)
		self.assertEqual(mod.get_setting("chatFilterMode"), "all")
		# Invalid filter mode safely falls back to "all".
		mod.set_setting("chatFilterMode", "bogus")
		self.assertEqual(mod.get_setting("chatFilterMode"), "all")

	def test_v012_feature1_open_chat_at_first_unread_or_silent_edit(self):
		orig_action = mod.get_setting("onOpenAction")
		try:
			mod.set_setting("onOpenAction", "first_unread")
			# 1. With an unread divider + message -> focuses first unread message.
			self.tree.msg_list.children = []
			m_old = self.tree.msg_list.add_child(FakeObj(FakeRole.LISTITEM, "Rahul: Old msg, 10:00 AM", app="whatsapp.root"))
			divider = self.tree.msg_list.add_child(FakeObj(FakeRole.LISTITEM, "1 unread message", app="whatsapp.root"))
			m_unread = self.tree.msg_list.add_child(FakeObj(FakeRole.LISTITEM, "Rahul: New unread msg, 10:05 AM", app="whatsapp.root", states={FakeState.FOCUSABLE}))
			self.plugin._invalidate_cache()
			state["messages"].clear()
			self.assertTrue(self.plugin._apply_open_action(self.tree.fg))
			self.assertIs(self.plugin._container, m_unread)
			self.assertIs(state["focus"], m_unread)
			self.assertTrue(any("First unread message" in m for m in state["messages"]))

			# 2. Without unread messages -> silently focuses message edit box (speaks nothing!).
			self.tree.msg_list.children = [m_old]
			m_old.next = None
			self.plugin._invalidate_cache()
			state["messages"].clear()
			self.assertTrue(self.plugin._apply_open_action(self.tree.fg))
			self.assertIs(state["focus"], self.tree.edit)
			self.assertEqual(state["messages"], [])
		finally:
			mod.set_setting("onOpenAction", orig_action)

	def test_v012_feature2_announce_chat_closed_not_on_popup(self):
		orig_setting = mod.get_setting("announceChatClosed")
		try:
			mod.set_setting("announceChatClosed", True)
			self.plugin._lists(self.tree.fg)

			# Popup / menu Escape must NOT say "Chat is now closed".
			popup = FakeObj(FakeRole.POPUPMENU, "Options", app="whatsapp.root")
			popup.parent = self.tree.fg
			state["focus"] = popup
			state["messages"].clear()
			state["call_later"].clear()
			self.plugin.script_smartEscape(FakeGesture("kb:escape"))
			self.assertEqual(state["messages"], [])
			self.assertEqual(state["call_later"], [])

			# Closing from message area back to chat list announces "Chat is now closed".
			state["focus"] = self.tree.m1
			state["messages"].clear()
			self.plugin.script_smartEscape(FakeGesture("kb:escape"))
			self.assertTrue(any("Chat is now closed" in m for m in state["messages"]))

			# Default OFF must never announce "Chat is now closed".
			mod.set_setting("announceChatClosed", False)
			state["focus"] = self.tree.m1
			state["messages"].clear()
			self.plugin.script_smartEscape(FakeGesture("kb:escape"))
			self.assertFalse(any("Chat is now closed" in m for m in state["messages"]))
		finally:
			mod.set_setting("announceChatClosed", orig_setting)

	def test_v012_feature3_tools_submenu_launch_and_force_close(self):
		orig_installed = mod.is_whatsapp_package_installed
		orig_startfile = getattr(mod.os, "startfile", None)
		orig_confirm = self.plugin._confirm_force_close
		orig_fc = mod.force_close_whatsapp_variant
		launched = []
		try:
			mod.is_whatsapp_package_installed = lambda variant: variant == "stable"
			mod.os.startfile = lambda target: launched.append(target)

			# Stable launches via AUMID.
			state["messages"].clear()
			self.plugin._on_menu_launch_whatsapp("stable")
			self.assertEqual(launched, [f"shell:AppsFolder\\{mod.WHATSAPP_STABLE_AUMID}"])
			self.assertTrue(any("Launching WhatsApp (Stable)." in m for m in state["messages"]))

			# Beta not installed reports clearly.
			state["messages"].clear()
			self.plugin._on_menu_launch_whatsapp("beta")
			self.assertTrue(any("not installed" in m.lower() for m in state["messages"]))

			# Force close respects cancel (No) and proceeds on Yes.
			fc_calls = []
			mod.force_close_whatsapp_variant = lambda variant: (fc_calls.append(variant) or (2, "closed", "Stable"))
			self.plugin._confirm_force_close = lambda label: False
			state["messages"].clear()
			self.plugin._on_menu_force_close_whatsapp("stable")
			self.assertEqual(fc_calls, [])
			self.assertEqual(state["messages"], [])

			self.plugin._confirm_force_close = lambda label: True
			self.plugin._on_menu_force_close_whatsapp("stable")
			self.assertEqual(fc_calls, ["stable"])
			self.assertTrue(any("Closed WhatsApp (Stable)." in m for m in state["messages"]))
		finally:
			mod.is_whatsapp_package_installed = orig_installed
			if orig_startfile is None:
				try:
					delattr(mod.os, "startfile")
				except Exception:
					pass
			else:
				mod.os.startfile = orig_startfile
			self.plugin._confirm_force_close = orig_confirm
			mod.force_close_whatsapp_variant = orig_fc

	def test_v012_feature4_call_shortcuts_active_guard_and_custom_words(self):
		orig_on = mod.get_setting("callShortcuts")
		orig_acc = mod.get_setting("callAcceptWords")
		orig_dec = mod.get_setting("callDeclineWords")
		try:
			state["fg"] = self.tree.fg
			state["focus"] = self.tree.m1
			# Shortcuts registered in WhatsApp.
			self.assertEqual(self.plugin.getScript(FakeGesture("kb:control+alt+a")).__name__, "script_acceptCall")
			self.assertEqual(self.plugin.getScript(FakeGesture("kb:control+alt+d")).__name__, "script_declineCall")

			# Default OFF passes keys straight through!
			mod.set_setting("callShortcuts", False)
			g_a = FakeGesture("kb:control+alt+a")
			self.plugin.script_acceptCall(g_a)
			self.assertEqual(g_a.sent, 1)

			# Enabled with no incoming call -> speaks "No incoming call found."
			mod.set_setting("callShortcuts", True)
			call_fg = FakeObj(FakeRole.WINDOW, "WhatsApp", app="whatsapp.root")
			state["fg"] = call_fg
			state["messages"].clear()
			self.plugin.script_acceptCall(FakeGesture("kb:control+alt+a"))
			self.assertTrue(any("No incoming call found" in m for m in state["messages"]))

			# Active call present -> refuses to accept.
			end_btn = call_fg.add_child(FakeObj(FakeRole.BUTTON, "End call", app="whatsapp.root"))
			state["messages"].clear()
			self.plugin.script_acceptCall(FakeGesture("kb:control+alt+a"))
			self.assertTrue(any("already in progress" in m.lower() for m in state["messages"]))
			self.assertEqual(end_btn.action_count, 0)

			# Custom localized button words work for accept and decline.
			call_fg.children = []
			acc_btn = call_fg.add_child(FakeObj(FakeRole.BUTTON, "स्वीकार", app="whatsapp.root"))
			dec_btn = call_fg.add_child(FakeObj(FakeRole.BUTTON, "अस्वीकार", app="whatsapp.root"))
			mod.set_setting("callAcceptWords", "स्वीकार, उत्तर")
			mod.set_setting("callDeclineWords", "अस्वीकार")
			state["messages"].clear()
			self.plugin.script_acceptCall(FakeGesture("kb:control+alt+a"))
			self.assertEqual(acc_btn.action_count, 1)
			self.assertTrue(any("Accepted call" in m for m in state["messages"]))

			state["messages"].clear()
			self.plugin.script_declineCall(FakeGesture("kb:control+alt+d"))
			self.assertEqual(dec_btn.action_count, 1)
			self.assertTrue(any("Declined call" in m for m in state["messages"]))
		finally:
			mod.set_setting("callShortcuts", orig_on)
			mod.set_setting("callAcceptWords", orig_acc)
			mod.set_setting("callDeclineWords", orig_dec)

	def test_v012_feature5_unread_count_event_rate_limited(self):
		orig_on = mod.get_setting("announceUnreadCount")
		try:
			hdr = FakeObj(FakeRole.HEADER, "3 unread chats", app="whatsapp.root")
			self.plugin._last_unread_count = None
			self.plugin._last_unread_announce_ts = 0.0

			# Default OFF does nothing.
			mod.set_setting("announceUnreadCount", False)
			state["messages"].clear()
			self.plugin.event_nameChange(hdr, lambda: None)
			self.assertEqual(state["messages"], [])

			# Enabled announces "3 unread chats".
			mod.set_setting("announceUnreadCount", True)
			state["messages"].clear()
			self.plugin.event_nameChange(hdr, lambda: None)
			self.assertEqual(state["messages"], ["3 unread chats"])

			# Same count does NOT repeat.
			state["messages"].clear()
			self.plugin._last_unread_announce_ts = mod.time.time() - 5.0
			self.plugin.event_nameChange(hdr, lambda: None)
			self.assertEqual(state["messages"], [])

			# Changed count within 2 seconds is suppressed.
			hdr.name = "4 unread chats"
			self.plugin._last_unread_announce_ts = mod.time.time()
			self.plugin.event_nameChange(hdr, lambda: None)
			self.assertEqual(state["messages"], [])

			# Changed count after 2 seconds announces.
			self.plugin._last_unread_announce_ts = mod.time.time() - 2.5
			self.plugin.event_nameChange(hdr, lambda: None)
			self.assertEqual(state["messages"], ["4 unread chats"])
		finally:
			mod.set_setting("announceUnreadCount", orig_on)

	def test_v012_feature6_photo_album_caption_optional(self):
		album = FakeObj(FakeRole.LISTITEM, "Rahul: 4 photos, 10:20 AM", app="whatsapp.root")
		album.add_child(FakeObj(FakeRole.GRAPHIC, "Photo 1", app="whatsapp.root"))
		album.add_child(FakeObj(FakeRole.GRAPHIC, "Photo 2", app="whatsapp.root"))
		album.add_child(FakeObj(FakeRole.STATICTEXT, "Trip memories from Goa", app="whatsapp.root"))
		album.add_child(FakeObj(FakeRole.STATICTEXT, "10:20 AM", app="whatsapp.root"))

		# OFF: no "Caption:" prefix added.
		plain = mod.message_text(album, read_album_captions=False)
		self.assertNotIn("Caption:", plain)

		# ON: caption is prefixed with "Caption:".
		with_cap = mod.message_text(album, read_album_captions=True)
		self.assertIn("Caption: Trip memories from Goa", with_cap)

		# Album with NO caption adds nothing extra.
		no_cap_album = FakeObj(FakeRole.LISTITEM, "Rahul: 4 photos, 10:25 AM", app="whatsapp.root")
		no_cap_album.add_child(FakeObj(FakeRole.GRAPHIC, "Photo 1", app="whatsapp.root"))
		no_cap_album.add_child(FakeObj(FakeRole.GRAPHIC, "Photo 2", app="whatsapp.root"))
		no_cap_album.add_child(FakeObj(FakeRole.STATICTEXT, "10:25 AM", app="whatsapp.root"))
		no_cap_txt = mod.message_text(no_cap_album, read_album_captions=True)
		self.assertNotIn("Caption:", no_cap_txt)

	def test_v012_feature7_optional_chat_filter_arrow_only(self):
		orig_on = mod.get_setting("chatFilterEnabled")
		orig_mode = mod.get_setting("chatFilterMode")
		try:
			c_priv = FakeObj(FakeRole.LISTITEM, "Rahul, Hello bhai, 10:15 AM", app="whatsapp.root")
			c_grp = FakeObj(FakeRole.LISTITEM, "Family Group, ~Mom: Lunch ready, 10:16 AM", app="whatsapp.root")
			c_chan = FakeObj(FakeRole.LISTITEM, "Tech News channel, 5K followers, 10:17 AM", app="whatsapp.root")
			c_unread = FakeObj(FakeRole.LISTITEM, "Priya, 2 unread messages, 10:18 AM", app="whatsapp.root")
			self.tree.chat_list.children = [c_priv, c_grp, c_chan, c_unread]
			for c in self.tree.chat_list.children:
				c.parent = self.tree.chat_list
			self.plugin._invalidate_cache()
			self.plugin._lists(self.tree.fg)

			# Default OFF: Down arrow passes straight through (no filtering!).
			mod.set_setting("chatFilterEnabled", False)
			mod.set_setting("chatFilterMode", "groups")
			state["focus"] = c_priv
			g_down = FakeGesture("kb:downArrow")
			self.plugin.script_arrowDown(g_down)
			self.assertEqual(g_down.sent, 1)

			# Enabled ("groups"): Down from c_priv jumps straight to c_grp, leaving WhatsApp's 4 rows untouched.
			mod.set_setting("chatFilterEnabled", True)
			mod.set_setting("chatFilterMode", "groups")
			state["focus"] = c_priv
			g_down2 = FakeGesture("kb:downArrow")
			self.plugin.script_arrowDown(g_down2)
			self.assertEqual(g_down2.sent, 0)
			self.assertIs(state["focus"], c_grp)
			self.assertEqual(len(self.tree.chat_list.children), 4)

			# Enabled ("unread"): Down from c_priv jumps straight to c_unread.
			mod.set_setting("chatFilterMode", "unread")
			state["focus"] = c_priv
			self.plugin.script_arrowDown(FakeGesture("kb:downArrow"))
			self.assertIs(state["focus"], c_unread)

			# Enabled ("channels"): Up from c_unread jumps to c_chan.
			mod.set_setting("chatFilterMode", "channels")
			self.plugin.script_arrowUp(FakeGesture("kb:upArrow"))
			self.assertIs(state["focus"], c_chan)

			# Immediate speech announcement when toggling on/off.
			state["messages"].clear()
			self.plugin.apply_chat_filter(True, "groups")
			self.assertEqual(state["messages"], ["Groups only filter on."])
			state["messages"].clear()
			self.plugin.apply_chat_filter(False, "groups")
			self.assertEqual(state["messages"], ["Filter off, all chats."])

			# Works alongside Alt+Shift+P phone filter.
			self.assertEqual(self.plugin.getScript(FakeGesture("kb:alt+shift+p")).__name__, "script_togglePhoneFilter")
		finally:
			mod.set_setting("chatFilterEnabled", orig_on)
			mod.set_setting("chatFilterMode", orig_mode)


class TestStoreBuildSupportAndDump(unittest.TestCase):
	def setUp(self):
		state["messages"].clear()
		state["browseable"].clear()
		state["call_later"].clear()
		state["canceled"] = 0
		state["clipboard"] = None
		self.plugin = mod.GlobalPlugin()
		state["plugin"] = self.plugin
		mod.set_setting("storeBuildSupport", False)
		self.plugin.apply_store_build_support(False)

	def tearDown(self):
		mod.set_setting("storeBuildSupport", False)
		if self.plugin._store_dump_thread is not None:
			self.plugin._store_dump_thread.join(timeout=2)
		self.plugin.terminate()
		state["plugin"] = None

	def _build_fake_store_tree(self, app="whatsapp.root"):
		"""Fake Microsoft Store build: NO LIST roles, empty descriptions, all rects (0,0,0,0),
		6 unnamed rail items each with a named STATICTEXT child, unnamed call buttons with
		named GRAPHIC/STATICTEXT children, and two sibling GROUPING containers where the
		message container has more named non-button descendants.
		"""
		zero = (0, 0, 0, 0)
		fg = FakeObj(FakeRole.WINDOW, "WhatsApp", app=app, location=zero)
		doc = fg.add_child(FakeObj(FakeRole.DOCUMENT, "", app=app, location=zero, cls="WebView2"))

		# 6-item vertical rail of unnamed BUTTON items with named STATICTEXT children
		rail = doc.add_child(FakeObj(FakeRole.GROUPING, "", app=app, location=zero))
		rail_items = {}
		rail_labels = [
			("chats", "Chats 12"),
			("status", "Status"),
			("communities", "Communities"),
			("channels", "Channels, 3 unread"),
			("calls", "Calls"),
			("meta_ai", "Meta AI"),
		]
		for key, lbl in rail_labels:
			btn = rail.add_child(FakeObj(FakeRole.BUTTON, "", desc="", app=app, location=zero))
			btn.add_child(FakeObj(FakeRole.STATICTEXT, lbl, app=app, location=zero))
			rail_items[key] = btn

		# Unnamed Voice / Video call buttons with named descendant
		header = doc.add_child(FakeObj(FakeRole.GROUPING, "", app=app, location=zero))
		voice_btn = header.add_child(FakeObj(FakeRole.BUTTON, "", desc="", app=app, location=zero))
		voice_btn.add_child(FakeObj(FakeRole.GRAPHIC, "Voice call", app=app, location=zero))
		video_btn = header.add_child(FakeObj(FakeRole.BUTTON, "", desc="", app=app, location=zero))
		video_btn.add_child(FakeObj(FakeRole.STATICTEXT, "Video call", app=app, location=zero))

		# Two sibling GROUPING lists (NO LIST/TABLE/DATAGRID/TREEVIEW roles anywhere!)
		panes = doc.add_child(FakeObj(FakeRole.GROUPING, "", app=app, location=zero))
		chat_list = panes.add_child(FakeObj(FakeRole.GROUPING, "", app=app, location=zero))
		c1 = chat_list.add_child(
			FakeObj(FakeRole.GROUPING, "Alice", desc="", app=app, location=zero, states={FakeState.FOCUSABLE})
		)
		c2 = chat_list.add_child(
			FakeObj(FakeRole.GROUPING, "Bob, 2 unread messages", desc="", app=app, location=zero, states={FakeState.FOCUSABLE})
		)

		msg_list = panes.add_child(FakeObj(FakeRole.GROUPING, "", app=app, location=zero))
		m1 = msg_list.add_child(
			FakeObj(FakeRole.GROUPING, "Msg 1", desc="", app=app, location=zero, states={FakeState.FOCUSABLE})
		)
		m1.add_child(FakeObj(FakeRole.STATICTEXT, "Alice", app=app, location=zero))
		m1.add_child(FakeObj(FakeRole.STATICTEXT, "Hello from Store build", app=app, location=zero))
		m1.add_child(FakeObj(FakeRole.STATICTEXT, "10:00 AM", app=app, location=zero))
		m2 = msg_list.add_child(
			FakeObj(FakeRole.GROUPING, "1 unread message", desc="", app=app, location=zero, states={FakeState.FOCUSABLE})
		)
		m2.add_child(FakeObj(FakeRole.STATICTEXT, "Alice", app=app, location=zero))
		m2.add_child(FakeObj(FakeRole.STATICTEXT, "Are you there?", app=app, location=zero))
		m2.add_child(FakeObj(FakeRole.STATICTEXT, "10:05 AM", app=app, location=zero))

		return types.SimpleNamespace(
			fg=fg,
			doc=doc,
			rail=rail,
			rail_items=rail_items,
			voice_btn=voice_btn,
			video_btn=video_btn,
			chat_list=chat_list,
			c1=c1,
			c2=c2,
			msg_list=msg_list,
			m1=m1,
			m2=m2,
		)

	def test_store_setting_default_off_in_spec_defaults_and_panel(self):
		self.assertIn("storeBuildSupport", mod._BOOL_SETTINGS)
		self.assertIn("storeBuildSupport", mod.CONF_SPEC)
		self.assertEqual(mod.CONF_SPEC["storeBuildSupport"], "boolean(default=False)")
		self.assertIs(mod.DEFAULT_SETTINGS["storeBuildSupport"], False)
		self.assertIs(mod.get_setting("storeBuildSupport"), False)

		# Verify panel checkbox in BOTH guiHelper and plain branches.
		class _FakeCheck:
			def __init__(self, parent, label=""):
				self.label = label
				self.val = False
			def SetValue(self, v):
				self.val = bool(v)
			def GetValue(self):
				return self.val

		class _FakeWidget:
			def __init__(self, *a, **kw):
				self.val = kw.get("initial", 0)
			def SetSelection(self, i):
				self.val = i
			def GetSelection(self):
				return self.val
			def SetValue(self, v):
				self.val = v
			def GetValue(self):
				return self.val
			def Bind(self, *a, **kw):
				pass

		class _FakeSizer:
			def Add(self, *a, **kw):
				pass

		class _FakeHelper:
			def __init__(self, parent, sizer=None):
				pass
			def addItem(self, item):
				return item
			def addLabeledControl(self, label, cls, **kw):
				return cls(None, **kw)

		orig_wx, orig_gui, orig_sd = mod.wx, mod.gui, mod.settingsDialogs
		try:
			fake_wx = types.SimpleNamespace(
				CheckBox=_FakeCheck,
				Button=_FakeWidget,
				Choice=_FakeWidget,
				SpinCtrl=_FakeWidget,
				StaticText=_FakeWidget,
				TextCtrl=_FakeWidget,
				EVT_BUTTON=1,
				ALL=0,
				EXPAND=0,
			)
			fake_sd = types.SimpleNamespace(AutoSettingsPanel=object)
			mod.wx = fake_wx
			mod.settingsDialogs = fake_sd

			# guiHelper branch
			mod.gui = types.SimpleNamespace(guiHelper=types.SimpleNamespace(BoxSizerHelper=_FakeHelper))
			cls_gh = mod._build_settings_panel_class()
			p1 = cls_gh()
			p1.makeSettings(_FakeSizer())
			self.assertEqual(p1._storeBuildCheck.label, "Store build support (experimental)")
			self.assertIs(p1._storeBuildCheck.GetValue(), False)

			# plain branch
			mod.gui = types.SimpleNamespace(guiHelper=None)
			cls_plain = mod._build_settings_panel_class()
			p2 = cls_plain()
			p2.makeSettings(_FakeSizer())
			self.assertEqual(p2._storeBuildCheck.label, "Store build support (experimental)")
			self.assertIs(p2._storeBuildCheck.GetValue(), False)
			p2._storeBuildCheck.SetValue(True)
			p2.onSave()
			self.assertIs(mod.get_setting("storeBuildSupport"), True)
		finally:
			mod.wx, mod.gui, mod.settingsDialogs = orig_wx, orig_gui, orig_sd

	def test_best_node_label_and_suffix_matching(self):
		btn_name = FakeObj(FakeRole.BUTTON, "Chats", desc="Other")
		self.assertEqual(mod.best_node_label(btn_name), "Chats")

		btn_desc = FakeObj(FakeRole.BUTTON, "", desc="Status")
		self.assertEqual(mod.best_node_label(btn_desc), "Status")

		btn_child = FakeObj(FakeRole.BUTTON, "", desc="")
		btn_child.add_child(FakeObj(FakeRole.GRAPHIC, "Voice call"))
		self.assertEqual(mod.best_node_label(btn_child), "Voice call")

		btn_link = FakeObj(FakeRole.BUTTON, "", desc="")
		btn_link.add_child(FakeObj(FakeRole.LINK, "Channels, 5 unread"))
		self.assertEqual(mod.best_node_label(btn_link), "Channels, 5 unread")

		self.assertEqual(mod._label_matches_word("Chats 12", "chats"), "exact")
		self.assertEqual(mod._label_matches_word("Chats, 12 unread", "chats"), "exact")
		self.assertEqual(mod._label_matches_word("Open Video Call", "video call"), "partial")
		self.assertEqual(mod._label_matches_word("Settings", "chats"), "")

	def test_fallback_list_candidate_rule_rejects_filter_strip_and_rail(self):
		# Valid fallback container: 2 same-role labeled GROUPING siblings
		cont = FakeObj(FakeRole.GROUPING, "")
		cont.add_child(FakeObj(FakeRole.GROUPING, "Alice"))
		cont.add_child(FakeObj(FakeRole.GROUPING, "Bob"))
		self.assertTrue(mod._is_store_fallback_list_candidate(cont, cont.children))

		# Rejects filter strip of toggle buttons
		filt = FakeObj(FakeRole.GROUPING, "")
		for lbl in ("All", "Unread", "Groups"):
			filt.add_child(FakeObj(FakeRole.TOGGLEBUTTON, lbl))
		self.assertFalse(mod._is_store_fallback_list_candidate(filt, filt.children))

		# Rejects 6-item vertical navigation rail
		rail = FakeObj(FakeRole.GROUPING, "")
		for lbl in ("Chats", "Status", "Communities", "Channels", "Calls", "Meta AI"):
			b = rail.add_child(FakeObj(FakeRole.BUTTON, ""))
			b.add_child(FakeObj(FakeRole.STATICTEXT, lbl))
		self.assertFalse(mod._is_store_fallback_list_candidate(rail, rail.children))

	def test_six_item_rail_position_fallback_all_sections(self):
		fg = FakeObj(FakeRole.WINDOW, "WhatsApp", app="whatsapp.root", location=(0, 0, 1200, 800))
		rail = fg.add_child(FakeObj(FakeRole.GROUPING, "", app="whatsapp.root", location=(0, 0, 80, 800)))
		items = []
		for i in range(6):
			items.append(rail.add_child(FakeObj(FakeRole.BUTTON, "", app="whatsapp.root", location=(0, i * 60, 80, i * 60 + 50))))
		expected = ("chats", "status", "communities", "channels", "calls", "meta_ai")
		for idx, key in enumerate(expected):
			got = mod.find_section_by_position(fg, key)
			self.assertIs(got, items[idx])

		# When Store build support is ON and labels are completely missing, _open_section announces "by position".
		mod.set_setting("storeBuildSupport", True)
		self.plugin.apply_store_build_support(True)
		state["fg"] = fg
		state["focus"] = fg
		state["messages"].clear()
		self.plugin.script_openStatusSection(FakeGesture("kb:alt+shift+2"))
		self.assertEqual(items[1].action_count, 1)
		self.assertTrue(any("by position" in m for m in state["messages"]))

	def test_fake_store_build_fails_off_and_succeeds_on(self):
		st = self._build_fake_store_tree()
		state["fg"] = st.fg
		state["focus"] = st.fg

		# --- Setting OFF (default): classic path MUST stay unchanged and fail on the Store tree ---
		mod.set_setting("storeBuildSupport", False)
		self.plugin.apply_store_build_support(False)
		(msg_off, msg_kids_off), (chat_off, chat_kids_off) = self.plugin._lists(st.fg, force=True)
		self.assertIsNone(msg_off)
		self.assertEqual(msg_kids_off, [])
		self.assertIsNone(chat_off)
		self.assertEqual(chat_kids_off, [])

		state["messages"].clear()
		self.plugin.script_nextUnreadChat(FakeGesture("kb:alt+u"))
		self.assertTrue(any("Chat list not found." in m for m in state["messages"]))

		state["messages"].clear()
		self.plugin.script_firstUnreadMessage(FakeGesture("kb:alt+3"))
		self.assertTrue(any("No messages found. Open a chat first." in m for m in state["messages"]))

		state["messages"].clear()
		self.plugin.script_openStatusSection(FakeGesture("kb:alt+shift+2"))
		self.assertTrue(any("section not found." in m for m in state["messages"]))

		state["messages"].clear()
		self.plugin.script_focusVoiceCall(FakeGesture("kb:alt+shift+c"))
		self.assertTrue(any("button not found." in m for m in state["messages"]))

		# --- Setting ON: Store fallback finds lists, sections, call buttons, Alt+U, Alt+2, Alt+3 ---
		mod.set_setting("storeBuildSupport", True)
		self.plugin.apply_store_build_support(True)
		(msg_on, msg_kids_on), (chat_on, chat_kids_on) = self.plugin._lists(st.fg, force=True)
		self.assertIs(msg_on, st.msg_list)
		self.assertEqual(len(msg_kids_on), 2)
		self.assertIs(chat_on, st.chat_list)
		self.assertEqual(len(chat_kids_on), 2)

		# All 6 sections resolve
		for script_name, key in (
			("script_openChatsSection", "chats"),
			("script_openStatusSection", "status"),
			("script_openCommunitiesSection", "communities"),
			("script_openChannelsSection", "channels"),
			("script_openCallsSection", "calls"),
			("script_openMetaAISection", "meta_ai"),
		):
			state["messages"].clear()
			getattr(self.plugin, script_name)(FakeGesture("kb:alt+shift+1"))
			if key == "chats":
				# Chats focuses the chat list when found
				self.assertIs(state["focus"], st.c1)
			else:
				self.assertEqual(st.rail_items[key].action_count, 1)

		# Voice & Video call buttons resolve
		state["messages"].clear()
		self.plugin.script_focusVoiceCall(FakeGesture("kb:alt+shift+c"))
		self.assertIs(state["focus"], st.voice_btn)
		self.assertTrue(any("Voice call button focused" in m for m in state["messages"]))

		state["messages"].clear()
		self.plugin.script_focusVideoCall(FakeGesture("kb:alt+shift+v"))
		self.assertIs(state["focus"], st.video_btn)
		self.assertTrue(any("Video call button focused" in m for m in state["messages"]))

		# Alt+U jumps to unread chat (c2)
		state["focus"] = st.c1
		state["messages"].clear()
		self.plugin.script_nextUnreadChat(FakeGesture("kb:alt+u"))
		self.assertIs(state["focus"], st.c2)

		# Alt+3 jumps to first unread message (m2)
		state["focus"] = st.m1
		state["messages"].clear()
		self.plugin.script_firstUnreadMessage(FakeGesture("kb:alt+3"))
		self.assertIs(state["focus"], st.m2)

		# Alt+2 (next message) steps through messages
		state["focus"] = st.m1
		state["messages"].clear()
		self.plugin.script_next(FakeGesture("kb:alt+2"))
		self.assertTrue(bool(state["messages"]))
		self.assertFalse(any("No messages found" in m for m in state["messages"]))

	def test_browse_mode_one_time_hint_only_when_store_support_on(self):
		st = self._build_fake_store_tree()
		st.fg.treeInterceptor = types.SimpleNamespace(passThrough=False)
		state["fg"] = st.fg
		state["focus"] = st.fg

		# Setting OFF: no Browse Mode hint spoken
		mod.set_setting("storeBuildSupport", False)
		self.plugin.apply_store_build_support(False)
		state["messages"].clear()
		self.plugin.script_focusVoiceCall(FakeGesture("kb:alt+shift+c"))
		self.assertFalse(any("Browse Mode is active" in m for m in state["messages"]))

		# Setting ON: spoken ONCE across repeated failures (never silently switched)
		mod.set_setting("storeBuildSupport", True)
		self.plugin.apply_store_build_support(True)
		empty_fg = FakeObj(FakeRole.WINDOW, "WhatsApp", app="whatsapp.root", location=(0, 0, 0, 0))
		empty_fg.treeInterceptor = types.SimpleNamespace(passThrough=False)
		state["fg"] = empty_fg
		state["focus"] = empty_fg
		state["messages"].clear()
		self.plugin.script_focusVoiceCall(FakeGesture("kb:alt+shift+c"))
		self.plugin.script_focusVideoCall(FakeGesture("kb:alt+shift+v"))
		hints = [m for m in state["messages"] if "Browse Mode is active in WhatsApp. Press F5 to switch mode." in m]
		self.assertEqual(len(hints), 1)
		self.assertFalse(empty_fg.treeInterceptor.passThrough)

	def test_f11_store_dump_writer_contents_and_background_summary(self):
		st = self._build_fake_store_tree()
		# Add node text, desc, value, and a fake pairing code: NONE of these may appear in either dump.
		st.fg.name = "Secret Contact Group"
		long_node = st.doc.add_child(
			FakeObj(FakeRole.STATICTEXT, "N" * 160, desc="D" * 160, value="V" * 10, app="whatsapp.root", location=(0, 0, 0, 0), cls="StoreText")
		)
		st.doc.add_child(FakeObj(FakeRole.STATICTEXT, "Enter code: B2C4-D6E8", app="whatsapp.root", location=(0, 0, 0, 0)))
		self.assertIsNotNone(long_node)
		state["fg"] = st.fg
		state["focus"] = st.c1
		state["messages"].clear()
		with tempfile.TemporaryDirectory() as tmp:
			old = {k: os.environ.get(k) for k in ("TEMP", "HOME", "USERPROFILE")}
			os.environ["TEMP"] = os.environ["HOME"] = os.environ["USERPROFILE"] = tmp
			try:
				self.plugin.script_dump(FakeGesture("kb:f11"))
				self.assertIsNotNone(self.plugin._store_dump_thread)
				self.plugin._store_dump_thread.join(timeout=5)
				while state["call_later"]:
					_d, fn, args, kw = state["call_later"].pop(0)
					fn(*args, **kw)
				main_path = os.path.join(tmp, "whatsapp-focus-dump.txt")
				store_path = os.path.join(tmp, "whatsapp-focus-dump-store.txt")
				self.assertTrue(os.path.isfile(main_path))
				self.assertTrue(os.path.isfile(store_path))
				with open(main_path, encoding="utf-8") as f:
					main_txt = f.read()
				with open(store_path, encoding="utf-8") as f:
					txt = f.read()

				# Structure-only checks for BOTH dumps: no names, descriptions, values, window titles, contacts, or messages.
				for label, content in (("main", main_txt), ("store", txt)):
					self.assertNotIn("name=", content, msg=label)
					self.assertNotIn("desc=", content, msg=label)
					self.assertNotIn("value=", content, msg=label)
					self.assertNotIn("Window title:", content, msg=label)
					self.assertNotIn("Secret Contact Group", content, msg=label)
					self.assertNotIn("Alice", content, msg=label)
					self.assertNotIn("Bob", content, msg=label)
					self.assertNotIn("Hello from Store build", content, msg=label)
					self.assertNotIn("Are you there?", content, msg=label)
					self.assertNotIn("N" * 20, content, msg=label)
					self.assertNotIn("D" * 20, content, msg=label)
					self.assertNotIn("V" * 10, content, msg=label)
					self.assertNotIn("B2C4-D6E8", content, msg=label)
					self.assertNotIn("B2C4D6E8", content, msg=label)
					self.assertIn("role=", content, msg=label)
					self.assertIn("class=", content, msg=label)
					self.assertIn("depth=", content, msg=label)
					self.assertIn("children=", content, msg=label)
					self.assertIn("has_rect=", content, msg=label)

				self.assertIn(f"WhatsApp Focus Walker {mod.ADDON_VERSION} Store build diagnostic dump", txt)
				self.assertIn("Windows:", txt)
				self.assertIn("Window appModule.appName: whatsapp.root", txt)
				self.assertIn("Focus appModule.appName: whatsapp.root", txt)
				self.assertIn("Process name:", txt)
				self.assertIn("Browse Mode active:", txt)
				self.assertIn("storeBuildSupport=False", txt)
				self.assertIn("== Full window subtree ==", txt)
				self.assertIn("path=0/0", txt)
				self.assertIn("class='WebView2'", txt)
				self.assertIn("== Scan results ==", txt)
				self.assertIn("SCAN_MAX_DEPTH=10", txt)
				self.assertIn("SCAN_NODE_CAP=300", txt)
				self.assertIn("STORE_SCAN_MAX_DEPTH=15", txt)
				self.assertIn("STORE_SCAN_NODE_CAP=6000", txt)
				self.assertIn("== Lookups ==", txt)
				for sk in ("chats", "status", "communities", "channels", "calls", "meta_ai"):
					self.assertIn(f"section:{sk}: NONE", txt)
				self.assertIn("voice_call: NONE", txt)
				self.assertIn("video_call: NONE", txt)
				self.assertIn("no matching label", txt)
				self.assertIn("== Rects ==", txt)
				self.assertIn("usable_rects=0", txt)
				# Spoken summary includes both paths, safe-to-share message, and summary counts
				self.assertTrue(any(
					main_path in m
					and store_path in m
					and "no message text" in m
					and "safe to share" in m
					and "nodes" in m
					and "deepest depth" in m
					and "list nodes" in m
					for m in state["messages"]
				))
			finally:
				for k, v in old.items():
					if v is not None:
						os.environ[k] = v
					else:
						os.environ.pop(k, None)

	def test_pass_through_in_editable_fields_calls_next_handler_not_send(self):
		fg = FakeObj(FakeRole.WINDOW, "WhatsApp", app="whatsapp.root", location=(0, 0, 1200, 800))
		compose = fg.add_child(FakeObj(FakeRole.EDITABLETEXT, "Type a message", app="whatsapp.root", location=(360, 720, 1180, 790)))
		compose_span = compose.add_child(FakeObj(FakeRole.STATICTEXT, "Hello", app="whatsapp.root", location=(360, 720, 600, 750)))
		search = fg.add_child(FakeObj(FakeRole.EDITABLETEXT, "Search or start new chat", app="whatsapp.root", location=(10, 50, 340, 90)))
		doc_edit = fg.add_child(FakeObj(FakeRole.DOCUMENT, "Draft", app="whatsapp.root", location=(360, 720, 1180, 790)))

		state["fg"] = fg
		nh_calls = []

		def _fake_next_handler():
			nh_calls.append(True)
			return "handled"

		had_nh = "nextHandler" in mod.__dict__
		old_nh = mod.__dict__.get("nextHandler")
		mod.__dict__["nextHandler"] = _fake_next_handler
		try:
			for target_name, target in (
				("compose", compose),
				("compose_span", compose_span),
				("search", search),
				("document", doc_edit),
			):
				state["focus"] = target
				for script_name, key_name in (
					("script_arrowUp", "kb:upArrow"),
					("script_arrowDown", "kb:downArrow"),
					("script_arrowLeft", "kb:leftArrow"),
					("script_arrowRight", "kb:rightArrow"),
				):
					nh_calls.clear()
					g = FakeGesture(key_name)
					res = getattr(self.plugin, script_name)(g)
					self.assertEqual(res, "handled", msg=f"{target_name} {script_name}")
					self.assertEqual(len(nh_calls), 1, msg=f"{target_name} {script_name}")
					self.assertEqual(g.sent, 0, msg=f"{target_name} {script_name}")
		finally:
			if had_nh:
				mod.__dict__["nextHandler"] = old_nh
			else:
				mod.__dict__.pop("nextHandler", None)

	def test_pass_through_falls_back_to_gesture_send_when_no_next_handler(self):
		fg = FakeObj(FakeRole.WINDOW, "WhatsApp", app="whatsapp.root", location=(0, 0, 1200, 800))
		compose = fg.add_child(FakeObj(FakeRole.EDITABLETEXT, "Type a message", app="whatsapp.root"))
		state["fg"] = fg
		state["focus"] = compose
		had_nh = "nextHandler" in mod.__dict__
		old_nh = mod.__dict__.pop("nextHandler", None)
		try:
			g = FakeGesture("kb:downArrow")
			self.plugin.script_arrowDown(g)
			self.assertEqual(g.sent, 1)
		finally:
			if had_nh:
				mod.__dict__["nextHandler"] = old_nh


	def test_release_without_addon_asset_offers_no_update_and_with_asset_offers_download(self):
		new_tag = "v0.9.17-beta"
		no_asset_release = {
			"tag_name": new_tag,
			"name": f"WhatsApp Focus Walker {new_tag}",
			"draft": False,
			"prerelease": True,
			"html_url": f"https://github.com/patelnitind-ctrl/whatsAppFocusWalker/releases/tag/{new_tag}",
			"body": "Waiting for CI asset upload.",
			"assets": [],
		}
		unsafe_asset_release = dict(
			no_asset_release,
			assets=[{
				"name": "whatsAppFocusWalker-0.9.17.nvda-addon",
				"browser_download_url": "https://evil.example.com/whatsAppFocusWalker-0.9.17.nvda-addon",
			}],
		)
		current_with_asset = {
			"tag_name": f"v{mod.ADDON_VERSION}-beta",
			"name": f"WhatsApp Focus Walker {mod.ADDON_VERSION}-beta",
			"draft": False,
			"prerelease": True,
			"html_url": f"https://github.com/patelnitind-ctrl/whatsAppFocusWalker/releases/tag/v{mod.ADDON_VERSION}-beta",
			"body": "Current release.",
			"assets": [{
				"name": f"whatsAppFocusWalker-{mod.ADDON_VERSION}.nvda-addon",
				"browser_download_url": f"https://github.com/patelnitind-ctrl/whatsAppFocusWalker/releases/download/v{mod.ADDON_VERSION}-beta/whatsAppFocusWalker-{mod.ADDON_VERSION}.nvda-addon",
			}],
		}
		with_asset_release = dict(
			no_asset_release,
			assets=[{
				"name": "whatsAppFocusWalker-0.9.17.nvda-addon",
				"browser_download_url": f"https://github.com/patelnitind-ctrl/whatsAppFocusWalker/releases/download/{new_tag}/whatsAppFocusWalker-0.9.17.nvda-addon",
			}],
		)

		logs = []
		orig_log = mod.log
		orig_wx = mod.wx
		orig_gui = mod.gui
		orig_state_path = mod._update_state_path
		orig_fetch_det = mod.fetch_latest_release_detailed
		orig_download = self.plugin._download_and_open_update
		created_dialogs = []
		dl_calls = []

		class _FakeButton:
			def __init__(self, parent, id_, label=""):
				self.label = label
				parent.buttons.append(self)
			def SetDefault(self):
				pass
			def Bind(self, *a, **kw):
				pass

		class _FakeDialog:
			def __init__(self, parent, title=""):
				self.title = title
				self.buttons = []
				self.destroyed = False
				created_dialogs.append(self)
			def SetSizerAndFit(self, s):
				pass
			def CentreOnScreen(self):
				pass
			def ShowModal(self):
				return 5103  # wx.ID_YES
			def EndModal(self, code):
				pass
			def Destroy(self):
				self.destroyed = True

		class _FakeWidget:
			def __init__(self, *a, **kw):
				pass
			def Add(self, *a, **kw):
				pass

		fake_wx = types.SimpleNamespace(
			Dialog=_FakeDialog,
			BoxSizer=_FakeWidget,
			StaticText=_FakeWidget,
			TextCtrl=_FakeWidget,
			Button=_FakeButton,
			VERTICAL=1,
			HORIZONTAL=2,
			ALL=0,
			EXPAND=0,
			LEFT=0,
			RIGHT=0,
			BOTTOM=0,
			ALIGN_RIGHT=0,
			TE_MULTILINE=0,
			TE_READONLY=0,
			TE_RICH2=0,
			ID_YES=5103,
			ID_NO=5104,
			ID_CANCEL=5101,
			ID_ANY=-1,
			EVT_BUTTON=1,
			GetActiveWindow=lambda: None,
		)
		fake_gui = types.SimpleNamespace(mainFrame=types.SimpleNamespace(_popupCount=0))

		with tempfile.TemporaryDirectory() as tmp:
			state_file = os.path.join(tmp, "updates.json")
			try:
				mod.log = types.SimpleNamespace(info=lambda m: logs.append(str(m)))
				mod.wx = fake_wx
				mod.gui = fake_gui
				mod._update_state_path = lambda: state_file
				mod.save_update_state({"last_check": 0.0, "skipped_version": "", "notified_version": ""})
				self.plugin._download_and_open_update = lambda rel: dl_calls.append(rel)

				# 1. Single JSON with right tag and NO .nvda-addon asset -> None + logged reason
				self.assertIsNone(mod.parse_release_payload(no_asset_release))
				self.assertTrue(any(new_tag in m and ".nvda-addon" in m for m in logs))

				# 2. Unsafe non-GitHub download URL -> None + logged reason
				logs.clear()
				self.assertIsNone(mod.parse_release_payload(unsafe_asset_release))
				self.assertTrue(any(new_tag in m and ".nvda-addon" in m for m in logs))

				# 3. Release list with assetless v0.9.17-beta above current v0.9.16-beta -> offers NO update,
				#    shows NO dialog, and does NOT mark v0.9.17-beta as seen.
				logs.clear()
				parsed_gap = mod.parse_release_payload([no_asset_release, current_with_asset])
				self.assertIsNotNone(parsed_gap)
				self.assertEqual(parsed_gap["version"], f"v{mod.ADDON_VERSION}-beta")
				self.assertTrue(any(new_tag in m and ".nvda-addon" in m for m in logs))

				state["messages"].clear()
				state["call_later"].clear()
				created_dialogs.clear()
				mod.fetch_latest_release_detailed = lambda *a, **kw: (parsed_gap, "")
				self.plugin._update_worker(manual=True)
				while state["call_later"]:
					_d, fn, args, kw = state["call_later"].pop(0)
					fn(*args, **kw)
				self.assertEqual(self.plugin._last_update_result, "up_to_date")
				self.assertEqual(created_dialogs, [])
				self.assertEqual(mod.load_update_state()["notified_version"], "")
				self.assertTrue(any(f"You have the latest version, {mod.ADDON_VERSION}." in m for m in state["messages"]))

				# 4. Direct guard: calling _show_update_notification on a dict without an asset shows no dialog
				#    and does not mark notified_version.
				fake_incomplete = {
					"version": new_tag,
					"tag_name": new_tag,
					"release_url": no_asset_release["html_url"],
					"download_url": no_asset_release["html_url"],
					"asset_name": "",
					"notes": "No asset",
				}
				self.plugin._show_update_notification(fake_incomplete, manual=True)
				self.assertEqual(created_dialogs, [])
				self.assertEqual(mod.load_update_state()["notified_version"], "")

				# 5. Same release JSON WITH the .nvda-addon asset -> normal Download & Install flow!
				parsed_ready = mod.parse_release_payload([with_asset_release, current_with_asset])
				self.assertIsNotNone(parsed_ready)
				self.assertEqual(parsed_ready["version"], new_tag)
				self.assertEqual(parsed_ready["asset_name"], "whatsAppFocusWalker-0.9.17.nvda-addon")

				state["messages"].clear()
				state["call_later"].clear()
				created_dialogs.clear()
				dl_calls.clear()
				mod.fetch_latest_release_detailed = lambda *a, **kw: (parsed_ready, "")
				self.plugin._update_worker(manual=False)
				while state["call_later"]:
					_d, fn, args, kw = state["call_later"].pop(0)
					fn(*args, **kw)
				self.assertEqual(self.plugin._last_update_result, "update_available")
				self.assertEqual(len(created_dialogs), 1)
				self.assertTrue(any("Download && Install" in b.label for b in created_dialogs[0].buttons))
				self.assertFalse(any("Open Download Page" in b.label for b in created_dialogs[0].buttons))
				self.assertEqual(len(dl_calls), 1)
				self.assertEqual(dl_calls[0]["asset_name"], "whatsAppFocusWalker-0.9.17.nvda-addon")
				self.assertEqual(mod.load_update_state()["notified_version"], new_tag)
			finally:
				mod.log = orig_log
				mod.wx = orig_wx
				mod.gui = orig_gui
				mod._update_state_path = orig_state_path
				mod.fetch_latest_release_detailed = orig_fetch_det
				self.plugin._download_and_open_update = orig_download


	def test_manual_update_check_always_speaks_exactly_one_outcome_including_concurrent(self):
		new_tag = "v0.9.17-beta"
		rel_newer = {
			"version": new_tag,
			"tag_name": new_tag,
			"release_url": f"https://github.com/patelnitind-ctrl/whatsAppFocusWalker/releases/tag/{new_tag}",
			"download_url": f"https://github.com/patelnitind-ctrl/whatsAppFocusWalker/releases/download/{new_tag}/whatsAppFocusWalker-0.9.17.nvda-addon",
			"asset_name": "whatsAppFocusWalker-0.9.17.nvda-addon",
			"notes": "Update notes",
		}
		rel_same = dict(rel_newer, version=f"v{mod.ADDON_VERSION}-beta", tag_name=f"v{mod.ADDON_VERSION}-beta")

		orig_state_path = mod._update_state_path
		orig_fetch_det = mod.fetch_latest_release_detailed
		orig_wx = mod.wx
		orig_gui = mod.gui

		def _drain():
			while state["call_later"]:
				_d, fn, args, kw = state["call_later"].pop(0)
				fn(*args, **kw)

		# Focus sits in another app (Notepad) to confirm results still speak via core.callLater + speak_now.
		state["fg"] = FakeObj(FakeRole.WINDOW, "Untitled - Notepad", app="notepad")
		state["focus"] = state["fg"]

		with tempfile.TemporaryDirectory() as tmp:
			state_file = os.path.join(tmp, "updates.json")
			try:
				mod._update_state_path = lambda: state_file
				mod.save_update_state({"last_check": 0.0, "skipped_version": "", "notified_version": ""})
				mod.wx = None
				mod.gui = None

				# 1. No newer release -> exactly one spoken outcome line.
				mod.fetch_latest_release_detailed = lambda *a, **kw: (rel_same, "")
				state["messages"].clear()
				state["call_later"].clear()
				self.plugin._update_worker(manual=True)
				self.assertTrue(len(state["call_later"]) >= 1)
				_drain()
				self.assertEqual(state["messages"], [f"You have the latest version, {mod.ADDON_VERSION}."])

				# 2. Newer release found -> exactly one spoken outcome line (dialog/browseable does not repeat it).
				mod.fetch_latest_release_detailed = lambda *a, **kw: (rel_newer, "")
				state["messages"].clear()
				state["browseable"].clear()
				state["call_later"].clear()
				self.plugin._update_worker(manual=True)
				_drain()
				self.assertEqual(state["messages"], [f"New update available: {new_tag}."])
				self.assertEqual(len(state["browseable"]), 1)

				# 3. Check failed -> exactly one spoken outcome line with short reason.
				mod.fetch_latest_release_detailed = lambda *a, **kw: (None, "HTTP 503")
				state["messages"].clear()
				state["call_later"].clear()
				self.plugin._update_worker(manual=True)
				_drain()
				self.assertEqual(state["messages"], ["Could not check for updates. HTTP 503."])

				# 4. Unexpected exception inside worker -> never silent.
				def _boom(*a, **kw):
					raise RuntimeError("boom")
				mod.fetch_latest_release_detailed = _boom
				state["messages"].clear()
				state["call_later"].clear()
				self.plugin._update_worker(manual=True)
				_drain()
				self.assertEqual(state["messages"], ["Could not check for updates. RuntimeError."])

				# 5. Concurrent manual check while an auto-check is already running still speaks the result.
				started = threading.Event()
				release_gate = threading.Event()

				def _slow_fetch(*a, **kw):
					started.set()
					release_gate.wait(timeout=3)
					return rel_same, ""

				mod.fetch_latest_release_detailed = _slow_fetch
				state["messages"].clear()
				state["call_later"].clear()
				self.plugin.start_update_check(manual=False)
				self.assertTrue(started.wait(timeout=2))
				self.plugin.start_update_check(manual=True)
				release_gate.set()
				self.plugin._update_thread.join(timeout=3)
				_drain()
				self.assertEqual(
					state["messages"],
					["Checking for updates.", f"You have the latest version, {mod.ADDON_VERSION}."],
				)

				# 6. Verify Tools menu check-for-updates entry exists and calls start_update_check(manual=True).
				menu_items = []
				bindings = []

				class _FakeMenu:
					def Append(self, id_, label, help_text=""):
						item = (label, help_text)
						menu_items.append(item)
						return item
					def AppendSeparator(self):
						pass
					def AppendSubMenu(self, submenu, label):
						return (label, submenu)
					def Remove(self, item):
						pass

				class _FakeTray:
					def __init__(self):
						self.toolsMenu = _FakeMenu()
					def Bind(self, evt, handler, item=None):
						bindings.append((item, handler))

				tray = _FakeTray()
				mod.wx = types.SimpleNamespace(ID_ANY=-1, EVT_MENU=1, Menu=_FakeMenu)
				mod.gui = types.SimpleNamespace(mainFrame=types.SimpleNamespace(sysTrayIcon=tray))
				self.plugin._install_tools_menu()
				update_items = [it for it in menu_items if "Check for" in it[0] and "updates" in it[0]]
				self.assertEqual(len(update_items), 1)
				matched_handlers = [h for it, h in bindings if it == update_items[0]]
				self.assertEqual(len(matched_handlers), 1)
				called_manual = []
				orig_start = self.plugin.start_update_check
				try:
					self.plugin.start_update_check = lambda manual=False, attempt=1: called_manual.append(manual)
					matched_handlers[0](None)
				finally:
					self.plugin.start_update_check = orig_start
				self.assertEqual(called_manual, [True])
			finally:
				mod._update_state_path = orig_state_path
				mod.fetch_latest_release_detailed = orig_fetch_det
				mod.wx = orig_wx
				mod.gui = orig_gui


if __name__ == "__main__":
	unittest.main(verbosity=2)

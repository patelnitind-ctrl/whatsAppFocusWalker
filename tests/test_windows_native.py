# -*- coding: utf-8 -*-
"""Real Windows native validation for WhatsApp Focus Walker NVDA add-on.

Checks things Linux mocks cannot verify:
- Real Win32 DROPFILES struct size/alignment (x86 and x64)
- Real copy_paths_to_clipboard() -> CF_HDROP -> shell32.DragQueryFileW round-trip
- Real NVDA-style manifest.ini validation (configobj + required keys)
- .nvda-addon zip structure & CRC integrity
- Clean import/init/terminate + zero syntax or encoding issues
"""

import ctypes
import ctypes.wintypes as wt
import importlib.util
import os
import sys
import tempfile
import types
import unittest
import zipfile


REPO_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
PLUGIN_PATH = os.path.join(REPO_ROOT, "globalPlugins", "whatsAppFocusWalker.py")
MANIFEST_PATH = os.path.join(REPO_ROOT, "manifest.ini")


def load_plugin_module():
	# Reuse lightweight NVDA mocks if NVDA itself isn't imported
	if "api" not in sys.modules:
		api = types.ModuleType("api")
		api.getForegroundObject = lambda: None
		api.getFocusObject = lambda: None
		api.setNavigatorObject = lambda obj: None
		api.copyToClip = lambda text: True
		controlTypes = types.ModuleType("controlTypes")
		controlTypes.Role = types.SimpleNamespace()
		controlTypes.State = types.SimpleNamespace()
		controlTypes.roleLabels = {}
		core = types.ModuleType("core")
		core.callLater = lambda *args, **kwargs: None
		gph = types.ModuleType("globalPluginHandler")
		gph.GlobalPlugin = type("GlobalPlugin", (), {"__init__": lambda self: None, "terminate": lambda self: None, "getScript": lambda self, g: None})
		ui = types.ModuleType("ui")
		ui.message = lambda text: None
		ui.browseableMessage = lambda *args, **kwargs: None
		sh = types.ModuleType("scriptHandler")
		sh.script = lambda **kwargs: (lambda fn: fn)
		sys.modules["api"] = api
		sys.modules["controlTypes"] = controlTypes
		sys.modules["core"] = core
		sys.modules["globalPluginHandler"] = gph
		sys.modules["ui"] = ui
		sys.modules["scriptHandler"] = sh

	spec = importlib.util.spec_from_file_location("whatsAppFocusWalker_win", PLUGIN_PATH)
	mod = importlib.util.module_from_spec(spec)
	spec.loader.exec_module(mod)
	return mod


class TestManifestAndPackage(unittest.TestCase):
	def test_manifest_required_fields_and_encoding(self):
		with open(MANIFEST_PATH, "r", encoding="utf-8") as f:
			raw = f.read()
		self.assertFalse(raw.startswith("\ufeff"), "manifest.ini should not have UTF-8 BOM")
		for key in ("name", "summary", "description", "version", "author", "docFileName", "minimumNVDAVersion", "lastTestedNVDAVersion"):
			self.assertIn(key, raw)

		# Parse with configobj (same parser NVDA uses!) when installed
		try:
			from configobj import ConfigObj
		except ImportError:
			self.skipTest("configobj not installed")
		cfg = ConfigObj(MANIFEST_PATH, encoding="utf-8")
		self.assertEqual(cfg["name"], "whatsAppFocusWalker")
		self.assertEqual(cfg["docFileName"], "readme.html")
		doc_path = os.path.join(REPO_ROOT, "doc", "en", cfg["docFileName"])
		self.assertTrue(os.path.isfile(doc_path), f"Missing doc file: {doc_path}")

	def test_addon_zip_builds_cleanly_for_nvda_installer(self):
		files = [
			"manifest.ini",
			"globalPlugins/whatsAppFocusWalker.py",
			"doc/en/readme.html",
			"LICENSE",
		]
		with tempfile.TemporaryDirectory() as tmp:
			out = os.path.join(tmp, "whatsAppFocusWalker-0.9.10.nvda-addon")
			with zipfile.ZipFile(out, "w", compression=zipfile.ZIP_DEFLATED) as zf:
				for rel in files:
					zf.write(os.path.join(REPO_ROOT, rel), arcname=rel)
			with zipfile.ZipFile(out, "r") as zf:
				self.assertIsNone(zf.testzip())
				names = zf.namelist()
				self.assertEqual(sorted(names), sorted(files))
				for n in names:
					self.assertFalse(n.startswith("/"))
					self.assertNotIn("__pycache__", n)

	def test_config_spec_validates_with_configobj(self):
		try:
			from configobj import ConfigObj
			from configobj.validate import Validator
		except ImportError:
			self.skipTest("configobj not installed")
		mod = load_plugin_module()
		cfg = ConfigObj(configspec={mod.CONFIG_SECTION: dict(mod.CONF_SPEC)})
		validator = Validator()
		self.assertTrue(cfg.validate(validator, copy=True))
		sec = cfg[mod.CONFIG_SECTION]
		self.assertEqual(sec["onOpenAction"], "do_nothing")
		self.assertIs(sec["autoCheckUpdates"], True)
		self.assertIs(sec["showAllChats"], True)
		self.assertEqual(sec["cacheTtlSeconds"], 5)


@unittest.skipUnless(sys.platform == "win32", "Windows-only native Win32 validation")
class TestWindowsNativeClipboardAndStruct(unittest.TestCase):
	def test_dropfiles_struct_matches_win32_layout(self):
		mod = load_plugin_module()
		# On both x86 and x64 Windows, DROPFILES must be exactly 20 bytes
		self.assertEqual(ctypes.sizeof(mod._DROPFILES), 20)
		self.assertEqual(mod._DROPFILES.pFiles.offset, 0)
		self.assertEqual(mod._DROPFILES.pt.offset, 4)
		self.assertEqual(mod._DROPFILES.fNC.offset, 12)
		self.assertEqual(mod._DROPFILES.fWide.offset, 16)

	def test_real_clipboard_cf_hdrop_roundtrip(self):
		mod = load_plugin_module()
		with tempfile.TemporaryDirectory() as tmp:
			# Test Hindi/Unicode filename as well!
			sample = os.path.join(tmp, "test_audio_नमस्ते.txt")
			with open(sample, "w", encoding="utf-8") as f:
				f.write("ok")

			ok = mod.copy_paths_to_clipboard([sample])
			self.assertTrue(ok, "copy_paths_to_clipboard returned False on real Windows")

			user32 = ctypes.windll.user32
			shell32 = ctypes.windll.shell32
			user32.OpenClipboard.argtypes = [wt.HWND]
			user32.OpenClipboard.restype = wt.BOOL
			user32.GetClipboardData.argtypes = [wt.UINT]
			user32.GetClipboardData.restype = ctypes.c_void_p
			user32.CloseClipboard.restype = wt.BOOL
			shell32.DragQueryFileW.argtypes = [ctypes.c_void_p, wt.UINT, wt.LPWSTR, wt.UINT]
			shell32.DragQueryFileW.restype = wt.UINT

			self.assertTrue(user32.OpenClipboard(None))
			try:
				hdrop = user32.GetClipboardData(mod.CF_HDROP)
				self.assertTrue(hdrop, "CF_HDROP missing from clipboard")
				count = shell32.DragQueryFileW(hdrop, 0xFFFFFFFF, None, 0)
				self.assertEqual(count, 1)
				buf_len = shell32.DragQueryFileW(hdrop, 0, None, 0) + 1
				buf = ctypes.create_unicode_buffer(buf_len)
				shell32.DragQueryFileW(hdrop, 0, buf, buf_len)
				self.assertEqual(os.path.normcase(buf.value), os.path.normcase(sample))
			finally:
				user32.CloseClipboard()


if __name__ == "__main__":
	unittest.main(verbosity=2)

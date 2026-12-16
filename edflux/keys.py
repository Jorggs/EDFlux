"""Elite Dangerous key names -> Flux / Polymath key descriptions.

Elite names keys by position on a UK layout (Key_Hash, Key_Apostrophe ...). Polymath
stores a QMK-style key code (KC_...), the USB HID usage number and a Windows VK name.
"""

# Elite key -> (Flux key code, HID usage, VK constant, display text)
_KEYS = {
    "Key_Escape": ("KC_ESCAPE", 41, "VK_ESCAPE", "Esc"),
    "Key_Grave": ("KC_GRAVE", 53, "VK_OEM_3", "`"),
    "Key_Minus": ("KC_MINUS", 45, "VK_OEM_MINUS", "-"),
    "Key_Equals": ("KC_EQUAL", 46, "VK_OEM_PLUS", "="),
    "Key_Backspace": ("KC_BACKSPACE", 42, "VK_BACK", "Backspace"),
    "Key_Tab": ("KC_TAB", 43, "VK_TAB", "Tab"),
    "Key_LeftBracket": ("KC_LEFT_BRACKET", 47, "VK_OEM_4", "["),
    "Key_RightBracket": ("KC_RIGHT_BRACKET", 48, "VK_OEM_6", "]"),
    "Key_Enter": ("KC_ENTER", 40, "VK_RETURN", "Enter"),
    "Key_CapsLock": ("KC_CAPS_LOCK", 57, "VK_CAPITAL", "Caps"),
    "Key_SemiColon": ("KC_SEMICOLON", 51, "VK_OEM_1", ";"),
    "Key_Apostrophe": ("KC_QUOTE", 52, "VK_OEM_7", "'"),
    "Key_Hash": ("KC_BACKSLASH", 50, "VK_OEM_5", "#"),          # ISO # key (Flux names it KC_BACKSLASH)
    "Key_BackSlash": ("KC_NONUS_BACKSLASH", 100, "VK_OEM_102", "\\"),
    "Key_Comma": ("KC_COMMA", 54, "VK_OEM_COMMA", ","),
    "Key_Period": ("KC_DOT", 55, "VK_OEM_PERIOD", "."),
    "Key_Slash": ("KC_SLASH", 56, "VK_OEM_2", "/"),
    "Key_Space": ("KC_SPACE", 44, "VK_SPACE", "Space"),
    "Key_PrintScreen": ("KC_PRINT_SCREEN", 70, "VK_SNAPSHOT", "Print Screen"),
    "Key_Pause": ("KC_PAUSE", 72, "VK_PAUSE", "Pause"),
    "Key_Insert": ("KC_INSERT", 73, "VK_INSERT", "Insert"),
    "Key_Home": ("KC_HOME", 74, "VK_HOME", "Home"),
    "Key_PageUp": ("KC_PAGE_UP", 75, "VK_PRIOR", "Page Up"),
    "Key_Delete": ("KC_DELETE", 76, "VK_DELETE", "Delete"),
    "Key_End": ("KC_END", 77, "VK_END", "End"),
    "Key_PageDown": ("KC_PAGE_DOWN", 78, "VK_NEXT", "Page Down"),
    "Key_RightArrow": ("KC_RIGHT", 79, "VK_RIGHT", "Right"),
    "Key_LeftArrow": ("KC_LEFT", 80, "VK_LEFT", "Left"),
    "Key_DownArrow": ("KC_DOWN", 81, "VK_DOWN", "Down"),
    "Key_UpArrow": ("KC_UP", 82, "VK_UP", "Up"),
    "Key_LeftControl": ("KC_LEFT_CTRL", 224, "VK_LCONTROL", "Ctrl"),
    "Key_LeftShift": ("KC_LEFT_SHIFT", 225, "VK_LSHIFT", "Shift"),
    "Key_LeftAlt": ("KC_LEFT_ALT", 226, "VK_LMENU", "Alt"),
    "Key_RightControl": ("KC_RIGHT_CTRL", 228, "VK_RCONTROL", "Right Ctrl"),
    "Key_RightShift": ("KC_RIGHT_SHIFT", 229, "VK_RSHIFT", "Right Shift"),
    "Key_RightAlt": ("KC_RIGHT_ALT", 230, "VK_RMENU", "Right Alt"),
}
for _i, _c in enumerate("ABCDEFGHIJKLMNOPQRSTUVWXYZ"):
    _KEYS[f"Key_{_c}"] = (f"KC_{_c}", 4 + _i, f"VK_{_c}", _c)
for _i, _d in enumerate("1234567890"):
    _KEYS[f"Key_{_d}"] = (f"KC_{_d}", 30 + _i, f"VK_{_d}", _d)
for _n in range(1, 13):
    _KEYS[f"Key_F{_n}"] = (f"KC_F{_n}", 57 + _n, f"VK_F{_n}", f"F{_n}")

# Keys the Flux (ISO) board physically has - from Polymath's keymap. Anything else
# (numpad, Num Lock, Insert ...) can't be shown, so those bindings are skipped.
FLUX_KEYS = {
    "KC_ESCAPE", "KC_PRINT_SCREEN", "KC_PAUSE", "KC_DELETE", "KC_GRAVE", "KC_MINUS", "KC_EQUAL",
    "KC_BACKSPACE", "KC_HOME", "KC_TAB", "KC_LEFT_BRACKET", "KC_RIGHT_BRACKET", "KC_ENTER", "KC_END",
    "KC_CAPS_LOCK", "KC_SEMICOLON", "KC_QUOTE", "KC_BACKSLASH", "KC_PAGE_UP", "KC_LEFT_SHIFT",
    "KC_NONUS_BACKSLASH", "KC_COMMA", "KC_DOT", "KC_SLASH", "KC_RIGHT_SHIFT", "KC_UP", "KC_PAGE_DOWN",
    "KC_LEFT_CTRL", "KC_LEFT_GUI", "KC_LEFT_ALT", "KC_SPACE", "KC_RIGHT_ALT", "KC_RIGHT_CTRL",
    "KC_LEFT", "KC_DOWN", "KC_RIGHT",
} | {f"KC_{c}" for c in "ABCDEFGHIJKLMNOPQRSTUVWXYZ1234567890"} | {f"KC_F{n}" for n in range(1, 13)}

# Elite modifier -> (HID flag in Polymath's HidKeyCode, generic Windows flag in keyCombo)
MODIFIERS = {
    "Key_LeftControl": ("lctrl", "WIN_CTRL"),
    "Key_RightControl": ("rctrl", "WIN_CTRL"),
    "Key_LeftShift": ("lshift", "WIN_SHIFT"),
    "Key_RightShift": ("rshift", "WIN_SHIFT"),
    "Key_LeftAlt": ("lalt", "WIN_ALT"),
    "Key_RightAlt": ("ralt", "WIN_ALT"),
}


def lookup(elite_key):
    """Return (kc, hid, vk, text) for a key the Flux board has, else None."""
    k = _KEYS.get(elite_key)
    if k and k[0] in FLUX_KEYS:
        return k
    return None

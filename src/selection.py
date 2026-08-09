from __future__ import annotations

import math
import threading
import time
import ctypes
from collections.abc import Callable

from pynput import keyboard, mouse

from .clipboard_win import get_text, sequence_number, set_text


class SelectionWatcher:
    def __init__(
        self,
        on_selection: Callable[[str, tuple[int, int]], None],
        should_auto_capture: Callable[[], bool],
        preserve_clipboard: Callable[[], bool],
    ) -> None:
        self.on_selection = on_selection
        self.should_auto_capture = should_auto_capture
        self.preserve_clipboard = preserve_clipboard
        self._mouse_listener: mouse.Listener | None = None
        self._keyboard_listener: keyboard.Listener | None = None
        self._press_position: tuple[int, int] | None = None
        self._last_click_at = 0.0
        self._last_click_position = (0, 0)
        self._ctrl = False
        self._shift = False
        self._manual_requested = False
        self._capturing = threading.Lock()
        self._keyboard = keyboard.Controller()
        self._double_click_seconds = max(0.45, ctypes.windll.user32.GetDoubleClickTime() / 1000 + 0.08)

    def start(self) -> None:
        self._mouse_listener = mouse.Listener(on_click=self._on_click)
        self._keyboard_listener = keyboard.Listener(
            on_press=self._on_key_press,
            on_release=self._on_key_release,
        )
        self._mouse_listener.start()
        self._keyboard_listener.start()

    def stop(self) -> None:
        if self._mouse_listener:
            self._mouse_listener.stop()
        if self._keyboard_listener:
            self._keyboard_listener.stop()

    def capture_now(self, position: tuple[int, int] | None = None) -> None:
        if position is None:
            pos = mouse.Controller().position
            position = (int(pos[0]), int(pos[1]))
        threading.Thread(
            target=self._capture_selection,
            args=(position,),
            daemon=True,
        ).start()

    def _on_click(self, x: int, y: int, button: mouse.Button, pressed: bool) -> None:
        if button != mouse.Button.left:
            return
        position = (int(x), int(y))
        if pressed:
            self._press_position = position
            return
        if not self.should_auto_capture() or self._press_position is None:
            return

        distance = math.dist(self._press_position, position)
        now = time.monotonic()
        double_click = (
            now - self._last_click_at < self._double_click_seconds
            and math.dist(self._last_click_position, position) < 10
        )
        self._last_click_at = now
        self._last_click_position = position
        if distance >= 7 or double_click:
            delay = 0.16 if double_click else 0.10
            threading.Timer(delay, self.capture_now, args=(position,)).start()

    def _on_key_press(self, key) -> None:
        if key in (keyboard.Key.ctrl, keyboard.Key.ctrl_l, keyboard.Key.ctrl_r):
            self._ctrl = True
        elif key in (keyboard.Key.shift, keyboard.Key.shift_l, keyboard.Key.shift_r):
            self._shift = True
        elif self._ctrl and self._shift:
            try:
                if key.char and key.char.lower() == "t":
                    self._manual_requested = True
            except AttributeError:
                pass

    def _on_key_release(self, key) -> None:
        if key in (keyboard.Key.ctrl, keyboard.Key.ctrl_l, keyboard.Key.ctrl_r):
            self._ctrl = False
        elif key in (keyboard.Key.shift, keyboard.Key.shift_l, keyboard.Key.shift_r):
            self._shift = False
        if self._manual_requested and not self._ctrl and not self._shift:
            self._manual_requested = False
            threading.Timer(0.06, self.capture_now).start()

    def _capture_selection(self, position: tuple[int, int]) -> None:
        if not self._capturing.acquire(blocking=False):
            return
        try:
            old_text = get_text()
            before = sequence_number()
            with self._keyboard.pressed(keyboard.Key.ctrl):
                self._keyboard.press("c")
                self._keyboard.release("c")

            selected = None
            # Chrome's PDF viewer can take noticeably longer than a normal web page
            # to place selected text on the clipboard.
            for _ in range(48):
                time.sleep(0.025)
                if sequence_number() != before:
                    selected = get_text()
                    break
            if selected is None:
                return
            selected = selected.strip()
            if old_text is not None and self.preserve_clipboard():
                time.sleep(0.03)
                set_text(old_text)
            if selected:
                self.on_selection(selected, position)
        finally:
            self._capturing.release()

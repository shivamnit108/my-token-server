import base64
import ctypes
import io
import os
import random
import re
import threading
import time
import tkinter as tk
from tkinter import messagebox

import keyboard
import mss
import pyautogui
import requests
import win32gui
from PIL import Image

# ================= CLIENT CONFIG =================
# लोकल टेस्टिंग के लिए [http://127.0.0.1:8000](http://127.0.0.1:8000) रखें।
# ऑनलाइन होस्ट करने के बाद यहाँ अपना Render/Railway URL डालें (जैसे [https://my-server.onrender.com](https://my-server.onrender.com))
SERVER_URL = "[http://127.0.0.1:8000](http://127.0.0.1:8000)"
TARGET_SITES = ["leetcode", "hackerrank"]
MAX_BUFFER = 7
# =================================================

pyautogui.FAILSAFE = False


class TokenCodingClient:
    def __init__(self, license_code, remaining_tokens, total_tokens):
        self.license_code = license_code
        self.remaining_tokens = remaining_tokens
        self.total_tokens = total_tokens

        self.screenshots = []
        self.solution_code = ""
        self.ui_visible = True
        self.icon_visible = True

        self.is_typing = False
        self.is_paused = False
        self.ghost_mode = False
        self.ghost_index = 0
        self.is_injecting = False
        self.ghost_hook = None

        # 1. नीचे बाईं तरफ का फ्लोटिंग आइकॉन
        self.root = tk.Tk()
        self.root.title("FloatingIcon")
        self.root.overrideredirect(True)
        self.root.attributes("-topmost", True)
        self.root.attributes("-alpha", 0.85)
        self.root.configure(bg="#111827")

        screen_h = self.root.winfo_screenheight()
        self.root.geometry(f"44x44+18+{screen_h - 105}")

        tk.Button(
            self.root,
            text="⚡",
            font=("Segoe UI", 16, "bold"),
            bg="#1e293b",
            fg="#38bdf8",
            bd=0,
            cursor="hand2",
            command=self.toggle_overlay,
        ).pack(fill="both", expand=True)

        # 2. वीडियो जैसा सेमि-ट्रांसपेरेंट ओवरले पॉपअप
        self.overlay = tk.Toplevel(self.root)
        self.overlay.title("CoreOverlay")
        self.overlay.overrideredirect(True)
        self.overlay.attributes("-topmost", True)
        self.overlay.attributes("-alpha", 0.78)
        self.overlay.configure(bg="#1e1e1e")
        self.overlay.geometry(f"370x270+18+{screen_h - 385}")

        self.status_var = tk.StringVar(value=f"Verified | Code: {self.license_code}")
        tk.Label(
            self.overlay,
            textvariable=self.status_var,
            bg="#0f172a",
            fg="#38bdf8",
            font=("Consolas", 9, "bold"),
            anchor="w",
            padx=8,
            pady=5,
        ).pack(fill="x")

        self.text_box = tk.Text(
            self.overlay,
            bg="#1e1e1e",
            fg="#e2e8f0",
            font=("Consolas", 9),
            bd=0,
            padx=8,
            pady=6,
            wrap="word",
        )
        self.text_box.pack(fill="both", expand=True)

        # नीचे टोकन बैलेंस दिखाने वाला बार (वीडियो के Remaining बार जैसा)
        self.footer_var = tk.StringVar()
        self.update_token_footer()
        tk.Label(
            self.overlay,
            textvariable=self.footer_var,
            bg="#0f172a",
            fg="#94a3b8",
            font=("Consolas", 8),
            anchor="w",
            padx=8,
            pady=4,
        ).pack(fill="x")

        self.show_help()

        # स्क्रीनशॉट/कैप्चर से खुद की विंडो को बाहर रखना
        self.root.update_idletasks()
        self.overlay.update_idletasks()
        self.exclude_from_capture(self.root)
        self.exclude_from_capture(self.overlay)

        self.register_hotkeys()
        self.monitor_active_window()

    def exclude_from_capture(self, window):
        try:
            WDA_EXCLUDEFROMCAPTURE = 0x00000011
            hwnd = ctypes.windll.user32.GetParent(window.winfo_id()) or window.winfo_id()
            ctypes.windll.user32.SetWindowDisplayAffinity(hwnd, WDA_EXCLUDEFROMCAPTURE)
        except Exception:
            pass

    def update_token_footer(self):
        self.footer_var.set(
            f"Alt+Shift+G: Ghost | Alt+Shift+A: Auto | Tokens: {self.remaining_tokens} / {self.total_tokens}"
        )

    def show_help(self):
        msg = (
            "HOTKEYS:\n"
            "• Alt+Shift+D : Hide / Show UI\n"
            "• Alt+Shift+B : Capture Screenshot (Max 7)\n"
            "• Alt+Shift+S : Send to AI (25 Tokens)\n"
            "• Alt+Shift+M : Quick MCQ (5 Tokens)\n"
            "• Alt+Shift+G : Ghost Type (On/Off)\n"
            "• Alt+Shift+A : Human-like Auto Type\n"
            "• Alt+Shift+F : Instant Fast Type\n"
            "• Alt+Shift+R : Pause / Resume Typing\n"
            "• Alt+Shift+T : Kill Switch"
        )
        self.update_ui(f"Ready | Tokens: {self.remaining_tokens}", msg)

    def update_ui(self, status, content=None):
        def _apply():
            self.status_var.set(status)
            self.update_token_footer()
            if content is not None:
                self.text_box.delete("1.0", tk.END)
                self.text_box.insert("1.0", content)

        self.root.after(0, _apply)

    def toggle_overlay(self):
        def _toggle():
            if self.ui_visible:
                self.overlay.withdraw()
                self.ui_visible = False
            else:
                self.overlay.deiconify()
                self.ui_visible = True

        self.root.after(0, _toggle)

    def monitor_active_window(self):
        try:
            hwnd = win32gui.GetForegroundWindow()
            title = (win32gui.GetWindowText(hwnd) or "").lower()
            if title in ("floatingicon", "coreoverlay"):
                pass
            elif any(site in title for site in TARGET_SITES):
                if not self.icon_visible:
                    self.root.deiconify()
                    self.icon_visible = True
            else:
                if self.icon_visible and not self.ui_visible:
                    self.root.withdraw()
                    self.icon_visible = False
        except Exception:
            pass
        self.root.after(700, self.monitor_active_window)

    # ================= SCREENSHOT & SERVER CALL =================

    def capture_base64_jpeg(self):
        with mss.mss() as sct:
            raw = sct.grab(sct.monitors[1])
            img = Image.frombytes("RGB", raw.size, raw.rgb)
            buf = io.BytesIO()
            img.save(buf, format="JPEG", quality=80)
            return base64.b64encode(buf.getvalue()).decode("utf-8")

    def add_to_buffer(self):
        if len(self.screenshots) >= MAX_BUFFER:
            self.update_ui(f"Buffer Full ({MAX_BUFFER}/{MAX_BUFFER}) - Press Alt+Shift+S")
            return
        self.screenshots.append(self.capture_base64_jpeg())
        self.update_ui(f"Added to Buffer ({len(self.screenshots)}/{MAX_BUFFER})")

    def send_to_server(self, mode="coding"):
        if mode == "mcq":
            images_payload = [self.capture_base64_jpeg()]
        else:
            if not self.screenshots:
                self.screenshots.append(self.capture_base64_jpeg())
            images_payload = list(self.screenshots)
            self.screenshots.clear()

        def _worker():
            self.update_ui(f"{mode.upper()} solving ({len(images_payload)} views)...", "// Contacting server...")
            try:
                resp = requests.post(
                    f"{SERVER_URL}/solve",
                    json={
                        "code": self.license_code,
                        "mode": mode,
                        "images": images_payload,
                    },
                    timeout=60,
                )
                if resp.status_code != 200:
                    err = resp.json().get("detail", resp.text)
                    self.update_ui("Server Error", str(err))
                    return

                data = resp.json()
                self.remaining_tokens = data["remaining_tokens"]
                self.total_tokens = data["total_tokens"]
                result = data["result"]

                if mode == "mcq":
                    match = re.search(r"[ABCD]", result.upper())
                    choice = match.group(0) if match else "?"
                    self.update_ui(f"MCQ Answer: {choice}", f"// Answer: {choice}\n// Remaining Tokens: {self.remaining_tokens}")
                    self.move_cursor_for_mcq(choice)
                else:
                    self.solution_code = result
                    self.ghost_index = 0
                    self.update_ui(f"Coding Ready ({len(result)} chars)", result)
                    self.signal_cursor_ready()

            except Exception as e:
                self.update_ui("Connection Failed", str(e))

        threading.Thread(target=_worker, daemon=True).start()

    def signal_cursor_ready(self):
        for _ in range(3):
            pyautogui.moveRel(0, -18, duration=0.25)
            pyautogui.moveRel(0, 18, duration=0.25)

    def move_cursor_for_mcq(self, option):
        w, h = pyautogui.size()
        corners = {
            "A": (40, 40),
            "B": (w - 40, 40),
            "C": (40, h - 80),
            "D": (w - 40, h - 80),
        }
        if option in corners:
            pyautogui.moveTo(*corners[option], duration=0.3)

    # ================= TYPING MODES =================

    def toggle_ghost_mode(self):
        if not self.solution_code:
            self.update_ui("No code ready! Press Alt+Shift+S first.")
            return
        if not self.ghost_mode:
            self.ghost_mode = True
            self.is_typing = False
            self.ghost_index = 0
            self.ghost_hook = keyboard.on_press(self._on_ghost_keypress, suppress=True)
            self.update_ui("Ghost Active (Type naturally | Alt+Shift+G: Stop)")
        else:
            self.stop_ghost_mode()

    def stop_ghost_mode(self):
        self.ghost_mode = False
        if self.ghost_hook:
            keyboard.unhook(self.ghost_hook)
            self.ghost_hook = None
        self.update_ui("Ghost Stopped")

    def _on_ghost_keypress(self, event):
        if self.is_injecting:
            return True
        if event.name in ("alt", "left alt", "right alt", "shift", "left shift", "right shift", "ctrl", "left ctrl", "right ctrl"):
            return True
        if keyboard.is_pressed("alt") and keyboard.is_pressed("shift"):
            return True
        if self.ghost_index >= len(self.solution_code):
            self.stop_ghost_mode()
            self.update_ui("Ghost Complete!")
            return True

        ch = self.solution_code[self.ghost_index]
        self.ghost_index += 1
        self.is_injecting = True
        try:
            if ch == "\n":
                keyboard.send("enter")
            elif ch == "\t":
                keyboard.send("tab")
            else:
                keyboard.write(ch)
        finally:
            self.is_injecting = False
        return False

    def start_auto_typing(self, fast=False):
        if not self.solution_code or self.is_typing:
            return
        if self.ghost_mode:
            self.stop_ghost_mode()
        self.is_typing = True
        self.is_paused = False

        def _worker():
            self.update_ui("Instant Typing..." if fast else "Human-like Typing...")
            time.sleep(0.5)
            for ch in self.solution_code:
                if not self.is_typing:
                    break
                while self.is_paused and self.is_typing:
                    time.sleep(0.1)
                if ch == "\n":
                    keyboard.send("enter")
                elif ch == "\t":
                    keyboard.send("tab")
                else:
                    keyboard.write(ch)
                time.sleep(0.002 if fast else random.uniform(0.03, 0.11))
            self.is_typing = False
            self.update_ui("Typing Complete!")

        threading.Thread(target=_worker, daemon=True).start()

    def toggle_pause_typing(self):
        if self.is_typing:
            self.is_paused = not self.is_paused
            self.update_ui("Typing Paused" if self.is_paused else "Typing Resumed")

    def kill_switch(self):
        try:
            keyboard.unhook_all()
        except Exception:
            pass
        os._exit(0)

    def register_hotkeys(self):
        keyboard.add_hotkey("alt+shift+d", self.toggle_overlay)
        keyboard.add_hotkey("alt+shift+b", self.add_to_buffer)
        keyboard.add_hotkey("alt+shift+s", lambda: self.send_to_server("coding"))
        keyboard.add_hotkey("alt+shift+m", lambda: self.send_to_server("mcq"))
        keyboard.add_hotkey("alt+shift+g", self.toggle_ghost_mode)
        keyboard.add_hotkey("alt+shift+a", lambda: self.start_auto_typing(fast=False))
        keyboard.add_hotkey("alt+shift+f", lambda: self.start_auto_typing(fast=True))
        keyboard.add_hotkey("alt+shift+r", self.toggle_pause_typing)
        keyboard.add_hotkey("alt+shift+t", self.kill_switch)

    def run(self):
        self.root.mainloop()


# ================= LOGIN / VERIFY WINDOW =================

def open_login_window():
    login = tk.Tk()
    login.title("CoreSync — Verify & Launch")
    login.geometry("360x200")
    login.configure(bg="#0f172a")
    login.resizable(False, False)

    tk.Label(
        login,
        text="Enter Unique ID / Access Code",
        bg="#0f172a",
        fg="#f8fafc",
        font=("Segoe UI", 12, "bold"),
    ).pack(pady=(24, 10))

    code_entry = tk.Entry(
        login,
        font=("Consolas", 12),
        bg="#1e293b",
        fg="#38bdf8",
        insertbackground="#38bdf8",
        justify="center",
        width=24,
        bd=0,
    )
    code_entry.pack(ipady=8, pady=6)
    code_entry.insert(0, "DEMO-25")

    status_lbl = tk.Label(login, text="", bg="#0f172a", fg="#f87171", font=("Segoe UI", 9))
    status_lbl.pack(pady=4)

    def verify_and_launch():
        code = code_entry.get().strip()
        if not code:
            status_lbl.config(text="Please enter a valid code.")
            return
        status_lbl.config(text="Verifying...", fg="#38bdf8")
        login.update()

        try:
            resp = requests.post(f"{SERVER_URL}/verify", json={"code": code}, timeout=15)
            if resp.status_code != 200:
                status_lbl.config(text=resp.json().get("detail", "Invalid Code"), fg="#f87171")
                return
            data = resp.json()
            login.destroy()
            app = TokenCodingClient(
                license_code=data["code"],
                remaining_tokens=data["remaining_tokens"],
                total_tokens=data["total_tokens"],
            )
            app.run()
        except Exception as e:
            status_lbl.config(text=f"Server unreachable: {e}", fg="#f87171")

    tk.Button(
        login,
        text="Verify & Launch",
        font=("Segoe UI", 10, "bold"),
        bg="#0284c7",
        fg="#ffffff",
        activebackground="#0369a1",
        bd=0,
        padx=20,
        pady=8,
        cursor="hand2",
        command=verify_and_launch,
    ).pack(pady=8)

    login.mainloop()


if __name__ == "__main__":
    open_login_window()

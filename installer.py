from __future__ import annotations

import os
import shutil
import subprocess
import sys
import threading
import tkinter as tk
from pathlib import Path
from tkinter import messagebox, ttk
import winreg
import zipfile


APP_NAME = "Cyberconvert By Love Boi"
APP_VERSION = "1.0.0"
PUBLISHER = "Love Boi"
DEFAULT_INSTALL_DIR = Path(os.environ.get("LOCALAPPDATA", Path.home() / "AppData/Local")) / "Programs" / "CyberConvert"


def _resource_path(name: str) -> Path:
    if getattr(sys, "frozen", False) and hasattr(sys, "_MEIPASS"):
        return Path(sys._MEIPASS) / name
    return Path(__file__).resolve().parent / name


def _create_shortcut(lnk_path: Path, target_path: Path, icon_path: Path, work_dir: Path, desc: str) -> None:
    lnk_path.parent.mkdir(parents=True, exist_ok=True)
    ps_script = (
        f'$ws = New-Object -ComObject WScript.Shell; '
        f'$s = $ws.CreateShortcut("{lnk_path}"); '
        f'$s.TargetPath = "{target_path}"; '
        f'$s.WorkingDirectory = "{work_dir}"; '
        f'$s.IconLocation = "{icon_path}"; '
        f'$s.Description = "{desc}"; '
        f'$s.Save()'
    )
    subprocess.run(
        ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-Command", ps_script],
        check=True,
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
    )


def _register_uninstall(install_dir: Path, exe_path: Path, icon_path: Path, uninstall_cmd: Path) -> None:
    key_path = rf"Software\Microsoft\Windows\CurrentVersion\Uninstall\{APP_NAME}"
    with winreg.CreateKey(winreg.HKEY_CURRENT_USER, key_path) as key:
        winreg.SetValueEx(key, "DisplayName", 0, winreg.REG_SZ, APP_NAME)
        winreg.SetValueEx(key, "DisplayVersion", 0, winreg.REG_SZ, APP_VERSION)
        winreg.SetValueEx(key, "Publisher", 0, winreg.REG_SZ, PUBLISHER)
        winreg.SetValueEx(key, "InstallLocation", 0, winreg.REG_SZ, str(install_dir))
        winreg.SetValueEx(key, "DisplayIcon", 0, winreg.REG_SZ, str(icon_path))
        winreg.SetValueEx(key, "UninstallString", 0, winreg.REG_SZ, f'"{uninstall_cmd}"')
        winreg.SetValueEx(key, "NoModify", 0, winreg.REG_DWORD, 1)
        winreg.SetValueEx(key, "NoRepair", 0, winreg.REG_DWORD, 1)


def _write_uninstaller(install_dir: Path, start_menu_dir: Path, desktop_lnk: Path) -> Path:
    uninst = install_dir / "Uninstall.bat"
    content = f"""@echo off
title Uninstall {APP_NAME}
taskkill /F /IM CyberConvert.exe >nul 2>nul
if exist "{desktop_lnk}" del /F /Q "{desktop_lnk}"
if exist "{start_menu_dir}" rmdir /S /Q "{start_menu_dir}"
reg delete "HKCU\\Software\\Microsoft\\Windows\\CurrentVersion\\Uninstall\\{APP_NAME}" /f >nul 2>nul
cd /d "%TEMP%"
start /b "" cmd /c "timeout /t 1 /nobreak >nul & rmdir /S /Q \\"{install_dir}\\""
"""
    uninst.write_text(content, encoding="utf-8")
    return uninst


class SetupWizard(tk.Tk):
    def __init__(self) -> None:
        super().__init__()
        self.title(f"{APP_NAME} Setup v{APP_VERSION}")
        self.geometry("460x360")
        self.resizable(False, False)
        self.configure(bg="#05070e")

        ico = _resource_path("cyberconvert.ico")
        if ico.exists():
            try:
                self.iconbitmap(str(ico))
            except Exception:
                pass

        self.desktop_var = tk.BooleanVar(value=True)
        self.startmenu_var = tk.BooleanVar(value=True)
        self.launch_var = tk.BooleanVar(value=True)

        tk.Label(
            self,
            text="CYBERCONVERT // SETUP",
            font=("Consolas", 16, "bold"),
            fg="#00f0ff",
            bg="#05070e",
        ).pack(pady=(18, 4))

        tk.Label(
            self,
            text="Universal Neural File Converter • Desktop App Installer",
            font=("Consolas", 9),
            fg="#7c8ba1",
            bg="#05070e",
        ).pack(pady=(0, 14))

        box = tk.Frame(self, bg="#0b101e", highlightbackground="#00f0ff", highlightthickness=1, padx=14, pady=12)
        box.pack(fill="x", padx=22)

        tk.Label(box, text="Install Location:", font=("Consolas", 9, "bold"), fg="#fcee0a", bg="#0b101e").pack(anchor="w")
        tk.Label(box, text=str(DEFAULT_INSTALL_DIR), font=("Consolas", 8), fg="#e2e8f0", bg="#0b101e", wraplength=390, justify="left").pack(anchor="w", pady=(2, 10))

        for text, var in [
            ("Create Desktop Shortcut", self.desktop_var),
            ("Add to Windows Start Menu", self.startmenu_var),
            ("Launch CyberConvert after install", self.launch_var),
        ]:
            tk.Checkbutton(
                box,
                text=text,
                variable=var,
                font=("Consolas", 9),
                fg="#e2e8f0",
                bg="#0b101e",
                selectcolor="#05070e",
                activebackground="#0b101e",
                activeforeground="#00f0ff",
            ).pack(anchor="w", pady=2)

        self.status_lbl = tk.Label(self, text="Ready to install.", font=("Consolas", 9), fg="#00ff9d", bg="#05070e")
        self.status_lbl.pack(pady=(14, 4))

        self.progress = ttk.Progressbar(self, mode="determinate", length=412)
        self.progress.pack(pady=(0, 14))

        self.install_btn = tk.Button(
            self,
            text="⚡ INSTALL CYBERCONVERT",
            command=self._start_install,
            font=("Consolas", 11, "bold"),
            fg="#05070e",
            bg="#00f0ff",
            activebackground="#ff007f",
            activeforeground="#ffffff",
            relief="flat",
            padx=20,
            pady=8,
            cursor="hand2",
        )
        self.install_btn.pack()

    def _start_install(self) -> None:
        self.install_btn.config(state="disabled")
        threading.Thread(target=self._do_install, daemon=True).start()

    def _set_status(self, text: str, pct: int) -> None:
        self.after(0, lambda: (self.status_lbl.config(text=text), self.progress.config(value=pct)))

    def _do_install(self) -> None:
        try:
            payload = _resource_path("payload.zip")
            if not payload.exists():
                raise FileNotFoundError("Installer payload.zip missing.")

            self._set_status("Preparing installation directory...", 10)
            subprocess.run(["taskkill", "/F", "/IM", "CyberConvert.exe"], capture_output=True)
            if DEFAULT_INSTALL_DIR.exists():
                shutil.rmtree(DEFAULT_INSTALL_DIR, ignore_errors=True)
            DEFAULT_INSTALL_DIR.mkdir(parents=True, exist_ok=True)

            self._set_status("Extracting CyberConvert files...", 35)
            with zipfile.ZipFile(payload, "r") as zf:
                zf.extractall(DEFAULT_INSTALL_DIR)

            exe_path = DEFAULT_INSTALL_DIR / "CyberConvert.exe"
            icon_path = DEFAULT_INSTALL_DIR / "_internal" / "assets" / "cyberconvert.ico"
            if not icon_path.exists():
                icon_path = exe_path

            desktop_lnk = Path(os.environ.get("USERPROFILE", str(Path.home()))) / "Desktop" / f"{APP_NAME}.lnk"
            start_menu_dir = Path(os.environ.get("APPDATA", str(Path.home() / "AppData/Roaming"))) / "Microsoft" / "Windows" / "Start Menu" / "Programs" / APP_NAME
            uninst_bat = _write_uninstaller(DEFAULT_INSTALL_DIR, start_menu_dir, desktop_lnk)

            if self.desktop_var.get():
                self._set_status("Creating Desktop shortcut...", 65)
                _create_shortcut(desktop_lnk, exe_path, icon_path, DEFAULT_INSTALL_DIR, "CyberConvert Universal File Converter")

            if self.startmenu_var.get():
                self._set_status("Creating Start Menu shortcuts...", 80)
                _create_shortcut(start_menu_dir / f"{APP_NAME}.lnk", exe_path, icon_path, DEFAULT_INSTALL_DIR, "CyberConvert Universal File Converter")
                _create_shortcut(start_menu_dir / f"Uninstall {APP_NAME}.lnk", uninst_bat, icon_path, DEFAULT_INSTALL_DIR, "Uninstall CyberConvert")

            self._set_status("Registering in Windows Apps...", 92)
            _register_uninstall(DEFAULT_INSTALL_DIR, exe_path, icon_path, uninst_bat)

            self._set_status("Installation Complete!", 100)
            if self.launch_var.get() and exe_path.exists():
                subprocess.Popen([str(exe_path)], cwd=str(DEFAULT_INSTALL_DIR))

            self.after(0, lambda: (messagebox.showinfo("Setup Complete", f"{APP_NAME} has been installed to:\n{DEFAULT_INSTALL_DIR}"), self.destroy()))
        except Exception as exc:
            self.after(0, lambda: (messagebox.showerror("Install Failed", str(exc)), self.install_btn.config(state="normal")))


if __name__ == "__main__":
    SetupWizard().mainloop()

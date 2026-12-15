"""Freefall panel for Linux: a small always-on-top window (tkinter).

Type a request (or hold "Falar" to speak), pick Dry-run or Live, press Run.
It runs `freefall run` as a child process and streams its log here. Stop
(or Esc twice anywhere on this display) ends the run. Live asks first.

  python -m freefall.linux.panel
"""
from __future__ import annotations

import os
import signal
import subprocess
import sys
import tempfile
import threading
import tkinter as tk
import wave
from tkinter import messagebox, scrolledtext

from . import child_env

RATE = 16000


class Recorder:
    def __init__(self) -> None:
        self.frames: list[bytes] = []
        self.stream = None

    def start(self) -> None:
        import sounddevice as sd

        self.frames = []
        self.stream = sd.RawInputStream(samplerate=RATE, channels=1, dtype="int16",
                                        callback=lambda data, n, t, s: self.frames.append(bytes(data)))
        self.stream.start()

    def stop(self) -> str | None:
        if self.stream is None:
            return None
        self.stream.stop()
        self.stream.close()
        self.stream = None
        pcm = b"".join(self.frames)
        if len(pcm) < RATE * 2 // 2:  # under half a second: ignore
            return None
        fd, path = tempfile.mkstemp(prefix="freefall-voz-", suffix=".wav")
        os.close(fd)
        with wave.open(path, "wb") as w:
            w.setnchannels(1)
            w.setsampwidth(2)
            w.setframerate(RATE)
            w.writeframes(pcm)
        return path


class Panel:
    def __init__(self, root: tk.Tk) -> None:
        self.root = root
        self.proc: subprocess.Popen | None = None
        self.rec = Recorder()
        root.title("Freefall (Linux)")
        root.attributes("-topmost", True)
        sw, sh = root.winfo_screenwidth(), root.winfo_screenheight()
        w, h = min(520, sw // 2), min(330, sh // 2)
        root.geometry(f"{w}x{h}+{sw - w - 8}+{sh - h - 8}")

        top = tk.Frame(root)
        top.pack(fill="x", padx=6, pady=4)
        self.entry = tk.Entry(top)
        self.entry.pack(side="left", fill="x", expand=True)
        self.entry.bind("<Return>", lambda e: self.run())
        tk.Button(top, text="Run", command=self.run).pack(side="left", padx=2)
        self.talk = tk.Button(top, text="Falar")
        self.talk.pack(side="left", padx=2)
        self.talk.bind("<ButtonPress-1>", self.talk_down)
        self.talk.bind("<ButtonRelease-1>", self.talk_up)
        tk.Button(top, text="Stop", command=self.stop, fg="red").pack(side="left", padx=2)

        opts = tk.Frame(root)
        opts.pack(fill="x", padx=6)
        self.mode = tk.StringVar(value="dry-run")
        tk.Radiobutton(opts, text="Dry-run (só mostra)", variable=self.mode, value="dry-run").pack(side="left")
        tk.Radiobutton(opts, text="Live (age)", variable=self.mode, value="live").pack(side="left")
        self.status = tk.Label(opts, text="pronto", anchor="e")
        self.status.pack(side="right")

        self.log = scrolledtext.ScrolledText(root, height=12, font=("monospace", 8))
        self.log.pack(fill="both", expand=True, padx=6, pady=4)
        self.write(f"provider={os.environ.get('FREEFALL_PROVIDER', '(config)')}\n"
                   "Esc duas vezes em 1 s nesta tela para tudo.\n")
        root.protocol("WM_DELETE_WINDOW", self.quit)

    # ---------------------------------------------------------------- log
    def write(self, text: str) -> None:
        self.log.insert("end", text)
        self.log.see("end")

    def _pump(self, proc: subprocess.Popen) -> None:
        for line in proc.stdout:  # type: ignore[union-attr]
            self.root.after(0, self.write, line)
        code = proc.wait()
        self.root.after(0, self._finished, code)

    def _finished(self, code: int) -> None:
        self.proc = None
        self.status.config(text=f"fim (código {code})")
        self.root.deiconify()

    # ---------------------------------------------------------------- run
    def _start(self, extra: list[str], label: str) -> None:
        if self.proc is not None:
            messagebox.showinfo("Freefall", "Já tem uma tarefa rodando. Use Stop.")
            return
        live = self.mode.get() == "live"
        if live and not messagebox.askyesno(
                "Freefall: modo Live",
                "Live mexe no mouse e no teclado DESTA tela.\nEsc duas vezes para tudo.\n\nContinuar?"):
            return
        argv = [sys.executable, "-u", "-m", "freefall.cli", "run", *extra]
        argv += ["--live", "--yes-live"] if live else ["--dry-run"]
        self.write(f"\n=== {label} ({'LIVE' if live else 'dry-run'}) ===\n")
        self.status.config(text="rodando…")
        self.proc = subprocess.Popen(argv, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
                                     stdin=subprocess.DEVNULL, env=child_env(), start_new_session=True)
        threading.Thread(target=self._pump, args=(self.proc,), daemon=True).start()
        if live:
            # Out of the way, so the agent's keys do not land in this window.
            self.root.after(300, self.root.iconify)

    def run(self) -> None:
        text = self.entry.get().strip()
        if text:
            self._start(["--text", text], text)

    def talk_down(self, _e=None) -> None:
        try:
            self.rec.start()
            self.status.config(text="ouvindo… (solte para enviar)")
        except Exception as exc:
            self.status.config(text=f"microfone: {exc}")

    def talk_up(self, _e=None) -> None:
        path = self.rec.stop()
        if path:
            self._start(["--voice-file", path], "voz")
        else:
            self.status.config(text="pronto")

    def stop(self) -> None:
        if self.proc is not None:
            os.killpg(self.proc.pid, signal.SIGINT)
            self.status.config(text="parando…")

    def quit(self) -> None:
        self.stop()
        self.root.destroy()


def main() -> None:
    root = tk.Tk()
    Panel(root)
    root.mainloop()


if __name__ == "__main__":
    main()

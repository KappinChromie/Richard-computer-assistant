"""Richard's window (taskbar presence) and the desktop pet, on one tkinter thread.

Other threads talk to it only through `call(fn)` and the `status` fields.
Closing the window (X, or right-click on the taskbar -> Close) quits Richard.
"""
import logging
import queue
import threading


class NoPet:
    """Stand-in on systems where the desktop buddy isn't available yet: does nothing, politely."""
    visible = False
    mode = "follow"
    items: set = set()
    game = None
    available = False

    def __getattr__(self, name):
        return lambda *a, **k: None

log = logging.getLogger("richard.gui")


class GUI(threading.Thread):
    def __init__(self, controls, *, show_window=True, minimized=False, pet_scale=1.0, pet_cfg=None, cfg=None):
        super().__init__(daemon=True, name="gui")
        self.cfg = cfg or {}
        self.settings_win = None
        self.controls = controls            # object with pause(), resume(), quit(), paused (Event)
        self.show_window, self.minimized, self.pet_scale = show_window, minimized, pet_scale
        self.pet_cfg = pet_cfg or {}
        self.q: queue.Queue = queue.Queue()
        self.ready = threading.Event()
        self.status = "Starting..."
        self.you = self.him = ""

    # ---- thread-safe API ------------------------------------------------
    def call(self, fn):
        self.q.put(fn)

    def show_pet(self):
        self.call(lambda: self.pet.show())

    def hide_pet(self):
        self.call(lambda: self.pet.hide())

    def pet_trick(self, name: str):
        self.call(lambda: self.pet.trick(name))

    def pet_do(self, method: str, *args):
        """Run any Pet method on the GUI thread (modes, items, games)."""
        self.call(lambda: getattr(self.pet, method)(*args))

    def open_settings(self, tab: str | None = None):
        self.call(lambda: self._open_settings(tab))

    def pet_info(self) -> dict:
        p = getattr(self, "pet", None)
        if p is None:
            return {}
        game = p.game                               # (read once: the window thread may change it meanwhile)
        return {"visible": p.visible, "mode": p.mode, "items": sorted(list(p.items)),
                "game": game.name if game else None}

    def _offer_linux_helper(self):
        """GNOME/KDE on Wayland: the first time the buddy appears, explain the helper and ask."""
        from tkinter import messagebox

        from . import desktop_linux as dl
        from . import storage
        from .config import save_user_settings
        kind = dl.session()
        if kind not in ("gnome", "kde") or storage.load("linux_helper_asked", False):
            return
        if kind == "gnome" and dl.gnome_extension_state() != "missing":
            return
        if kind == "kde" and self.cfg.get("pet", {}).get("kde_helper"):
            return
        storage.save("linux_helper_asked", True)
        desk = "GNOME" if kind == "gnome" else "KDE Plasma"
        what = "a small GNOME extension" if kind == "gnome" else "a small KWin script (loaded only while Richard runs)"
        if not messagebox.askyesno(
                "Richard", f"On {desk} with Wayland, apps can't see other windows or where your mouse is.\n\n"
                f"So I can follow you and do parkour across your windows, Richard needs {what}. It only tells "
                "Richard where windows and the mouse are. Nothing is read from inside your apps and nothing "
                "leaves your PC.\n\nSet it up now? (You can also do it later in Settings > Buddy.)"):
            return
        if kind == "gnome":
            try:
                messagebox.showinfo("Richard", dl.install_gnome_extension())
            except Exception as e:  # noqa: BLE001
                messagebox.showerror("Richard", f"Couldn't install the GNOME helper: {e}")
        else:
            save_user_settings({"pet": {"kde_helper": True}})
            self.cfg.setdefault("pet", {})["kde_helper"] = True
            dl.allow_kwin(True)

    # ---- GUI thread -----------------------------------------------------
    def run(self):
        import tkinter as tk
        from tkinter import ttk

        from .icon import ensure_ico

        from . import paths
        root = self.root = tk.Tk(className="Richard")
        root.title("Richard")
        try:
            if paths.IS_WINDOWS:
                root.iconbitmap(default=ensure_ico())
            else:
                from PIL import ImageTk
                from .icon import draw
                self._icon_img = ImageTk.PhotoImage(draw(64))
                root.iconphoto(True, self._icon_img)
        except Exception:  # noqa: BLE001 - a missing icon must never stop the window from opening
            pass
        root.protocol("WM_DELETE_WINDOW", self.controls.quit)
        try:
            from .pet import Pet
            self.pet = Pet(root, self.pet_scale, see_inside=self.pet_cfg.get("see_inside_apps", True),
                           chill_sleep_after=self.pet_cfg.get("chill_sleep_after", 60),
                           dance_to_music=self.pet_cfg.get("dance_to_music", True))
        except Exception:  # noqa: BLE001 - e.g. Linux without an X server: Richard still works
            logging.getLogger(__name__).exception("desktop buddy unavailable")
            self.pet = NoPet()
        if not paths.IS_WINDOWS and not isinstance(self.pet, NoPet):
            from . import desktop_linux
            desktop_linux.allow_kwin(self.cfg.get("pet", {}).get("kde_helper", False))
            self.pet.before_show = self._offer_linux_helper

        if not self.show_window:
            root.withdraw()
        else:
            root.geometry("380x190")
            root.minsize(320, 160)
            root.configure(bg="#1e2430")
            fg, sub = "#f2f2f2", "#9aa4b5"
            head = tk.Frame(root, bg="#1e2430")
            head.pack(fill="x", padx=14, pady=(12, 4))
            tk.Label(head, text="Richard", font=("Segoe UI Semibold", 15), fg=fg, bg="#1e2430").pack(side="left")
            gear = tk.Label(head, text="⚙", font=("Segoe UI Symbol", 15), fg=sub, bg="#1e2430", cursor="hand2")
            gear.pack(side="right")
            gear.bind("<Button-1>", lambda e: self._open_settings())
            gear.bind("<Enter>", lambda e: gear.config(fg=fg))
            gear.bind("<Leave>", lambda e: gear.config(fg=sub))
            self.dot = tk.Label(head, text="●", font=("Segoe UI", 13), fg="#3ccf6e", bg="#1e2430")
            self.dot.pack(side="left", padx=(8, 4))
            self.lbl_status = tk.Label(head, text=self.status, font=("Segoe UI", 10), fg=sub, bg="#1e2430")
            self.lbl_status.pack(side="left")
            # buttons first, so a long reply can never push them out of the window
            btns = tk.Frame(root, bg="#1e2430")
            btns.pack(side="bottom", fill="x", padx=12, pady=10)
            # what you said and his reply: fills the space in between and scrolls when it's long
            convo = tk.Frame(root, bg="#1e2430")
            convo.pack(fill="both", expand=True, padx=(14, 4))
            bar = ttk.Scrollbar(convo, orient="vertical")
            self.txt = tk.Text(convo, font=("Segoe UI", 9), fg=fg, bg="#1e2430", relief="flat", bd=0,
                               highlightthickness=0, wrap="word", height=1, cursor="arrow", padx=0, pady=0,
                               takefocus=0, state="disabled")
            self.txt.tag_configure("you", foreground=sub)
            self.txt.tag_configure("him", foreground=fg, spacing1=2)

            def on_scroll(first, last):
                bar.set(first, last)
                if float(first) <= 0.0 and float(last) >= 1.0:
                    bar.pack_forget()                       # everything fits: no scrollbar
                elif not bar.winfo_ismapped():
                    bar.pack(side="right", fill="y", before=self.txt)   # claim its space before the text
            self.txt.config(yscrollcommand=on_scroll)
            bar.config(command=self.txt.yview)
            self.txt.pack(side="left", fill="both", expand=True)
            self._shown_convo = None
            style = ttk.Style(root)
            style.configure("R.TButton", font=("Segoe UI", 9))
            self.btn_pause = ttk.Button(btns, text="Pause listening", style="R.TButton", command=self._toggle_pause)
            self.btn_pause.pack(side="left")
            self.btn_pet = ttk.Button(btns, text="Show buddy", style="R.TButton", command=self._toggle_pet)
            if not isinstance(self.pet, NoPet):
                self.btn_pet.pack(side="left", padx=6)
            from .hush import hush
            self.btn_stop = ttk.Button(btns, text="Stop", style="R.TButton", command=hush, width=6)
            self.update_bar = tk.Label(root, text="", font=("Segoe UI Semibold", 9), fg="#10351f", bg="#3ccf6e",
                                       cursor="hand2", pady=3)
            self.update_bar.bind("<Button-1>", lambda e: self._open_settings("Updates"))
            if self.minimized:
                root.iconify()
            import os

            from . import keys, llm
            if not any(keys.is_saved(v) or os.environ.get(v)
                       for v in ("GROQ_API_KEY", "NVIDIA_API_KEY", "GOOGLE_API_KEY", "OPENROUTER_API_KEY",
                                 "XKIRO_API_KEY", "CLOUDFLARE_API_TOKEN")) and not llm.custom_provider():
                root.after(800, lambda: self._open_settings("API keys", welcome=True))   # first run

        self.ready.set()
        root.after(100, self._poll)
        root.mainloop()

    def _open_settings(self, tab=None, welcome=False):
        import tkinter as tk
        from .settings_ui import SettingsWindow
        if self.settings_win is not None and self.settings_win.win.winfo_exists():
            self.settings_win.win.deiconify()
            self.settings_win.win.lift()
        else:
            self.settings_win = SettingsWindow(self.root, self)
        if tab:
            nb = self.settings_win.nb
            for i in range(len(nb.tabs())):
                if nb.tab(i, "text") == tab:
                    nb.select(i)
        if welcome:
            from tkinter import messagebox
            messagebox.showinfo("Welcome to Richard!",
                                "To get started, Richard needs at least one free AI key (Groq is the best start) "
                                "and one speech key (Groq covers both).\n\nPress \"How do I get these keys?\" for "
                                "a simple step-by-step guide.", parent=self.settings_win.win)

    def update_available(self, res):
        """Called when a newer version is out: show the bar and ask once."""
        from tkinter import messagebox
        from . import paths
        from .config import save_user_settings
        if hasattr(self, "update_bar"):
            self.update_bar.config(text=f"  Update available: Richard {res['version']}  (click)  ")
            self.update_bar.pack(fill="x", side="bottom", before=self.btn_pause.master)
        if not paths.FROZEN:
            return                                   # running from source: just show the bar
        notes = (res.get("notes") or "").strip()
        msg = f"Richard {res['version']} is available.\n\n" + (notes[:700] + ("..." if len(notes) > 700 else "")) \
            + "\n\nUpdate now? (Yes = update and restart, No = later, Cancel = skip this version)"
        ans = messagebox.askyesnocancel("Update available", msg, parent=self.root)
        if ans is None:
            save_user_settings({"updates": {"skipped": res["version"]}})
        elif ans:
            self._open_settings("Updates")
            self.settings_win._do_update(confirm=False)

    def _toggle_pause(self):
        (self.controls.resume if self.controls.paused.is_set() else self.controls.pause)()

    def _toggle_pet(self):
        self.pet.hide() if self.pet.visible else self.pet.show()

    def _poll(self):
        while True:
            try:
                fn = self.q.get_nowait()
            except queue.Empty:
                break
            try:
                fn()
            except Exception:  # noqa: BLE001 - one failed action mustn't freeze the window
                log.exception("window action failed")
        if self.show_window:
            paused = self.controls.paused.is_set()
            status = "Paused" if paused else self.status
            self.lbl_status.config(text=status)
            self.dot.config(fg="#8a8f99" if paused else {"Thinking...": "#f0b429", "Speaking": "#4aa3ff"}.get(status, "#3ccf6e"))
            if (self.you, self.him) != self._shown_convo:      # only redraw when it changes (keeps your scroll)
                self._shown_convo = (self.you, self.him)
                self.txt.config(state="normal")
                self.txt.delete("1.0", "end")
                if self.you:
                    self.txt.insert("end", f"You: {self.you}", "you")
                if self.him:
                    self.txt.insert("end", ("\n" if self.you else "") + f"Richard: {self.him}", "him")
                self.txt.config(state="disabled")
                self.txt.yview_moveto(0)
            active = not paused and not (status.startswith("Listening for \"") or status.startswith("Starting"))
            if active != bool(self.btn_stop.winfo_manager()):          # only there when there's something to stop
                self.btn_stop.pack(side="right") if active else self.btn_stop.pack_forget()
            self.btn_pause.config(text="Resume listening" if paused else "Pause listening")
            self.btn_pet.config(text="Hide buddy" if self.pet.visible else "Show buddy")
        self.root.after(200, self._poll)

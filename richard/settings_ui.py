"""The Settings window (gear icon): API keys, general options, buddy options, updates, about.

Runs on the GUI thread. Anything slow (testing a key, loading voices, checking for updates)
happens on a worker thread and reports back with root.after().
"""
import os
import threading
import tkinter as tk
from tkinter import messagebox, ttk

import requests

from . import REPO, __version__, keys, paths
from .config import load_config, save_user_settings
from .platform_util import open_path, open_url, restart

BG, CARD, FG, SUB, ACCENT, OK, BAD, WARN = ("#1e2430", "#262d3b", "#f2f2f2", "#9aa4b5",
                                           "#4aa3ff", "#3ccf6e", "#ff6b6b", "#f0b429")
KEYS_GUIDE = f"https://github.com/{REPO}/blob/main/docs/API_KEYS.md"
LOCKED = "•" * 24


# ------------------------------------------------------------------ key testing
def _provider_url(cfg, name):
    from .llm import base_url
    for p in cfg.get("llm", {}).get("providers", []):
        if p["name"] == name:
            return base_url(p)
    return None


def test_key(provider: str, values: dict, cfg) -> tuple[str, str]:
    """('ok'|'bad'|'unknown', message). Never spends paid credits."""
    try:
        if provider == "groq":
            r = requests.get(_provider_url(cfg, "groq") + "/models", timeout=12,
                             headers={"Authorization": f"Bearer {values['GROQ_API_KEY']}"})
        elif provider == "openrouter":                    # its model list is public; /key needs a real key
            r = requests.get("https://openrouter.ai/api/v1/key", timeout=12,
                             headers={"Authorization": f"Bearer {values['OPENROUTER_API_KEY']}"})
        elif provider in ("nvidia", "xkiro"):             # model lists are public: send a 1-token hello instead
            model = next((p["model"] for p in cfg["llm"]["providers"] if p["name"] == provider), "")
            r = requests.post(_provider_url(cfg, provider) + "/chat/completions", timeout=20,
                              headers={"Authorization": f"Bearer {values[next(iter(values))]}"},
                              json={"model": model, "max_tokens": 1, "messages": [{"role": "user", "content": "hi"}]})
            if r.status_code in (400, 404, 503):          # key accepted, model/service hiccup
                return "ok", "Key accepted."
        elif provider == "google":
            r = requests.get("https://generativelanguage.googleapis.com/v1beta/models", timeout=12,
                             headers={"x-goog-api-key": values["GOOGLE_API_KEY"]})
        elif provider == "tavily":
            r = requests.get("https://api.tavily.com/usage", timeout=12,
                             headers={"Authorization": f"Bearer {values['TAVILY_API_KEY']}"})
            if r.status_code == 404:
                return "unknown", "Saved (Tavily couldn't be tested, but the key looks fine)."
        elif provider == "cloudflare":
            tok, acct = values["CLOUDFLARE_API_TOKEN"], values["CLOUDFLARE_ACCOUNT_ID"]
            r = requests.get("https://api.cloudflare.com/client/v4/user/tokens/verify", timeout=12,
                             headers={"Authorization": f"Bearer {tok}"})
            if r.status_code == 200:
                r = requests.get(f"https://api.cloudflare.com/client/v4/accounts/{acct}/ai/models/search",
                                 params={"per_page": 1}, timeout=12, headers={"Authorization": f"Bearer {tok}"})
                if r.status_code != 200:
                    return "bad", "The token works, but not with that Account ID (or it lacks Workers AI permission)."
        elif provider == "spotify":
            v = values["SPOTIFY_CLIENT_ID"]
            ok = len(v) == 32 and all(c in "0123456789abcdefABCDEF" for c in v)
            return ("ok", "Saved. Now press Connect Spotify.") if ok else \
                ("bad", "That doesn't look like a Spotify Client ID (it should be 32 letters/numbers).")
        else:
            return "unknown", "Saved."
    except requests.RequestException:
        return "unknown", "Saved, but couldn't test it (are you online?)."
    if r.status_code == 200:
        return "ok", "Key works!"
    if r.status_code in (401, 403) or (r.status_code == 400 and "key" in r.text.lower() and
                                       ("invalid" in r.text.lower() or "not valid" in r.text.lower())):
        return "bad", "That key was rejected. Check you copied all of it."
    if r.status_code == 429:
        return "ok", "Key works (the provider says you're rate-limited right now)."
    return "unknown", f"Saved, but the test gave an unexpected answer ({r.status_code})."


# ------------------------------------------------------------------ window
class SettingsWindow:
    def __init__(self, root, gui):
        self.root, self.gui = root, gui
        self.cfg = load_config()
        self.win = tk.Toplevel(root)
        self.win.title("Richard - Settings")
        self.win.configure(bg=BG)
        self.win.geometry("600x640")
        self.win.minsize(520, 480)
        self.needs_restart = False
        self.canvases: list[tk.Canvas] = []
        for ev in ("<MouseWheel>", "<Button-4>", "<Button-5>"):
            self.win.bind(ev, self._wheel)
        style = ttk.Style(self.win)
        try:
            style.theme_use("clam")
        except tk.TclError:
            pass
        style.configure("TNotebook", background=BG, borderwidth=0)
        style.configure("TNotebook.Tab", padding=(12, 6), font=("Segoe UI", 10))
        style.configure("TFrame", background=BG)
        style.configure("Card.TFrame", background=CARD)
        nb = ttk.Notebook(self.win)
        nb.pack(fill="both", expand=True, padx=8, pady=(8, 0))
        self.nb = nb
        for title, build in (("API keys", self._keys_tab), ("General", self._general_tab),
                             ("Buddy", self._buddy_tab), ("Memory vault", self._vault_tab),
                             ("Updates", self._updates_tab), ("About", self._about_tab)):
            outer = ttk.Frame(nb)
            nb.add(outer, text=title)
            build(self._scrollable(outer))
        bar = tk.Frame(self.win, bg=BG)
        bar.pack(fill="x", padx=10, pady=8)
        self.restart_btn = tk.Button(bar, text="Restart Richard to apply changes", bg=WARN, fg="#2a1d00",
                                     relief="flat", font=("Segoe UI Semibold", 10), padx=12,
                                     command=lambda: restart())
        tk.Button(bar, text="Close", relief="flat", padx=16, command=self.win.destroy).pack(side="right")
        self.win.lift()
        self.win.focus_force()

    # -- helpers
    def _scrollable(self, outer) -> tk.Frame:
        canvas = tk.Canvas(outer, bg=BG, highlightthickness=0)
        sb = ttk.Scrollbar(outer, orient="vertical", command=canvas.yview)
        inner = tk.Frame(canvas, bg=BG)
        inner.bind("<Configure>", lambda e: canvas.configure(scrollregion=canvas.bbox("all")))
        wid = canvas.create_window((0, 0), window=inner, anchor="nw")
        canvas.bind("<Configure>", lambda e: canvas.itemconfig(wid, width=e.width))
        canvas.configure(yscrollcommand=sb.set)
        canvas.pack(side="left", fill="both", expand=True)
        sb.pack(side="right", fill="y")
        self.canvases.append(canvas)
        return inner

    def _wheel(self, e):
        """Scroll the open tab. (Bound to this window only, so nothing is left behind when it closes.)"""
        step = {4: -1, 5: 1}.get(e.num) or int(-e.delta / 120) or (-1 if e.delta > 0 else 1)   # 4/5 = Linux
        for c in self.canvases:
            if c.winfo_ismapped():
                c.yview_scroll(step, "units")

    def _section(self, parent, title, sub=""):
        f = tk.Frame(parent, bg=CARD, padx=12, pady=10)
        f.pack(fill="x", padx=10, pady=6)
        tk.Label(f, text=title, bg=CARD, fg=FG, font=("Segoe UI Semibold", 11), anchor="w").pack(fill="x")
        if sub:
            tk.Label(f, text=sub, bg=CARD, fg=SUB, font=("Segoe UI", 9), anchor="w", justify="left",
                     wraplength=500).pack(fill="x", pady=(0, 6))
        return f

    def _row(self, parent, label):
        r = tk.Frame(parent, bg=CARD)
        r.pack(fill="x", pady=3)
        tk.Label(r, text=label, bg=CARD, fg=FG, font=("Segoe UI", 10), width=27, anchor="w").pack(side="left")
        return r

    def _changed(self, section, key, value, restart_needed=True):
        save_user_settings({section: {key: value}})
        if restart_needed and not self.needs_restart:
            self.needs_restart = True
            self.restart_btn.pack(side="left")

    def _bg(self, work, done):
        def run():
            try:
                res = work()
            except Exception as e:  # noqa: BLE001
                res = e
            self.gui.call(lambda: done(res) if self.win.winfo_exists() else None)   # on the window's thread
        threading.Thread(target=run, daemon=True).start()

    # ------------------------------------------------------------------ API keys
    def _keys_tab(self, p):
        top = tk.Frame(p, bg=BG)
        top.pack(fill="x", padx=12, pady=(10, 2))
        # button first, so it always gets its full width; the label wraps into what's left
        tk.Button(top, text="How do I get these keys?", relief="flat", bg=ACCENT, fg="white",
                  activebackground=ACCENT, activeforeground="white", padx=10, pady=3,
                  font=("Segoe UI Semibold", 9), cursor="hand2",
                  command=lambda: open_url(KEYS_GUIDE)).pack(side="right", padx=(8, 0))
        tk.Label(top, text=f"Keys are stored securely in {keys.storage_name()}. All of these are free.",
                 bg=BG, fg=SUB, font=("Segoe UI", 9), wraplength=360, justify="left",
                 anchor="w").pack(side="left", fill="x", expand=True)
        for pid, label, vars_, what, need in keys.PROVIDERS:
            tag = {"recommended": "recommended", "optional": "optional",
                   "not required": "optional - not required"}[need]
            box = self._section(p, f"{label}  ({tag})", what)
            status = tk.Label(box, text="", bg=CARD, fg=SUB, font=("Segoe UI", 9), anchor="w", wraplength=500,
                              justify="left")
            rows = {}
            for var in vars_:
                nice = {"CLOUDFLARE_ACCOUNT_ID": "Account ID", "CLOUDFLARE_API_TOKEN": "API token",
                        "SPOTIFY_CLIENT_ID": "Client ID"}.get(var, "API key")
                r = self._row(box, nice)
                ent = tk.Entry(r, font=("Consolas", 10), relief="flat", bg="#11151d", fg=FG,
                               insertbackground=FG, disabledbackground="#11151d", disabledforeground=SUB)
                ent.pack(side="left", fill="x", expand=True, padx=(0, 6))
                btn = tk.Button(r, relief="flat", width=9, font=("Segoe UI Semibold", 9))
                btn.pack(side="right")
                rows[var] = (ent, btn)
            status.pack(fill="x", pady=(4, 0))
            for var, (ent, btn) in rows.items():
                self._set_key_row(pid, var, rows, status, locked=keys.is_saved(var))
            if pid == "spotify":
                self._spotify_controls(box, status)
        self._custom_llm(p)

    def _custom_llm(self, p):
        """Your own AI: any OpenAI-compatible server, e.g. a local model in Ollama or LM Studio."""
        from . import llm
        c = llm.custom_settings()
        box = self._section(p, "Your own AI server  (optional)",
                            "Run a model on your own PC (Ollama, LM Studio, llama.cpp...) or use any other "
                            "OpenAI-compatible service. Fill in the address, press Find models, pick one, Save. "
                            "Choose a model that supports tool calling (e.g. Qwen 2.5/3, Llama 3.1+), or Richard "
                            "can talk but not do things.")
        r = self._row(box, "Server address")
        url = tk.Entry(r, font=("Consolas", 10), relief="flat", bg="#11151d", fg=FG, insertbackground=FG)
        url.pack(side="left", fill="x", expand=True)
        url.insert(0, c.get("base_url", ""))
        tk.Label(box, text="Ollama: http://localhost:11434/v1     LM Studio: http://localhost:1234/v1", bg=CARD,
                 fg=SUB, font=("Segoe UI", 8), anchor="w").pack(fill="x")
        r = self._row(box, "API key (leave empty if none)")
        key = tk.Entry(r, font=("Consolas", 10), relief="flat", bg="#11151d", fg=FG, insertbackground=FG, show="•")
        key.pack(side="left", fill="x", expand=True)
        if keys.is_saved(llm.CUSTOM_KEY):
            key.insert(0, LOCKED)
        r = self._row(box, "Model")
        model = ttk.Combobox(r, values=[c["model"]] if c.get("model") else [], width=34)
        model.pack(side="left", fill="x", expand=True, padx=(0, 6))
        model.set(c.get("model", ""))
        find = tk.Button(r, text="Find models", relief="flat", bg=ACCENT, fg="white", activebackground=ACCENT,
                         activeforeground="white", padx=8)
        find.pack(side="right")
        first = tk.BooleanVar(value=c.get("first", True))
        tk.Checkbutton(box, text="Try this one first (otherwise it's used only when the free services are busy)",
                       variable=first, bg=CARD, fg=FG, selectcolor="#11151d", activebackground=CARD,
                       anchor="w").pack(fill="x", pady=(4, 0))
        status = tk.Label(box, text="", bg=CARD, fg=SUB, font=("Segoe UI", 9), anchor="w", wraplength=500,
                          justify="left")
        if c.get("model") and c.get("enabled", True):
            status.config(text=f"✓ Using {c['model']}.", fg=OK)
        btns = tk.Frame(box, bg=CARD)
        btns.pack(fill="x", pady=(6, 0))
        status.pack(fill="x", pady=(4, 0))

        def typed_key() -> str:
            v = key.get().strip()
            return keys.get(llm.CUSTOM_KEY) if v == LOCKED else v

        def do_find():
            if not url.get().strip():
                status.config(text="Type the server's address first.", fg=WARN)
                return
            status.config(text="Asking the server for its models...", fg=SUB)
            find.config(state="disabled")
            k, addr = typed_key(), url.get()

            def done(res):
                find.config(state="normal")
                if isinstance(res, Exception):
                    status.config(text=f"✗ {res}", fg=BAD)
                    return
                base, ids = res
                url.delete(0, "end")
                url.insert(0, base)
                model.config(values=ids)
                if model.get() not in ids:
                    model.set(ids[0])
                status.config(text=f"✓ Found {len(ids)} model{'s' if len(ids) != 1 else ''}. Pick one, then Save.",
                              fg=OK)
            self._bg(lambda: llm.list_models(addr, k), done)

        def save():
            base, m = url.get().strip().rstrip("/"), model.get().strip()
            if not base or not m:
                status.config(text="Fill in the address and pick a model first (Find models helps).", fg=WARN)
                return
            k = key.get().strip()
            if k and k != LOCKED:
                try:
                    keys.put(llm.CUSTOM_KEY, k)
                except keys.KeySaveError as e:
                    status.config(text=f"✗ {e}", fg=BAD)
                    return
                os.environ[llm.CUSTOM_KEY] = k
                key.delete(0, "end")
                key.insert(0, LOCKED)
            elif not k:
                keys.delete(llm.CUSTOM_KEY)
                os.environ.pop(llm.CUSTOM_KEY, None)
            save_user_settings({"custom_llm": {"base_url": base, "model": m, "first": bool(first.get()),
                                               "enabled": True}})
            status.config(text=f"✓ Saved. Richard will use {m} {'first' if first.get() else 'as a backup'} "
                               "(no restart needed).", fg=OK)

        def remove():
            save_user_settings({"custom_llm": {"enabled": False}})
            keys.delete(llm.CUSTOM_KEY)
            os.environ.pop(llm.CUSTOM_KEY, None)
            key.delete(0, "end")
            status.config(text="Removed. Richard is back to the free services only.", fg=SUB)

        find.config(command=do_find)
        tk.Button(btns, text="Save", relief="flat", bg=OK, fg="#10351f", font=("Segoe UI Semibold", 10),
                  padx=14, command=save).pack(side="left")
        tk.Button(btns, text="Remove", relief="flat", padx=10, command=remove).pack(side="left", padx=6)

    def _set_key_row(self, pid, var, rows, status, locked):
        ent, btn = rows[var]
        ent.config(state="normal")
        ent.delete(0, "end")
        if locked:
            ent.insert(0, LOCKED)
            ent.config(state="disabled")
            btn.config(text="Reset", bg="#3a4252", fg=FG, command=lambda: self._reset_key(pid, var, rows, status))
        else:
            btn.config(text="Lock in", bg=OK, fg="#10351f", command=lambda: self._lock_key(pid, var, rows, status))

    def _lock_key(self, pid, var, rows, status):
        ent, btn = rows[var]
        value = ent.get().strip()
        if not value:
            status.config(text="Paste your key in the box first.", fg=WARN)
            return
        try:
            keys.put(var, value)
        except keys.KeySaveError as e:
            status.config(text=f"✗ {e}", fg=BAD)
            return
        self._set_key_row(pid, var, rows, status, locked=True)
        missing = [v for v in rows if not keys.is_saved(v)]
        if missing:
            status.config(text="Saved. Now add the " + ", ".join(
                {"CLOUDFLARE_ACCOUNT_ID": "Account ID", "CLOUDFLARE_API_TOKEN": "API token"}.get(m, m) for m in missing)
                + " too.", fg=SUB)
            return
        status.config(text="Testing...", fg=SUB)
        values = {v: keys.get(v) for v in rows}

        def done(res):
            if isinstance(res, Exception):
                res = ("unknown", "Saved, but couldn't test it.")
            verdict, msg = res
            if verdict == "bad":
                keys.delete(var)
                self._set_key_row(pid, var, rows, status, locked=False)
                ent.insert(0, value)
            status.config(text=("✓ " if verdict == "ok" else "✗ " if verdict == "bad" else "⚠ ") + msg,
                          fg={"ok": OK, "bad": BAD}.get(verdict, WARN))
        self._bg(lambda: test_key(pid, values, self.cfg), done)

    def _reset_key(self, pid, var, rows, status):
        keys.delete(var)
        self._set_key_row(pid, var, rows, status, locked=False)
        rows[var][0].focus_set()
        status.config(text="Key removed. Paste a new one and press Lock in.", fg=SUB)

    def _spotify_controls(self, box, status):
        from . import spotify
        r = tk.Frame(box, bg=CARD)
        r.pack(fill="x", pady=(6, 0))
        lbl = tk.Label(r, text="", bg=CARD, fg=SUB, font=("Segoe UI", 9))
        lbl.pack(side="left")

        def refresh():
            lbl.config(text="Spotify: connected" if spotify.connected() else "Spotify: not connected yet")
        refresh()

        # login port: Spotify sends you back to http://127.0.0.1:<port>/callback after you press Agree
        pr = tk.Frame(box, bg=CARD)
        pr.pack(fill="x", pady=(6, 0), before=r)          # right under the Client ID box
        tk.Label(pr, text="Login port", bg=CARD, fg=FG, font=("Segoe UI", 10), width=27, anchor="w").pack(side="left")
        port_var = tk.StringVar(value=str(spotify.port()))
        tk.Entry(pr, textvariable=port_var, width=7, font=("Consolas", 10), relief="flat", bg="#11151d", fg=FG,
                 insertbackground=FG).pack(side="left")
        uri = tk.Label(box, text="", bg=CARD, fg=SUB, font=("Segoe UI", 8), anchor="w", justify="left",
                       wraplength=500)
        uri.pack(fill="x", before=r)

        def port_changed(*_):
            try:
                n = int(port_var.get())
            except ValueError:
                n = 0
            if not 1024 <= n <= 65535:
                uri.config(text="Use a number from 1024 to 65535 (8888 normally works).", fg=WARN)
                return
            if n != spotify.port():
                save_user_settings({"spotify": {"login_port": n}})
            extra = "" if n == spotify.DEFAULT_PORT else "  (you changed the port, so add this new address there)"
            uri.config(text=f"Your Spotify app's Redirect URI must be: {spotify.redirect_uri(n)}{extra}", fg=SUB)
        port_var.trace_add("write", port_changed)
        port_changed()
        links = tk.Frame(box, bg=CARD)                     # shown while connecting: in case no browser opens

        def connect():
            if not keys.is_saved("SPOTIFY_CLIENT_ID"):
                status.config(text="Lock in your Spotify Client ID first.", fg=WARN)
                return
            status.config(text="Opening the Spotify page in your browser - press Agree there.", fg=SUB)

            def offer_link(url):
                def ui():
                    for w in links.winfo_children():
                        w.destroy()
                    tk.Label(links, text="No page opened?", bg=CARD, fg=SUB, font=("Segoe UI", 9)).pack(side="left")
                    tk.Button(links, text="Open it", relief="flat", command=lambda: open_url(url)).pack(
                        side="left", padx=(6, 0))

                    def copy():
                        self.win.clipboard_clear()
                        self.win.clipboard_append(url)
                        status.config(text="Link copied: paste it into your browser and press Agree.", fg=SUB)
                    tk.Button(links, text="Copy link", relief="flat", command=copy).pack(side="left", padx=(6, 0))
                    links.pack(fill="x", pady=(4, 0))
                self.root.after(0, ui)

            def done(res):
                links.pack_forget()
                status.config(text=("✗ " + str(res)) if isinstance(res, Exception) else "✓ " + res,
                              fg=BAD if isinstance(res, Exception) else OK)
                refresh()
            self._bg(lambda: spotify.login(on_url=offer_link), done)

        def disconnect():
            from . import storage
            p = storage.DATA / "spotify_token.json"
            p.unlink(missing_ok=True)
            refresh()
            status.config(text="Disconnected from Spotify.", fg=SUB)
        tk.Button(r, text="Disconnect", relief="flat", command=disconnect).pack(side="right", padx=(6, 0))
        tk.Button(r, text="Connect Spotify", relief="flat", bg="#1db954", fg="white", command=connect).pack(side="right")

    # ------------------------------------------------------------------ General
    def _general_tab(self, p):
        cfg = self.cfg
        s = self._section(p, "Listening")
        r = self._row(s, "Microphone")
        devs = ["System default"]
        try:
            import sounddevice as sd
            devs += sorted({d["name"] for d in sd.query_devices() if d["max_input_channels"] > 0})
        except Exception:  # noqa: BLE001
            pass
        mic = ttk.Combobox(r, values=devs, state="readonly", width=38)
        mic.set(cfg["audio"].get("input_device") or "System default")
        mic.pack(side="left")
        mic.bind("<<ComboboxSelected>>", lambda e: self._changed(
            "audio", "input_device", "" if mic.get() == "System default" else mic.get()))

        r = self._row(s, "Wake word (his name)")
        wake = tk.Entry(r, width=18, font=("Segoe UI", 10))
        wake.insert(0, cfg["wake"].get("word", "richard").title())
        wake.pack(side="left")
        wake_msg = tk.Label(r, text="", bg=CARD, fg=SUB, font=("Segoe UI", 9))

        def save_wake():
            w = wake.get().strip().lower()
            if not w or " " in w:
                wake_msg.config(text="One word please", fg=WARN)
                return
            if not _in_vocabulary(w, cfg):
                wake_msg.config(text=f"✗ He can't recognise \"{w}\" - try another", fg=BAD)
                return
            self._changed("wake", "word", w)
            wake_msg.config(text="✓ Saved", fg=OK)
        tk.Button(r, text="Save", relief="flat", command=save_wake).pack(side="left", padx=6)
        wake_msg.pack(side="left")

        r = self._row(s, "Wake sensitivity")
        sens = tk.Scale(r, from_=0.55, to=0.95, resolution=0.05, orient="horizontal", length=220, bg=CARD,
                        fg=FG, highlightthickness=0, troughcolor="#11151d")
        sens.set(cfg["wake"].get("min_confidence", 0.75))
        sens.pack(side="left")
        tk.Label(s, text="     left = hears you more easily        right = fewer accidental wake-ups", bg=CARD,
                 fg=SUB, font=("Segoe UI", 8), anchor="w").pack(fill="x")
        sens.bind("<ButtonRelease-1>", lambda e: self._changed("wake", "min_confidence", float(sens.get())))
        self._check(s, "Beep when he hears his name", "wake", "chime", cfg["wake"].get("chime", True))
        self._check(s, "Say \"stop\" to interrupt him", "conversation", "stop_to_interrupt",
                    cfg.get("conversation", {}).get("stop_to_interrupt", True))
        self._spin(s, "Follow-up listening (seconds)", "conversation", "followup_seconds",
                   cfg.get("conversation", {}).get("followup_seconds", 2.5), 0, 10, 0.5)
        self._spin(s, "Exchanges he remembers", "llm", "remember_exchanges",
                   cfg["llm"].get("remember_exchanges", 8), 0, 30, 1)

        s = self._section(p, "Voice")
        r = self._row(s, "Voice type")
        eng = tk.StringVar(value=cfg["tts"].get("engine", "edge"))
        for val, txt in (("edge", "Natural (online)"), ("sapi", "Offline (built-in)")):
            tk.Radiobutton(r, text=txt, variable=eng, value=val, bg=CARD, fg=FG, selectcolor="#11151d",
                           activebackground=CARD, command=lambda: self._changed("tts", "engine", eng.get())
                           ).pack(side="left")
        r = self._row(s, "Natural voice")
        voice = ttk.Combobox(r, values=[cfg["tts"].get("voice", "en-GB-RyanNeural")], state="readonly", width=30)
        voice.set(self._current_voice())
        voice.pack(side="left")

        def got_voices(res):
            if not isinstance(res, Exception):
                voice.config(values=res)
        self._bg(_list_voices, got_voices)

        def set_voice(e=None):
            v = voice.get().split(" ")[0]
            tts = self._tts()
            if tts:
                tts.voice = v
                tts.save_settings()
            else:
                self._changed("tts", "voice", v, restart_needed=False)
        voice.bind("<<ComboboxSelected>>", set_voice)
        r = self._row(s, "Speaking speed")
        speed = tk.Scale(r, from_=-50, to=100, resolution=5, orient="horizontal", length=220, bg=CARD, fg=FG,
                         highlightthickness=0, troughcolor="#11151d")
        speed.set(self._tts().rate if self._tts() else 0)
        speed.pack(side="left")

        def set_speed(e=None):
            tts = self._tts()
            if tts:
                tts.rate = int(speed.get())
                tts.save_settings()
        speed.bind("<ButtonRelease-1>", set_speed)
        r = self._row(s, "Voice volume")
        vol = tk.Scale(r, from_=5, to=100, resolution=5, orient="horizontal", length=220, bg=CARD, fg=FG,
                       highlightthickness=0, troughcolor="#11151d")
        vol.set(self._tts().volume if self._tts() else 100)
        vol.pack(side="left")

        def set_volume(e=None):
            tts = self._tts()
            if tts:
                tts.volume = int(vol.get())
                tts.save_settings()
        vol.bind("<ButtonRelease-1>", set_volume)

        def test_voice():
            tts = self._tts()
            if tts:
                set_volume()
                threading.Thread(target=tts.say, args=("This is how loud I'll be.",), daemon=True).start()
        tk.Button(r, text="Test", relief="flat", padx=10, command=test_voice).pack(side="left", padx=(8, 0))
        tk.Label(s, text="Only changes how loud Richard talks, not the rest of your PC.", bg=CARD, fg=SUB,
                 font=("Segoe UI", 8), anchor="w").pack(fill="x")

        s = self._section(p, "You")
        info = cfg.get("info", {})
        r = self._row(s, "Temperature")
        unit = tk.StringVar(value=info.get("temperature_unit", "fahrenheit"))
        for val, txt in (("fahrenheit", "°F"), ("celsius", "°C")):
            tk.Radiobutton(r, text=txt, variable=unit, value=val, bg=CARD, fg=FG, selectcolor="#11151d",
                           activebackground=CARD,
                           command=lambda: self._live("info", "temperature_unit", unit.get())).pack(side="left")
        r = self._row(s, "Home city (for weather)")
        city = tk.Entry(r, width=24)
        city.insert(0, info.get("home_city", ""))
        city.pack(side="left")
        tk.Button(r, text="Save", relief="flat",
                  command=lambda: self._live("info", "home_city", city.get().strip())).pack(side="left", padx=6)
        r = self._row(s, "News from")
        region = ttk.Combobox(r, values=["US", "GB", "CA", "AU", "IN", "IE", "NZ", "ZA"], state="readonly", width=6)
        region.set(info.get("news_region", "US"))
        region.pack(side="left")
        region.bind("<<ComboboxSelected>>", lambda e: self._live("info", "news_region", region.get()))

        if paths.IS_WINDOWS:
            ac = cfg.get("app_control", {})
            s = self._section(p, "Using apps for you",
                              "\"Open Discord and send hi to Sam\", \"write a list in a Google Doc\"... Richard reads "
                              "the window and presses the buttons. He always asks before sending, posting or deleting, "
                              "never types passwords and never buys anything. Say \"stop\" or move your mouse to stop him.")
            self._check(s, "If an app doesn't list its buttons, let him look at one screenshot of it "
                           "(sent to Google Gemini)", "app_control", "use_vision", ac.get("use_vision", True),
                        restart_needed=False)
        s = self._section(p, "Startup")
        if paths.IS_WINDOWS:
            from . import shortcuts
            var = tk.BooleanVar(value=shortcuts.startup_enabled())

            def toggle():
                (shortcuts.install if var.get() else shortcuts.remove)(["startup"])
            tk.Checkbutton(s, text="Start Richard when I log in (minimized)", variable=var, command=toggle,
                           bg=CARD, fg=FG, selectcolor="#11151d", activebackground=CARD).pack(anchor="w")
        else:
            from . import linux
            var = tk.BooleanVar(value=linux.autostart_enabled())
            tk.Checkbutton(s, text="Start Richard when I log in (minimized)", variable=var,
                           command=lambda: linux.set_autostart(var.get()), bg=CARD, fg=FG, selectcolor="#11151d",
                           activebackground=CARD).pack(anchor="w")
            tk.Button(s, text="Add Richard to my app menu", relief="flat",
                      command=linux.install_menu_entry).pack(anchor="w", pady=(4, 0))

    def _tts(self):
        from .tools import app
        return app.tts

    def _current_voice(self):
        tts = self._tts()
        return tts.voice if tts else self.cfg["tts"].get("voice", "en-GB-RyanNeural")

    def _live(self, section, key, value):
        """Save a setting that takes effect right away."""
        from .tools import app
        save_user_settings({section: {key: value}})
        if app.cfg:
            app.cfg.setdefault(section, {})[key] = value

    def _check(self, parent, text, section, key, value, restart_needed=True):
        var = tk.BooleanVar(value=bool(value))
        tk.Checkbutton(parent, text=text, variable=var, bg=CARD, fg=FG, selectcolor="#11151d",
                       activebackground=CARD, command=lambda: self._changed(section, key, var.get(), restart_needed)
                       ).pack(anchor="w")

    def _spin(self, parent, label, section, key, value, lo, hi, step):
        r = self._row(parent, label)
        var = tk.DoubleVar(value=value) if isinstance(step, float) else tk.IntVar(value=int(value))
        sp = tk.Spinbox(r, from_=lo, to=hi, increment=step, textvariable=var, width=6,
                        command=lambda: self._changed(section, key, var.get()))
        sp.pack(side="left")
        sp.bind("<FocusOut>", lambda e: self._changed(section, key, var.get()))

    # ------------------------------------------------------------------ Buddy
    def _buddy_tab(self, p):
        pet = self.cfg.get("pet", {})
        s = self._section(p, "Desktop buddy", "Say \"Richard, show yourself\" to see him.")
        r = self._row(s, "Size")
        size = tk.Scale(r, from_=0.75, to=2.0, resolution=0.25, orient="horizontal", length=220, bg=CARD, fg=FG,
                        highlightthickness=0, troughcolor="#11151d")
        size.set(pet.get("scale", 1.0))
        size.pack(side="left")
        size.bind("<ButtonRelease-1>", lambda e: self._changed("pet", "scale", float(size.get())))
        self._check(s, "Parkour on lines and boxes inside apps (reads the screen locally)", "pet",
                    "see_inside_apps", pet.get("see_inside_apps", True))
        self._check(s, "Dance when Spotify is playing", "pet", "dance_to_music", pet.get("dance_to_music", True))
        self._spin(s, "Chill mode bedtime (seconds)", "pet", "chill_sleep_after",
                   pet.get("chill_sleep_after", 60), 15, 900, 15)
        if not paths.IS_WINDOWS:
            self._linux_buddy(p)

    def _linux_buddy(self, p):
        """What works on this Linux desktop, and the GNOME/KDE helper switch."""
        from . import desktop_linux as dl
        names = {"x11": "X11", "gnome": "GNOME (Wayland)", "kde": "KDE Plasma (Wayland)",
                 "hyprland": "Hyprland", "sway": "Sway", "wayland": "Wayland"}
        try:
            caps = dl.capabilities()
        except Exception as e:  # noqa: BLE001 - no X server etc.
            s = self._section(p, "On this desktop")
            tk.Label(s, text=f"The buddy can't start here: {e}", bg=CARD, fg=WARN, wraplength=500,
                     justify="left").pack(fill="x")
            return
        s = self._section(p, f"On this desktop: {names.get(caps['session'], caps['session'])}",
                          "What your buddy can do here.")
        rows = [("Follows your mouse everywhere", caps["mouse_everywhere"]),
                ("Parkour across your windows", caps["windows"]),
                ("Reacts when you click", caps["click_reactions"]),
                ("Parkour inside apps", caps["inside_apps"]),
                ("\"Close / switch to ...\" by voice", caps["close_switch"])]
        for text, ok in rows:
            tk.Label(s, text=("✓  " if ok else "✗  ") + text, bg=CARD, fg=OK if ok else SUB, anchor="w",
                     font=("Segoe UI", 10)).pack(fill="x")
        kind = caps["session"]
        status = tk.Label(s, text="", bg=CARD, fg=SUB, wraplength=500, justify="left", anchor="w")
        if kind == "gnome":
            state = dl.gnome_extension_state()
            msg = {"running": "✓ Richard's GNOME helper is on.",
                   "installed": "Richard's GNOME helper is installed. Log out and back in once to turn it on.",
                   "missing": "Install Richard's small GNOME helper so he can see your windows and mouse. "
                              "It only tells Richard where windows and the mouse are; nothing leaves your PC."}[state]
            status.config(text=msg, fg=OK if state == "running" else SUB)
            status.pack(fill="x", pady=(8, 4))
            if state != "running":
                def install():
                    status.config(text="Installing...", fg=SUB)
                    self._bg(dl.install_gnome_extension,
                             lambda r: status.config(text=("✗ " + str(r)) if isinstance(r, Exception) else r,
                                                     fg=BAD if isinstance(r, Exception) else OK))
                tk.Button(s, text="Install GNOME helper" if state == "missing" else "Reinstall GNOME helper",
                          relief="flat", bg=ACCENT, fg="white", command=install).pack(anchor="w")
        elif kind == "kde":
            on = bool(self.cfg.get("pet", {}).get("kde_helper", False))
            status.config(text="✓ Richard's KWin helper is on (it's loaded into KWin while Richard runs; "
                               "nothing is installed)." if on else
                          "Turn on Richard's KWin helper so he can see your windows and mouse. It's loaded into "
                          "KWin only while Richard runs; nothing is installed and nothing leaves your PC.",
                          fg=OK if on else SUB)
            status.pack(fill="x", pady=(8, 4))
            if not on:
                def enable():
                    self._changed("pet", "kde_helper", True, restart_needed=False)
                    dl.allow_kwin(True)
                    status.config(text="✓ KWin helper turned on.", fg=OK)
                tk.Button(s, text="Turn on KWin helper", relief="flat", bg=ACCENT, fg="white",
                          command=enable).pack(anchor="w")
        elif kind == "sway":
            status.config(text="Sway doesn't tell apps where the mouse is, so he follows it only over his own "
                               "windows. Everything else works.")
            status.pack(fill="x", pady=(8, 0))
        elif kind == "wayland":
            status.config(text="This Wayland desktop doesn't let apps see other windows, so he walks along the "
                               "bottom of your screens. Log in with an X11 session for everything.")
            status.pack(fill="x", pady=(8, 0))

    # ------------------------------------------------------------------ Memory vault
    def _vault_tab(self, p):
        """Your own voice commands (routines) and the facts Richard remembers about you."""
        from . import routines, storage
        s = self._section(p, "Your routines",
                          "Your own voice commands. Say the phrase and Richard does the rest, using any of his "
                          "skills. You can also just tell him: \"Richard, remember when I say 'wake up' to open "
                          "Discord and Spotify.\"")
        listing = tk.Frame(s, bg=CARD)
        listing.pack(fill="x")
        form = tk.Frame(s, bg=CARD)
        form.pack(fill="x", pady=(10, 0))
        status = tk.Label(s, text="", bg=CARD, fg=SUB, font=("Segoe UI", 9), anchor="w", wraplength=500,
                          justify="left")
        status.pack(fill="x", pady=(4, 0))

        def entry(parent):
            return tk.Entry(parent, font=("Segoe UI", 10), relief="flat", bg="#11151d", fg=FG, insertbackground=FG)

        def show():
            for w in listing.winfo_children():
                w.destroy()
            items = routines.all_routines()
            if not items:
                tk.Label(listing, text="No routines yet.", bg=CARD, fg=SUB, anchor="w").pack(fill="x")
            for r in items:
                row = tk.Frame(listing, bg="#1b2130", padx=8, pady=6)
                row.pack(fill="x", pady=2)
                tk.Button(row, text="Delete", relief="flat", padx=8,
                          command=lambda t=r["trigger"]: (routines.delete(t), show(),
                                                          status.config(text=f'Deleted "{t}".', fg=SUB))
                          ).pack(side="right")
                tk.Label(row, text=f'"{r["trigger"]}"', bg="#1b2130", fg=FG, font=("Segoe UI Semibold", 10),
                         anchor="w").pack(fill="x")
                tk.Label(row, text=r["actions"], bg="#1b2130", fg=SUB, font=("Segoe UI", 9), anchor="w",
                         justify="left", wraplength=400).pack(fill="x")

        r1 = self._row(form, "When I say")
        trig = entry(r1)
        trig.pack(side="left", fill="x", expand=True)
        r2 = self._row(form, "Richard should")
        acts = entry(r2)
        acts.pack(side="left", fill="x", expand=True)
        tk.Label(form, text="e.g.  When I say \"wake up\"  →  open Discord and Spotify, then tell me the weather",
                 bg=CARD, fg=SUB, font=("Segoe UI", 8), anchor="w").pack(fill="x")

        def add():
            t, a = trig.get().strip(), acts.get().strip()
            if not t or not a:
                status.config(text="Fill in both: the phrase, and what Richard should do.", fg=WARN)
                return
            replaced, r = routines.save(t, a)
            trig.delete(0, "end")
            acts.delete(0, "end")
            show()
            status.config(text=f'✓ {"Updated" if replaced else "Added"}. Say "{r["trigger"]}" to use it.', fg=OK)
        tk.Button(form, text="Add routine", relief="flat", bg=OK, fg="#10351f", font=("Segoe UI Semibold", 10),
                  padx=12, command=add).pack(anchor="w", pady=(6, 0))
        show()

        # ---- facts ("remember I live in Chicago")
        f = self._section(p, "Things Richard remembers about you",
                          "Facts you asked him to remember, and what he's learned about how you talk (when you "
                          "correct him or explain what you mean, he saves it here so he gets it right next time).")
        facts_box = tk.Frame(f, bg=CARD)
        facts_box.pack(fill="x")

        def show_facts():
            for w in facts_box.winfo_children():
                w.destroy()
            facts = storage.load("facts", [])
            if not facts:
                tk.Label(facts_box, text="Nothing yet. Say \"Richard, remember that...\"", bg=CARD, fg=SUB,
                         anchor="w").pack(fill="x")
            for i, fact in enumerate(facts):
                row = tk.Frame(facts_box, bg=CARD)
                row.pack(fill="x", pady=1)

                def drop(i=i):
                    items = storage.load("facts", [])
                    if 0 <= i < len(items):
                        items.pop(i)
                        storage.save("facts", items)
                    show_facts()
                tk.Button(row, text="Forget", relief="flat", padx=8, command=drop).pack(side="right")
                tag = {"clarification": "  (learned)", "correction": "  (learned from a correction)",
                       "spelling": "  (spelling)", "preference": "  (preference)"}.get(fact.get("kind", ""), "")
                tk.Label(row, text="• " + fact.get("fact", "") + tag, bg=CARD, fg=FG, anchor="w", justify="left",
                         wraplength=420).pack(fill="x")
        r3 = self._row(f, "Add something")
        new_fact = entry(r3)
        new_fact.pack(side="left", fill="x", expand=True, padx=(0, 6))

        def add_fact():
            text = new_fact.get().strip()
            if text:
                items = storage.load("facts", [])
                from datetime import datetime
                items.append({"fact": text, "added": datetime.now().isoformat(timespec="minutes")})
                storage.save("facts", items)
                new_fact.delete(0, "end")
                show_facts()
        tk.Button(r3, text="Add", relief="flat", padx=10, command=add_fact).pack(side="left")
        show_facts()

    # ------------------------------------------------------------------ Updates
    def _updates_tab(self, p):
        from . import updater
        s = self._section(p, "Updates", f"You have Richard {__version__}.")
        self.upd_status = tk.Label(s, text="", bg=CARD, fg=SUB, font=("Segoe UI", 10), anchor="w", justify="left",
                                   wraplength=500)
        self.upd_status.pack(fill="x", pady=4)
        btns = tk.Frame(s, bg=CARD)
        btns.pack(fill="x")
        self.check_btn = tk.Button(btns, text="Check for updates", relief="flat", bg=ACCENT, fg="white",
                                   command=self._check_updates)
        self.check_btn.pack(side="left")
        self.update_btn = tk.Button(btns, text="Update now", relief="flat", bg=OK, fg="#10351f",
                                    font=("Segoe UI Semibold", 10), command=self._do_update)
        self.notes = tk.Text(s, height=12, wrap="word", bg="#11151d", fg=FG, relief="flat", font=("Segoe UI", 9))
        auto = self.cfg.get("updates", {}).get("auto_check", True)
        self._check(s, "Check for updates automatically", "updates", "auto_check", auto, restart_needed=False)
        tk.Button(s, text="See all versions and patch notes", relief="flat",
                  command=lambda: open_url(f"https://github.com/{REPO}/releases")).pack(anchor="w", pady=(6, 0))
        if not paths.FROZEN:
            tk.Label(s, text="You're running Richard from source code, so updates come through git. "
                            "The Update button is for the installed app.", bg=CARD, fg=WARN, font=("Segoe UI", 9),
                     wraplength=500, justify="left").pack(fill="x", pady=(6, 0))
        info = updater.last_result
        if info:
            self._show_update(info)

    def _check_updates(self):
        from . import updater
        self.upd_status.config(text="Checking...", fg=SUB)
        self._bg(updater.check, self._show_update)

    def _show_update(self, res):
        from . import updater
        if isinstance(res, Exception) or res is None:
            self.upd_status.config(text="Couldn't reach GitHub. Are you online?", fg=WARN)
            return
        if not res["newer"]:
            self.upd_status.config(text=f"✓ You're up to date (latest is {res['version']}).", fg=OK)
            self.update_btn.pack_forget()
            return
        self.upd_status.config(text=f"Version {res['version']} is available!", fg=OK)
        self.notes.delete("1.0", "end")
        self.notes.insert("1.0", res.get("notes") or "No patch notes.")
        self.notes.pack(fill="x", pady=6)
        if updater.can_self_update():
            self.update_btn.pack(side="left", padx=8)

    def _do_update(self, confirm=True):
        from . import updater
        if confirm and not messagebox.askyesno("Update Richard", "Download and install the update now? "
                                               "Richard will restart.", parent=self.win):
            return
        self.update_btn.config(state="disabled", text="Downloading...")

        def done(res):
            if isinstance(res, Exception):
                self.update_btn.config(state="normal", text="Update now")
                self.upd_status.config(text=f"✗ Update failed: {res}", fg=BAD)
        self._bg(updater.download_and_install, done)

    # ------------------------------------------------------------------ About
    def _about_tab(self, p):
        s = self._section(p, f"Richard {__version__}",
                          "A free, lightweight voice assistant for your computer, with a little desktop buddy.")
        for text, action in (("GitHub page", lambda: open_url(f"https://github.com/{REPO}")),
                             ("How to get API keys", lambda: open_url(KEYS_GUIDE)),
                             ("Report a bug", lambda: open_url(f"https://github.com/{REPO}/issues/new/choose")),
                             ("Open my Richard folder (settings, memory, logs)", lambda: open_path(paths.CONFIG_DIR))):
            tk.Button(s, text=text, relief="flat", anchor="w", command=action).pack(fill="x", pady=2)
        tk.Label(s, text="Free for personal, non-commercial use (PolyForm Strict License 1.0.0). For commercial use, "
                        "email kappinchromie@gmail.com. Richard is not affiliated with Microsoft, Google, Spotify or "
                        "any AI provider.",
                 bg=CARD, fg=SUB, font=("Segoe UI", 8), wraplength=500, justify="left").pack(fill="x", pady=(8, 0))


def _in_vocabulary(word: str, cfg) -> bool:
    try:
        from . import speech_model
        return speech_model.knows(word, cfg)            # the copy Richard already uses, not a second one
    except Exception:  # noqa: BLE001
        return True                     # can't check: let them try


def _list_voices():
    import asyncio
    import edge_tts
    vs = asyncio.run(edge_tts.list_voices())
    return [f"{v['ShortName']} ({v['Gender']})" for v in vs if v["Locale"].startswith("en-")]

"""A simple window for the program: ``hunt-sim gui``, ``hunt-sim-gui``, or ``hunt-sim`` without anything.

The window only starts the command line program in another process and shows what it says, so both always give the same result.
"""
from __future__ import annotations

import json
import os
import queue
import re
import signal
import subprocess
import sys
import tempfile
import threading
import time
import traceback

from . import scenario as sc
from .gui_model import (ALL, RULES, Changes, Value, compare_arguments, describe, dot, error_text, estimate, headline, line, made_file, plain, players, progress, questions, quoted,
                        reading_arguments, replay_arguments, reproduce_arguments, rows, said, supplies_arguments, values, with_sets, write_csv)
from .gui_text import LANGUAGES, TEXT, language
from .players import WHEN

_FLAGS = getattr(subprocess, 'CREATE_NO_WINDOW', 0)
ROLES = 'knight', 'paladin', 'druid', 'sorcerer', 'monk', 'none'

# -- the program in another process ------------------------------------------------------------------------------------------

def _program() -> list[str]:
    """The command line program.  python.exe also when the window was started with pythonw.exe: what it starts must not open a console."""
    if getattr(sys, 'frozen', False):
        return [os.path.join(os.path.dirname(sys.executable), 'hunt-sim.exe' if os.name == 'nt' else 'hunt-sim')]
    d, n = os.path.split(sys.executable)
    p = os.path.join(d, n.lower().replace('pythonw', 'python'))
    return [p if n.lower().startswith('pythonw') and os.path.isfile(p) else sys.executable, '-m', 'tibia_hunt_sim']


def _typed_name() -> str:
    """The program as a person writes it in a terminal: the Windows package is not in the search path, so there it is the whole path."""
    if not getattr(sys, 'frozen', False):
        return 'hunt-sim'
    q = quoted(_program()[0])
    return f'& {q}' if os.name == 'nt' and q[0] in '"\'' else q      # PowerShell starts a program in quotation marks only with &


def _tied(p: subprocess.Popen):
    """Windows: a job object with the program and everything that it starts.  They end with the window, also when the window is killed.  None when there is none."""
    if os.name != 'nt':
        return None
    import ctypes
    from ctypes import wintypes as w
    k = ctypes.WinDLL('kernel32', use_last_error=True)
    k.CreateJobObjectW.restype, k.CreateJobObjectW.argtypes = w.HANDLE, (w.LPVOID, w.LPCWSTR)
    k.SetInformationJobObject.argtypes = w.HANDLE, ctypes.c_int, w.LPVOID, w.DWORD
    k.AssignProcessToJobObject.argtypes = w.HANDLE, w.HANDLE
    k.TerminateJobObject.argtypes = w.HANDLE, w.UINT
    k.CloseHandle.argtypes = w.HANDLE,
    limits = (ctypes.c_uint32 * (36 if ctypes.sizeof(ctypes.c_void_p) == 8 else 28))()         # JOBOBJECT_EXTENDED_LIMIT_INFORMATION
    limits[4] = 0x2000                                               # its LimitFlags: end all when the last handle is closed
    j = k.CreateJobObjectW(None, None)
    if j and k.SetInformationJobObject(j, 9, limits, ctypes.sizeof(limits)) and k.AssignProcessToJobObject(j, int(p._handle)):
        return k, j
    return None


class Job:
    """The command line program in another process.  ``lines`` gives its messages, then (exit code, what it printed)."""

    def __init__(self, args: list[str]):
        self.lines: queue.Queue = queue.Queue()
        here = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        env = {**os.environ, 'PYTHONUTF8': '1', 'PYTHONUNBUFFERED': '1', 'PYTHONSAFEPATH': '1', 'HUNT_SIM_PROGRESS': '1',
               'PYTHONPATH': os.pathsep.join(p for p in (here, os.environ.get('PYTHONPATH')) if p)}
        self.p = subprocess.Popen([*_program(), *args], stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                  text=True, encoding='utf-8', errors='replace', env=env, creationflags=_FLAGS, start_new_session=os.name != 'nt')
        self.tie = _tied(self.p)
        threading.Thread(target=self._listen, daemon=True).start()

    def _listen(self) -> None:
        out: list[str] = []
        t = threading.Thread(target=lambda: out.append(self.p.stdout.read()), daemon=True)
        t.start()
        for s in self.p.stderr:
            if s.strip():
                self.lines.put(s.rstrip())
        t.join()
        code = self.p.wait()
        if self.tie:
            (k, j), self.tie = self.tie, None
            k.CloseHandle(j)
        self.lines.put((code, ''.join(out)))

    def stop(self) -> None:
        """End the program and the processes that it started."""
        tie = self.tie
        if self.p.poll() is not None:
            return
        if tie:
            tie[0].TerminateJobObject(tie[1], 1)
        elif os.name == 'nt':
            subprocess.run(['taskkill', '/PID', str(self.p.pid), '/T', '/F'], capture_output=True, creationflags=_FLAGS)
        else:
            os.killpg(self.p.pid, signal.SIGTERM)


def show_file(path: str) -> None:
    """Open a file with the program that the system uses for it: a page opens in the browser."""
    if os.name == 'nt':
        os.startfile(path)                                           # noqa: S606
    else:
        subprocess.Popen(['open' if sys.platform == 'darwin' else 'xdg-open', path])


# -- the window --------------------------------------------------------------------------------------------------------------

PARTS = 'hunt', 'change', 'compare', 'watch', 'supplies'
GREY = {'foreground': '#666666'}
COLUMNS = {'what': 235, 'a': 80, 'b': 80, 'difference': 70, 'range': 115, 'result': 120}      # of a result, and their widths


class App:
    def __init__(self, root, lang: str | None = None):
        import tkinter as tk
        from tkinter import font, ttk
        self.tk, self.ttk, self.root = tk, ttk, root
        self.lang = lang or language()
        self.texts: list[tuple] = []                                 # (widget, key): changed when the language changes
        self.job: Job | None = None
        self.source = ''                                             # the hunt as the command line takes it: a name or a file
        self.changes: Changes | None = None
        self.report = ''                                             # what from-reading said about the scenario
        self.answer: tuple | None = None                             # (result, arguments) of the last comparison
        self.page = self.counted = ''                                # the last replay page, and the last text about supplies
        self.ask_who: tuple = ([], {})
        self.pace = 1.                                               # this computer against the estimate
        self.status: tuple = ('ready', ())
        self.active, self.tried = 'example', ''                      # the button that belongs to the hunt that is loaded, and the last file that was tried
        root.report_callback_exception = self.broken
        self.k = root.winfo_fpixels('1i') / 96                       # larger on screens with larger text
        root.minsize(self.px(900), self.px(560))
        style = ttk.Style(root)
        style.configure('Treeview', rowheight=font.nametofont('TkDefaultFont', root).metrics('linespace') + self.px(5))
        style.configure('Head.TButton', anchor='w', padding=(8, 5), font=('TkDefaultFont', 10, 'bold'))
        style.configure('Big.TLabel', font=('TkDefaultFont', 11, 'bold'))
        m = ttk.Frame(root, padding=10)
        m.pack(fill='both', expand=True)
        m.columnconfigure(1, weight=1)
        m.rowconfigure(0, weight=1)
        left = self._scrolled(m)
        self.right = ttk.Frame(m, padding=(12, 0, 0, 0))
        self.right.grid(row=0, column=1, sticky='nsew')
        self.heads, self.left, self.views = {}, {}, {}
        for k in PARTS:
            b = self.heads[k] = self._keyed(ttk.Button(left, style='Head.TButton', command=lambda k=k: self.show(k)), k)
            b.pack(fill='x', pady=(0, 3))
            f = self.left[k] = ttk.Frame(left, padding=(8, 4, 4, 10))
            f.columnconfigure(0, weight=1)
            v = self.views[k] = ttk.Frame(self.right)
            getattr(self, f'_{k}')(f, v)
        f = ttk.Frame(m)
        f.grid(row=1, column=0, columnspan=2, sticky='ew', pady=(8, 0))
        f.columnconfigure(0, weight=1)
        self.bar = ttk.Progressbar(f, maximum=1.)
        self.bar.grid(row=0, column=0, sticky='ew')
        self.b_stop = self._keyed(ttk.Button(f, command=self.stop, state='disabled'), 'stop')
        self.b_stop.grid(row=0, column=1, padx=8)
        self.c_lang = ttk.Combobox(f, values=list(LANGUAGES.values()), state='readonly', width=10)
        self.c_lang.set(LANGUAGES[self.lang])
        self.c_lang.bind('<<ComboboxSelected>>', lambda _: self.set_language(list(LANGUAGES)[self.c_lang.current()]))
        self.c_lang.grid(row=0, column=2)
        self.l_status = ttk.Label(f, wraplength=self.px(850))
        self.l_status.grid(row=1, column=0, columnspan=3, sticky='w', pady=(4, 0))
        root.bind('<Configure>', lambda e: e.widget is root and self.l_status.configure(wraplength=max(300, e.width - 40)))
        root.protocol('WM_DELETE_WINDOW', self.close)
        self.part = 'hunt'
        self.load('party-circuit')
        self.set_language(self.lang)
        self.show('hunt')

    # -- building

    def px(self, n: float) -> int:
        return round(n * self.k)

    def _keyed(self, w, key: str):
        self.texts.append((w, key))
        return w

    def _scrolled(self, m):
        """A column with a scroll bar, for small screens."""
        tk, ttk = self.tk, self.ttk
        f = ttk.Frame(m)
        f.grid(row=0, column=0, sticky='ns')
        c = self.column = tk.Canvas(f, width=self.px(450), highlightthickness=0, background=ttk.Style(self.root).lookup('TFrame', 'background') or '#f0f0f0')
        s = ttk.Scrollbar(f, command=c.yview)
        c.configure(yscrollcommand=s.set)
        s.pack(side='right', fill='y')
        c.pack(side='left', fill='both', expand=True)
        inside = ttk.Frame(c)
        i = c.create_window(0, 0, window=inside, anchor='nw')
        inside.bind('<Configure>', lambda _: c.configure(scrollregion=(0, 0, 1, inside.winfo_reqheight())))
        c.bind('<Configure>', lambda e: c.itemconfigure(i, width=e.width))

        def turn(e):
            if str(e.widget).startswith(str(c)) and inside.winfo_reqheight() > c.winfo_height():
                c.yview_scroll(-1 if getattr(e, 'num', 0) == 4 or e.delta > 0 else 1, 'units')
        for w in ('<MouseWheel>', '<Button-4>', '<Button-5>'):
            self.root.bind_all(w, turn)
        for w in ('TCombobox', 'TSpinbox'):                          # the wheel over a field would change its value by accident
            for e in ('<MouseWheel>', '<Button-4>', '<Button-5>'):
                self.root.unbind_class(w, e)
        return inside

    def _text(self, parent, height: int = 8):
        w = self.tk.Text(parent, wrap='none', height=height, width=40, relief='flat', state='disabled', font='TkDefaultFont', padx=6, pady=4)
        w.tag_configure('table', font='TkFixedFont')
        f, g = self.ttk.Scrollbar(parent, command=w.yview), self.ttk.Scrollbar(parent, orient='horizontal', command=w.xview)

        def across(a, b):                                            # this bar is only there when a line is too long
            g.set(a, b)
            g.pack(side='bottom', fill='x', before=w) if float(b) - float(a) < 1 else g.pack_forget()
        w.configure(yscrollcommand=f.set, xscrollcommand=across)
        f.pack(side='right', fill='y')
        w.pack(side='left', fill='both', expand=True)
        return w

    def _write(self, w, text: str) -> None:
        """Sentences are folded at the border, the lines of a table (two spaces between words) are not."""
        w.configure(state='normal')
        w.delete('1.0', 'end')
        for t in text.splitlines(True):
            n = len(t) - len(t.lstrip(' '))
            w.tag_configure(f'text{n}', wrap='word', lmargin2=self.px(5 * n))
            w.insert('end', t, 'table' if re.search(r'\S {2,}\S', t) else f'text{n}')
        w.configure(state='disabled')

    def _field(self, f, key: str, var, row: int, low=0, high=1000, step=1, **k):
        """A name and a number."""
        self._keyed(self.ttk.Label(f, wraplength=self.px(300)), key).grid(row=row, column=0, sticky='w', pady=2)
        w = self.ttk.Spinbox(f, from_=low, to=high, increment=step, textvariable=var, width=8, **k)
        w.grid(row=row, column=1, sticky='e')
        return w

    def _file(self, f, var, kinds: str, pattern: str, row: int, many: bool = False):
        """A field for a file with a button.  ``kinds`` empty: a folder."""
        g = self.ttk.Frame(f)
        g.grid(row=row, column=0, columnspan=2, sticky='ew', pady=2)
        e = self.ttk.Entry(g, textvariable=var)
        e.pack(side='left', fill='x', expand=True)
        if var is self.v_file:
            e.bind('<Return>', lambda _: self.typed(True))
            e.bind('<FocusOut>', lambda _: self.typed())

        def choose():
            from tkinter import filedialog
            what = [(self.tr[kinds], pattern), (self.tr['all_files'], '*')] if kinds else None
            p = filedialog.askdirectory(mustexist=True) if not kinds else filedialog.askopenfilenames(filetypes=what) if many else filedialog.askopenfilename(filetypes=what)
            if p:
                var.set('; '.join(map(os.path.normpath, p)) if many else os.path.normpath(p))
                return True
        b = self._keyed(self.ttk.Button(g), 'choose')
        b.configure(command=choose)
        b.pack(side='left', padx=(6, 0))
        return choose, b

    def _hunt(self, f, v) -> None:
        tk, ttk = self.tk, self.ttk
        self.v_kind = tk.StringVar(value='example')
        self.v_file, self.v_reading, self.v_folder, self.v_leader, self.v_from = (tk.StringVar() for _ in range(5))
        self.v_fit = tk.BooleanVar(value=True)
        for i, k in enumerate(('example', 'file', 'reading', 'folder')):
            self._keyed(ttk.Radiobutton(f, variable=self.v_kind, value=k, command=self.kind), k).grid(row=3 * i, column=0, columnspan=2, sticky='w', pady=(6 * (i > 0), 0))
        self.c_example = ttk.Combobox(f, state='readonly', width=30)
        self.c_example.grid(row=1, column=0, columnspan=2, sticky='w', padx=(20, 0), pady=2)
        self.c_example.bind('<<ComboboxSelected>>', lambda _: (self.v_kind.set('example'), self.kind()))
        choose, b = self._file(f, self.v_file, 'json_files', '*.json', 4)
        b.configure(command=lambda: choose() and (self.v_kind.set('file'), self.kind()))
        choose2, b = self._file(f, self.v_reading, 'reading_files', '*.jsonl', 7)
        b.configure(command=lambda: choose2() and (self.v_kind.set('reading'), self.forget_who()))
        self._keyed(ttk.Label(f, wraplength=self.px(430), **GREY), 'reading_help').grid(row=8, column=0, columnspan=2, sticky='w')
        choose3, b = self._file(f, self.v_folder, '', '', 10)
        b.configure(command=lambda: choose3() and (self.v_kind.set('folder'), self.forget_who()))
        self._keyed(ttk.Label(f, wraplength=self.px(430), **GREY), 'folder_help').grid(row=11, column=0, columnspan=2, sticky='w')
        self._keyed(ttk.Checkbutton(f, variable=self.v_fit), 'fit').grid(row=12, column=0, columnspan=2, sticky='w', pady=2)
        self.f_who = ttk.Frame(f)
        self.f_who.grid(row=13, column=0, columnspan=2, sticky='ew')
        g = ttk.Frame(f)
        g.grid(row=14, column=0, columnspan=2, sticky='w', pady=(4, 0))
        self.b_make = self._keyed(ttk.Button(g, command=self.make), 'make')
        self.b_reproduce = self._keyed(ttk.Button(g, command=self.reproduce), 'reproduce')
        self.b_make.pack(side='left', padx=(0, 8))
        self.b_reproduce.pack(side='left', padx=(0, 8))
        self._keyed(ttk.Label(g), 'from_at').pack(side='left')
        ttk.Entry(g, textvariable=self.v_from, width=7).pack(side='left', padx=4)
        self._keyed(ttk.Label(f, wraplength=self.px(430), **GREY), 'reproduce_help').grid(row=15, column=0, columnspan=2, sticky='w')
        self.v_reading.trace_add('write', lambda *_: self.forget_who())      # another video has other players
        self.w_map = tk.Canvas(v, background='#20242a', highlightthickness=0, height=self.px(300))
        self.w_map.pack(side='bottom', fill='both', expand=True)
        self.w_map.bind('<Configure>', lambda _: self.draw_map())
        self._keyed(ttk.Label(v, **GREY), 'd_map').pack(side='bottom', anchor='w', pady=2)
        g = ttk.Frame(v)
        g.pack(side='top', fill='both', expand=True)
        self.w_hunt = self._text(g, height=9)

    def _change(self, f, v) -> None:
        ttk = self.ttk
        self.f_all, self.f_own = ttk.Frame(f), ttk.Frame(f)
        self.f_all.grid(row=0, column=0, sticky='ew')
        g = ttk.Frame(f)
        g.grid(row=1, column=0, sticky='w', pady=(8, 2))
        self._keyed(ttk.Label(g), 'player').pack(side='left')
        self.c_player = ttk.Combobox(g, state='readonly', width=16)
        self.c_player.pack(side='left', padx=8)
        self.c_player.bind('<<ComboboxSelected>>', lambda _: self.fill_player())
        self.f_own.grid(row=2, column=0, sticky='ew')
        self._keyed(ttk.Label(f, wraplength=self.px(430)), 'spells').grid(row=3, column=0, sticky='w', pady=(8, 2))
        self.t_spells = ttk.Treeview(f, columns=('spell', 'from', 'when'), show='headings', height=5, selectmode='browse')
        for c, w in (('spell', 210), ('from', 80), ('when', 90)):
            self.t_spells.column(c, width=self.px(w), anchor='w' if c != 'from' else 'center')
        self.t_spells.grid(row=4, column=0, sticky='ew')
        self.t_spells.bind('<<TreeviewSelect>>', lambda _: self.spell_chosen())
        g = ttk.Frame(f)
        g.grid(row=5, column=0, sticky='ew', pady=3)
        for k, by in (('up', -1), ('down', 1)):
            self._keyed(ttk.Button(g, width=7, command=lambda by=by: self.spell_moved(by)), k).pack(side='left', padx=(0, 4))
        self._keyed(ttk.Label(g), 's_least').pack(side='left', padx=(6, 4))
        self.v_least, self.v_when = self.tk.StringVar(), self.tk.StringVar()
        ttk.Spinbox(g, from_=1, to=30, textvariable=self.v_least, width=4, command=self.spell_changed).pack(side='left')
        self.c_when = ttk.Combobox(g, values=[self.tr[k] for k in WHEN], state='readonly', width=9)
        self.c_when.pack(side='left', padx=(6, 0))
        self.c_when.bind('<<ComboboxSelected>>', lambda _: self.spell_changed())
        self.v_least.trace_add('write', lambda *_: self.spell_changed())
        g = ttk.Frame(f)
        g.grid(row=6, column=0, sticky='ew', pady=(8, 0))
        self._keyed(ttk.Label(g), 'other').pack(side='left')
        self.v_other = self.tk.StringVar()
        self.v_other.trace_add('write', lambda *_: self.other_changed())
        e = ttk.Entry(g, textvariable=self.v_other)
        e.pack(side='left', fill='x', expand=True, padx=(8, 0))
        e.bind('<FocusIn>', lambda _: self.explain('h_other'))
        self.t_spells.bind('<FocusIn>', lambda _: self.explain('h_spells'))
        self._keyed(ttk.Button(f, command=self.reset), 'reset').grid(row=7, column=0, sticky='w', pady=(8, 0))
        self.l_help = ttk.Label(v, justify='left')
        self.l_help.pack(anchor='w', fill='x', pady=(2, 10))
        v.bind('<Configure>', lambda e: self.l_help.configure(wraplength=max(200, e.width - 10)))
        g = ttk.Frame(v)
        g.pack(fill='both', expand=True)
        self.w_changes = self._text(g)
        self.help_of: Value | str = 'h_click'

    def _compare(self, f, v) -> None:
        tk, ttk = self.tk, self.ttk
        cpu = os.cpu_count() or 2
        self.v_runs, self.v_minutes, self.v_jobs = tk.StringVar(value='20'), tk.StringVar(value='30'), tk.StringVar(value=str(max(1, min(4, cpu // 2))))
        self.v_fresh = tk.BooleanVar()
        self.l_a = ttk.Label(f, wraplength=self.px(430))
        self.l_a.grid(row=0, column=0, columnspan=2, sticky='w')
        self.l_b = ttk.Label(f)
        self.l_b.grid(row=1, column=0, columnspan=2, sticky='w', pady=(0, 6))
        self._field(f, 'runs', self.v_runs, 2, 2, 500, 5)
        self._field(f, 'minutes', self.v_minutes, 3, 1, 600, 5)
        self._field(f, 'jobs', self.v_jobs, 4, 1, cpu)
        self._keyed(ttk.Checkbutton(f, variable=self.v_fresh), 'fresh').grid(row=5, column=0, columnspan=2, sticky='w', pady=2)
        self.l_takes = ttk.Label(f, **GREY)
        self.l_takes.grid(row=6, column=0, columnspan=2, sticky='w', pady=2)
        self.b_start = self._keyed(ttk.Button(f, command=self.compare), 'start')
        self.b_start.grid(row=7, column=0, sticky='w', pady=(4, 0))
        for q in (self.v_runs, self.v_minutes, self.v_jobs):
            q.trace_add('write', lambda *_: self.show_time())
        self.l_head = ttk.Label(v, style='Big.TLabel', wraplength=self.px(600), justify='left')
        self.l_head.pack(anchor='w', pady=(0, 4))
        self.l_what = ttk.Label(v, wraplength=self.px(600), justify='left')
        self.l_what.pack(anchor='w', pady=(0, 8))
        self.f_table = ttk.Frame(v)
        self.t_result = ttk.Treeview(self.f_table, columns=tuple(COLUMNS), show='headings', height=12, selectmode='none')
        for c, w in COLUMNS.items():
            self.t_result.column(c, width=self.px(w), minwidth=20, anchor='w' if c in ('what', 'result') else 'e')
        self.t_result.pack(fill='x')
        self.t_result.tag_configure('better', foreground='#1a7f37')
        self.t_result.tag_configure('worse', foreground='#b42318')
        self.l_note = ttk.Label(self.f_table, wraplength=self.px(600), justify='left', **GREY)
        self.l_note.pack(anchor='w', pady=8)
        g = ttk.Frame(self.f_table)
        g.pack(anchor='w')
        self._keyed(ttk.Button(g, command=self.save), 'save').pack(side='left')
        self._keyed(ttk.Button(g, command=self.copy), 'copy').pack(side='left', padx=8)
        v.bind('<Configure>', lambda e: self.fit(e.width))

    def fit(self, width: int) -> None:
        """The result uses the width that is there."""
        for w in (self.l_head, self.l_what, self.l_note):
            w.configure(wraplength=max(200, width - 10))
        for c, w in COLUMNS.items():
            self.t_result.column(c, width=max(20, (width - 6) * w // sum(COLUMNS.values())))

    def _watch(self, f, v) -> None:
        tk, ttk = self.tk, self.ttk
        self.v_which, self.v_world, self.v_length = tk.StringVar(value='A'), tk.StringVar(value='1'), tk.StringVar(value='3')
        self._keyed(ttk.Label(f), 'which').grid(row=0, column=0, sticky='w')
        g = ttk.Frame(f)
        g.grid(row=0, column=1, sticky='e')
        for k in 'AB':
            ttk.Radiobutton(g, text=k, value=k, variable=self.v_which).pack(side='left', padx=(8, 0))
        self._field(f, 'world', self.v_world, 1, 1, 100000)
        self._field(f, 'length', self.v_length, 2, 1, 30)
        g = ttk.Frame(f)
        g.grid(row=3, column=0, columnspan=2, sticky='w', pady=(6, 0))
        self.b_play = self._keyed(ttk.Button(g, command=self.watch), 'play')
        self.b_play.pack(side='left')
        self.b_again = self._keyed(ttk.Button(g, command=lambda: show_file(self.page), state='disabled'), 'again')
        self.b_again.pack(side='left', padx=8)
        self.w_watch = self._text(v)

    def _supplies(self, f, v) -> None:
        tk, ttk = self.tk, self.ttk
        self.v_laps, self.v_want, self.v_have = tk.StringVar(), tk.StringVar(value='10'), tk.StringVar()
        self._keyed(ttk.Label(f), 'laps_file').grid(row=0, column=0, columnspan=2, sticky='w')
        self._file(f, self.v_laps, 'lap_files', '*.csv *.jsonl', 1, many=True)
        self._field(f, 'want', self.v_want, 2, 1, 1000)
        self._keyed(ttk.Label(f), 'have').grid(row=3, column=0, sticky='w', pady=(6, 0))
        ttk.Entry(f, textvariable=self.v_have).grid(row=4, column=0, columnspan=2, sticky='ew', pady=2)
        self._keyed(ttk.Label(f, wraplength=self.px(430), **GREY), 'have_help').grid(row=5, column=0, columnspan=2, sticky='w')
        self.v_more = tk.StringVar()
        self._keyed(ttk.Label(f), 'more').grid(row=6, column=0, sticky='w', pady=(6, 0))
        ttk.Entry(f, textvariable=self.v_more).grid(row=7, column=0, columnspan=2, sticky='ew', pady=2)
        self._keyed(ttk.Label(f, wraplength=self.px(430), **GREY), 'more_help').grid(row=8, column=0, columnspan=2, sticky='w')
        self.b_count = self._keyed(ttk.Button(f, command=self.supplies), 'count')
        self.b_count.grid(row=9, column=0, sticky='w', pady=(6, 0))
        self.w_supplies = self._text(v)

    # -- texts

    @property
    def tr(self) -> dict:
        return TEXT[self.lang]

    def set_language(self, lang: str) -> None:
        self.lang = lang
        self.root.title(self.tr['title'])
        for w, k in self.texts:
            w.configure(text=self.tr[k])
        i = self.c_example.current()
        self.c_example.configure(values=[self.tr[k] for k in sc.names()])
        self.c_example.current(max(0, i))
        self.c_when.configure(values=[self.tr[k] for k in WHEN])
        for c, k in (('spell', 's_spell'), ('from', 's_from'), ('when', 's_when')):
            self.t_spells.heading(c, text=self.tr[k])
        for c, k in (('what', 't_what'), ('a', 't_a'), ('b', 't_b'), ('difference', 't_diff'), ('range', 't_range'), ('result', 't_result')):
            self.t_result.heading(c, text=self.tr[k])
        self.c_lang.set(LANGUAGES[lang])
        self.explain(self.help_of)
        self.say(*self.status)
        self.ask_again()
        self.fill()
        self.show_answer()
        self._write(self.w_watch, self.tr['watch_done'].format(self.page) if self.page else self.tr['watch_empty'])
        self._write(self.w_supplies, self.counted or self.tr['supplies_empty'])

    def say(self, key: str, values: tuple = ()) -> None:
        self.status = key, values
        t = self.shown(key, values)
        left = ' ' + self.tr['left'].format(self.long(t[2])) if key == 'runs_done' and len(t) > 2 else ''
        self.l_status.configure(text=self.tr[key].format(*t) + left)

    def shown(self, key: str, values) -> list:
        """The values of a message as the person reads them: names, messages and numbers in the language of the window."""
        return [v.name(self.tr) if isinstance(v, Value) else said(v, self.lang) if key in ('failed', 'bad_change') else
                self.point(v) if key == 'bad_whole' and v.replace('.', '', 1).isdigit() else v for v in values]

    def broken(self, kind, e, trace) -> None:
        """An error in a click: a wrong field becomes its message, every other error one sentence.  The window has no terminal, so nobody would see it otherwise."""
        if isinstance(e, ValueError) and len(e.args) > 1 and e.args[0] in self.tr:
            return self.say(e.args[0], e.args[1:])
        if sys.stderr:
            traceback.print_exception(kind, e, trace)
        self.say('failed', (f'{kind.__name__}: {e}',))

    def point(self, t: str) -> str:
        """A number with the decimal mark of the language."""
        return t.replace('.', self.tr['point'])

    def long(self, seconds: float) -> str:
        return self.tr['under'] if seconds < 50 else self.tr['around'].format(max(1, round(seconds / 60)))

    def show(self, part: str) -> None:
        """Open one of the five parts."""
        if self.part == 'hunt':
            self.typed()                                             # a click on a button does not take the focus from the field
        self.part = part
        for k in PARTS:
            self.left[k].pack_forget()
            self.views[k].pack_forget()
        self.left[part].pack(fill='x', after=self.heads[part])
        self.views[part].pack(fill='both', expand=True)
        self.column.yview_moveto(0)
        self.show_changes()

    # -- 1 the hunt

    def load(self, source: str, report: str = '') -> bool:
        try:
            s = sc.load(source)
        except (ValueError, OSError) as e:
            self.say('failed', (str(e).splitlines()[0],))
            return False
        self.source, self.changes, self.report = source, Changes(s), report
        self.active = self.v_kind.get()
        self.answer = None
        self.c_player.configure(values=players(s))
        self.c_player.current(next((i for i, p in enumerate(players(s)) if p != s['leader']['who']), 0))
        self.v_other.set('')
        self.fill()
        self.show_answer()
        self.say('loaded', (s['name'],))
        return True

    def kind(self) -> None:
        """Another example or file was chosen."""
        k = self.v_kind.get()
        p = self.v_file.get().strip().strip('"')
        if k == 'example':
            self.load(sc.names()[self.c_example.current()])
        elif k == 'file' and p:
            self.tried = p
            if not self.load(p):
                self.v_kind.set(self.active)                         # the hunt from before is still the one of all parts

    def typed(self, again: bool = False) -> None:
        """The name of a scenario file was written or pasted: take it.  ``again``: also when it was tried before."""
        p = self.v_file.get().strip().strip('"')
        if p and (again or p != self.tried):
            self.v_kind.set('file')
            self.kind()

    def hunt_name(self) -> str:
        return self.tr[self.source] if self.source in sc.names() else os.path.basename(self.source)

    def fill(self) -> None:
        """Show the hunt that was loaded."""
        if not self.changes:
            return
        s = self.changes.s
        self._write(self.w_hunt, f"{self.tr['report_language']}\n\n{self.report}" if self.report else describe(s, self.tr, self.lang))
        self.rows_of(self.f_all, values(s, ALL, self.changes.rule()))
        self.fill_player()
        self.draw_map()

    def draw_map(self) -> None:
        c, R = self.w_map, self.changes.s['map']['rows']
        w, h, n = c.winfo_width(), c.winfo_height(), max(map(len, R))
        c.delete('all')
        z = min((w - 8) // n, (h - 8) // len(R))
        if z < 1:
            z = 1 if w > 50 and h > 50 else 0
        if not z:
            return
        color = lambda q: '#20242a' if q in '# ' else '#7d8794' if q == '*' else '#4a525e'
        p = self.tk.PhotoImage(width=n, height=len(R), master=c)
        p.put(' '.join('{' + ' '.join(map(color, r.ljust(n))) + '}' for r in R))
        self.picture = p.zoom(z)
        x, y = max(0, (w - n * z) // 2), max(0, (h - len(R) * z) // 2)
        c.create_image(x, y, image=self.picture, anchor='nw')
        for j, r in enumerate(R):
            for i, q in enumerate(r):
                if q.isalpha():
                    c.create_text(x + (i + .5) * z, y + (j + .5) * z, text=q, fill='#ffd166', font=('TkDefaultFont', 11, 'bold'))

    def forget_who(self) -> None:
        self.ask_who = [], {}
        self.v_leader.set('')
        self.ask_again()

    def ask_again(self) -> None:
        """The questions about the players of a video, when the program could not answer them."""
        ttk, (lead, roles) = self.ttk, self.ask_who
        old = getattr(self, 'v_roles', {})
        self.v_roles = {n: old.get(n) or self.tk.StringVar() for n in roles}
        for w in self.f_who.winfo_children():
            w.destroy()
        self.f_who.configure(height=1)                               # an empty frame keeps its old height without this
        if lead:
            ttk.Label(self.f_who, text=self.tr['leads']).grid(row=0, column=0, sticky='w', pady=2)
            ttk.Combobox(self.f_who, values=lead, textvariable=self.v_leader, state='readonly', width=12).grid(row=0, column=1, sticky='w', padx=8)
        if roles:
            ttk.Label(self.f_who, text=self.tr['ask_role'], wraplength=self.px(430)).grid(row=1, column=0, columnspan=2, sticky='w', pady=(4, 2))
        for i, (n, where) in enumerate(roles.items(), 2):
            ttk.Label(self.f_who, text=self.tr['usually'].format(n, said(where, self.lang)) if where else n, wraplength=self.px(300)).grid(row=i, column=0, sticky='w')
            c = ttk.Combobox(self.f_who, values=[self.tr['none'] if r == 'none' else r for r in ROLES], state='readonly', width=12)
            if self.v_roles[n].get():
                c.current(ROLES.index(self.v_roles[n].get()))
            c.bind('<<ComboboxSelected>>', lambda _, c=c, n=n: self.v_roles[n].set(ROLES[c.current()]))
            c.grid(row=i, column=1, sticky='w', padx=8, pady=1)

    def recorded(self) -> str | None:
        """The recorded hunt that was chosen, a file or a folder; None after a message."""
        folder = self.v_kind.get() == 'folder' or not self.v_reading.get().strip() and bool(self.v_folder.get().strip())
        p = os.path.normpath((self.v_folder if folder else self.v_reading).get().strip().strip('"') or '.')
        if p == '.' or not (os.path.isdir if folder else os.path.isfile)(p):
            self.say(*(('no_folder' if folder else 'no_file', (p,)) if p != '.' else ('no_reading', ())))
            return None
        self.v_kind.set('folder' if folder else 'reading')
        return p

    def known(self) -> dict[str, str]:
        """The vocations that were answered; the program asks again for the others."""
        return {n: v.get() for n, v in self.v_roles.items() if v.get()}

    def make(self) -> None:
        """A scenario from a recorded hunt."""
        from tkinter import messagebox
        if not (p := self.recorded()):
            return
        to = made_file(p)
        there = [q for q in (to, os.path.splitext(to)[0] + '.txt') if os.path.exists(q)]
        if there and not messagebox.askyesno(self.tr['title'], self.tr['replace'].format('\n'.join(there))):
            return
        self.made = to
        self.launch('make', reading_arguments(p, to, self.known(), self.v_leader.get(), self.v_fit.get(), self.whole(self.v_jobs, 'jobs', 1, 999), bool(there)))

    def reproduce(self) -> None:
        """The recorded hunt and a simulated one on one page.  The scenario that was made from this hunt is used again, so this is fast after "make"."""
        if not (p := self.recorded()):
            return
        start = self.v_from.get().strip()
        if start and not re.fullmatch(r'(\d+:)?\d+:[0-5]\d', start):
            return self.say('bad_time', (start,))
        made, page = made_file(p), os.path.join(tempfile.gettempdir(), f'hunt-sim-reproduce-{os.getpid()}.html')
        self.launch('reproduce', reproduce_arguments(p, page, self.known(), self.v_leader.get(), self.v_fit.get(), self.whole(self.v_jobs, 'jobs', 1, 999), start,
                                                     made if self.source == made and os.path.isfile(made) else ''))
        self.next_page = page

    # -- 2 what to change

    def rows_of(self, f, V: list[Value]) -> None:
        """One line per value: its name, the value of now, the new one, and back."""
        ttk = self.ttk
        for w in f.winfo_children():
            w.destroy()
        f.columnconfigure(0, weight=1)
        for c, k in ((1, 'now'), (2, 'new')):
            ttk.Label(f, text=self.tr[k], **GREY).grid(row=0, column=c, padx=4)
        for i, v in zip(range(1, 2 * len(V), 2), V):
            word = v.kind == 'word'                                  # a list of words gets a line of its own: beside the name it would cut off the other names
            ttk.Label(f, text=v.name(self.tr), wraplength=self.px(250)).grid(row=i, column=0, columnspan=1 + 3 * word, sticky='w', pady=1)
            if not word:
                ttk.Label(f, text=self.point(v.shown()), **GREY).grid(row=i, column=1, padx=4)
            q = self.tk.StringVar(value=self.changes.text.get(v.path, v.shown()) if word else self.point(self.changes.text.get(v.path, v.shown())))
            if word:
                w = ttk.Combobox(f, values=[self.tr[k] for k in RULES], state='readonly', width=30)
                w.current(list(RULES).index(q.get()))
                w.bind('<<ComboboxSelected>>', lambda _, v=v, w=w: (self.changed(v, list(RULES)[w.current()]), self.rows_of(f, values(self.changes.s, ALL, self.changes.rule())),
                                                                    self.explain(v)))
                w.grid(row=i + 1, column=0, columnspan=3, sticky='e', pady=(0, 2))
            else:
                w = ttk.Spinbox(f, from_=v.low, to=v.high, increment=v.step, textvariable=q, width=8)
                w.grid(row=i, column=2, padx=(4, 0))
                for e, by in (('<<Increment>>', 1), ('<<Decrement>>', -1)):
                    w.bind(e, lambda _, v=v, q=q, by=by: self.step(v, q, by))
                q.trace_add('write', lambda *_, v=v, q=q: self.changed(v, q.get()))
            w.bind('<FocusIn>', lambda _, v=v: self.explain(v))
            w.keep = q                                               # a variable without a reference would lose its value
            back = (lambda q=q, v=v: q.set(self.point(v.shown()))) if not word else lambda v=v, f=f: (self.changed(v, v.now), self.rows_of(f, values(self.changes.s, ALL)))
            ttk.Button(f, text='↺', width=3, command=back).grid(row=i + word, column=3, padx=(4, 0))

    def step(self, v: Value, q, by: int) -> str:
        """The arrows of a field.  The ones of the toolkit do not know a decimal comma."""
        try:
            n = min(v.high, max(v.low, float(dot(q.get(), self.lang)) + by * v.step))
        except ValueError:
            n = v.low
        q.set(self.point(plain(n)))
        return 'break'

    def explain(self, v: Value | str) -> None:
        self.help_of = v
        self.l_help.configure(text=self.tr[v] if isinstance(v, str) else f'{v.name(self.tr)}\n{v.help(self.tr)}')

    def changed(self, v: Value, text: str) -> None:
        text = text if v.kind == 'word' else dot(text, self.lang)
        if text == v.shown():
            self.changes.text.pop(v.path, None)
        else:
            self.changes.text[v.path] = text
        self.show_changes()

    def other_changed(self) -> None:
        if self.changes:
            self.changes.other = self.v_other.get()
            self.show_changes()

    def fill_player(self) -> None:
        self.rows_of(self.f_own, values(self.changes.s, self.c_player.get()))
        self.fill_spells(0)

    def fill_spells(self, at: int) -> None:
        t, A = self.t_spells, self.changes.attack[self.c_player.get()]
        t.delete(*t.get_children())
        t.configure(height=min(9, max(2, len(A))))
        for i, a in enumerate(A):
            t.insert('', 'end', iid=str(i), values=(a['spell'], a['min_targets'], self.tr[a['when']]))
        if A:
            t.selection_set(str(at))
            self.spell_chosen()                                      # the event of the list comes later
        self.show_changes()

    def chosen(self) -> int | None:
        return int(q[0]) if (q := self.t_spells.selection()) else None

    filling = False

    def spell_chosen(self) -> None:
        if (i := self.chosen()) is not None:
            a = self.changes.attack[self.c_player.get()][i]
            self.filling = True
            self.v_least.set(str(a['min_targets']))
            self.c_when.current(WHEN.index(a['when']))
            self.filling = False

    def spell_moved(self, by: int) -> None:
        if (i := self.chosen()) is not None:
            self.fill_spells(self.changes.move(self.c_player.get(), i, by))

    def spell_changed(self) -> None:
        i = self.chosen()
        if self.filling or i is None:
            return
        a, n = self.changes.attack[self.c_player.get()][i], self.v_least.get().strip()
        if n.isdigit() and 1 <= int(n) <= 100:
            a['min_targets'] = int(n)
        wrong = n and str(a['min_targets']) != n.lstrip('0')
        a['when'] = WHEN[self.c_when.current()]
        self.t_spells.item(str(i), values=(a['spell'], a['min_targets'], self.tr[a['when']]))
        self.show_changes()
        if wrong:
            self.say(*(('bad_range', (self.tr['s_least'], 1, 100)) if n.isdigit() else ('bad_whole', (self.tr['s_least'], n))))

    def reset(self) -> None:
        self.changes = Changes(self.changes.s)
        self.v_other.set('')
        self.fill()
        self.show_changes()

    def sets(self) -> list[str] | None:
        """The changes of variant B, or None after a message when a field is wrong."""
        try:
            return self.changes.check()
        except ValueError as e:
            key, *v = e.args
            self.say(key, tuple(t.splitlines()[0] if isinstance(t, str) and t else t for t in v))
            return None

    def show_changes(self) -> None:
        """The right side of part 2, and the lines of part 3 that depend on it."""
        if not self.changes or self.root.tk.call('winfo', 'exists', self.w_changes) != 1:
            return
        tr = self.tr
        try:
            W, c = self.changes.words(tr), self.changes.check()
            t = '\n'.join([tr['changes'], '', *(f'• {w}' for w in W), '', tr['c_same_line'], '', line(['compare', self.source, *with_sets(c)], _typed_name())]) if c else tr['no_changes']
            if self.status[0].startswith('bad_'):
                self.say('ready')
        except ValueError as e:
            key, *v = e.args
            W, t = [], tr[key].format(*self.shown(key, v))
        self._write(self.w_changes, t)
        self.l_a.configure(text=tr['a_is'].format(self.hunt_name()))
        self.l_b.configure(text=tr['b_is'].format(len(W)))
        self.show_time()

    # -- 3 compare

    def whole(self, var, key: str, low: int, high: int) -> int:
        """A whole number of a field.  ValueError as in ``Value.change``."""
        t = dot(var.get(), self.lang)
        if not t.isdigit():
            raise ValueError('bad_whole', self.tr[key], var.get().strip())
        if not low <= int(t) <= high:
            raise ValueError('bad_range', self.tr[key], low, high)
        return int(t)

    def how_much(self) -> tuple[int, int, int]:
        return self.whole(self.v_runs, 'runs', 1, 100000), self.whole(self.v_minutes, 'minutes', 1, 100000), self.whole(self.v_jobs, 'jobs', 1, 999)

    def show_time(self) -> None:
        try:
            t = self.tr['takes'].format(self.long(self.pace * estimate(self.changes.s, *self.how_much())))
        except ValueError:
            t = ''
        self.l_takes.configure(text=t)

    def guarded(self, f) -> None:
        """Run ``f``; a wrong field becomes a message."""
        try:
            f()
        except ValueError as e:
            self.say(e.args[0], e.args[1:])

    def compare(self) -> None:
        def go():
            q, c = self.how_much(), self.sets()
            if c is None:
                return
            if not c:
                return self.say('same')
            self.expected = estimate(self.changes.s, *q)
            self.asked = compare_arguments(self.source, c, *q, self.v_fresh.get())
            self.meant = {k: self.changes.words(TEXT[k]) for k in LANGUAGES}
            self.launch('compare', [*self.asked, '--json'])
        self.guarded(go)

    def show_answer(self) -> None:
        tr = self.tr
        self.t_result.delete(*self.t_result.get_children())
        if not self.answer:
            self.f_table.pack_forget()
            self.l_what.configure(text='')
            return self.l_head.configure(text=tr['compare_empty'], style='TLabel')
        r = self.answer[0]
        self.l_head.configure(text=headline(r, self.lang, sc.with_changes(self.changes.s, r['sets'])), style='Big.TLabel')
        self.l_what.configure(text=tr['compared'].format(self.hunt_name(), plain(len(r['seeds'])), plain(r['minutes']), ';  '.join(self.answer[2][self.lang])))
        T = rows(r, self.lang)
        for q in T:
            self.t_result.insert('', 'end', values=[q[k] for k in COLUMNS], tags=(q['verdict'],))
        self.t_result.configure(height=len(T))
        bad = r['failed']
        self.l_note.configure(text=tr['compare_note'] + ('\n' + tr['failed_runs'].format(len(bad), bad[0]['error']) if bad else ''))
        self.f_table.pack(fill='both', expand=True)

    def save(self) -> None:
        from tkinter import filedialog
        p = filedialog.asksaveasfilename(defaultextension='.csv', filetypes=[(self.tr['csv_files'], '*.csv')], initialfile='comparison.csv')
        if p:
            try:
                write_csv(self.answer[0], p, self.lang)
                self.say('saved', (os.path.normpath(p),))
            except OSError as e:
                self.say('failed', (e.strerror or str(e),))

    def copy(self) -> None:
        self.root.clipboard_clear()
        self.root.clipboard_append(line(self.answer[1], _typed_name()))
        self.say('copied')

    # -- 4 watch, 5 supplies

    def watch(self) -> None:
        def go():
            c = self.sets() if self.v_which.get() == 'B' else []
            if c is not None:
                page = os.path.join(tempfile.gettempdir(), f'hunt-sim-{self.v_which.get()}-{os.getpid()}.html')
                self.launch('watch', replay_arguments(self.source, c, self.whole(self.v_world, 'world', 0, 10 ** 9), self.whole(self.v_length, 'length', 1, 120), page))
                self.next_page = page
        self.guarded(go)

    def supplies(self) -> None:
        def go():
            F = [p.strip().strip('"') for p in self.v_laps.get().split(';') if p.strip()]
            if not F:
                return self.say('no_laps')
            if lost := [p for p in F if not os.path.isfile(p)]:
                return self.say('no_file', (lost[0],))
            self.launch('supplies', supplies_arguments(F, self.whole(self.v_want, 'want', 1, 100000), self.v_have.get(), self.lang, self.v_more.get()))
        self.guarded(go)

    # -- the program in the other process

    stopping = False

    def buttons(self, on: bool) -> None:
        for b in (self.b_make, self.b_reproduce, self.b_start, self.b_play, self.b_count):
            b.configure(state='normal' if on else 'disabled')
        self.b_stop.configure(state='disabled' if on else 'normal')

    def waiting(self, on: bool) -> None:
        """A bar that moves without a value, for the steps of unknown length."""
        self.bar.stop()
        self.bar.configure(mode='indeterminate' if on else 'determinate', value=0)
        if on:
            self.bar.start(15)

    def launch(self, what: str, args: list[str]) -> None:
        if self.job:
            return
        self.what, self.log, self.began, self.of = what, [], time.monotonic(), self.source
        try:
            self.job = Job(args)
        except OSError:
            return self.say('no_program', (_program()[0],))
        self.buttons(False)
        self.waiting(True)
        self.say('working')
        self.root.after(100, self.listen)

    def stop(self) -> None:
        if self.job:
            self.stopping = True
            self.job.stop()

    def close(self) -> None:
        from tkinter import messagebox
        if self.job and not messagebox.askyesno(self.tr['title'], self.tr['quit']):
            return
        if self.job:
            self.job.stop()
        self.root.destroy()

    def listen(self) -> None:
        try:
            while True:
                s = self.job.lines.get_nowait()
                if isinstance(s, tuple):
                    return self.finish(*s)
                self.log.append(s)
                key, v, done = progress(s)
                if done:
                    self.waiting(False)
                    self.bar.configure(value=done)
                    v = *v, (time.monotonic() - self.began) * (1 - done) / done
                if key != 'working':
                    self.say(key, v)
        except queue.Empty:
            pass
        self.root.after(100, self.listen)

    def finish(self, code: int, out: str) -> None:
        self.job = None
        self.waiting(False)
        self.buttons(True)
        stopped, self.stopping = self.stopping, False
        if stopped:
            return self.say('stopped')
        if code:
            return self.wrong(error_text(self.log))
        self.bar.configure(value=1.)
        self.say('done')
        if self.what == 'make':
            self.forget_who()
            self.v_kind.set('reading')                               # also when another hunt was chosen in the meantime
            if self.load(self.made, out.strip()):
                self.say('made', (self.made,))
            else:
                self.v_kind.set(self.active)
        elif self.what == 'compare':
            self.pace = (time.monotonic() - self.began) / self.expected
            if self.of == self.source:                               # not when another hunt was chosen in the meantime
                self.answer = json.loads(out), self.asked, self.meant
                self.show_answer()
                self.show_time()
        elif self.what == 'watch':
            self.page = self.next_page
            self.b_again.configure(state='normal')
            self._write(self.w_watch, self.tr['watch_done'].format(self.page))
            show_file(self.page)                                     # the person asked for it with the button
        elif self.what == 'reproduce':
            self._write(self.w_hunt, out.strip())
            show_file(self.next_page)
        else:
            self.counted = out.strip()
            self._write(self.w_supplies, self.counted)

    def wrong(self, message: str) -> None:
        """The program stopped with an error, or with a question about the players of a video."""
        if self.what in ('make', 'reproduce'):
            lead, roles = questions(message)
            if lead or roles:
                self.ask_who = lead or self.ask_who[0], {**self.ask_who[1], **roles}      # the players of before stay, with their answers
                self.ask_again()
                return self.say('ask_leader' if lead else 'ask_role')
        elif self.what == 'supplies':
            self._write(self.w_supplies, said(message, self.lang))
        self.say('failed', (message.splitlines()[0],))


def window():
    """The root of a window, or a RuntimeError with the reason why there is none."""
    try:
        import tkinter as tk
    except ImportError:
        raise RuntimeError('tkinter was not found. On Linux, install the package python3-tk.') from None
    if os.name == 'nt':
        try:
            import ctypes
            ctypes.windll.shcore.SetProcessDpiAwareness(1)           # sharp text on scaled screens
        except (OSError, AttributeError):
            pass
    try:
        return tk.Tk()
    except tk.TclError as e:
        raise RuntimeError(f'no window can be opened here ({e})') from None


def main() -> int:
    try:
        root = window()
    except RuntimeError as e:
        print(f'hunt-sim: {e}', file=sys.stderr)
        return 1
    root.withdraw()                                                  # shown when everything is in its place
    k = root.winfo_fpixels('1i') / 96                                # a screen with larger text needs a larger window
    root.geometry(f'{min(round(1240 * k), root.winfo_screenwidth() - 60)}x{min(round(800 * k), root.winfo_screenheight() - 110)}')
    App(root)
    root.deiconify()
    root.mainloop()
    return 0


if __name__ == '__main__':
    sys.exit(main())

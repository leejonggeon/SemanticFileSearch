"""tkinter 기반 윈도우 GUI."""

from __future__ import annotations

import os
import subprocess
import threading
import time
import tkinter as tk
import traceback
from datetime import datetime
from pathlib import Path
from tkinter import filedialog, messagebox, simpledialog, ttk
from typing import Optional

from . import APP_TITLE, __version__
from .config import (DEFAULT_EXCLUDE_DIRS, DEFAULT_EXCLUDE_EXTS, Settings, app_dir, data_dir, db_path,
                     model_dir_candidates)
from .indexer import ContentOptions, IndexDB, IndexSnapshot, update_index
from .model import Embedder, download_model, find_model_dir, get_spec
from .search import Hit, SearchResults, search

_KIND_LABELS = {"exact": "정확 일치", "keyword": "키워드 일치", "semantic": "의미 유사 후보"}
_CONTENT_LABELS = {"ok": "내용", "empty": "내용 없음", "encrypted": "🔒 암호화", "denied": "접근 거부",
                   "unreadable": "읽기 실패", "unsupported": "", "too_large": "크기 초과", None: ""}
# 더블클릭으로 바로 실행되면 위험한 확장자: 실행 대신 확인창/탐색기 표시
_RISKY_EXTS = {"exe", "msi", "msp", "bat", "cmd", "com", "scr", "pif", "ps1", "psm1", "vbs", "vbe", "js", "jse",
               "wsf", "wsh", "hta", "reg", "lnk", "url", "jar", "cpl", "inf", "appx", "msix"}


def _basis_label(h: Hit) -> str:
    if h.kind == "semantic" and h.basis == "content":
        return "내용 ✔"
    if h.content_status in ("encrypted", "denied", "unreadable", "too_large"):
        return _CONTENT_LABELS[h.content_status]
    return "파일명"


def _relevance_bars(hits: list[Hit]) -> list[str]:
    """의미 점수를 결과 집합 내 상대값으로 1~5 칸 막대로 변환 (절대 코사인 값은 사용자에게 무의미)."""
    if not hits:
        return []
    scores = [h.score for h in hits]
    lo, hi = min(scores), max(scores)
    span = hi - lo
    out = []
    for s in scores:
        level = 5 if span < 1e-9 else 1 + round(4 * (s - lo) / span)
        out.append("█" * level + "░" * (5 - level))
    return out


def _fmt_size(n: int) -> str:
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if n < 1024 or unit == "TB":
            return f"{n:,.0f} {unit}" if unit == "B" else f"{n:,.1f} {unit}"
        n /= 1024
    return f"{n} B"


def _fmt_time(ts: float) -> str:
    try:
        return datetime.fromtimestamp(ts).strftime("%Y-%m-%d %H:%M")
    except (OverflowError, OSError, ValueError):
        return ""


class _Placeholder:
    """ttk.Entry 에 회색 안내문을 표시. 값이 비어 있고 포커스가 없을 때만 보이며 StringVar 값은 오염시키지 않는다."""

    def __init__(self, entry: ttk.Entry, var: tk.StringVar, text: str):
        self.entry, self.var, self.text = entry, var, text
        self.showing = False
        entry.bind("<FocusIn>", self._hide, add="+")
        entry.bind("<FocusOut>", self._show, add="+")
        entry.after_idle(self._show)

    def _show(self, _e=None):
        if not self.var.get() and self.entry.focus_get() is not self.entry:
            self.showing = True
            self.entry.configure(foreground="#8a8a8a")
            self.entry.insert(0, self.text)

    def _hide(self, _e=None):
        if self.showing:
            self.showing = False
            self.entry.delete(0, "end")
            self.entry.configure(foreground="")

    def value(self) -> str:
        return "" if self.showing else self.var.get()


class ResultTab(ttk.Frame):
    COLS = ("name", "score", "basis", "folder", "size", "mtime")
    HEADINGS = {"name": "파일명", "score": "관련도", "basis": "근거", "folder": "폴더", "size": "크기", "mtime": "수정일"}
    WIDTHS = {"name": 240, "score": 70, "basis": 80, "folder": 500, "size": 90, "mtime": 130}

    def __init__(self, master, app: "App", kind: str):
        super().__init__(master)
        self.app = app
        self.kind = kind
        self.hits: list[Hit] = []
        self.sort_key: Optional[str] = None
        self.sort_desc = False
        self.tree = ttk.Treeview(self, columns=self.COLS, show="headings", selectmode="browse")
        for c in self.COLS:
            self.tree.heading(c, text=self.HEADINGS[c], command=lambda c=c: self.sort_by(c))
            self.tree.column(c, width=self.WIDTHS[c], anchor="e" if c in ("size",) else "w",
                             stretch=(c == "folder"))
        # 정확/키워드 일치에서는 관련도 열이 의미가 없으므로 숨김
        if kind != "semantic":
            self.tree.configure(displaycolumns=[c for c in self.COLS if c != "score"])
        vsb = ttk.Scrollbar(self, orient="vertical", command=self.tree.yview)
        hsb = ttk.Scrollbar(self, orient="horizontal", command=self.tree.xview)
        self.tree.configure(yscrollcommand=vsb.set, xscrollcommand=hsb.set)
        self.tree.grid(row=0, column=0, sticky="nsew")
        vsb.grid(row=0, column=1, sticky="ns")
        hsb.grid(row=1, column=0, sticky="ew")
        self.rowconfigure(0, weight=1)
        self.columnconfigure(0, weight=1)

        self.tree.bind("<Double-1>", lambda e: self.app.open_selected(self))
        self.tree.bind("<Return>", lambda e: self.app.open_selected(self))
        self.tree.bind("<Control-Return>", lambda e: self.app.reveal_selected(self))
        self.tree.bind("<Control-c>", lambda e: self.app.copy_selected(self))
        self.tree.bind("<<TreeviewSelect>>", lambda e: self.app.on_hit_selected(self))
        self.tree.bind("<Button-3>", self._popup)
        self.menu = tk.Menu(self, tearoff=0)
        self.menu.add_command(label="열기\tEnter", command=lambda: self.app.open_selected(self))
        self.menu.add_command(label="탐색기에서 보기\tCtrl+Enter", command=lambda: self.app.reveal_selected(self))
        self.menu.add_separator()
        self.menu.add_command(label="경로 복사\tCtrl+C", command=lambda: self.app.copy_selected(self))
        self.menu.add_command(label="폴더 경로 복사", command=lambda: self.app.copy_selected(self, folder=True))

    def _popup(self, event):
        iid = self.tree.identify_row(event.y)
        if iid:
            self.tree.selection_set(iid)
            self.tree.focus(iid)
            self.menu.tk_popup(event.x_root, event.y_root)

    def set_hits(self, hits: list[Hit]) -> None:
        self.hits = list(hits)
        self.sort_key, self.sort_desc = None, False
        self._render()

    def _render(self) -> None:
        self.tree.delete(*self.tree.get_children())
        bars = _relevance_bars(self.hits) if self.kind == "semantic" else [""] * len(self.hits)
        for i, (h, bar) in enumerate(zip(self.hits, bars)):
            self.tree.insert("", "end", iid=str(i), values=(h.name, bar, _basis_label(h), os.path.dirname(h.path),
                                                           _fmt_size(h.size), _fmt_time(h.mtime)))
        for c in self.COLS:
            arrow = "" if c != self.sort_key else (" ▼" if self.sort_desc else " ▲")
            self.tree.heading(c, text=self.HEADINGS[c] + arrow)

    def sort_by(self, col: str) -> None:
        keyfn = {"name": lambda h: h.name.lower(), "score": lambda h: h.score, "basis": lambda h: _basis_label(h),
                 "folder": lambda h: os.path.dirname(h.path).lower(), "size": lambda h: h.size,
                 "mtime": lambda h: h.mtime}[col]
        if self.sort_key == col:
            self.sort_desc = not self.sort_desc
        else:
            self.sort_key, self.sort_desc = col, col in ("score", "size", "mtime")
        self.hits.sort(key=keyfn, reverse=self.sort_desc)
        self._render()

    def selected_hit(self) -> Optional[Hit]:
        sel = self.tree.selection()
        if not sel:
            return None
        return self.hits[int(sel[0])]


class App:
    def __init__(self, root: tk.Tk):
        self.root = root
        self.root.title(f"{APP_TITLE} v{__version__}")
        self.root.geometry("1180x720")
        self.root.minsize(820, 480)

        self.settings = Settings.load()
        self.spec = get_spec(self.settings.model)
        self.db = IndexDB(db_path(), self.spec.name)
        self.snapshot: IndexSnapshot = IndexSnapshot()
        self.embedder: Optional[Embedder] = None
        self.model_error: Optional[str] = None
        self.index_cancel = threading.Event()
        self.indexing = False
        self.search_seq = 0

        self._build_menu()
        self._build_widgets()
        self.root.protocol("WM_DELETE_WINDOW", self.on_close)
        threading.Thread(target=self._startup_worker, daemon=True).start()

    # ------------------------------------------------------------------ UI 구성
    def _build_menu(self) -> None:
        menubar = tk.Menu(self.root)
        m_file = tk.Menu(menubar, tearoff=0)
        m_file.add_command(label="데이터 폴더 열기", command=lambda: os.startfile(str(data_dir())))
        m_file.add_command(label="데이터 폴더 변경...", command=self.change_data_dir)
        m_file.add_separator()
        m_file.add_command(label="종료", command=self.on_close)
        menubar.add_cascade(label="파일", menu=m_file)

        m_index = tk.Menu(menubar, tearoff=0)
        m_index.add_command(label="색인 폴더 설정...", command=self.open_settings)
        m_index.add_command(label="색인 갱신", command=self.start_index)
        m_index.add_command(label="색인 중지", command=self.stop_index)
        menubar.add_cascade(label="색인", menu=m_index)

        m_help = tk.Menu(menubar, tearoff=0)
        m_help.add_command(label="정보", command=self.show_about)
        menubar.add_cascade(label="도움말", menu=m_help)
        self.root.config(menu=menubar)

    def _build_widgets(self) -> None:
        pad = {"padx": 6, "pady": 4}
        top = ttk.Frame(self.root)
        top.pack(fill="x", **pad)

        ttk.Label(top, text="검색어").pack(side="left")
        self.query_var = tk.StringVar()
        self.query_entry = ttk.Entry(top, textvariable=self.query_var, font=("Malgun Gothic", 11))
        self.query_entry.pack(side="left", fill="x", expand=True, padx=6)
        self.query_entry.bind("<Return>", lambda e: self.do_search())
        self.query_entry.focus_set()
        self.query_ph = _Placeholder(self.query_entry, self.query_var,
                                     "예: 지난 분기 매출 보고서 / invoice 2024 / meeting notes")

        ttk.Label(top, text="확장자").pack(side="left")
        self.ext_var = tk.StringVar()
        ext_entry = ttk.Entry(top, textvariable=self.ext_var, width=14)
        ext_entry.pack(side="left", padx=(4, 10))
        ext_entry.bind("<Return>", lambda e: self.do_search())
        self.ext_ph = _Placeholder(ext_entry, self.ext_var, "pdf,xlsx")

        ttk.Label(top, text="결과 수").pack(side="left")
        self.topk_var = tk.IntVar(value=self.settings.top_k)
        topk = ttk.Spinbox(top, from_=5, to=500, increment=5, textvariable=self.topk_var, width=6)
        topk.pack(side="left", padx=(4, 10))
        topk.bind("<Return>", lambda e: self.do_search())

        self.search_btn = ttk.Button(top, text="검색", command=self.do_search)
        self.search_btn.pack(side="left")
        help_btn = ttk.Button(top, text="?", width=3, command=self.show_help)
        help_btn.pack(side="left", padx=(6, 0))

        # 결과 영역: 색인이 없으면 온보딩 패널, 있으면 결과 탭
        self.body = ttk.Frame(self.root)
        self.body.pack(fill="both", expand=True, **pad)
        self.nb = ttk.Notebook(self.body)
        self.tabs: dict[str, ResultTab] = {}
        for kind in ("exact", "keyword", "semantic"):
            tab = ResultTab(self.nb, self, kind)
            self.nb.add(tab, text=_KIND_LABELS[kind])
            self.tabs[kind] = tab
        self.onboarding = self._build_onboarding(self.body)
        self._show_body()

        bottom = ttk.Frame(self.root)
        bottom.pack(fill="x", **pad)
        self.progress = ttk.Progressbar(bottom, mode="determinate", length=260)
        self.progress_label = ttk.Label(bottom, text="준비 중...")
        self.progress_label.pack(side="left", padx=8, fill="x", expand=True)
        self.stop_btn = ttk.Button(bottom, text="중지", command=self.stop_index, state="disabled")
        self.stop_btn.pack(side="right")
        self.index_btn = ttk.Button(bottom, text="색인 갱신 (F5)", command=self.start_index)
        self.index_btn.pack(side="right", padx=4)
        ttk.Button(bottom, text="색인 폴더 설정", command=self.open_settings).pack(side="right", padx=4)

        self.status_var = tk.StringVar(value="")
        ttk.Label(self.root, textvariable=self.status_var, relief="sunken", anchor="w").pack(fill="x", side="bottom")
        self._update_status()

        # 전역 단축키
        for seq in ("<Control-f>", "<Control-l>", "<Control-F>", "<Control-L>"):
            self.root.bind(seq, lambda e: self._focus_query())
        self.root.bind("<Escape>", lambda e: self._clear_query())
        self.root.bind("<F5>", lambda e: self.start_index())
        self.root.bind("<F1>", lambda e: self.show_help())

    def _build_onboarding(self, parent) -> ttk.Frame:
        f = ttk.Frame(parent, padding=40)
        ttk.Label(f, text="아직 색인된 파일이 없습니다", font=("Malgun Gothic", 16, "bold")).pack(anchor="w")
        ttk.Label(f, foreground="#444", justify="left", font=("Malgun Gothic", 10),
                  text="의미 검색을 사용하려면 먼저 검색할 폴더를 색인해야 합니다. 세 단계면 끝납니다.\n").pack(anchor="w")
        steps = [
            ("1", "색인 폴더 설정", "검색 대상 폴더를 추가하고 제외할 폴더·확장자를 확인합니다.", self.open_settings),
            ("2", "색인 갱신", "파일명(및 선택 시 내용)을 벡터로 변환합니다. 처음에는 몇 분 걸릴 수 있습니다.", self.start_index),
            ("3", "검색", "자연어로 입력하세요. 예) '지난 분기 매출 보고서', 'beach photo'", self._focus_query),
        ]
        for num, title, desc, cmd in steps:
            row = ttk.Frame(f)
            row.pack(fill="x", pady=6)
            ttk.Label(row, text=num, width=3, font=("Malgun Gothic", 14, "bold"), foreground="#1a73e8").pack(side="left")
            box = ttk.Frame(row)
            box.pack(side="left", fill="x", expand=True)
            ttk.Label(box, text=title, font=("Malgun Gothic", 11, "bold")).pack(anchor="w")
            ttk.Label(box, text=desc, foreground="#555").pack(anchor="w")
            ttk.Button(row, text=title, command=cmd, width=16).pack(side="right", padx=10)
        ttk.Label(f, foreground="#777", justify="left",
                  text="\n모든 처리는 이 PC 안에서만 이루어지며, 파일 본문은 저장하지 않습니다.").pack(anchor="w")
        return f

    def _show_body(self) -> None:
        """색인 유무에 따라 온보딩 패널 ↔ 결과 탭 전환."""
        if len(self.snapshot) == 0 and not self.indexing:
            self.nb.pack_forget()
            self.onboarding.pack(fill="both", expand=True)
        else:
            self.onboarding.pack_forget()
            self.nb.pack(fill="both", expand=True)

    def _focus_query(self) -> None:
        self.query_entry.focus_set()
        self.query_entry.select_range(0, "end")

    def _clear_query(self) -> None:
        if self.root.focus_get() is self.query_entry:
            self.query_var.set("")
        else:
            self._focus_query()

    def show_help(self) -> None:
        messagebox.showinfo("사용법",
                            "검색어: 자연어 문장이나 키워드. 한국어·영어 혼용 가능.\n"
                            "확장자: pdf,xlsx 처럼 쉼표로 구분하면 해당 형식만 검색.\n\n"
                            "결과 탭\n"
                            "  정확 일치 — 파일명이 검색어와 같은 파일\n"
                            "  키워드 일치 — 검색어의 모든 단어가 파일명/경로에 포함\n"
                            "  의미 유사 후보 — 뜻이 비슷한 파일 (관련도 막대는 결과 내 상대값)\n"
                            "  열 머리글 클릭: 정렬\n\n"
                            "단축키\n"
                            "  Ctrl+F / Ctrl+L  검색창으로 이동      Esc  검색어 지우기\n"
                            "  Enter  파일 열기      Ctrl+Enter  탐색기에서 보기      Ctrl+C  경로 복사\n"
                            "  F5  색인 갱신      F1  이 도움말\n\n"
                            "실행 파일(exe, bat, ps1 등)은 열기 전에 확인창이 표시됩니다.")

    # ------------------------------------------------------------------ 스레드 헬퍼
    def ui(self, fn, *args) -> None:
        try:
            self.root.after(0, fn, *args)
        except RuntimeError:
            pass

    def set_progress(self, msg: str, done: int = 0, total: int = 0, busy: Optional[bool] = None) -> None:
        """하단 메시지 갱신. busy=True 면 진행률 막대 표시, False 면 숨김, None 이면 현재 상태 유지."""
        def _apply():
            self.progress_label.config(text=msg)
            if busy is True and not self.progress.winfo_ismapped():
                self.progress.pack(side="left", before=self.progress_label)
            elif busy is False and self.progress.winfo_ismapped():
                self.progress.pack_forget()
            if total > 0:
                self.progress.config(mode="determinate", maximum=total, value=done)
            else:
                self.progress.config(mode="indeterminate")
        self.ui(_apply)

    def _update_status(self) -> None:
        model = "준비됨" if self.embedder else ("오류: " + self.model_error if self.model_error else "로딩 중")
        n = len(self.settings.roots)
        roots = (f"폴더 {n}개" if n > 2 else ", ".join(self.settings.roots)) if n else "(색인 폴더 없음)"
        content = f"내용 색인 {len(self.snapshot.cemb_rows):,}개" if self.settings.content_index else "내용 색인 꺼짐"
        self.status_var.set(f"색인 파일 {len(self.snapshot):,}개 ({content})   |   의미 검색 모델: {model}   |   {roots}")
        self._show_body()

    def on_hit_selected(self, tab: "ResultTab") -> None:
        h = tab.selected_hit()
        if h:
            extra = f"   |   의미 점수 {h.score:.3f}" if h.kind == "semantic" else ""
            self.status_var.set(f"{h.path}{extra}")

    # ------------------------------------------------------------------ 시작 시 작업
    def _startup_worker(self) -> None:
        try:
            self.set_progress("색인 불러오는 중...", busy=True)
            snap = self.db.load_snapshot()
            self.snapshot = snap
            self.ui(self._update_status)

            self.set_progress("의미 검색 모델 확인 중...")
            mdir = find_model_dir(self.spec, model_dir_candidates())
            if mdir is None:
                mdir = download_model(self.spec, model_dir_candidates()[-1],
                                      progress=lambda m, d, t: self.set_progress(
                                          f"{m} ({d / 1e6:,.0f} / {t / 1e6:,.0f} MB)", d, t))
            self.set_progress("의미 검색 모델 로딩 중...")
            self.embedder = Embedder(mdir, self.spec)
            self.set_progress("준비 완료", busy=False)
        except Exception as e:  # noqa: BLE001
            self.model_error = str(e)
            self.set_progress("모델 준비 실패 - 정확/키워드 검색만 가능", busy=False)
            self.ui(messagebox.showwarning, "의미 검색 모델 준비 실패",
                    f"{e}\n\n인터넷 연결을 확인하거나, 모델 파일(model.onnx, tokenizer.json)을\n"
                    f"다음 폴더 중 하나에 넣어 주세요:\n"
                    + "\n".join(str(p / self.spec.name) for p in model_dir_candidates()))
        self.ui(self._update_status)
        if self.embedder and self.settings.auto_index_on_start and self.settings.roots:
            self.ui(self.start_index)

    # ------------------------------------------------------------------ 색인
    def reload_settings(self) -> None:
        """설정 파일을 다시 읽는다. GUI 가 떠 있는 동안 CLI 등으로 바뀐 설정을 덮어쓰지 않기 위함."""
        self.settings = Settings.load()
        self._update_status()

    def start_index(self) -> None:
        if self.indexing:
            return
        if not self.embedder:
            messagebox.showinfo("안내", "의미 검색 모델이 아직 준비되지 않았습니다. 잠시 후 다시 시도하세요.")
            return
        self.reload_settings()
        if not self.settings.roots:
            self.open_settings()
            return
        self.indexing = True
        self.index_cancel.clear()
        self.index_btn.config(state="disabled")
        self.stop_btn.config(state="normal")
        self._show_body()
        self.set_progress("색인 시작...", busy=True)
        threading.Thread(target=self._index_worker, daemon=True).start()

    def stop_index(self) -> None:
        if self.indexing:
            self.index_cancel.set()
            self.set_progress("중지 요청됨...")

    def _index_worker(self) -> None:
        try:
            s = self.settings
            content = ContentOptions(s.content_scope(), s.content_max_chars, s.content_max_file_mb)
            stats = update_index(self.db, self.embedder, s.roots, s.exclude_dirs, s.include_hidden,
                                 progress=self.set_progress, cancel=self.index_cancel,
                                 max_count=s.max_file_count, content=content, exclude_exts=s.exclude_exts)
            self.snapshot = self.db.load_snapshot()
            msg = (f"{'중지됨' if stats.cancelled else '색인 완료'}: 스캔 {stats.scanned:,} / 추가 {stats.added:,} / "
                   f"변경 {stats.updated:,} / 삭제 {stats.removed:,} / 전체 {len(self.snapshot):,}개 ({stats.seconds:,.1f}초)")
            if stats.content:
                c = stats.content
                msg += (f"   내용: 색인 {c.get('ok', 0):,} / 암호화 {c.get('encrypted', 0):,} / "
                        f"거부 {c.get('denied', 0):,} / 실패 {c.get('unreadable', 0):,}")
            self.set_progress(msg, busy=False)
        except Exception as e:  # noqa: BLE001
            traceback.print_exc()
            self.set_progress(f"색인 오류: {e}", busy=False)
        finally:
            def _done():
                self.indexing = False
                self.index_btn.config(state="normal")
                self.stop_btn.config(state="disabled")
                self._update_status()
            self.ui(_done)

    # ------------------------------------------------------------------ 검색
    def do_search(self) -> None:
        query = self.query_ph.value().strip()
        if not query:
            self._focus_query()
            return
        if len(self.snapshot) == 0:
            messagebox.showinfo("안내", "색인된 파일이 없습니다. 먼저 '색인 폴더 설정' 후 '색인 갱신'을 실행하세요.")
            return
        self.search_seq += 1
        seq = self.search_seq
        exts = [e for e in self.ext_ph.value().replace(";", ",").split(",") if e.strip()]
        try:
            top_k = max(1, int(self.topk_var.get()))
        except (tk.TclError, ValueError):
            top_k = self.settings.top_k
        self.search_btn.config(state="disabled")
        snap, emb = self.snapshot, self.embedder
        use_content = Settings.load().content_index  # CLI 로 토글했을 수 있으므로 매번 파일 기준
        threading.Thread(target=self._search_worker, args=(seq, snap, emb, query, top_k, exts, use_content),
                         daemon=True).start()

    def _search_worker(self, seq, snap, emb, query, top_k, exts, use_content) -> None:
        t0 = time.time()
        try:
            res = search(snap, emb, query, top_k, exts, use_content=use_content)
        except Exception as e:  # noqa: BLE001
            traceback.print_exc()
            self.ui(lambda: (self.search_btn.config(state="normal"),
                             messagebox.showerror("검색 오류", str(e))))
            return
        self.ui(self._show_results, seq, res, time.time() - t0)

    def _show_results(self, seq: int, res: SearchResults, elapsed: float) -> None:
        self.search_btn.config(state="normal")
        if seq != self.search_seq:
            return
        for kind, hits in (("exact", res.exact), ("keyword", res.keyword), ("semantic", res.semantic)):
            self.tabs[kind].set_hits(hits)
            self.nb.tab(self.tabs[kind], text=f"{_KIND_LABELS[kind]} ({len(hits)})")
        first = "exact" if res.exact else "keyword" if res.keyword else "semantic"
        self.nb.select(self.tabs[first])
        note = "" if self.embedder else "  (모델 미준비: 의미 검색 생략)"
        total = len(res.exact) + len(res.keyword) + len(res.semantic)
        self.set_progress(f"'{res.query}' 검색 완료 — {total}건 ({elapsed * 1000:,.0f} ms){note}")
        # 첫 결과 행에 포커스를 두어 키보드(↑↓, Enter)로 바로 탐색 가능
        tree = self.tabs[first].tree
        if tree.get_children():
            tree.selection_set("0")
            tree.focus("0")

    # ------------------------------------------------------------------ 결과 조작
    def open_selected(self, tab: ResultTab) -> None:
        h = tab.selected_hit()
        if not h:
            return
        ext = os.path.splitext(h.name)[1].lstrip(".").lower()
        if ext in _RISKY_EXTS:
            # 실행 파일은 더블클릭 실수로 실행되지 않도록 확인. 기본 선택은 '탐색기에서 보기'
            choice = messagebox.askyesnocancel(
                "실행 파일 열기 확인",
                f"'{h.name}' 은(는) 실행 가능한 파일입니다.\n\n{h.path}\n\n"
                "실행하시겠습니까?\n\n예: 실행    아니요: 탐색기에서 위치만 보기    취소: 아무것도 안 함",
                default="no", icon="warning")
            if choice is None:
                return
            if not choice:
                self.reveal_selected(tab)
                return
        try:
            os.startfile(h.path)
        except OSError as e:
            messagebox.showerror("열기 실패", str(e))

    def reveal_selected(self, tab: ResultTab) -> None:
        h = tab.selected_hit()
        if h:
            subprocess.Popen(["explorer", "/select,", h.path])

    def copy_selected(self, tab: ResultTab, folder: bool = False) -> None:
        h = tab.selected_hit()
        if h:
            text = os.path.dirname(h.path) if folder else h.path
            self.root.clipboard_clear()
            self.root.clipboard_append(text)
            self.set_progress(f"복사됨: {text}")

    # ------------------------------------------------------------------ 설정
    def open_settings(self) -> None:
        self.reload_settings()
        SettingsDialog(self)

    def change_data_dir(self) -> None:
        from .config import move_data, resolve_data_dir, set_redirect
        current, how = resolve_data_dir()
        if how != "기본 위치" and not how.startswith("리다이렉트"):
            messagebox.showinfo("데이터 폴더 변경",
                                f"현재 데이터 폴더는 '{how}' 로 지정되어 있어 여기서 바꿀 수 없습니다.\n{current}")
            return
        if self.indexing:
            messagebox.showinfo("데이터 폴더 변경", "색인이 진행 중입니다. 중지한 뒤 다시 시도하세요.")
            return
        target = filedialog.askdirectory(parent=self.root, title="설정·색인 DB 를 저장할 폴더 선택",
                                         initialdir=str(current))
        if not target:
            return
        target_p = Path(os.path.normpath(target))
        if target_p.resolve() == current.resolve():
            return
        move = messagebox.askyesnocancel(
            "데이터 폴더 변경",
            f"새 위치: {target_p}\n\n기존 설정과 색인(파일 {len(self.snapshot):,}개)을 새 폴더로 옮길까요?\n\n"
            "예: 옮김 (재색인 불필요)\n아니요: 옮기지 않음 (새 폴더에서 새로 색인)\n취소: 변경하지 않음")
        if move is None:
            return
        try:
            self.db.close()
            moved = move_data(current, target_p) if move else []
            set_redirect(str(target_p))
        except OSError as e:
            messagebox.showerror("데이터 폴더 변경 실패", str(e))
            self.db = IndexDB(db_path(), self.spec.name)
            return
        messagebox.showinfo("데이터 폴더 변경",
                            f"변경되었습니다.\n{current}\n→ {target_p}\n\n"
                            + (f"옮긴 항목: {', '.join(moved) or '(없음)'}\n\n" if move else "")
                            + "프로그램을 종료합니다. 다시 실행하면 새 위치가 적용됩니다.")
        self.root.destroy()

    def show_about(self) -> None:
        messagebox.showinfo("정보",
                            f"{APP_TITLE} v{__version__}\n\n"
                            f"파일명·경로를 다국어 문장 임베딩({self.spec.name}, ONNX Runtime)으로\n"
                            "벡터화하여 의미 기준으로 검색합니다. 파일 내용 색인은 옵트인이며 모든 처리는 로컬에서 수행됩니다.\n\n"
                            f"데이터 폴더: {data_dir()}")

    def on_close(self) -> None:
        self.index_cancel.set()
        try:
            # 메모리의 설정 전체를 쓰지 않고, 최신 파일에 GUI 소유 값(top_k)만 병합해 저장한다
            fresh = Settings.load()
            fresh.top_k = int(self.topk_var.get())
            fresh.save()
        except Exception:  # noqa: BLE001
            pass
        self.root.destroy()


class _ListEditor(ttk.Frame):
    """Listbox + 추가/제거/기본값 버튼. 자유 텍스트 대신 항목 단위로 편집해 실수로 전체가 지워지는 일을 막는다."""

    def __init__(self, master, items: list[str], add_cmd, defaults: Optional[list[str]] = None, height: int = 6):
        super().__init__(master)
        self.lb = tk.Listbox(self, height=height, selectmode="extended", exportselection=False)
        vsb = ttk.Scrollbar(self, orient="vertical", command=self.lb.yview)
        self.lb.configure(yscrollcommand=vsb.set)
        self.lb.grid(row=0, column=0, sticky="nsew")
        vsb.grid(row=0, column=1, sticky="ns")
        btns = ttk.Frame(self)
        btns.grid(row=0, column=2, sticky="n", padx=(6, 0))
        ttk.Button(btns, text="추가...", command=lambda: add_cmd(self)).pack(fill="x")
        ttk.Button(btns, text="선택 제거", command=self.remove_selected).pack(fill="x", pady=4)
        if defaults is not None:
            ttk.Button(btns, text="기본값 복원", command=lambda: self.set_items(defaults)).pack(fill="x")
        self.rowconfigure(0, weight=1)
        self.columnconfigure(0, weight=1)
        self.lb.bind("<Delete>", lambda e: self.remove_selected())
        self.set_items(items)

    def set_items(self, items) -> None:
        self.lb.delete(0, "end")
        for it in items:
            self.lb.insert("end", it)

    def items(self) -> list[str]:
        return list(self.lb.get(0, "end"))

    def add(self, value: str) -> None:
        value = value.strip()
        if value and value.lower() not in (x.lower() for x in self.items()):
            self.lb.insert("end", value)
            self.lb.see("end")

    def remove_selected(self) -> None:
        for i in reversed(self.lb.curselection()):
            self.lb.delete(i)


class SettingsDialog(tk.Toplevel):
    def __init__(self, app: App):
        super().__init__(app.root)
        self.app = app
        self.title("색인 설정")
        self.geometry("720x720")
        self.minsize(600, 520)
        self.transient(app.root)
        self.grab_set()
        self.original = Settings.load()
        s = self.original

        frm = ttk.Frame(self, padding=8)
        frm.pack(fill="both", expand=True)
        nb = ttk.Notebook(frm)
        nb.pack(fill="both", expand=True)

        # --- 탭 1: 색인 폴더
        t1 = ttk.Frame(nb, padding=8)
        nb.add(t1, text="색인 폴더")
        ttk.Label(t1, text="색인할 폴더 (하위 폴더 포함)").pack(anchor="w")
        self.roots = _ListEditor(t1, s.roots, self._add_root_dialog, height=6)
        self.roots.pack(fill="both", expand=True, pady=(2, 8))
        self.hidden_var = tk.BooleanVar(value=s.include_hidden)
        ttk.Checkbutton(t1, text="숨김 파일/폴더 포함", variable=self.hidden_var).pack(anchor="w")
        self.auto_var = tk.BooleanVar(value=s.auto_index_on_start)
        ttk.Checkbutton(t1, text="프로그램 시작 시 자동으로 색인 갱신", variable=self.auto_var).pack(anchor="w")

        # --- 탭 2: 제외
        t2 = ttk.Frame(nb, padding=8)
        nb.add(t2, text="제외 규칙")
        ttk.Label(t2, text="제외할 폴더 이름 (대소문자 무시, 어느 깊이에 있든 해당 이름의 폴더는 건너뜀)").pack(anchor="w")
        self.excl = _ListEditor(t2, s.exclude_dirs, self._add_exclude_dialog, defaults=list(DEFAULT_EXCLUDE_DIRS), height=9)
        self.excl.pack(fill="both", expand=True, pady=(2, 10))
        ttk.Label(t2, text="제외할 확장자 (실행 파일·바이너리 등 검색 가치가 없는 형식)").pack(anchor="w")
        self.excl_ext = _ListEditor(t2, s.exclude_exts, self._add_ext_dialog, defaults=list(DEFAULT_EXCLUDE_EXTS), height=5)
        self.excl_ext.pack(fill="both", expand=True, pady=(2, 0))

        # --- 탭 3: 내용 색인
        t3 = ttk.Frame(nb, padding=8)
        nb.add(t3, text="파일 내용 색인")
        self.content_var = tk.BooleanVar(value=s.content_index)
        ttk.Checkbutton(t3, text="파일 내용도 색인 (옵트인)", variable=self.content_var).pack(anchor="w")
        ttk.Label(t3, foreground="#555", justify="left", wraplength=640,
                  text="지원: 텍스트·코드·마크다운·JSON/CSV/HTML, Word/Excel/PowerPoint(docx/xlsx/pptx), PDF, 한글(hwp/hwpx).\n"
                       "각 파일의 앞부분만 읽어 벡터로 바꾸며 본문 텍스트는 저장하지 않습니다.\n"
                       "암호화·DRM·접근 거부 파일은 복호화를 시도하지 않고 건너뛰며 파일명으로만 색인됩니다.\n"
                       "DLP/DRM 에이전트가 있는 PC 에서는 대량 파일 열람이 보안 로그에 남을 수 있으니 적용 폴더를 제한하세요.").pack(anchor="w", pady=(2, 10))
        ttk.Label(t3, text="내용 색인 적용 폴더 (비우면 색인 폴더 전체)").pack(anchor="w")
        self.content_roots = _ListEditor(t3, s.content_roots, self._add_content_root_dialog, height=6)
        self.content_roots.pack(fill="both", expand=True, pady=(2, 0))

        action = ttk.Frame(frm)
        action.pack(fill="x", pady=(10, 0))
        ttk.Button(action, text="취소", command=self.destroy).pack(side="right")
        ttk.Button(action, text="저장", command=lambda: self.save(False)).pack(side="right", padx=4)
        ttk.Button(action, text="저장 후 색인 갱신", command=lambda: self.save(True)).pack(side="right", padx=4)
        self.bind("<Escape>", lambda e: self.destroy())

    # --- 항목 추가 대화상자들
    def _add_root_dialog(self, editor: _ListEditor) -> None:
        d = filedialog.askdirectory(parent=self, title="색인할 폴더 선택")
        if d:
            editor.add(os.path.normpath(d))

    def _add_content_root_dialog(self, editor: _ListEditor) -> None:
        d = filedialog.askdirectory(parent=self, title="내용 색인을 적용할 폴더 선택")
        if d:
            editor.add(os.path.normpath(d))

    def _add_exclude_dialog(self, editor: _ListEditor) -> None:
        v = simpledialog.askstring("제외 폴더 이름", "건너뛸 폴더 이름 (예: node_modules, 백업):", parent=self)
        if v:
            editor.add(v.strip().strip("\\/"))

    def _add_ext_dialog(self, editor: _ListEditor) -> None:
        v = simpledialog.askstring("제외 확장자", "확장자 (쉼표로 여러 개 가능, 예: iso, bak):", parent=self)
        if v:
            for ext in v.replace(";", ",").split(","):
                ext = ext.strip().lstrip(".").lower()
                if ext:
                    editor.add(ext)

    # --- 저장
    def _collect(self) -> Settings:
        s = Settings.load()  # 대화상자가 다루지 않는 항목(top_k 등)은 최신 파일 값 유지
        s.roots = self.roots.items()
        s.exclude_dirs = self.excl.items()
        s.exclude_exts = [e.lower().lstrip(".") for e in self.excl_ext.items()]
        s.include_hidden = self.hidden_var.get()
        s.auto_index_on_start = self.auto_var.get()
        s.content_index = self.content_var.get()
        s.content_roots = self.content_roots.items()
        return s

    def _diff_summary(self, old: Settings, new: Settings) -> list[str]:
        lines = []

        def listdiff(label, a, b, fold=False):
            key = (lambda x: x.lower()) if fold else (lambda x: x)
            sa, sb = {key(x): x for x in a}, {key(x): x for x in b}
            added = [sb[k] for k in sb if k not in sa]
            removed = [sa[k] for k in sa if k not in sb]
            if added:
                lines.append(f"{label} 추가: " + ", ".join(added))
            if removed:
                lines.append(f"{label} 제거: " + ", ".join(removed))

        listdiff("색인 폴더", old.roots, new.roots, fold=True)
        listdiff("제외 폴더", old.exclude_dirs, new.exclude_dirs, fold=True)
        listdiff("제외 확장자", old.exclude_exts, new.exclude_exts, fold=True)
        listdiff("내용 색인 폴더", old.content_roots, new.content_roots, fold=True)
        if old.include_hidden != new.include_hidden:
            lines.append(f"숨김 파일 포함: {'켜짐' if new.include_hidden else '꺼짐'}")
        if old.auto_index_on_start != new.auto_index_on_start:
            lines.append(f"시작 시 자동 색인: {'켜짐' if new.auto_index_on_start else '꺼짐'}")
        if old.content_index != new.content_index:
            lines.append(f"파일 내용 색인: {'켜짐' if new.content_index else '꺼짐'}")
        return lines

    def save(self, reindex: bool) -> None:
        new = self._collect()
        if not new.roots:
            messagebox.showwarning("색인 폴더 없음", "색인할 폴더를 하나 이상 추가하세요.", parent=self)
            return
        changes = self._diff_summary(self.original, new)
        if not changes:
            self.destroy()
            if reindex:
                self.app.start_index()
            return
        # 실수 방지: 무엇이 바뀌는지 보여주고 확인
        msg = "다음 변경 사항을 저장합니다.\n\n• " + "\n• ".join(changes)
        removed_roots = any(c.startswith("색인 폴더 제거") for c in changes)
        if removed_roots:
            msg += "\n\n제거한 폴더의 파일은 다음 색인 갱신 때 색인에서 삭제됩니다."
        if not messagebox.askokcancel("설정 저장 확인", msg, parent=self):
            return
        new.save()
        self.app.settings = new
        self.app._update_status()
        self.destroy()
        if reindex:
            self.app.start_index()


def run() -> None:
    try:
        from ctypes import windll
        windll.shcore.SetProcessDpiAwareness(1)
    except Exception:  # noqa: BLE001
        pass
    root = tk.Tk()
    icon = find_icon()
    if icon:
        try:
            root.iconbitmap(default=str(icon))  # default= 로 지정하면 Toplevel(설정 대화상자)도 상속
        except tk.TclError:
            pass
    style = ttk.Style(root)
    if "vista" in style.theme_names():
        style.theme_use("vista")
    apply_row_height(style, Settings.load().row_height_scale)
    App(root)
    root.mainloop()


def apply_row_height(style: ttk.Style, scale: float = 1.0) -> int:
    """Treeview 행 높이를 글꼴 줄 간격에서 계산한다.

    Tk 기본값은 DPI·글꼴과 무관한 20px 고정이라 맑은 고딕 등 한글 글꼴의 아랫부분이 잘린다.
    줄 간격 × 1.6 (96 DPI, 9pt 기준 15px → 24px, 기본 대비 +20%) 에 사용자 배율을 곱한다.
    """
    from tkinter import font as tkfont
    linespace = tkfont.nametofont("TkDefaultFont").metrics("linespace")
    height = max(20, int(round(linespace * 1.6 * max(0.5, scale))))
    style.configure("Treeview", rowheight=height)
    style.configure("Treeview.Heading", padding=(4, max(2, height // 6)))
    return height


def find_icon() -> Optional[Path]:
    """app.ico 위치: PyInstaller 번들(_internal) → 실행 폴더 → 개발 소스 트리(packaging/)."""
    import sys
    candidates = []
    if getattr(sys, "_MEIPASS", None):
        candidates.append(Path(sys._MEIPASS) / "app.ico")
    candidates.append(app_dir() / "app.ico")
    candidates.append(app_dir() / "packaging" / "app.ico")
    return next((p for p in candidates if p.is_file()), None)

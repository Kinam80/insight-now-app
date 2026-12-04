"""화면(tkinter)이 없는 환경에서 GUI 조립 코드를 검증하기 위한 최소 스텁.

실제 tkinter를 흉내 내는 것이 목적이 아니라,
`LauncherApp._build_ui()` 처럼 위젯을 만들고 배치하는 코드가
이름 오타·잘못된 호출 없이 끝까지 실행되는지 확인하는 것이 목적이다.
"""

from __future__ import annotations

import types


class FakeVar:
    def __init__(self, master=None, value=None, **kwargs):
        self._value = value if value is not None else ""

    def get(self):
        return self._value

    def set(self, value):
        self._value = value

    def trace_add(self, *args, **kwargs):
        return "trace"


class FakeWidget:
    def __init__(self, master=None, **kwargs):
        self.kwargs = dict(kwargs)
        self.master = master
        self.content = ""
        self.grid_info = {}
        self.children = []
        if isinstance(getattr(master, "children", None), list):
            master.children.append(self)

    def winfo_children(self):
        return list(self.children)

    def winfo_toplevel(self):
        return self.master.winfo_toplevel() if hasattr(self.master, "winfo_toplevel") else self

    def create_window(self, *args, **kwargs):
        return "canvas-window"

    def itemconfigure(self, *args, **kwargs):
        pass

    def bbox(self, *args):
        return (0, 0, 100, 100)

    def grid(self, **kwargs):
        self.grid_info = kwargs

    def pack(self, **kwargs):
        pass

    def place(self, **kwargs):
        pass

    def configure(self, **kwargs):
        self.kwargs.update(kwargs)

    config = configure

    def cget(self, key):
        return self.kwargs.get(key, "")

    def bind(self, *args, **kwargs):
        pass

    def columnconfigure(self, *args, **kwargs):
        pass

    def rowconfigure(self, *args, **kwargs):
        pass

    def yview(self, *args):
        return (0.0, 1.0)

    def see(self, *args):
        pass

    def insert(self, *args):
        texts = [x for x in args if isinstance(x, str) and x not in ("end", "end-1c")]
        if texts:
            self.content += texts[0] + "\n"

    def delete(self, *args):
        self.content = ""

    def tag_configure(self, *args, **kwargs):
        pass

    def set(self, *args, **kwargs):
        pass

    def start(self, *args, **kwargs):
        self.running = True

    def stop(self):
        self.running = False

    def state(self, *args):
        pass

    def title(self, *args):
        pass

    def minsize(self, *args):
        pass

    def geometry(self, *args):
        return "1000x780+0+0" if not args else None

    def protocol(self, *args, **kwargs):
        pass

    def after(self, delay, callback=None):
        self.after_calls = getattr(self, "after_calls", [])
        self.after_calls.append((delay, callback))
        return f"after-{len(self.after_calls)}"

    def after_cancel(self, identifier):
        self.cancelled = getattr(self, "cancelled", [])
        self.cancelled.append(identifier)

    def mainloop(self):
        pass

    def destroy(self):
        pass


class FakeRoot(FakeWidget):
    pass


class FakeStyle:
    def __init__(self, master=None):
        pass

    def theme_names(self):
        return ("clam", "default")

    def theme_use(self, name):
        self.theme = name

    def configure(self, *args, **kwargs):
        pass


class Popups:
    """messagebox 대신 눌린 버튼을 기록한다."""

    def __init__(self):
        self.calls = []
        self.answer = True

    def showinfo(self, *args, **kwargs):
        self.calls.append(("info", args))

    def showwarning(self, *args, **kwargs):
        self.calls.append(("warning", args))

    def showerror(self, *args, **kwargs):
        self.calls.append(("error", args))

    def askyesno(self, *args, **kwargs):
        self.calls.append(("askyesno", args))
        return self.answer

    @property
    def last(self):
        return self.calls[-1][0] if self.calls else None


def install(monkeypatch, module):
    """모듈의 tkinter 의존을 스텁으로 바꾼다. (테스트가 끝나면 원래대로 돌아간다)"""
    tk = types.SimpleNamespace(
        Tk=FakeRoot,
        Text=FakeWidget,
        Frame=FakeWidget,
        Label=FakeWidget,
        Canvas=FakeWidget,
        StringVar=FakeVar,
        BooleanVar=FakeVar,
        END="end",
    )
    ttk = types.SimpleNamespace(
        Frame=FakeWidget,
        Label=FakeWidget,
        LabelFrame=FakeWidget,
        Button=FakeWidget,
        Combobox=FakeWidget,
        Entry=FakeWidget,
        Radiobutton=FakeWidget,
        Checkbutton=FakeWidget,
        Scrollbar=FakeWidget,
        Progressbar=FakeWidget,
        Separator=FakeWidget,
        Style=FakeStyle,
    )
    popups = Popups()
    monkeypatch.setattr(module, "tk", tk)
    monkeypatch.setattr(module, "ttk", ttk)
    monkeypatch.setattr(module, "messagebox", popups)
    monkeypatch.setattr(module, "filedialog", types.SimpleNamespace(askdirectory=lambda **kw: ""))
    monkeypatch.setattr(module, "TK_AVAILABLE", True)
    return popups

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

    def winfo_screenwidth(self):
        return getattr(self, "screen_width", 1920)

    def winfo_screenheight(self):
        return getattr(self, "screen_height", 1080)

    def winfo_height(self):
        return getattr(self, "drawn_height", 0)

    def winfo_width(self):
        return getattr(self, "drawn_width", 0)

    def update_idletasks(self):
        pass

    def winfo_toplevel(self):
        return self.master.winfo_toplevel() if hasattr(self.master, "winfo_toplevel") else self

    def create_window(self, *args, **kwargs):
        return "canvas-window"

    def create_rectangle(self, *args, **kwargs):
        # QR 창처럼 캔버스에 사각형을 그리는 코드를 검사할 수 있게 기록한다 (v1.6.5)
        self.rectangles = getattr(self, "rectangles", [])
        self.rectangles.append((args, dict(kwargs)))
        return f"rect-{len(self.rectangles)}"

    def itemconfigure(self, *args, **kwargs):
        # 캔버스 안쪽 프레임 폭을 맞추는지 검사할 수 있게 기록한다 (v1.6.2)
        self.item_configs = getattr(self, "item_configs", [])
        self.item_configs.append((args, dict(kwargs)))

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

    def bind(self, sequence=None, func=None, add=None):
        # 붙은 처리기를 직접 불러 볼 수 있게 남겨 둔다 (v1.6.2)
        self.bound = getattr(self, "bound", {})
        if sequence:
            self.bound[sequence] = func
        return "bind"

    def columnconfigure(self, index, cnf=None, **kwargs):
        self.column_config = getattr(self, "column_config", {})
        self.column_config[index] = dict(cnf or {}, **kwargs)

    def rowconfigure(self, index, cnf=None, **kwargs):
        self.row_config = getattr(self, "row_config", {})
        self.row_config[index] = dict(cnf or {}, **kwargs)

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

    def geometry(self, *args):
        if args:
            self.geometry_value = args[0]
            return None
        return getattr(self, "geometry_value", "1000x780+0+0")

    def minsize(self, *args):
        if args:
            self.minsize_value = tuple(args)
            return None
        return getattr(self, "minsize_value", (1, 1))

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
        self.destroyed = True

    def transient(self, *args, **kwargs):
        pass

    def resizable(self, *args, **kwargs):
        pass

    def grab_set(self):
        self.grabbed = True

    def grab_release(self):
        self.grabbed = False

    def wait_window(self, *args, **kwargs):
        # 가짜 창은 바로 닫힌 것으로 본다 (대화상자 안에서 이벤트 루프를 돌리지 않는다)
        return None


class FakeRoot(FakeWidget):
    pass


class FakeNotebook(FakeWidget):
    """ttk.Notebook 스텁 — 탭을 실제로 담고, 어떤 탭이 붙었는지 검사할 수 있게 한다."""

    def __init__(self, master=None, **kwargs):
        super().__init__(master, **kwargs)
        self.tab_list = []
        self.selected_tab = None

    def add(self, child, **kwargs):
        self.tab_list.append((child, kwargs.get("text", "")))
        self.children.append(child) if child not in self.children else None

    def select(self, child=None):
        self.selected_tab = child

    def index(self, child):
        for position, (item, _text) in enumerate(self.tab_list):
            if item is child:
                return position
        return None

    def tabs(self):
        return tuple(f"tab-{position}" for position, _item in enumerate(self.tab_list))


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
        Toplevel=FakeWidget,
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
        Notebook=FakeNotebook,
        Style=FakeStyle,
    )
    popups = Popups()
    monkeypatch.setattr(module, "tk", tk)
    monkeypatch.setattr(module, "ttk", ttk)
    monkeypatch.setattr(module, "messagebox", popups)
    monkeypatch.setattr(module, "filedialog", types.SimpleNamespace(askdirectory=lambda **kw: ""))
    monkeypatch.setattr(module, "TK_AVAILABLE", True)
    return popups

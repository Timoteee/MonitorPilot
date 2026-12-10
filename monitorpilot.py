import sys
import os
import json
import ctypes
from ctypes import wintypes
from datetime import datetime, timedelta
from pathlib import Path
from PySide6.QtCore import Qt, QTimer, QTime, QAbstractNativeEventFilter
from PySide6.QtGui import QAction, QIcon, QPixmap, QPainter, QColor
from PySide6.QtWidgets import (QApplication, QWidget, QLabel, QPushButton, QCheckBox,
    QVBoxLayout, QHBoxLayout, QTimeEdit, QComboBox, QSystemTrayIcon, QMenu,
    QMessageBox, QFrame, QGridLayout)

VERSION = "1.0.1"
TEST_OFF_MS = 5000
CONFIG = Path(os.getenv("LOCALAPPDATA", str(Path.home()))) / "MonitorPilot" / "settings.json"
DEFAULT = dict(start="05:00", end="15:00", days=list(range(7)), enabled=True,
               wake="Ctrl+Alt+F9", resume="Ctrl+Alt+F10", enforce=True,
               keep_awake=True, startup=False)
KEYS = [f"{mod}+F{n}" for mod in ("Ctrl+Alt", "Ctrl+Shift", "Win+Alt") for n in range(1, 13)]

def load():
    try:
        data = json.loads(CONFIG.read_text(encoding="utf-8"))
        cfg = {**DEFAULT, **data}
        for k in ("start", "end"):
            datetime.strptime(cfg[k], "%H:%M")
        if cfg["start"] == cfg["end"] or not isinstance(cfg["days"], list):
            raise ValueError("Invalid schedule")
        if any(d not in range(7) for d in cfg["days"]):
            raise ValueError("Invalid days")
        if cfg["wake"] not in KEYS or cfg["resume"] not in KEYS or cfg["wake"] == cfg["resume"]:
            raise ValueError("Invalid shortcuts")
        return cfg
    except (OSError, ValueError, TypeError, KeyError):
        return DEFAULT.copy()

def bounds(now, cfg):
    result = []
    start = datetime.strptime(cfg["start"], "%H:%M").time()
    end = datetime.strptime(cfg["end"], "%H:%M").time()
    for offset in range(-1, 8):
        day = now.date() + timedelta(days=offset)
        if day.weekday() in cfg["days"]:
            a = datetime.combine(day, start)
            b = datetime.combine(day, end) + timedelta(days=int(end <= start))
            result.append((a, b))
    return result

def active_window(now, cfg):
    return next(((a,b) for a,b in bounds(now,cfg) if a <= now < b), None)

class Native(QAbstractNativeEventFilter):
    def __init__(self, app):
        super().__init__()
        self.app = app
    def nativeEventFilter(self, event_type, message):
        msg = wintypes.MSG.from_address(int(message))
        if msg.message == 0x0312:
            if msg.wParam == 1:
                self.app.wake()
                return True, 0
            if msg.wParam == 2:
                self.app.resume()
                return True, 0
        return False, 0

class Pilot(QWidget):
    def __init__(self):
        super().__init__()
        self.cfg = load()
        self.override = None
        self.requested_off = False
        self.last_off = datetime.min
        self.user32 = ctypes.windll.user32
        self.kernel = ctypes.windll.kernel32
        self.user32.SendMessageTimeoutW.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM, wintypes.UINT, wintypes.UINT, ctypes.POINTER(ctypes.c_size_t)]
        self.user32.SendMessageTimeoutW.restype = wintypes.LPARAM
        self.kernel.SetThreadExecutionState.argtypes = [wintypes.DWORD]
        self.kernel.SetThreadExecutionState.restype = wintypes.DWORD
        self.setWindowTitle("MonitorPilot")
        self.resize(700, 730)
        self.setMinimumWidth(560)
        self.setStyleSheet("""
            QWidget {background:#101722;color:#e7edf7;font-family:'Segoe UI';font-size:14px;}
            QFrame#panel {background:#192435;border:1px solid #2b394d;border-radius:13px;}
            QFrame#panel QLabel,QFrame#panel QCheckBox {background:transparent;}
            QLabel#heading {font-size:29px;font-weight:700;}
            QLabel#muted {color:#a4b3c8;}
            QLabel#status {font-size:25px;font-weight:700;color:#7dd3fc;}
            QPushButton {background:#26374e;border:1px solid #405571;border-radius:8px;padding:10px 15px;}
            QPushButton:hover {background:#354c69;}
            QPushButton#primary {background:#2563eb;border:0;color:white;font-weight:600;}
            QTimeEdit,QComboBox {background:#101722;border:1px solid #405571;border-radius:7px;padding:8px;}
            QCheckBox {spacing:8px;}
        """)
        root = QVBoxLayout(self)
        root.setContentsMargins(26,22,26,22)
        root.setSpacing(14)
        title = QLabel("MonitorPilot"); title.setObjectName("heading"); root.addWidget(title)
        self.label(root,"Display power, on your schedule.","muted")
        dash = self.panel(root)
        self.label(dash,"CURRENT MODE","muted")
        self.status = self.label(dash,"Starting…","status")
        self.next = self.label(dash,"","muted")
        row = QHBoxLayout(); dash.addLayout(row)
        self.button(row,"Wake / override",self.wake,True)
        self.button(row,"Resume schedule",self.resume)
        self.test_button = self.button(row,"Test off (5 sec)",self.test_off)
        self.test_button.setToolTip("Briefly turn off all displays. Your wake shortcut ends the test early.")
        schedule = self.panel(root)
        self.label(schedule,"Weekly schedule")
        times = QHBoxLayout(); schedule.addLayout(times)
        self.label(times,"Off at")
        self.start = QTimeEdit(QTime.fromString(self.cfg["start"],"HH:mm"))
        self.start.setDisplayFormat("hh:mm AP"); times.addWidget(self.start)
        self.label(times,"On at")
        self.end = QTimeEdit(QTime.fromString(self.cfg["end"],"HH:mm"))
        self.end.setDisplayFormat("hh:mm AP"); times.addWidget(self.end)
        days = QHBoxLayout(); schedule.addLayout(days)
        self.days = []
        for i,name in enumerate(("Mon","Tue","Wed","Thu","Fri","Sat","Sun")):
            cb = QCheckBox(name); cb.setChecked(i in self.cfg["days"]); days.addWidget(cb); self.days.append(cb)
        self.enabled = self.check(schedule,"Enable automatic schedule","enabled")
        self.enforce = self.check(schedule,"Reapply display-off after accidental input","enforce")
        self.keep = self.check(schedule,"Keep PC awake during scheduled off-hours","keep_awake")
        controls = self.panel(root)
        self.label(controls,"Keyboard shortcuts")
        grid = QGridLayout(); controls.addLayout(grid)
        self.wake_key = QComboBox(); self.resume_key = QComboBox()
        for i,(name,box,key) in enumerate((("Wake all monitors",self.wake_key,"wake"),("Resume automation",self.resume_key,"resume"))):
            box.addItems(KEYS); box.setCurrentText(self.cfg[key]); grid.addWidget(QLabel(name),i,0); grid.addWidget(box,i,1)
        self.startup = self.check(controls,"Start with Windows (system tray)","startup")
        bottom = QHBoxLayout(); root.addLayout(bottom)
        self.button(bottom,"Save settings",self.save,True)
        self.button(bottom,"Hide to tray",self.hide)
        self.label(root,"v"+VERSION+"  •  Timoteee","muted")
        pix = QPixmap(64,64); pix.fill(Qt.GlobalColor.transparent)
        p = QPainter(pix); p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setBrush(QColor("#2563eb")); p.setPen(Qt.PenStyle.NoPen); p.drawRoundedRect(5,9,54,38,6,6)
        p.setBrush(QColor("#7dd3fc")); p.drawRect(28,47,8,8); p.drawRoundedRect(18,55,28,4,2,2); p.end()
        self.setWindowIcon(QIcon(pix))
        self.tray = QSystemTrayIcon(QIcon(pix),self)
        menu = QMenu()
        for label, fn in (("Open MonitorPilot",self.showNormal),("Wake / override",self.wake),("Resume schedule",self.resume),("Exit",self.quit)):
            action = menu.addAction(label); action.triggered.connect(fn)
        self.tray.setContextMenu(menu); self.menu = menu
        self.tray.activated.connect(lambda reason: self.showNormal() if reason == QSystemTrayIcon.ActivationReason.DoubleClick else None)
        self.tray.show()
        self.hwnd = int(self.winId())
        self.native = Native(self); QApplication.instance().installNativeEventFilter(self.native)
        self.hotkeys_ok = self.register(self.cfg)
        self.test_timer = QTimer(self)
        self.test_timer.setSingleShot(True)
        self.test_timer.setTimerType(Qt.TimerType.PreciseTimer)
        self.test_timer.timeout.connect(self.finish_test)
        self.timer = QTimer(self); self.timer.timeout.connect(self.tick); self.timer.start(1000)
        # Start with a brief grace period so the user can see the controls.
        QTimer.singleShot(5000,self.tick)
    def label(self, layout, text, style=""):
        w = QLabel(text); w.setObjectName(style); layout.addWidget(w); return w
    def panel(self, root):
        frame = QFrame(); frame.setObjectName("panel"); root.addWidget(frame)
        layout = QVBoxLayout(frame); layout.setContentsMargins(16,14,16,14); layout.setSpacing(10); return layout
    def button(self, layout, title, callback, primary=False):
        b = QPushButton(title); b.clicked.connect(callback)
        if primary: b.setObjectName("primary")
        layout.addWidget(b)
        return b
    def check(self, layout, title, key):
        c = QCheckBox(title); c.setChecked(self.cfg[key]); layout.addWidget(c); return c
    def register(self,cfg):
        for i in (1,2): self.user32.UnregisterHotKey(self.hwnd,i)
        for i,key in enumerate(("wake","resume"),1):
            parts = cfg[key].split("+")
            mods = sum({"Alt":1,"Ctrl":2,"Shift":4,"Win":8}[x] for x in parts[:-1]) | 0x4000
            if not self.user32.RegisterHotKey(self.hwnd,i,mods,0x6f+int(parts[-1][1:])):
                for j in (1,2): self.user32.UnregisterHotKey(self.hwnd,j)
                return False
        return True
    def power(self,off):
        result = ctypes.c_size_t()
        ok = self.user32.SendMessageTimeoutW(0xffff,0x0112,0xf170,2 if off else -1,2,150,ctypes.byref(result))
        self.requested_off = off
        return bool(ok)
    def scheduled_off(self, window):
        return bool(self.cfg["enabled"] and self.hotkeys_ok and window and self.override != window)
    def test_off(self):
        if self.test_timer.isActive() or not self.hotkeys_ok:
            return
        now = datetime.now()
        if self.scheduled_off(active_window(now,self.cfg)):
            self.tick()
            return
        self.test_timer.start(TEST_OFF_MS)
        self.tick()
        if not self.power(True):
            self.finish_test()
            QMessageBox.warning(self,"Display test","Windows did not confirm the display-off command. A wake command was sent.")
    def finish_test(self):
        self.test_timer.stop()
        self.power(False)
        # If the schedule began during the test, keep the displays awake so the
        # user can see the result. Resume schedule restores the off interval.
        window = active_window(datetime.now(),self.cfg)
        if self.scheduled_off(window):
            self.override = window
        self.tick()
    def wake(self):
        self.test_timer.stop()
        self.override = active_window(datetime.now(),self.cfg)
        self.power(False); self.tick()
    def resume(self):
        if self.test_timer.isActive():
            self.test_timer.stop()
            self.power(False)
        self.override = None
        self.tick()
    def tick(self):
        now = datetime.now()
        window = active_window(now,self.cfg)
        if self.override != window: self.override = None
        off = self.scheduled_off(window)
        testing = self.test_timer.isActive()
        self.test_button.setEnabled(self.hotkeys_ok and not testing and not off)
        if testing:
            self.kernel.SetThreadExecutionState(0x80000001)
            status = "Testing display standby"
            self.status.setText(status)
            self.next.setText("Automatically wakes after 5 seconds • " + self.cfg["wake"] + " wakes now")
            self.tray.setToolTip("MonitorPilot — "+status)
            return
        self.kernel.SetThreadExecutionState(0x80000000 | (1 if off and self.cfg["keep_awake"] else 0))
        if off:
            if not self.requested_off or (self.cfg["enforce"] and (now-self.last_off).total_seconds()>=5):
                self.power(True); self.last_off = now
        elif self.requested_off:
            self.power(False)
        if not self.hotkeys_ok:
            status = "Paused • shortcut conflict"
        elif not self.cfg["enabled"]:
            status = "Schedule disabled"
        elif self.override:
            status = "Awake • temporary override"
        elif off:
            status = "Scheduled off • standby requested"
        else:
            status = "Awake • schedule armed"
        self.status.setText(status)
        next_time = window[1] if window else next((a for a,b in bounds(now,self.cfg) if a>now),None)
        self.next.setText(("Next change: "+next_time.strftime("%a, %d %b at %I:%M %p")) if next_time and self.cfg["enabled"] else "No automatic transition")
        self.tray.setToolTip("MonitorPilot — "+status)
    def save(self):
        cfg = dict(start=self.start.time().toString("HH:mm"),end=self.end.time().toString("HH:mm"),
                   days=[i for i,c in enumerate(self.days) if c.isChecked()],enabled=self.enabled.isChecked(),
                   wake=self.wake_key.currentText(),resume=self.resume_key.currentText(),
                   enforce=self.enforce.isChecked(),keep_awake=self.keep.isChecked(),startup=self.startup.isChecked())
        if cfg["start"]==cfg["end"] or cfg["wake"]==cfg["resume"]:
            QMessageBox.warning(self,"Check settings","Choose different times and different shortcuts."); return
        if not self.register(cfg):
            self.hotkeys_ok=self.register(self.cfg)
            QMessageBox.warning(self,"Shortcut unavailable","Another application may already use one of these shortcuts."); return
        try:
            CONFIG.parent.mkdir(parents=True,exist_ok=True)
            temp=CONFIG.with_suffix(".tmp"); temp.write_text(json.dumps(cfg,indent=2),encoding="utf-8"); temp.replace(CONFIG)
            import winreg
            with winreg.CreateKey(winreg.HKEY_CURRENT_USER,r"Software\Microsoft\Windows\CurrentVersion\Run") as key:
                if cfg["startup"]:
                    command = '"'+sys.executable+'"'
                    if not getattr(sys,"frozen",False): command += ' "'+str(Path(__file__).resolve())+'"'
                    winreg.SetValueEx(key,"MonitorPilot",0,winreg.REG_SZ,command+" --tray")
                else:
                    try: winreg.DeleteValue(key,"MonitorPilot")
                    except FileNotFoundError: pass
        except OSError as exc:
            self.hotkeys_ok=self.register(self.cfg)
            QMessageBox.warning(self,"Settings error",str(exc)); return
        self.cfg=cfg; self.hotkeys_ok=True; self.override=None
        self.tray.showMessage("MonitorPilot","Settings saved.")
        QTimer.singleShot(1500,self.tick)
    def closeEvent(self,event):
        event.ignore(); self.hide()
    def quit(self):
        self.test_timer.stop()
        self.timer.stop()
        self.power(False)
        self.kernel.SetThreadExecutionState(0x80000000)
        for i in (1,2): self.user32.UnregisterHotKey(self.hwnd,i)
        self.tray.hide(); QApplication.instance().quit()

def main():
    if sys.platform != "win32":
        raise SystemExit("MonitorPilot requires Windows.")
    kernel = ctypes.windll.kernel32
    kernel.CreateMutexW.restype = wintypes.HANDLE
    kernel.CreateMutexW(None,False,"Local\\MonitorPilot")
    if kernel.GetLastError()==183: return
    app=QApplication(sys.argv); app.setQuitOnLastWindowClosed(False)
    pilot=Pilot()
    if "--tray" not in sys.argv: pilot.show()
    sys.exit(app.exec())

if __name__=="__main__": main()

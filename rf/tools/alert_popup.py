"""On-screen alert for the laptop car unit: a window above every other window that appears when an
emergency vehicle is approaching and hides by itself once it has gone.

laptop_car_unit.py starts this as its own process and writes one JSON line per change to its stdin:
    {"level": 0|1|2, "vehicle": "ambulance", "id": 1, "dist": 23}
Try it on its own:  python rf/tools/alert_popup.py --demo
"""
import json
import queue
import sys
import threading
import time
import tkinter as tk

SAFE, CAUTION, DANGER = 0, 1, 2
VEHICLE_AR = {"ambulance": "عربية إسعاف", "fire": "عربية مطافي"}
TEXT = {
    CAUTION: ("انتبه", "{v} جاية ناحيتك", "خليك على يمين الطريق واستعد تفسحلها"),
    DANGER: ("وسّع يمين دلوقتي", "{v} قريبة جداً منك", "افسح الطريق فوراً"),
}
BG = {CAUTION: "#ffcc00", DANGER: "#ff3b30"}
FG = {CAUTION: "#111111", DANGER: "#ffffff"}
FONT = "Segoe UI" if sys.platform.startswith("win") else "DejaVu Sans"


class Popup:
    def __init__(self, inbox):
        self.inbox = inbox
        self.level = SAFE
        self.dismissed_until = 0.0          # clicking hides it for this event
        self.flash = False
        r = self.root = tk.Tk()
        r.title("NAJDA")
        r.overrideredirect(True)            # no title bar
        r.attributes("-topmost", True)
        try:
            r.attributes("-alpha", 0.96)
        except tk.TclError:
            pass
        w, h = 720, 230
        x = (r.winfo_screenwidth() - w) // 2
        self.geom = f"{w}x{h}+{x}+40"
        r.geometry(self.geom)
        self.frame = tk.Frame(r, bd=0)
        self.frame.pack(fill="both", expand=True)
        self.title = tk.Label(self.frame, font=(FONT, 40, "bold"))
        self.sub = tk.Label(self.frame, font=(FONT, 22, "bold"))
        self.hint = tk.Label(self.frame, font=(FONT, 15))
        self.dist = tk.Label(self.frame, font=(FONT, 15))
        for wdg in (self.title, self.sub, self.hint, self.dist):
            wdg.pack(pady=(6, 0))
        for wdg in (r, self.frame, self.title, self.sub, self.hint, self.dist):
            wdg.bind("<Button-1>", self.dismiss)
        r.withdraw()
        r.after(100, self.poll)
        r.after(300, self.blink)

    def dismiss(self, _e=None):
        self.dismissed_until = time.monotonic() + 15
        self.root.withdraw()

    def paint(self, bg, fg):
        for wdg in (self.root, self.frame, self.title, self.sub, self.hint, self.dist):
            wdg.configure(bg=bg)
        for wdg in (self.title, self.sub, self.hint, self.dist):
            wdg.configure(fg=fg)

    def show(self, msg):
        lv = msg.get("level", SAFE)
        if lv == SAFE:
            self.level = SAFE
            self.dismissed_until = 0.0
            self.root.withdraw()
            return
        if lv > self.level:                 # getting worse always shows again, even after a click
            self.dismissed_until = 0.0
        self.level = lv
        v = VEHICLE_AR.get(msg.get("vehicle"), "عربية طوارئ")
        t, s, hnt = TEXT[lv]
        self.title.configure(text=t)
        self.sub.configure(text=s.format(v=v))
        self.hint.configure(text=hnt)
        d = msg.get("dist")
        self.dist.configure(text=f"≈ {d:.0f} m" if isinstance(d, (int, float)) else "")
        self.paint(BG[lv], FG[lv])
        if time.monotonic() >= self.dismissed_until:
            self.root.deiconify()
            self.root.geometry(self.geom)
            self.root.lift()
            self.root.attributes("-topmost", True)

    def poll(self):
        try:
            while True:
                msg = self.inbox.get_nowait()
                if msg is None:
                    self.root.destroy()
                    return
                self.show(msg)
        except queue.Empty:
            pass
        self.root.after(100, self.poll)

    def blink(self):
        if self.level == DANGER:
            self.flash = not self.flash
            self.paint("#ffffff" if self.flash else BG[DANGER], BG[DANGER] if self.flash else FG[DANGER])
        self.root.after(300, self.blink)


def read_stdin(inbox):
    for line in sys.stdin:
        try:
            inbox.put(json.loads(line))
        except ValueError:
            pass
    inbox.put(None)                         # parent closed the pipe: quit


def demo(inbox):
    steps = [(SAFE, None, 2), (CAUTION, 70, 4), (CAUTION, 45, 3), (DANGER, 20, 5), (CAUTION, 40, 2), (SAFE, None, 2)]
    for lv, d, s in steps:
        inbox.put({"level": lv, "vehicle": "ambulance", "id": 1, "dist": d})
        time.sleep(s)
    inbox.put(None)


if __name__ == "__main__":
    q = queue.Queue()
    threading.Thread(target=demo if "--demo" in sys.argv else read_stdin, args=(q,), daemon=True).start()
    Popup(q).root.mainloop()

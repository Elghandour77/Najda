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
from pathlib import Path

SAFE, CAUTION, DANGER = 0, 1, 2
VEHICLE_AR = {"ambulance": "عربية إسعاف", "fire": "عربية مطافي"}
TEXT = {
    CAUTION: ("انتبه", "{v} جاية وراك", "خليك على يمين الطريق"),
    DANGER: ("وسع يمين حالا", "{v} قريبة منك جدا", "افسح لها الطريق"),
}
BG = {CAUTION: "#ffcc00", DANGER: "#ff3b30"}
FG = {CAUTION: "#111111", DANGER: "#ffffff"}
FONT = "Segoe UI" if sys.platform.startswith("win") else "DejaVu Sans"
SIZES = (46, 26, 18, 18)                 # title, vehicle line, hint, distance

# Tk does not join Arabic letters on every system, so the lines are drawn as pictures:
# arabic_reshaper picks the joined letter forms, python-bidi puts them right-to-left, Pillow draws them.
try:
    import arabic_reshaper
    from bidi import get_display
    from PIL import Image, ImageDraw, ImageFont, ImageTk
    _FONT_FILES = [r"C:\Windows\Fonts\tahomabd.ttf", r"C:\Windows\Fonts\arialbd.ttf",
                   r"C:\Windows\Fonts\segoeuib.ttf", "/System/Library/Fonts/Supplemental/Arial Bold.ttf",
                   "/usr/share/fonts/truetype/noto/NotoSansArabic-Bold.ttf",
                   "/usr/share/fonts/truetype/noto/NotoNaskhArabic-Bold.ttf",
                   "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"]
    _FONT_FILE = next(f for f in _FONT_FILES if Path(f).exists())
    _fonts = {}

    def line_image(text, size, fg, bg):
        f = _fonts.get(size) or _fonts.setdefault(size, ImageFont.truetype(_FONT_FILE, size,
                                                                          layout_engine=ImageFont.Layout.BASIC))
        shown = get_display(arabic_reshaper.reshape(text))
        x0, y0, x1, y1 = f.getbbox(shown)
        im = Image.new("RGB", (max(1, x1 - x0 + 8), int(size * 1.45)), bg)
        ImageDraw.Draw(im).text((4 - x0, (im.height - (y1 - y0)) // 2 - y0), shown, font=f, fill=fg)
        return ImageTk.PhotoImage(im)
except Exception:                         # missing packages or font: Tk draws the text itself
    line_image = None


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
        w, h = 720, 215
        x = (r.winfo_screenwidth() - w) // 2
        self.geom = f"{w}x{h}+{x}+40"
        r.geometry(self.geom)
        self.frame = tk.Frame(r, bd=0)
        self.frame.pack(fill="both", expand=True)
        self.inner = tk.Frame(self.frame, bd=0)
        self.inner.pack(expand=True)          # keeps the lines centred
        self.title = tk.Label(self.inner, font=(FONT, 40, "bold"))
        self.sub = tk.Label(self.inner, font=(FONT, 22, "bold"))
        self.hint = tk.Label(self.inner, font=(FONT, 15))
        self.dist = tk.Label(self.inner, font=(FONT, 15))
        self.lines = [self.title, self.sub, self.hint, self.dist]
        self.texts = ["", "", "", ""]
        self.pics = []                      # keep the pictures alive while Tk shows them
        for wdg in self.lines:
            wdg.pack(pady=(4, 0))
        for wdg in (r, self.frame, self.inner, self.title, self.sub, self.hint, self.dist):
            wdg.bind("<Button-1>", self.dismiss)
        r.withdraw()
        r.after(100, self.poll)
        r.after(300, self.blink)

    def dismiss(self, _e=None):
        self.dismissed_until = time.monotonic() + 15
        self.root.withdraw()

    def paint(self, bg, fg):
        for wdg in (self.root, self.frame, self.inner, *self.lines):
            wdg.configure(bg=bg)
        if line_image:
            self.pics = [line_image(t, sz, fg, bg) if t else None for t, sz in zip(self.texts, SIZES)]
            for wdg, pic in zip(self.lines, self.pics):
                wdg.configure(image=pic or "", text="")
        else:
            for wdg, t in zip(self.lines, self.texts):
                wdg.configure(fg=fg, text=t)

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
        d = msg.get("dist")
        self.texts = [t, s.format(v=v), hnt, f"على بعد حوالي {d:.0f} متر" if isinstance(d, (int, float)) else ""]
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

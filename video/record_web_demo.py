"""Screen recording of the web demo (satellite map) with a visible cursor. Windows: record_web_demo.bat
Serves the built demo from video/web_demo_build on :8091, plays it once, writes video/out/web_demo/*.webm + marks.json."""
import functools, http.server, threading
from pathlib import Path
HERE = Path(__file__).resolve().parent
OUT = HERE / "out" / "web_demo"
def serve():
    h = functools.partial(http.server.SimpleHTTPRequestHandler, directory=str(HERE / "web_demo_build"))
    h.log_message = lambda *a, **k: None
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 8091), h)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
import asyncio, json, time
from playwright.async_api import async_playwright
CURSOR = """
(() => { const c = document.createElement('div'); c.id='fake-cursor';
 c.style.cssText='position:fixed;left:0;top:0;width:22px;height:22px;z-index:99999;pointer-events:none;transform:translate(-3px,-2px);transition:transform .08s';
 c.innerHTML='<svg width="22" height="22" viewBox="0 0 24 24"><path d="M4 2l15 11-6.5 1.2L16 21l-3 1.4-3.4-6.8L4 20z" fill="#fff" stroke="#000" stroke-width="1.3" stroke-linejoin="round"/></svg>';
 document.body.appendChild(c);
 addEventListener('mousemove', e => { c.style.left = e.clientX + 'px'; c.style.top = e.clientY + 'px'; }, true);
 addEventListener('mousedown', () => c.style.transform='translate(-3px,-2px) scale(.82)', true);
 addEventListener('mouseup', () => c.style.transform='translate(-3px,-2px)', true); })();
"""
async def glide(pg, x0, y0, x1, y1, steps=40):
    for i in range(1, steps + 1):
        t = i / steps; t = t * t * (3 - 2 * t)
        await pg.mouse.move(x0 + (x1 - x0) * t, y0 + (y1 - y0) * t)
        await pg.wait_for_timeout(16)

async def main():
    marks = {}
    async with async_playwright() as p:
        try:
            b = await p.chromium.launch(channel="chrome")
        except Exception:
            b = await p.chromium.launch()
        ctx = await b.new_context(viewport={"width": 1920, "height": 1080}, record_video_dir=str(OUT),
                                  record_video_size={"width": 1920, "height": 1080})
        pg = await ctx.new_page(); t0 = time.time()
        await pg.goto("http://127.0.0.1:8091/index.html")
        await pg.wait_for_timeout(9000)   # satellite tiles
        await pg.evaluate(CURSOR)
        cur = (1500, 760); await pg.mouse.move(*cur)
        await pg.wait_for_timeout(1500)
        run = pg.get_by_role("button", name="تشغيل السيناريو"); bb = await run.bounding_box()
        tgt = (bb["x"] + bb["width"] / 2, bb["y"] + bb["height"] / 2)
        await glide(pg, *cur, *tgt); cur = tgt
        await pg.wait_for_timeout(400); await pg.mouse.down(); await pg.mouse.up()
        marks["trigger"] = time.time() - t0
        appr = pg.get_by_role("button", name="موافقة على الإرسال")
        for _ in range(240):
            if await appr.is_enabled(): break
            await pg.wait_for_timeout(500)
        marks["ready"] = time.time() - t0
        await pg.wait_for_timeout(2500)
        bb = await appr.bounding_box(); tgt = (bb["x"] + bb["width"] / 2, bb["y"] + bb["height"] / 2)
        await glide(pg, *cur, *tgt); cur = tgt
        await pg.wait_for_timeout(500); await pg.mouse.down(); await pg.mouse.up()
        marks["approve"] = time.time() - t0
        await glide(pg, *cur, 1500, 760)
        for _ in range(300):
            if await pg.get_by_text("الوحدات وصلت").count(): break
            await pg.wait_for_timeout(500)
        marks["arrived"] = time.time() - t0
        await pg.wait_for_timeout(14000)
        marks["end"] = time.time() - t0
        await ctx.close(); await b.close()
    json.dump(marks, open(OUT / "marks.json", "w")); print(marks)
OUT.mkdir(parents=True, exist_ok=True)
for f in OUT.glob("*.webm"):
    f.unlink()
serve()
asyncio.run(main())

"""Send one test message with the bot in .env. Run from backend/:  python scripts/check_telegram.py"""
import asyncio
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from najda import config  # noqa: E402,F401  (loads .env)
from najda.notify import Telegram  # noqa: E402

t = Telegram.from_env()
if not t.enabled:
    sys.exit("Set TELEGRAM_BOT_TOKEN and TELEGRAM_CHAT_ID in .env first.")
ok = asyncio.run(t.send("نجدة | رسالة تجربة. لو وصلتك يبقى البوت شغال مع غرفة العمليات."))
print("SENT" if ok else f"FAILED: {t.last_error}")

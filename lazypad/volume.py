"""System output volume through AppleScript (`osascript`).

Slider drags arrive much faster than osascript runs, so only the newest
requested level is applied: older pending values are dropped.
"""

import asyncio
import logging

log = logging.getLogger(__name__)


async def _osascript(*lines: str) -> str:
    args = ["osascript"]
    for line in lines:
        args += ["-e", line]
    proc = await asyncio.create_subprocess_exec(
        *args, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE
    )
    out, err = await proc.communicate()
    if proc.returncode != 0:
        log.warning("osascript failed: %s", err.decode().strip())
    return out.decode().strip()


class Volume:
    def __init__(self) -> None:
        self.level: int | None = None  # None when the output device has no volume control
        self.muted = False
        self._pending: int | None = None
        self._wake = asyncio.Event()
        self._lock = asyncio.Lock()
        self._worker: asyncio.Task | None = None

    def start(self) -> None:
        self._worker = asyncio.create_task(self._run())

    async def refresh(self) -> tuple[int | None, bool]:
        async with self._lock:
            out = await _osascript("get volume settings")
        # "output volume:42, input volume:50, alert volume:100, output muted:false"
        fields = dict(part.strip().split(":", 1) for part in out.split(",") if ":" in part)
        raw = fields.get("output volume", "")
        self.level = int(raw) if raw.isdigit() else None
        self.muted = fields.get("output muted", "false") == "true"
        return self.level, self.muted

    def set_level(self, level: int) -> None:
        self._pending = max(0, min(100, int(level)))
        self.level = self._pending
        self.muted = False
        self._wake.set()

    async def set_muted(self, muted: bool) -> None:
        self.muted = muted
        async with self._lock:
            await _osascript(f"set volume {'with' if muted else 'without'} output muted")

    async def _run(self) -> None:
        while True:
            await self._wake.wait()
            self._wake.clear()
            level, self._pending = self._pending, None
            if level is None:
                continue
            async with self._lock:
                await _osascript(
                    f"set volume output volume {level}",
                    "set volume without output muted",
                )

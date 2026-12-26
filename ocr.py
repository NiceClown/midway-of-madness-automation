"""Pack independent UI crops into one atlas per language. No files leave this machine."""
from __future__ import annotations
from i18n import tr
import base64
from collections import OrderedDict
from functools import lru_cache
import json
import os
from pathlib import Path
import queue
import subprocess
import threading
import time
import zlib
import cv2
import numpy as np

ROOT = Path(__file__).resolve().parent


class Stop(RuntimeError):
    """Fail closed. There is no automatic retry of a mouse action."""


class WindowsOCR:
    def __init__(self, check=lambda: None, *, client="ru"):
        if client not in ("ru", "en"):
            raise Stop(tr("Unknown Dota 2 language."))
        self.client = client
        self.check = check
        self.cache = OrderedDict()
        self.results = queue.Queue()
        exe = Path(os.environ["SystemRoot"]) / "System32/WindowsPowerShell/v1.0/powershell.exe"
        self.proc = subprocess.Popen(
            [str(exe), "-NoProfile", "-NonInteractive", "-Command",
             (ROOT / "winocr.ps1").read_text(encoding="utf-8")],
            stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
            env=dict(os.environ, MIDWAY_OCR_CLIENT=client),
            creationflags=subprocess.CREATE_NO_WINDOW)
        threading.Thread(target=self._reader, daemon=True).start()
        try:
            reply = self._wait(12)
            if reply != "READY":
                message = tr("Windows OCR en-US unavailable: ") if client == "en" else tr("Windows OCR ru/en-US unavailable: ")
                raise Stop(message + reply)
        except BaseException:
            self.close()
            raise

    def _reader(self):
        for line in self.proc.stdout:
            self.results.put(line.decode("utf-8", errors="replace").strip())
        self.results.put(None)

    def _wait(self, timeout=4):
        limit = time.monotonic() + timeout
        while time.monotonic() < limit:
            self.check()
            try:
                text = self.results.get(timeout=.04)
            except queue.Empty:
                continue
            if text is None:
                raise Stop(tr("OCR worker exited"))
            return text
        raise Stop(tr("OCR timeout"))

    def close(self):
        self.cache.clear()
        self.check=lambda:None
        if self.proc.poll() is None:
            self.proc.terminate()
            self.proc.wait(timeout=2)
        self.proc.stdin.close()
        self.proc.stdout.close()

    def _recognize(self, language, image):
        h, w = image.shape
        # Most of an OCR atlas is whitespace. Raw DEFLATE shortens the
        # PowerShell text pipe without altering a single input pixel.
        pixels=image.tobytes()
        if len(pixels)>=16384:
            compressor=zlib.compressobj(1,zlib.DEFLATED,-15)
            packed=compressor.compress(pixels)+compressor.flush()
            payload=b"!"+base64.b64encode(packed)
        else:
            payload=base64.b64encode(pixels)
        data = f"{language} {w} {h} ".encode() + payload + b"\n"
        self.proc.stdin.write(data)
        self.proc.stdin.flush()
        msg = json.loads(self._wait())
        if msg.get("error"):
            raise Stop("Windows OCR: " + msg["error"])
        return msg["words"]

    def batch(self, language, pieces):
        # Exact bytes only. Even a one-pixel change forces another OCR pass.
        self.check()
        lookup={k:(language,v.shape,v.tobytes()) for k,v in pieces.items()}
        values={}
        pending={}
        for k,index in lookup.items():
            if index in self.cache:
                values[k]=self.cache[index]
                self.cache.move_to_end(index)
            else:
                pending[k]=pieces[k]
        try:
            values_new=self._atlas(language,pending)
        except Stop as exc:
            if tr("merged regions") not in str(exc):
                raise
            # A large OCR word box may extend into the whitespace between
            # crops. Read each patch in isolation, never assign it by proximity.
            values_new={}
            for label,img in pending.items():
                tile=cv2.copyMakeBorder(img,28,28,16,16,cv2.BORDER_CONSTANT,value=255)
                values_new[label]=self._atlas(language,{label:tile})[label]
        for k,text in values_new.items():
            values[k]=text
            if text:
                self.cache[lookup[k]]=text
                if len(self.cache)>128:
                    self.cache.popitem(last=False)
        return values

    def _atlas(self, language, pieces):
        """Use local rectangles, never nearest-neighbour assignment across a column."""
        if not pieces:
            return {}
        margin = 32
        rects = {}
        x = y = margin
        height = 0
        for key, im in pieces.items():
            h, w = im.shape
            if x + w + margin > 2200:
                x, y = margin, height + 2 * margin
            rects[key] = (x, y, x + w, y + h)
            x += w + 2 * margin
            height = max(height, y + h)
        width = max(r[2] for r in rects.values()) + margin
        if height + margin > 3300:
            raise Stop(tr("Too many OCR regions"))
        canvas = np.full((height + margin, width), 255, dtype="uint8")
        for key, (x, y, x2, y2) in rects.items():
            canvas[y:y2, x:x2] = pieces[key]
        words = {key: [] for key in rects}
        for x, y, w, h, text in self._recognize(language, canvas):
            where = [k for k, (x1, y1, x2, y2) in rects.items()
                     if x1-5 <= x and y1-5 <= y and x+w <= x2+5 and y+h <= y2+5]
            if len(where) != 1:
                raise Stop(tr("OCR merged regions. Check scale and boundaries"))
            words[where[0]].append((y + h/2, x, text))
        def lines(tokens):
            rows = []
            for cy, x, word in sorted(tokens):
                if not rows or cy > rows[-1][0] + 14:
                    rows.append((cy, []))
                rows[-1][1].append((x, word))
            return " ".join(t for _, row in rows for _, t in sorted(row))
        return {key: lines(val) for key, val in words.items()}


def print_image(region, scale=2.4, low=115, high=188):
    """Memoize only small exact BGR crops, never a complete column."""
    if region.dtype!=np.uint8 or region.ndim!=3 or region.shape[2]!=3 or region.nbytes>65536:
        return _print_image(region,scale,low,high)
    data=np.ascontiguousarray(region).tobytes()
    return _print_image_cached(region.shape,data,scale,low,high)


@lru_cache(maxsize=128)
def _print_image_cached(shape,data,scale,low,high):
    region=np.frombuffer(data,dtype=np.uint8).reshape(shape)
    out=_print_image(region,scale,low,high)
    return np.frombuffer(out.tobytes(),dtype=out.dtype).reshape(out.shape)


def _print_image(region,scale,low,high):
    b,g,r = cv2.split(region)
    channel = cv2.min(b,cv2.min(g,r)).astype(np.float32)
    channel = cv2.resize(channel, None, fx=scale, fy=scale, interpolation=cv2.INTER_CUBIC)
    return np.clip((high - channel) * (255.0 / (high - low)), 0, 255).astype("uint8")

"""Ctrl+F for the whole screen: read it with Windows' text recognition, then match on this PC."""
import asyncio
import importlib.util
import unicodedata

from PyQt6.QtCore import QRectF
from PyQt6.QtGui import QImage

from i18n import tr
HAS_OCR = importlib.util.find_spec("winsdk") is not None


def fold(text):
    """Lower case without accents."""
    return "".join(c for c in unicodedata.normalize("NFKD", text) if not unicodedata.combining(c)).casefold()


def find_matches(lines, query):
    """lines: [[(word, QRectF)]]. Returns one rectangle per match, which may span several words."""
    needle = " ".join(fold(query).split())
    out = []
    if not needle:
        return out
    for words in lines:
        text, spans = "", []
        for word, rect in words:
            text += " " if text else ""
            start = len(text)
            text += fold(word)
            spans.append((start, len(text), rect))
        i = text.find(needle)
        while i >= 0:
            j, box = i + len(needle), QRectF()
            for a, b, r in spans:
                if a < j and b > i:
                    n = max(1, b - a)
                    x0 = r.left() + r.width() * (max(a, i) - a) / n
                    x1 = r.left() + r.width() * (min(b, j) - a) / n
                    box = box.united(QRectF(x0, r.top(), x1 - x0, r.height()))
            out.append(box)
            i = text.find(needle, j)
    return out


def read_image(image):
    """OCR a QImage on a worker thread. Rectangles are in its pixels."""
    if not HAS_OCR:
        raise RuntimeError(tr("Reading the screen needs Windows 10 or 11 and the winsdk package"))
    # Imported here, on the worker thread. See media_service for the reason.
    from winsdk.windows.graphics.imaging import BitmapPixelFormat, SoftwareBitmap
    from winsdk.windows.media.ocr import OcrEngine
    from winsdk.windows.security.cryptography import CryptographicBuffer

    async def go():
        engine = OcrEngine.try_create_from_user_profile_languages()
        if engine is None:
            raise RuntimeError(tr("Windows has no text recognition for your language. Add its language pack"))
        img, limit, scale = image, OcrEngine.max_image_dimension, 1.0
        if max(img.width(), img.height()) > limit:
            scale = limit / max(img.width(), img.height())
            img = img.scaled(int(img.width() * scale), int(img.height() * scale))
        img = img.convertToFormat(QImage.Format.Format_RGB32)
        bits = img.constBits()
        bits.setsize(img.sizeInBytes())
        buf = CryptographicBuffer.create_from_byte_array(bytes(bits))
        bmp = SoftwareBitmap.create_copy_from_buffer(buf, BitmapPixelFormat.BGRA8, img.width(), img.height())
        result = await engine.recognize_async(bmp)
        return [[(w.text, QRectF(w.bounding_rect.x / scale, w.bounding_rect.y / scale,
                                 w.bounding_rect.width / scale, w.bounding_rect.height / scale))
                 for w in line.words] for line in result.lines]
    return asyncio.run(go())

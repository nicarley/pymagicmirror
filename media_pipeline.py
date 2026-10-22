"""Bounded background capture and image processing; QPixmap stays on the UI thread."""
from concurrent.futures import ThreadPoolExecutor
import time
import cv2
import numpy as np
from PySide6.QtGui import QImage


class SourceOpenError(ValueError):
    """An actionable source-opening error safe to display to the user."""


class OpenCvMediaBackend:
    backend_name = "opencv"

    def __init__(self, source, source_kind="video"):
        self.source, self.source_kind = source, source_kind
        self.cap, self.fps = None, 0.0
        self.first_frame = None

    def start(self):
        if self.source_kind == "youtube":
            self.cap = cv2.VideoCapture(self.source, cv2.CAP_FFMPEG,
                [cv2.CAP_PROP_OPEN_TIMEOUT_MSEC, 10000, cv2.CAP_PROP_READ_TIMEOUT_MSEC, 10000])
        else:
            self.cap = cv2.VideoCapture(self.source)
        if not self.cap.isOpened():
            self.stop()
            return False
        self.fps = float(self.cap.get(cv2.CAP_PROP_FPS) or 0)
        if not 1 < self.fps <= 240:
            self.fps = 0.0
        self.cap.set(cv2.CAP_PROP_BUFFERSIZE, 1)
        return True

    def is_open(self):
        return self.cap is not None and self.cap.isOpened()

    def get_frame(self):
        if self.first_frame is not None:
            frame, self.first_frame = self.first_frame, None
            return frame
        if not self.is_open():
            return None
        ok, frame = self.cap.read()
        if not ok and self.source_kind == "video":
            self.cap.set(cv2.CAP_PROP_POS_FRAMES, 0)
            ok, frame = self.cap.read()
        return frame if ok else None

    def get_fps(self):
        return self.fps

    def stop(self):
        if self.cap is not None:
            self.cap.release()
        self.cap = None
        self.first_frame = None

    def get_volume(self):
        return 0

    def set_volume(self, value):
        pass


def effect_settings(config):
    return (bool(config.get("mirror_video", False)), int(config.get("video_rotation", 0)),
            float(config.get("background_brightness", 1.0)), int(config.get("background_blur", 0)))


def process_frame(frame, settings):
    mirror, rotation, brightness, blur = settings
    if isinstance(frame, QImage):
        source = frame.convertToFormat(QImage.Format.Format_RGB888)
        pixels = np.frombuffer(source.constBits(), dtype=np.uint8).reshape(source.height(), source.bytesPerLine())
        rgb = pixels[:, :source.width() * 3].reshape(source.height(), source.width(), 3).copy()
    else:
        rgb = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
    if mirror:
        rgb = cv2.flip(rgb, 1)
    if rotation:
        rgb = cv2.rotate(rgb, [cv2.ROTATE_90_CLOCKWISE, cv2.ROTATE_180, cv2.ROTATE_90_COUNTERCLOCKWISE][rotation - 1])
    if abs(brightness - 1.0) > 0.001:
        rgb = cv2.convertScaleAbs(rgb, alpha=max(0, brightness))
    if blur > 0:
        rgb = cv2.GaussianBlur(rgb, (blur if blur % 2 else blur + 1,) * 2, 0)
    rgb = np.ascontiguousarray(rgb)
    return QImage(rgb.data, rgb.shape[1], rgb.shape[0], rgb.strides[0], QImage.Format.Format_RGB888).copy()


class FramePipeline:
    def __init__(self, on_image, on_source):
        self.on_image, self.on_source = on_image, on_source
        self.executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix="mirror-background")
        self.generation = 0
        self.pending = None
        self.closed = False
        self.static_cache = None

    def invalidate(self):
        self.generation += 1
        self.static_cache = None
        return self.generation

    def open_source(self, factory):
        if self.closed:
            return None
        generation = self.generation
        def open_worker():
            if self.closed or generation != self.generation:
                return
            backend = None
            error = ""
            try:
                backend = factory()
                if backend is None:
                    error = "The background source could not be opened."
            except SourceOpenError as exception:
                error = str(exception)
            except Exception:
                error = "The background source could not be opened."
            if self.closed or generation != self.generation:
                if backend:
                    backend.stop()
                return
            self.on_source(generation, backend, error)
        return self.executor.submit(open_worker)

    def request(self, settings, *, backend=None, image=None, static=False):
        if self.closed or (self.pending is not None and not self.pending.done()):
            return None
        generation = self.generation
        key = (id(image), settings) if static else None
        if static and self.static_cache and self.static_cache[0] == key:
            return None
        def worker():
            started = time.perf_counter()
            try:
                frame = image if image is not None else backend.get_frame()
                if frame is None:
                    result, error = None, "No background frame is available."
                else:
                    result, error = process_frame(frame, settings), ""
            except Exception:
                result, error = None, "The background frame could not be processed."
            if self.closed or generation != self.generation:
                return
            if static and result is not None:
                self.static_cache = (key, result)
            self.on_image(generation, result, error, (time.perf_counter() - started) * 1000)
        self.pending = self.executor.submit(worker)
        return self.pending

    def retire(self, backend):
        if backend is not None and not self.closed:
            # Release only after any in-flight capture using this backend.
            self.executor.submit(backend.stop)

    def close(self, backend=None):
        if self.closed:
            return
        self.retire(backend)
        self.closed = True
        self.invalidate()
        self.executor.shutdown(wait=False)

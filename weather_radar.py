"""Download NOAA radar GIFs off-thread and play them on the Qt GUI thread."""

import time

from PySide6.QtCore import QObject, Signal, Slot, QBuffer, QIODevice, Qt
from PySide6.QtGui import QMovie


RADAR_GIF_URL = "https://radar.weather.gov/ridge/standard/CONUS_loop.gif"
RADAR_SOURCES = {
    "national": {"label": "National radar (CONUS)", "url": RADAR_GIF_URL},
    "klsx": {"label": "St. Louis radar (KLSX)",
             "url": "https://radar.weather.gov/ridge/standard/KLSX_loop.gif"},
}
MAX_GIF_BYTES = 16 * 1024 * 1024


def radar_source(settings):
    return RADAR_SOURCES.get(str(settings.get("source", "national")), RADAR_SOURCES["national"])


def download_radar(session, url=RADAR_GIF_URL):
    # Stream with both a size limit and an overall deadline; never block the GUI.
    started = time.monotonic()
    with session.get(url, timeout=(10, 15), stream=True,
                     headers={"Cache-Control": "no-cache"}) as response:
        response.raise_for_status()
        content = bytearray()
        for chunk in response.iter_content(65536):
            content.extend(chunk)
            if len(content) > MAX_GIF_BYTES or time.monotonic() - started > 30:
                raise ValueError("Radar download exceeded its limit.")
    data = bytes(content)
    if len(data) < 13 or data[:6] not in (b"GIF87a", b"GIF89a"):
        raise ValueError("The radar service did not return a GIF.")
    width = int.from_bytes(data[6:8], "little")
    height = int.from_bytes(data[8:10], "little")
    if not (0 < width <= 4096 and 0 < height <= 4096 and width * height <= 8000000):
        raise ValueError("The radar image has an unsupported size.")
    return data


class RadarPlayer(QObject):
    """Own the movie and its buffer together; ignore late worker completions."""

    result_ready = Signal(object, str)

    def __init__(self, parent, on_result, on_frame):
        super().__init__(parent)
        self.movie = None
        self.buffer = None
        self.closed = False
        self.on_result = on_result
        self.on_frame = on_frame
        self.result_ready.connect(self.receive, Qt.ConnectionType.QueuedConnection)

    @Slot(object, str)
    def receive(self, data, error):
        if not self.closed:
            self.on_result(data, error)

    def install(self, data):
        buffer = QBuffer(self)
        buffer.setData(data)
        buffer.open(QIODevice.OpenModeFlag.ReadOnly)
        movie = QMovie(buffer, b"gif", self)
        # CacheNone keeps memory bounded even for long loops.
        movie.setCacheMode(QMovie.CacheMode.CacheNone)
        if not movie.isValid() or not movie.jumpToFrame(0) or movie.currentImage().isNull():
            movie.deleteLater()
            buffer.close()
            buffer.deleteLater()
            return False
        self.release_movie()
        self.movie, self.buffer = movie, buffer
        movie.frameChanged.connect(self.on_frame)
        movie.finished.connect(self.restart)
        movie.start()
        return True

    def restart(self):
        # Also loop GIFs whose metadata requests a finite number of repeats.
        if not self.closed and self.movie:
            self.movie.start()

    def release_movie(self):
        if self.movie:
            self.movie.stop()
            self.movie.deleteLater()
            self.movie = None
        if self.buffer:
            self.buffer.close()
            self.buffer.deleteLater()
            self.buffer = None

    def close(self):
        self.closed = True
        self.release_movie()
        self.deleteLater()

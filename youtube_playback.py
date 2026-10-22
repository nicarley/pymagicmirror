"""YouTube link validation and bounded background-stream setup."""
from pathlib import Path
import re
import shutil
import sys
from urllib.parse import parse_qs, urlparse

from media_pipeline import OpenCvMediaBackend, SourceOpenError


def normalize_youtube_url(value):
    text = str(value or "").strip()
    if not text:
        raise SourceOpenError("Paste a YouTube video or live-stream link.")
    if "://" not in text:
        text = "https://" + text
    parsed = urlparse(text)
    host = (parsed.hostname or "").lower()
    if parsed.scheme not in ("https", "http") or parsed.username or parsed.password:
        raise SourceOpenError("Enter a valid YouTube video or live-stream link.")
    parts = parsed.path.strip("/").split("/")
    video_id = None
    if host in ("youtu.be", "www.youtu.be"):
        video_id = parts[0]
    elif host in ("youtube.com", "www.youtube.com", "m.youtube.com", "music.youtube.com", "youtube-nocookie.com", "www.youtube-nocookie.com"):
        if parsed.path == "/watch":
            video_id = (parse_qs(parsed.query).get("v") or [""])[0]
        elif len(parts) == 2 and parts[0] in ("shorts", "live", "embed", "v"):
            video_id = parts[1]
        elif parts[-1] == "live" and (len(parts) == 2 and parts[0].startswith("@") or len(parts) == 3 and parts[0] == "channel"):
            return "https://www.youtube.com/" + "/".join(parts)
    if not video_id or not re.fullmatch(r"[A-Za-z0-9_-]{11}", video_id):
        raise SourceOpenError("Enter a complete YouTube video or live-stream link.")
    return "https://www.youtube.com/watch?v=" + video_id


def youtube_runtime_options():
    bundled = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent)) / "youtube-runtime" / "node.exe"
    node = str(bundled) if bundled.is_file() else shutil.which("node")
    runtimes = {}
    if node:
        runtimes["node"] = {"path": node}
    deno = shutil.which("deno")
    if deno:
        runtimes["deno"] = {"path": deno}
    if not runtimes:
        raise SourceOpenError("YouTube playback support is missing. Reinstall the latest MagicMirror build, or install Node.js 22 or newer when running from source.")
    return runtimes


def preferred_stream_urls(info, quality="Best Available"):
    target = {"480p":480, "720p":720, "1080p":1080}.get(quality)
    candidates = []
    for fmt in info.get("formats") or []:
        url = fmt.get("url")
        protocol = str(fmt.get("protocol") or "").lower()
        codec = str(fmt.get("vcodec") or "none").lower()
        if not url or codec == "none" or fmt.get("has_drm") or protocol not in ("https", "http", "m3u8", "m3u8_native"):
            continue
        height = float(fmt.get("height") or 0)
        score = ("m3u8" in protocol, bool(target and height > target),
                 abs(height-target) if target else 0,
                 0 if codec.startswith(("avc", "h264")) else 1,
                 -height, -float(fmt.get("fps") or 0))
        candidates.append((score, url))
    urls = list(dict.fromkeys(url for _, url in sorted(candidates)))
    direct = info.get("url")
    if direct and info.get("vcodec") != "none" and direct not in urls:
        urls.append(direct)
    return urls


def youtube_error_message(error):
    text = str(error).lower()
    if any(word in text for word in ("sign in", "private", "members-only", "age-restricted", "not a bot")):
        return "YouTube requires sign-in for this video. Try a public video that plays without signing in."
    if any(word in text for word in ("unavailable", "removed", "copyright", "not available")):
        return "This YouTube video is unavailable. Try another video link."
    if any(word in text for word in ("timed out", "timeout", "connection", "network", "resolve", "ssl")):
        return "Could not connect to YouTube. Check the internet connection and try again."
    return "YouTube could not open this video. Try again or use another public video link."


class QuietYoutubeLogger:
    # yt-dlp errors can include signed stream URLs; show a safe summary in the UI.
    def debug(self, message): pass
    def warning(self, message): pass
    def error(self, message): pass


def open_youtube_source(url, quality, is_current=lambda: True):
    import yt_dlp
    normalized = normalize_youtube_url(url)
    options = {"quiet":True, "no_warnings":True, "logger":QuietYoutubeLogger(),
               "noplaylist":True, "socket_timeout":10, "retries":1, "extractor_retries":1,
               "js_runtimes":youtube_runtime_options(), "format":"bestvideo/best"}
    try:
        with yt_dlp.YoutubeDL(options) as downloader:
            info = downloader.extract_info(normalized, download=False)
    except Exception as error:
        raise SourceOpenError(youtube_error_message(error)) from error
    if not isinstance(info, dict):
        raise SourceOpenError("YouTube did not return a playable video. Try another link.")
    # Verify a frame before reporting success; an opened URL alone can still fail.
    for source in preferred_stream_urls(info, quality)[:5]:
        if not is_current():
            return None
        backend = OpenCvMediaBackend(source, "youtube")
        try:
            if backend.start():
                frame = backend.get_frame()
                if frame is not None and is_current():
                    backend.first_frame = frame
                    return backend
        except Exception:
            pass
        backend.stop()
    raise SourceOpenError("YouTube opened, but the video stream could not play. Try a lower quality or another video.")

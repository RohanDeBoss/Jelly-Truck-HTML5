#!/usr/bin/env python3
"""Build a single-file Jelly Truck copy without modifying jelly_truck/."""

from __future__ import annotations

import base64
import json
import mimetypes
import re
from pathlib import Path, PurePosixPath

ROOT = Path(__file__).resolve().parent
GAME = ROOT / "jelly_truck"
OUTPUT = ROOT / "JellyTruck.html"


def mime_type(path: Path) -> str:
    return {
        ".woff": "font/woff",
        ".ttf": "font/ttf",
        ".m4a": "audio/mp4",
        ".mp3": "audio/mpeg",
        ".json": "application/json",
        ".xml": "application/xml",
    }.get(path.suffix.lower()) or mimetypes.guess_type(path.name)[0] or "application/octet-stream"


def data_uri(path: Path) -> str:
    encoded = base64.b64encode(path.read_bytes()).decode("ascii")
    return f"data:{mime_type(path)};base64,{encoded}"


def key_for(path: Path) -> str:
    key = PurePosixPath(path.relative_to(GAME).as_posix()).as_posix()
    while key.startswith("./"):
        key = key[2:]
    return key.lstrip("/")


def assets_for_runtime() -> dict[str, str]:
    paths = {p for p in (GAME / "assets").rglob("*") if p.is_file()}
    # Phaser loads these JSON/XML files with XHR at runtime, including Tiled maps.
    paths.update(
        p for p in (GAME / "js").rglob("*")
        if p.is_file() and p.suffix.lower() in {".json", ".xml", ".tmx", ".tsx", ".csv"}
    )
    return {key_for(p): data_uri(p) for p in sorted(paths)}


def inline_css_urls(css: str, css_path: Path) -> str:
    pattern = re.compile(r"url\(\s*(?P<quote>['\"]?)(?P<url>.*?)(?P=quote)\s*\)", re.IGNORECASE)

    def replace(match: re.Match[str]) -> str:
        url = match.group("url").strip()
        if not url or url.startswith(("data:", "http:", "https:", "//", "#")):
            return match.group(0)
        relative = url.split("?", 1)[0].split("#", 1)[0]
        path = (GAME / css_path.parent / relative).resolve()
        try:
            path.relative_to(GAME.resolve())
        except ValueError:
            return match.group(0)
        if not path.is_file():
            # The source references a missing orientation-only image. It was already
            # unavailable in the original folder, so keep the ordinary view unchanged.
            print(f"Note: missing CSS image {url}; keeping that background empty.")
            return "none"
        return f'url("{data_uri(path)}")'

    return pattern.sub(replace, css)


XHR_SHIM = r"""
(function () {
  "use strict";
  var assets = window.__ASSETS__;
  var lookup = Object.create(null);
  var decodedCache = Object.create(null);
  Object.keys(assets).forEach(function (key) { lookup[key.toLowerCase()] = key; });

  function findKey(value) {
    if (value && typeof value === "object" && value.url) value = value.url;
    var raw = String(value || "").split(/[?#]/, 1)[0];
    try { raw = new URL(raw, location.href).pathname; } catch (_) {}
    try { raw = decodeURIComponent(raw); } catch (_) {}
    raw = raw.replace(/\\/g, "/").replace(/^\/+/, "");
    var parts = raw.split("/").filter(function (part) { return part && part !== "."; });
    for (var i = 0; i < parts.length; i++) {
      var key = lookup[parts.slice(i).join("/").toLowerCase()];
      if (key) return key;
    }
    return null;
  }

  function decode(uri, key) {
    if (key && decodedCache[key]) return decodedCache[key];
    var comma = uri.indexOf(",");
    var mime = (uri.slice(0, comma).match(/^data:([^;,]+)/i) || [null, "application/octet-stream"])[1];
    var binary = atob(uri.slice(comma + 1));
    var bytes = new Uint8Array(binary.length);
    for (var i = 0; i < binary.length; i++) bytes[i] = binary.charCodeAt(i);
    var item = { mime: mime, bytes: bytes };
    if (key) decodedCache[key] = item;
    return item;
  }

  function makeResponse(xhr, item) {
    var type = (xhr.responseType || "").toLowerCase();
    if (type === "arraybuffer") return item.bytes.buffer.slice(item.bytes.byteOffset, item.bytes.byteOffset + item.bytes.byteLength);
    if (type === "blob") return new Blob([item.bytes], { type: item.mime });
    var text = new TextDecoder("utf-8").decode(item.bytes);
    if (type === "json") return JSON.parse(text);
    if (type === "document") return new DOMParser().parseFromString(text, item.mime.indexOf("html") >= 0 ? "text/html" : "application/xml");
    return text;
  }

  var nativeOpen = XMLHttpRequest.prototype.open;
  var nativeSend = XMLHttpRequest.prototype.send;
  XMLHttpRequest.prototype.open = function (method, url) {
    var key = findKey(url);
    this.__singleFileAssetKey = key;
    this.__singleFileAsset = key ? assets[key] : null;
    return nativeOpen.apply(this, arguments);
  };
  XMLHttpRequest.prototype.send = function () {
    var uri = this.__singleFileAsset;
    if (!uri) return nativeSend.apply(this, arguments);

    var xhr = this, item = decode(uri, xhr.__singleFileAssetKey), state = 1, aborted = false;
    var text = null;
    var response = makeResponse(xhr, item);
    function define(name, getter) {
      try { Object.defineProperty(xhr, name, { configurable: true, get: getter }); } catch (_) {}
    }
    define("readyState", function () { return state; });
    define("status", function () { return state === 4 ? 200 : 0; });
    define("statusText", function () { return state === 4 ? "OK" : ""; });
    define("response", function () { return state === 4 ? response : null; });
    define("responseText", function () {
      if (text === null) text = new TextDecoder("utf-8").decode(item.bytes);
      return text;
    });
    define("responseXML", function () {
      return item.mime.indexOf("xml") >= 0 ? new DOMParser().parseFromString(text, "application/xml") : null;
    });
    xhr.getResponseHeader = function (name) { return String(name).toLowerCase() === "content-type" ? item.mime : null; };
    xhr.getAllResponseHeaders = function () { return "content-type: " + item.mime + "\r\n"; };
    xhr.abort = function () {
      if (state === 4 || aborted) return;
      aborted = true; state = 0;
      xhr.dispatchEvent(new Event("readystatechange"));
      xhr.dispatchEvent(new Event("abort"));
      xhr.dispatchEvent(new Event("loadend"));
    };
    function fire(type, event) { xhr.dispatchEvent(event || new Event(type)); }
    fire("loadstart");
    setTimeout(function () {
      if (aborted) return;
      state = 2; fire("readystatechange");
      state = 3; fire("readystatechange");
      if (typeof ProgressEvent !== "undefined") {
        fire("progress", new ProgressEvent("progress", { lengthComputable: true, loaded: item.bytes.length, total: item.bytes.length }));
      }
      state = 4; fire("readystatechange");
      fire("load"); fire("loadend");
    }, 0);
  };

  if (window.fetch) {
    var nativeFetch = window.fetch.bind(window);
    window.fetch = function (input, init) {
      var key = findKey(input);
      if (!key) return nativeFetch(input, init);
      var item = decode(assets[key], key);
      return Promise.resolve(new Response(item.bytes, { status: 200, headers: { "Content-Type": item.mime } }));
    };
  }

  var src = Object.getOwnPropertyDescriptor(HTMLImageElement.prototype, "src");
  var nativeSetAttribute = Element.prototype.setAttribute;
  if (src && src.get && src.set) {
    Object.defineProperty(HTMLImageElement.prototype, "src", {
      configurable: true, enumerable: src.enumerable,
      get: function () { return src.get.call(this); },
      set: function (value) {
        var key = findKey(value);
        src.set.call(this, key ? assets[key] : value);
      }
    });
  }
  Element.prototype.setAttribute = function (name, value) {
    if (this instanceof HTMLImageElement && String(name).toLowerCase() === "src") {
      this.src = value;
      return;
    }
    return nativeSetAttribute.apply(this, arguments);
  };
})();
"""

AUDIO_UNLOCK_SHIM = r"""
(function () {
  var unlocked = false;
  function unlockAudio() {
    if (unlocked) return;
    var app = window.JellyTruck;
    var game = app && app.game;
    var sound = game && game.sound;
    if (!sound) return;

    var context = sound.context;
    if (!context) {
      if (sound.unlock) sound.unlock();
      unlocked = true;
      return;
    }
    if (context.state === "running") {
      unlocked = true;
      return;
    }

    var resume;
    try { resume = context.resume(); }
    catch (_) { return; }
    Promise.resolve(resume).then(function () {
      unlocked = true;
      var jt = window.jt;
      var menu = game.state && game.state.states && game.state.states.menu;
      var music = jt && jt.sfx && jt.sfx.menufx;
      if (context.state === "running" && jt && jt.game_data && jt.game_data.music === "1" &&
          menu && menu.main_menu && menu.main_menu.visible && music) {
        if (music.isPlaying) music.stop();
        jt.sfx.playMusic("menufx");
      }
    }).catch(function () { unlocked = false; });
  }

  document.addEventListener("pointerdown", unlockAudio, true);
  document.addEventListener("touchstart", unlockAudio, true);
  document.addEventListener("keydown", unlockAudio, true);
})();
"""


def build() -> None:
    if not GAME.is_dir():
        raise FileNotFoundError(f"Game source folder not found: {GAME}")
    source_files = [p for p in GAME.rglob("*") if p.is_file()]
    source_size = sum(p.stat().st_size for p in source_files)
    print(f"Total jelly_truck/ size: {source_size:,} bytes ({source_size / 1048576:.2f} MiB)")

    html = (GAME / "index.html").read_text(encoding="utf-8")
    html = re.sub(r"<link\b(?=[^>]*\brel=['\"]manifest['\"])[^>]*>", "", html, flags=re.IGNORECASE)

    css_files = {"fonts/fonts.css": Path("fonts/fonts.css"), "css/main.css": Path("css/main.css")}
    css_text = {}
    for rel, path in css_files.items():
        css = (GAME / path).read_text(encoding="utf-8")
        css_text[rel] = inline_css_urls(css, path)

    def inline_stylesheet(match: re.Match[str]) -> str:
        href = match.group("href").replace("\\", "/")
        return "<style>\n" + css_text[href] + "\n</style>" if href in css_text else match.group(0)

    html = re.sub(
        r"<link\b(?=[^>]*\brel=['\"]stylesheet['\"])[^>]*\bhref=['\"](?P<href>[^'\"]+)['\"][^>]*>",
        inline_stylesheet, html, flags=re.IGNORECASE,
    )

    assets = assets_for_runtime()
    assets_json = json.dumps(assets, ensure_ascii=True, separators=(",", ":"))
    shim = (
        "<script>window.__ASSETS__=" + assets_json + ";</script>\n<script>" + XHR_SHIM +
        "</script>\n<script>" + AUDIO_UNLOCK_SHIM + "</script>"
    )
    marker = "<!-- Required Libraries and frameworks Starts -->"
    if marker not in html:
        raise RuntimeError("Could not find the script insertion point in index.html")
    html = html.replace(marker, shim, 1)

    def inline_image(match: re.Match[str]) -> str:
        path = (GAME / match.group("src")).resolve()
        try:
            path.relative_to(GAME.resolve())
        except ValueError:
            return match.group(0)
        if not path.is_file():
            raise FileNotFoundError(f"Static HTML image not found: {match.group('src')}")
        quote = match.group("quote")
        return match.group("prefix") + quote + data_uri(path) + quote

    html = re.sub(
        r"(?P<prefix>\bsrc\s*=\s*)(?P<quote>['\"])(?P<src>assets/[^'\"]+)(?P=quote)",
        inline_image, html, flags=re.IGNORECASE,
    )

    # Remove only disabled script tags wrapped in HTML comments.
    html = re.sub(r"<!--\s*script\b.*?-->", "", html, flags=re.IGNORECASE | re.DOTALL)
    script_pattern = re.compile(
        r"<script\b[^>]*\bsrc=['\"](?P<src>js/[^'\"]+)['\"][^>]*>\s*</script\s*>",
        re.IGNORECASE | re.DOTALL,
    )
    script_order: list[str] = []

    def inline_script(match: re.Match[str]) -> str:
        rel = match.group("src").replace("\\", "/")
        path = GAME / rel
        if not path.is_file():
            raise FileNotFoundError(f"Script referenced by index.html was not found: {rel}")
        script_order.append(rel)
        source = path.read_text(encoding="utf-8", errors="replace")
        source = re.sub(r"</script", r"<\\/script", source, flags=re.IGNORECASE)
        return "<script>\n" + source + "\n</script>"

    html = script_pattern.sub(inline_script, html)
    if re.search(r"<script\b[^>]*\bsrc=['\"]js/", html, flags=re.IGNORECASE):
        raise RuntimeError("A local JavaScript file was not inlined")

    OUTPUT.write_text(html, encoding="utf-8", newline="\n")
    final_size = OUTPUT.stat().st_size
    print(f"Inlined {len(script_order)} JavaScript files in original order.")
    print(f"Embedded {len(assets)} runtime assets/data files.")
    print(f"Built {OUTPUT.name}: {final_size:,} bytes ({final_size / 1048576:.2f} MiB)")


if __name__ == "__main__":
    build()

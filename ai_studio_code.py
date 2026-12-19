import base64, json, pathlib, urllib.parse

script_dir = pathlib.Path(__file__).resolve().parent
har_file = next(script_dir.glob("*.har"))
data = json.loads(har_file.read_text(encoding="utf-8"))

prefix = "/sites/default/files/public_games/53996/"
out = script_dir / "jelly_truck"
standalone = next(
    (candidate for candidate in (script_dir.parent / "jelly_truck", out)
     if (candidate / "index.html").is_file()),
    None
)
if standalone is None:
    raise FileNotFoundError("Could not find the standalone jelly_truck/index.html")
shell_files = {
    name: (standalone / name).read_bytes()
    for name in ("index.html", "fonts/fonts.css")
}

saved = 0
for entry in data["log"]["entries"]:
    path = urllib.parse.urlparse(entry["request"]["url"]).path
    content = entry["response"]["content"]
    text = content.get("text")
    if text is None:
        continue

    if path == "/0-jelly-truck/play":
        continue
    elif prefix in path:
        rel = urllib.parse.unquote(path.split(prefix, 1)[1]).lstrip("/")
        if not rel or rel.endswith("/"):
            continue
        dest = out / rel
    else:
        continue

    dest.parent.mkdir(parents=True, exist_ok=True)
    if content.get("encoding") == "base64":
        dest.write_bytes(base64.b64decode(text))
    else:
        dest.write_text(text, encoding="utf-8")
    saved += 1

for name, content in shell_files.items():
    destination = out / name
    destination.parent.mkdir(parents=True, exist_ok=True)
    destination.write_bytes(content)
    saved += 1

print(f"Saved {saved} files to {out.resolve()} with the standalone game shell")

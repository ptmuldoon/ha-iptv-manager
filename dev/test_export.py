"""Playlist and guide links: the M3U / XMLTV builders, the link token and the local-network
check. Run: python dev/test_export.py

export.py, models.py and epg.py have no Home Assistant imports; token_for and is_local are
taken out of share.py with ast (share.py imports Home Assistant).
"""
import ast, hashlib, hmac, importlib.util, pathlib, sys, types
from ipaddress import ip_address
import xml.etree.ElementTree as ET

_here = pathlib.Path(__file__).resolve().parents[1]
PKG = _here if (_here / "export.py").exists() else _here / "custom_components" / "iptv_manager"
pkg = types.ModuleType("iptv"); pkg.__path__ = [str(PKG)]; sys.modules["iptv"] = pkg
def load(name):
    spec = importlib.util.spec_from_file_location(f"iptv.{name}", PKG / f"{name}.py")
    mod = importlib.util.module_from_spec(spec); sys.modules[f"iptv.{name}"] = mod; spec.loader.exec_module(mod)
    return mod
models = load("models"); epg = load("epg"); export = load("export")

ok = 0
def check(cond, msg):
    global ok
    assert cond, msg; ok += 1

C = models.Channel
# playlist order puts "USA | Local NBC" channels first, but the provider lists Sports first
CH = [
    C(0, 101, "US | Springfield | NBC WNBX", "http://p:80/live/u/p/101.ts", "USA | Local NBC", "http://l/wnbx.png", "WNBX.us"),
    C(1, 102, "PA | Erie | NBC WICU", "http://p:80/live/u/p/102.ts", "USA | Local NBC"),
    C(2, 201, 'US: ESPN "4K"', "http://p:80/live/u/p/201.ts", "USA | Sports", None, "ESPN.us"),
    C(3, 202, "US: ESPN 2", "http://p:80/live/u/p/202.ts", "USA | Sports"),
    C(4, 103, "NY | Rochester | NBC WHEC", "http://p:80/live/u/p/103.ts", "USA | Local NBC"),
    C(5, 301, "24/7: Star Wars", "http://p:80/live/u/p/301.ts", "24/7 | Signature"),
]
PL = models.Playlist(CH, categories=["USA | Sports", "Unused", "USA | Local NBC", "24/7 | Signature"])

order = export.export_order(PL)
check([c.number for c in order] == [201, 202, 101, 102, 103, 301], [c.number for c in order])
# place in group in the file == IPTV Manager's position_in_group
for group in PL.category_order():
    in_file = [c for c in order if c.group == group]
    check(all(PL.position_in_group(c) == i + 1 for i, c in enumerate(in_file)), f"places in {group}")

m3u = export.build_m3u(PL)
lines = m3u.splitlines()
check(lines[0] == "#EXTM3U" and len(lines) == 1 + 2 * len(CH), lines[:2])
check(lines[1].startswith('#EXTINF:-1 tvg-id="ESPN.us" tvg-name="US: ESPN \'4K\'" tvg-chno="201" group-title="USA | Sports",'), lines[1])
check(lines[2] == "http://p:80/live/u/p/201.ts", "stream link follows")
check('tvg-logo="http://l/wnbx.png"' in lines[5] and 'tvg-chno="101"' in lines[5], lines[5])
check(lines[5].endswith(",US | Springfield | NBC WNBX"), lines[5])
check('tvg-id=""' in lines[3], "no tvg-id: empty")
# a group whose name has a quote, and a name with a line break, stay one line
odd = models.Playlist([C(0, 1, "Bad\nName", "http://x/1.ts", 'Grp "A"')])
o = export.build_m3u(odd).splitlines()
check(len(o) == 3 and 'group-title="Grp \'A\'"' in o[1] and o[1].endswith(",Bad Name"), o)
# names are kept exactly (a squeezed double space would rename the group in the app)
sp = export.build_m3u(models.Playlist([C(0, 1, "AR:  Kuwait  TV", "http://x/1.ts", "AR | Kuwait -  X")])).splitlines()
check('group-title="AR | Kuwait -  X"' in sp[1] and 'tvg-name="AR:  Kuwait  TV"' in sp[1] and sp[1].endswith(",AR:  Kuwait  TV"), sp)

# guide: tvg-id becomes the guide's channel id (by name when the playlist has none)
G = epg.Guide(
    programmes={"espn.guide": [(1765130400.0, 1765134000.0, "SportsCenter & More"), (1765134000.0, 1765137600.0, "<NFL>")],
                "wnbx.guide": [(1765130400.0, 1765137600.0, "Today")],
                "orphan": [(1765130400.0, 1765137600.0, "Nobody")]},
    by_id={"espn.us": "espn.guide"}, by_name={epg.norm_name("US | Springfield | NBC WNBX"): "wnbx.guide"},
)
m3u = export.build_m3u(PL, G, "http://ha:8123/api/iptv_manager/share/t/guide.xml")
lines = m3u.splitlines()
check(lines[0] == '#EXTM3U url-tvg="http://ha:8123/api/iptv_manager/share/t/guide.xml" x-tvg-url="http://ha:8123/api/iptv_manager/share/t/guide.xml"', lines[0])
check('tvg-id="espn.guide"' in lines[1] and 'tvg-id="wnbx.guide"' in lines[5] and 'tvg-id=""' in lines[3], "guide ids")

xml = export.build_xmltv(PL, G)
root = ET.fromstring(xml)
check(root.tag == "tv" and [c.get("id") for c in root.findall("channel")] == ["espn.guide", "wnbx.guide"], "channels the playlist uses, in file order")
check(root.find("channel/display-name").text == 'US: ESPN "4K"', "display name")
progs = root.findall("programme")
check(len(progs) == 3 and progs[0].get("channel") == "espn.guide" and progs[0].findtext("title") == "SportsCenter & More", "programmes")
check(progs[1].findtext("title") == "<NFL>", "escaped title")
check(progs[0].get("start") == "20251207180000 +0000" and progs[0].get("stop") == "20251207190000 +0000", progs[0].attrib)
check(all(p.get("channel") != "orphan" for p in progs), "guide channels the playlist doesn't use are left out")

# share.py: token and local-network check
src = (PKG / "share.py").read_text()
tree = ast.parse(src)
ns = {"hmac": hmac, "hashlib": hashlib, "ip_address": ip_address}
for node in tree.body:
    if isinstance(node, ast.FunctionDef) and node.name in ("token_for", "is_local"):
        exec(compile(ast.Module([node], []), "share.py", "exec"), ns)
tok = ns["token_for"]("secret", "playlist1")
check(len(tok) == 32 and tok == ns["token_for"]("secret", "playlist1") and tok != ns["token_for"]("secret", "playlist2") and tok != ns["token_for"]("other", "playlist1"), "token")
for addr, want in (("192.168.1.50", True), ("10.0.0.2", True), ("172.30.32.1", True), ("127.0.0.1", True), ("::1", True),
                   ("fe80::1%eth0", True), ("::ffff:192.168.1.5", True), ("8.8.8.8", False), ("2001:4860::8888", False),
                   ("::ffff:8.8.8.8", False), (None, False), ("junk", False)):
    check(ns["is_local"](addr) is want, f"is_local({addr})")
check("_LOGGER" not in "".join(l for l in src.splitlines() if "body" in l and "_LOGGER" in l), "the file body is never logged")

print(f"export: {ok} checks passed")

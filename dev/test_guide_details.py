"""Program details (epg.details_of + XmltvReader, guide_details.py): parsed from XMLTV, kept in SQLite,
looked up one at a time.
Run: python dev/test_guide_details.py
"""
import importlib.util, os, pathlib, sys, tempfile, types
import xml.etree.ElementTree as ET

_here = pathlib.Path(__file__).resolve().parents[1]
PKG = _here if (_here / "models.py").exists() else _here / "custom_components" / "iptv_manager"
pkg = types.ModuleType("iptv"); pkg.__path__ = [str(PKG)]; sys.modules["iptv"] = pkg
def load(name):
    spec = importlib.util.spec_from_file_location(f"iptv.{name}", PKG / f"{name}.py")
    m = importlib.util.module_from_spec(spec); sys.modules[f"iptv.{name}"] = m; spec.loader.exec_module(m)
    return m
gd = load("guide_details")
epg = load("epg")

ok = 0
def check(cond, msg):
    global ok
    assert cond, msg; ok += 1

E = lambda xml: ET.fromstring(xml)

# ------------------------------------------------------------------ episode labels
check(epg.episode_label(E('<programme><episode-num system="xmltv_ns">0.4.0/1</episode-num></programme>')) == "S1 E5", "xmltv_ns counts from 0")
check(epg.episode_label(E('<programme><episode-num system="xmltv_ns">2/5.11/22.</episode-num></programme>')) == "S3 E12", "xmltv_ns with totals")
check(epg.episode_label(E('<programme><episode-num system="xmltv_ns">.7.</episode-num></programme>')) == "E8", "episode only")
check(epg.episode_label(E('<programme><episode-num system="onscreen">S02E05</episode-num></programme>')) == "S02E05", "onscreen as written")
check(epg.episode_label(E('<programme><episode-num system="onscreen">S02E05</episode-num><episode-num system="xmltv_ns">1.4.</episode-num></programme>')) == "S2 E5", "xmltv_ns wins")
check(epg.episode_label(E('<programme><episode-num system="dd_progid">EP123</episode-num></programme>')) == "", "other systems ignored")

# ------------------------------------------------------------------ details_of
full = E("""<programme><title>Hawks Hockey</title><sub-title>Harbor City at   Springfield</sub-title>
<desc lang="en">The Hawks
 visit Springfield.</desc><desc lang="fr">Les Hawks</desc>
<category>Sports</category><category>Hockey</category><category>Sports</category><category>Live</category><category>Extra</category>
<episode-num system="xmltv_ns">0.11.</episode-num><new/></programme>""")
d = epg.details_of(full)
check(d == ("The Hawks visit Springfield.", "Harbor City at Springfield", "S1 E12", "Sports, Hockey, Live", 1), f"all details: {d}")
check(epg.details_of(E("<programme><title>Plain</title></programme>")) is None, "only a title: none")
check(epg.details_of(E("<programme><title>x</title><desc>" + "a" * 3000 + "</desc></programme>"))[0] == "a" * epg.DESC_MAX, "description capped")
check(epg.details_of(E("<programme><new/></programme>")) == ("", "", "", "", 1), "new alone counts")

# ------------------------------------------------------------------ reader -> writer -> lookup
T0 = 1_800_000_000
def t(sec):  # XMLTV time
    import datetime
    return datetime.datetime.fromtimestamp(sec, datetime.timezone.utc).strftime("%Y%m%d%H%M%S +0000")
xml = f"""<?xml version="1.0"?><tv>
<channel id="hawks.us"><display-name>Sports Net Metro</display-name></channel>
<channel id="other.us"><display-name>Not In Playlist</display-name></channel>
<programme start="{t(T0)}" stop="{t(T0+3600)}" channel="hawks.us"><title>Pre-game</title><desc>Warm-up talk.</desc></programme>
<programme start="{t(T0+3600)}" stop="{t(T0+9000)}" channel="hawks.us"><title>Hawks Hockey</title><sub-title>Hawks at Bears</sub-title><desc>Game 1.</desc><category>Sports</category><new/></programme>
<programme start="{t(T0+9000)}" stop="{t(T0+9900)}" channel="hawks.us"><title>Post-game</title></programme>
<programme start="{t(T0+3600)}" stop="{t(T0+7200)}" channel="hawks.us"><title>Hawks Hockey</title><desc>A repeat entry.</desc></programme>
<programme start="{t(T0)}" stop="{t(T0+3600)}" channel="other.us"><title>Elsewhere</title><desc>Not kept.</desc></programme>
<programme start="{t(T0-90000)}" stop="{t(T0-86400)}" channel="hawks.us"><title>Old</title><desc>Out of the window.</desc></programme>
</tv>"""
with tempfile.TemporaryDirectory() as tmp:
    path = pathlib.Path(tmp) / "guide" / "pl1.db"
    w = gd.DetailsWriter(path)
    r = epg.XmltvReader(["hawks.us"], ["Sports Net Metro"], T0 - 3600, T0 + 86400, w.add)
    data = xml.encode()
    for i in range(0, len(data), 97):  # fed in odd chunks
        r.feed(data[i:i + 97])
    guide = r.close()
    check(not path.exists() and w.tmp.exists(), "written to .new until closed")
    w.close()
    check(path.exists() and not w.tmp.exists(), "swapped in on close")
    check(len(guide.programmes["hawks.us"]) == 4 and all(len(p) == 3 for p in guide.programmes["hawks.us"]), "in-memory guide keeps (start, end, title) only")
    got = gd.lookup(path, "hawks.us", T0 + 3600)
    check(got == {"desc": "Game 1.", "subtitle": "Hawks at Bears", "episode": "", "category": "Sports", "new": True}, f"lookup: {got}")
    check(gd.lookup(path, "hawks.us", float(T0)) == {"desc": "Warm-up talk.", "subtitle": "", "episode": "", "category": "", "new": False}, "float start")
    check(gd.lookup(path, "hawks.us", T0 + 9000) is None, "no details: None")
    check(gd.lookup(path, "other.us", T0) is None, "channels not in the playlist: not kept")
    check(gd.lookup(path, "hawks.us", T0 - 90000) is None, "outside the window: not kept")
    check(w.count == 3, f"3 rows written (repeat ignored): {w.count}")
    check(gd.lookup(pathlib.Path(tmp) / "nope.db", "x", 1) is None, "no file: None")
    # a new download replaces it; aborting keeps the old one
    w2 = gd.DetailsWriter(path); w2.add("hawks.us", T0, ("Changed.", "", "", "", 0)); w2.abort()
    check(gd.lookup(path, "hawks.us", T0)["desc"] == "Warm-up talk." and not w2.tmp.exists(), "abort keeps the old file")
    w3 = gd.DetailsWriter(path); w3.add("hawks.us", T0, ("Changed.", "", "", "", 0)); w3.close()
    check(gd.lookup(path, "hawks.us", T0)["desc"] == "Changed." and gd.lookup(path, "hawks.us", T0 + 3600) is None, "close replaces")
    # without a writer the reader works as before
    r2 = epg.XmltvReader(["hawks.us"], [], T0 - 3600, T0 + 86400)
    r2.feed(data); check(len(r2.close().programmes["hawks.us"]) == 4, "no writer: guide still read")
    gd.remove(path); check(not path.exists(), "remove")
    gd.remove(path)  # twice is fine

# ------------------------------------------------------------------ wiring
ws = (PKG / "websocket.py").read_text()
check('"iptv_manager/guide/details"' in ws and "ws_guide_details)" in ws, "details command registered")
check("allowed is None or allowed(channel)" in ws.split("def ws_guide_details")[1], "limits respected")
api = (PKG / "api.py").read_text()
check('_decode_epg_text(item.get("description"))' in api, "short guide keeps the description")
coord = (PKG / "coordinator.py").read_text()
check("writer.add if writer else None" in coord and "writer.close if guide.programmes else writer.abort" in coord, "guide download writes details")
init = (PKG / "__init__.py").read_text()
check("remove_details" in init and "_stale_details" in init, "details of deleted playlists removed")
print(f"test_guide_details: {ok} checks passed")

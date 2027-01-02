"""Channel checks (streamcheck.py): is a stream working at the provider?
Run: python dev/test_streamcheck.py

aiohttp is replaced by a small fake, so the request logic (read the first bytes, give up
after the wait, close the connection) runs without a network or Home Assistant.
The answers used here are the ones two real providers gave (2027-01-01): working channels
sent MPEG-TS within 0.2-2 s; off-air event feeds answered 404 or sent nothing.
"""
import asyncio, importlib.util, pathlib, sys, types
from dataclasses import dataclass

_here = pathlib.Path(__file__).resolve().parents[1]
PKG = _here if (_here / "streamcheck.py").exists() else _here / "custom_components" / "iptv_manager"


class ClientError(Exception): pass
class ClientConnectorError(ClientError): pass
class ServerTimeoutError(ClientError, asyncio.TimeoutError): pass
class ClientPayloadError(ClientError): pass
class TooManyRedirects(ClientError): pass
fake = types.ModuleType("aiohttp")
fake.__dict__.update(ClientError=ClientError, ClientConnectorError=ClientConnectorError, ServerTimeoutError=ServerTimeoutError,
                     ClientPayloadError=ClientPayloadError, TooManyRedirects=TooManyRedirects, ClientSession=object,
                     ClientResponse=object, ClientTimeout=lambda **kw: kw)
sys.modules["aiohttp"] = fake
spec = importlib.util.spec_from_file_location("streamcheck", PKG / "streamcheck.py")
sc = importlib.util.module_from_spec(spec); sys.modules["streamcheck"] = sc; spec.loader.exec_module(sc)

ok = 0
def check(cond, msg):
    global ok
    assert cond, msg; ok += 1

TS = bytes([0x47] + [0] * 187) * 20

# ---- classify: the provider's answer and the first bytes
cases = [
    ((404, "", b"", True), sc.DOWN, "not found"),
    ((410, "", b"", True), sc.DOWN, "not found"),
    ((502, "", b"", True), sc.DOWN, "server failed"),
    ((503, "text/html", b"<html>", True), sc.DOWN, "server failed"),
    ((403, "", b"", True), sc.UNKNOWN, "HTTP 403"),  # refused this client / too many connections
    ((401, "", b"", True), sc.UNKNOWN, "HTTP 401"),
    ((458, "", b"", True), sc.UNKNOWN, "HTTP 458"),
    ((302, "", b"", True), sc.UNKNOWN, "HTTP 302"),
    ((200, "video/mp2t", TS[:1448], False), sc.OK, "video"),
    ((200, "video/mp2t", b"\x00\x01" + TS[:2000], False), sc.OK, "video"),  # sync found past a stray byte
    ((200, "application/octet-stream", b"", False), sc.DOWN, "no video within 8 s"),
    ((200, "video/mp2t", b"", True), sc.DOWN, "no video was sent"),
    ((200, "text/html", b"<!DOCTYPE html><html>Offline</html>", True), sc.DOWN, "web page was sent"),
    ((200, "application/json", b'{"error":"stream not found"}', True), sc.DOWN, "web page was sent"),
    ((200, "application/vnd.apple.mpegurl", b"#EXTM3U\n#EXT-X-VERSION:3\n#EXTINF:10,\nseg1.ts\n", True), sc.OK, "HLS"),
    ((200, "application/x-mpegurl", b"#EXTM3U\n#EXT-X-STREAM-INF:BANDWIDTH=1\nlow.m3u8\n", True), sc.OK, "HLS"),
    ((200, "application/x-mpegurl", b"#EXTM3U\n#EXT-X-ENDLIST\n", True), sc.DOWN, "empty playlist was sent"),
    ((200, "video/mp4", b"\x00\x00\x00\x18ftypmp42" + b"\x00" * 100, False), sc.OK, "media"),
]
for args, state, words in cases:
    got, reason = sc.classify(*args)
    check(got == state and words in reason, f"classify{args[:2]}: {got}, {reason}")
check(sc._is_ts(TS) and not sc._is_ts(b"\x47" + b"\x00" * 100) and not sc._is_ts(b"<html>" * 100), "TS detection")

# ---- async_probe with a fake session
class Content:
    def __init__(s, chunks, stall=False):
        s.chunks = list(chunks); s.stall = stall
    async def read(s, n):
        if s.chunks:
            return s.chunks.pop(0)[:n]
        if s.stall:
            await asyncio.sleep(3600)
        return b""

class Resp:
    def __init__(s, status, chunks=(), ctype="video/mp2t", stall=False, reply_after=0):
        s.status = status; s.headers = {"Content-Type": ctype}; s.content = Content(chunks, stall); s.closed = False
        s.reply_after = reply_after
    def close(s): s.closed = True
    async def __aenter__(s):
        await asyncio.sleep(s.reply_after)  # the provider's first reply (status and headers)
        return s
    async def __aexit__(s, *a): return False

class Session:
    def __init__(s, result): s.result = result; s.calls = []
    def get(s, url, **kw):
        s.calls.append((url, kw))
        if isinstance(s.result, Exception):
            raise s.result
        return s.result

async def probes():
    session = Session(Resp(200, [TS[:1448], TS[1448:3000]]))
    p = await sc.async_probe(session, "http://x/live/u/p/1.ts", "UA/1", first_bytes_wait=2)
    check(p.state == sc.OK and p.reason == "video" and session.result.closed, p)
    check(session.calls[0][1]["headers"] == {"User-Agent": "UA/1"} and session.calls[0][1]["max_redirects"] == 5, session.calls)
    check("http" not in p.reason and "/live/" not in p.reason, "the reason never holds the link")
    session = Session(Resp(404, ctype=""))
    p = await sc.async_probe(session, "http://x/1.ts")
    check(p.state == sc.DOWN and "404" in p.reason and session.result.closed, p)
    session = Session(Resp(200, stall=True))  # the provider opens the stream and sends nothing
    p = await sc.async_probe(session, "http://x/1.ts", first_bytes_wait=0.6)
    check(p.state == sc.DOWN and p.reason == "no video within 1 s" and 0.4 < p.seconds < 2 and session.result.closed, p)
    session = Session(Resp(200, [b""], reply_after=30))  # connected, but no reply at all (seen live: 21 s)
    p = await sc.async_probe(session, "http://x/1.ts", first_bytes_wait=0.6)
    check(p.state == sc.DOWN and p.reason == "no video within 1 s" and p.seconds < 1.6, p)
    session = Session(Resp(200, [b""]))  # closes at once
    p = await sc.async_probe(session, "http://x/1.ts", first_bytes_wait=1)
    check(p.state == sc.DOWN and p.reason == "no video was sent", p)
    session = Session(Resp(200, [TS[:100]], stall=True))  # a little, then stalls: not enough to tell video
    p = await sc.async_probe(session, "http://x/1.ts", first_bytes_wait=0.6)
    check(p.state == sc.OK and p.reason == "media", p)  # some bytes came: not called down
    for err, words in ((ClientConnectorError("x"), "can't be reached"), (ServerTimeoutError("x"), "can't be reached"),
                       (asyncio.TimeoutError(), "can't be reached"), (TooManyRedirects("x"), "redirects"),
                       (ClientError("x"), "connection problem")):
        p = await sc.async_probe(Session(err), "http://x/1.ts")
        check(p.state == sc.UNKNOWN and words in p.reason, (type(err).__name__, p))
asyncio.run(probes())

# ---- similar channels, to suggest when one is down
@dataclass(frozen=True)
class Ch:
    number: int; name: str; url: str; group: str
import importlib
espec = importlib.util.spec_from_file_location("epg", PKG / "epg.py"); epg = importlib.util.module_from_spec(espec)
sys.modules["epg"] = epg; espec.loader.exec_module(epg)
chans = [Ch(1, "US: ESPN", "u1", "USA | Sports"), Ch(2, "US: ESPN FHD", "u2", "USA | Sports"),
         Ch(3, "US: ESPN 2", "u3", "USA | Sports"), Ch(4, "CA: ESPN (Backup)", "u4", "Canada"),
         Ch(5, "US: ESPN HD", "u5", "USA | Sports"), Ch(6, "ESPN", "u1", "Other")]  # 6: same link as 1
got = sc.similar_channels(chans[0], chans, epg.loose_name)
check([c.number for c in got] == [2, 5], got)  # same group first, ESPN 2 isn't ESPN, same link skipped
got = sc.similar_channels(chans[0], chans, epg.loose_name, skip=lambda c: c.number == 2, limit=3)
check([c.number for c in got] == [5, 4], got)
check(sc.similar_channels(Ch(9, "###", "u9", "G"), chans, epg.loose_name) == [], "no name, no suggestion")

print(f"streamcheck: {ok} checks passed")

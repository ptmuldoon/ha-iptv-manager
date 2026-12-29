"""Channel logos through Home Assistant (logos.py): which links are fetched, signed links,
image check, public addresses only. Run: python dev/test_logos.py

logos.py needs Home Assistant and aiohttp, so its plain helpers are taken out (ast).
"""
import ast, base64, hashlib, hmac, pathlib, textwrap
from ipaddress import ip_address
from urllib.parse import urlsplit

_here = pathlib.Path(__file__).resolve().parents[1]
PKG = _here if (_here / "logos.py").exists() else _here / "custom_components" / "iptv_manager"
src = (PKG / "logos.py").read_text(encoding="utf-8")
tree = ast.parse(src)
wanted = {"safe_logo", "logo_sig", "encode_link", "decode_link", "sniff", "is_public"}
nodes = [n for n in tree.body if (isinstance(n, ast.FunctionDef) and n.name in wanted)
         or (isinstance(n, ast.Assign) and getattr(n.targets[0], "id", "") in ("_SECRET_QUERY", "MAX_BYTES"))]
assert {n.name for n in nodes if isinstance(n, ast.FunctionDef)} == wanted
ns = {"urlsplit": urlsplit, "hmac": hmac, "hashlib": hashlib, "base64": base64, "ip_address": ip_address,
      "binascii": __import__("binascii")}
exec(compile(ast.Module(body=nodes, type_ignores=[]), "logos", "exec"), ns)

ok = 0
def check(cond, msg):
    global ok
    assert cond, msg; ok += 1

sl = ns["safe_logo"]
check(sl("https://img.example/cnn.png") == "https://img.example/cnn.png" and sl(" http://a.b/x.png ") == "http://a.b/x.png", "plain links kept")
check(all(sl(u) is None for u in (None, "", "s://x", "/rel.png", "ftp://a/x", "javascript:alert(1)", "https://u:p@a.b/x.png",
                                   "http://1.2.3.4/x.png?token=abc", "http://a.b/x.php?username=u&password=p", "https://a/" + "x" * 1001)),
      "odd or login-carrying links refused")
for url in ("https://img.example/a b/ü.png?w=1", "http://x/y"):
    check(ns["decode_link"](ns["encode_link"](url)) == url, f"link round trip {url}")
check("=" not in ns["encode_link"]("https://a/b.png") and "/" not in ns["encode_link"]("https://a/???>>>.png"), "link is path-safe")
check(ns["decode_link"]("%%%") is None and ns["decode_link"]("gA") is None, "garbage link refused")
sig = ns["logo_sig"]("s3cret", "https://a/b.png")
check(len(sig) == 32 and sig != ns["logo_sig"]("other", "https://a/b.png") and sig != ns["logo_sig"]("s3cret", "https://a/c.png"), "signature per secret and link")
sn = ns["sniff"]
check(sn(b"\x89PNG\r\n\x1a\n....") == "image/png" and sn(b"\xff\xd8\xff\xe0") == "image/jpeg" and sn(b"GIF89a..") == "image/gif", "png/jpeg/gif")
check(sn(b"RIFF\x00\x00\x00\x00WEBPVP8 ") == "image/webp" and sn(b"\x00\x00\x00\x1cftypavif") == "image/avif" and sn(b"\x00\x00\x01\x00\x01") == "image/x-icon", "webp/avif/ico")
check(sn(b"<svg xmlns='http://www.w3.org/2000/svg'><script>") is None and sn(b"<html>") is None and sn(b"") is None, "svg/html refused")
pub = ns["is_public"]
check(pub("8.8.8.8") and pub("2606:4700::1111"), "public addresses")
check(not any(pub(a) for a in ("127.0.0.1", "192.168.1.10", "10.0.0.1", "172.16.0.1", "169.254.1.1", "::1", "fe80::1", "fd00::1", "100.64.0.1", "0.0.0.0", "::ffff:192.168.1.1", "nonsense")), "private, loopback, link-local, CGNAT refused")
check(src.count("await self._public_host(") == 1 and "allow_redirects=False" in src and "for _hop in range(MAX_REDIRECTS + 1)" in src, "every redirect hop is checked")
check("requires_auth = False" in src and "hmac.compare_digest(logo_sig(" in src and "safe_logo(url) != url" in src, "view: signed links only")
check('"X-Content-Type-Options": "nosniff"' in src and "sandbox" in src, "served with nosniff + sandbox")
check("len(data) > MAX_BYTES" in src and ns["MAX_BYTES"] <= 1024 * 1024, "size cap")
check('_LOGGER.debug("Logo from %s' in src and "url)" not in src.split("_LOGGER")[1][:200], "logs name the host only")
ws = (PKG / "websocket.py").read_text(encoding="utf-8")
check('"logo": logo_link(' in ws and "safe_logo" not in ws, "guide rows carry only Home Assistant's logo links")
print(f"logos: {ok} checks passed")

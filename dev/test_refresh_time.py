"""Daily playlist refresh time (coordinator.py: parse_refresh_time, last_daily,
PlaylistCoordinator._cache_fresh). Run: python dev/test_refresh_time.py

coordinator.py needs Home Assistant, so the helpers are taken out of it (ast).
"""
import ast, pathlib, textwrap, types
from datetime import datetime, timedelta, timezone
from typing import Any

_here = pathlib.Path(__file__).resolve().parents[1]
PKG = _here if (_here / "coordinator.py").exists() else _here / "custom_components" / "iptv_manager"
src = (PKG / "coordinator.py").read_text()
tree = ast.parse(src)
funcs = [n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name in ("parse_refresh_time", "last_daily")]
cls = next(n for n in tree.body if isinstance(n, ast.ClassDef) and n.name == "PlaylistCoordinator")
method = next(f for f in cls.body if getattr(f, "name", None) == "_cache_fresh")
LOCAL = timezone(timedelta(hours=-5))
g = {"Any": Any, "datetime": datetime, "timedelta": timedelta,
     "dt_util": types.SimpleNamespace(as_local=lambda d: d.astimezone(LOCAL))}
exec("\n\n".join(ast.get_source_segment(src, f) for f in funcs) + "\n\n" + textwrap.dedent(ast.get_source_segment(src, method)), g)

ok = 0
def check(cond, msg):
    global ok
    assert cond, msg; ok += 1

p = g["parse_refresh_time"]
check(p("04:30:00") == (4, 30, 0) and p("4:30") == (4, 30, 0) and p("23:59:59") == (23, 59, 59), "times")
check(p(None) is None and p("") is None and p("25:00") is None and p("ab:cd") is None and p("4:61") is None, "bad times")
ld = g["last_daily"]
now = datetime(2026, 12, 10, 13, 0, tzinfo=LOCAL)
check(ld(now, (4, 0, 0)) == datetime(2026, 12, 10, 4, 0, tzinfo=LOCAL), "earlier today")
check(ld(now, (20, 0, 0)) == datetime(2026, 12, 9, 20, 0, tzinfo=LOCAL), "later today -> yesterday")
check(ld(datetime(2026, 12, 10, 4, 0, tzinfo=LOCAL), (4, 0, 0)) == datetime(2026, 12, 10, 4, 0, tzinfo=LOCAL), "exactly now")

fresh = lambda **kw: g["_cache_fresh"](types.SimpleNamespace(**kw), now.astimezone(timezone.utc))
utc = lambda h, d=10: datetime(2026, 12, d, h, 0, tzinfo=LOCAL).astimezone(timezone.utc)
check(fresh(last_refresh=utc(5), refresh_time=(4, 0, 0), update_interval=None), "downloaded after today's 4:00: fresh")
check(not fresh(last_refresh=utc(3), refresh_time=(4, 0, 0), update_interval=None), "downloaded before today's 4:00: stale")
check(fresh(last_refresh=utc(21, 9), refresh_time=(20, 0, 0), update_interval=None), "after yesterday's 20:00: fresh")
check(fresh(last_refresh=utc(1), refresh_time=None, update_interval=timedelta(hours=24)), "interval: 12 h old of 24")
check(not fresh(last_refresh=utc(1, 9), refresh_time=None, update_interval=timedelta(hours=24)), "interval: 36 h old")
check(not fresh(last_refresh=None, refresh_time=(4, 0, 0), update_interval=None), "no cache")
print(f"refresh time: {ok} checks passed")

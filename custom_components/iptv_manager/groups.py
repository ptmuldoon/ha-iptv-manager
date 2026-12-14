"""Several TVs tuned together: TV groups (sub-entry type tv_group) and parallel tuning.

No Home Assistant imports, so dev/test_groups.py can run it with fake TVs.

Every TV tunes with its own app and method, at the same time. The channel is worked out
once (on the first TV, the "lead"), then found again for each other TV in that TV's own
active playlist (same playlist = same channel; another playlist = the same name, else the
best name match). A TV that can't find the channel or fails to tune doesn't stop the
others: the result lists it.
"""

from __future__ import annotations

import asyncio
from collections.abc import Awaitable, Callable, Iterable, Mapping
from dataclasses import dataclass, field
import re
from typing import TYPE_CHECKING, Any

from .const import CONF_ALIASES, CONF_TVS, SOURCE_ACTION, SOURCE_STEP

if TYPE_CHECKING:
    from .coordinator import PlaylistCoordinator
    from .models import Channel
    from .tv import TV


def fold(text: str) -> str:
    """'Basement TVs!' -> 'basement tvs': lower case, letters and digits, single spaces."""
    return " ".join(re.split(r"[^\w]+", text.casefold())).strip()


def parse_aliases(text: str | Iterable[str] | None) -> list[str]:
    """'Downstairs, basement screens' -> ['Downstairs', 'basement screens'] (no repeats)."""
    if not text:
        return []
    parts = text.split(",") if isinstance(text, str) else list(text)
    seen: dict[str, str] = {}
    for part in parts:
        if (clean := " ".join(str(part).split())) and fold(clean) not in seen:
            seen[fold(clean)] = clean
    return list(seen.values())


@dataclass
class TVGroup:
    """A named set of TVs, tuned together."""

    group_id: str  # sub-entry id
    name: str
    players: list[str] = field(default_factory=list)  # media player entity ids, in order
    aliases: list[str] = field(default_factory=list)

    @classmethod
    def from_data(cls, group_id: str, title: str, data: Mapping[str, Any]) -> TVGroup:
        return cls(
            group_id,
            title,
            [p for p in data.get(CONF_TVS) or [] if isinstance(p, str)],
            parse_aliases(data.get(CONF_ALIASES)),
        )

    @property
    def names(self) -> list[str]:
        return [self.name, *self.aliases]

    def matches(self, wanted: str, drop: Iterable[str] = ()) -> bool:
        """The group's id, name or an alias (case, punctuation and the `drop` words such as
        "tv"/"tvs" ignored, so "the basement TVs" finds "Basement")."""
        if wanted == self.group_id:
            return True
        dropped = {w.casefold() for w in drop}

        def key(text: str) -> str:
            return " ".join(w for w in fold(text).split() if w not in dropped)

        said = key(wanted)
        return bool(said) and any(key(name) == said for name in self.names)

    def tvs(self, tvs: Mapping[str, TV]) -> list[TV]:
        """The group's TVs that are set up (a removed TV is skipped)."""
        return [tvs[p] for p in self.players if p in tvs]


def find_group(groups: Iterable[TVGroup], wanted: str | None, drop: Iterable[str] = ()) -> TVGroup | None:
    if not wanted:
        return None
    drop = list(drop)
    return next((g for g in groups if g.matches(wanted, drop)), None)


def common_playlists(playlist_sets: Iterable[Iterable[str]]) -> set[str]:
    """Playlist ids every TV has."""
    sets = [set(s) for s in playlist_sets]
    return set.intersection(*sets) if sets else set()


def channel_for(
    tv: TV, channel: Channel, pool: PlaylistCoordinator | None, explicit: bool = False
) -> tuple[Channel, PlaylistCoordinator] | None:
    """The lead TV's channel on another TV.

    Same playlist as the TV's active one (or a playlist named in the request that the TV
    has): the same channel. Otherwise the TV's active playlist: the same name, else the best
    name match. None when it has no loaded playlist or nothing matches.
    """
    if pool is not None and (pool is tv.active or (explicit and pool in tv.playlists)):
        return channel, pool
    own = tv.active
    if own is None or own.data is None:
        return None
    found = own.channel_by_name(channel.name) or own.best_channel(channel.name)
    return (found, own) if found is not None else None


@dataclass
class Outcome:
    """What happened on one TV."""

    name: str
    channel: Channel | None = None
    error: BaseException | None = None

    @property
    def ok(self) -> bool:
        return self.error is None


async def run_together(jobs: list[tuple[str, Callable[[], Awaitable[Any]]]]) -> list[Outcome]:
    """Start every (name, job) at once; one failing doesn't stop the others.

    A job returns the channel it tuned (or None). Cancellation of the caller still cancels
    them all.
    """
    results = await asyncio.gather(*(job() for _name, job in jobs), return_exceptions=True)
    outcomes: list[Outcome] = []
    for (name, _job), result in zip(jobs, results, strict=True):
        if isinstance(result, asyncio.CancelledError):
            raise result
        if isinstance(result, BaseException):
            outcomes.append(Outcome(name, error=result))
        else:
            outcomes.append(Outcome(name, channel=result))
    return outcomes


def _follower_job(
    tv: TV,
    chosen: Awaitable[tuple[Channel, PlaylistCoordinator | None] | None],
    source: str,
    context: Any,
    recall_same: bool = False,
) -> Callable[[], Awaitable[Channel | None]]:
    """A job that waits for the lead TV's channel, then tunes this TV to it."""

    async def job() -> Channel | None:
        if (picked := await chosen) is None:
            return None  # the lead had nothing to move to (its error is reported there)
        channel, pool = picked
        if (found := channel_for(tv, channel, pool)) is None:
            raise LookupError(f"no channel matching '{channel.name}' in its playlist")
        mine, mine_pool = found
        # The app's own "previous channel" key only when it is this TV's previous channel too.
        recall = False
        if recall_same and (last := tv.last_channel) is not None:
            recall = last[0].name == mine.name and last[1] is mine_pool
        await tv.async_play(mine, mine_pool, source=source, context=context, recall=recall)
        return mine

    return job


async def async_step_together(
    lead: TV, others: list[TV], delta: int, context: Any = None
) -> list[Outcome]:
    """Next / previous on the lead TV; the other TVs go to the channel it picks, at the
    same moment (so TVs on different categories don't drift apart)."""
    chosen: asyncio.Future = asyncio.get_running_loop().create_future()

    def pick(channel: Channel) -> None:
        if not chosen.done():
            chosen.set_result((channel, lead.active))

    async def lead_job() -> Channel | None:
        try:
            return await lead.async_step(delta, context, on_channel=pick)
        finally:
            if not chosen.done():
                chosen.set_result(None)

    jobs = [(lead.name, lead_job)]
    jobs += [(tv.name, _follower_job(tv, chosen, SOURCE_STEP, context)) for tv in others]
    return await run_together(jobs)


async def async_last_together(
    lead: TV, others: list[TV], source: str = SOURCE_ACTION, context: Any = None
) -> list[Outcome] | None:
    """The lead TV's last channel on every TV, at the same time. None when the lead has no
    last channel."""
    if (last := lead.last_channel) is None:
        return None
    done: asyncio.Future = asyncio.get_running_loop().create_future()
    done.set_result(last)

    async def lead_job() -> Channel | None:
        return await lead.async_play_last(source=source, context=context)

    jobs = [(lead.name, lead_job)]
    jobs += [(tv.name, _follower_job(tv, done, source, context, recall_same=True)) for tv in others]
    return await run_together(jobs)


def join_names(names: list[str], and_word: str = "and") -> str:
    """['A'] -> 'A'; ['A', 'B', 'C'] -> 'A, B and C'."""
    if len(names) <= 1:
        return "".join(names)
    return f"{', '.join(names[:-1])} {and_word} {names[-1]}"


def summary(outcomes: list[Outcome]) -> str:
    """'Basement Roku TV: <reason>; Basement Bar TV: <reason>' for the TVs that failed."""
    return "; ".join(f"{o.name}: {o.error}" for o in outcomes if not o.ok)

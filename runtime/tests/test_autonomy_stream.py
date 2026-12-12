import asyncio
from dataclasses import replace

import pytest

from actor_autonomy import Frame, FrameStream


START = Frame("owner", "a", "day", 0, {}, ())


async def test_events_before_during_and_after_subscription_cannot_lose_the_latest_frame():
    stream = FrameStream(START)
    waits = [asyncio.create_task(stream.wait_newer(START)) for _ in range(4)]
    await asyncio.sleep(0)
    waits.pop().cancel()
    stream.publish(replace(START, sequence=1))
    night = replace(START, generation="night", sequence=5)
    stream.publish(night)
    assert (await asyncio.gather(*waits)) == [night] * 3
    assert await stream.wait_newer(START) is night and stream.read() is night
    waiter = asyncio.create_task(stream.wait_newer(night))
    await asyncio.sleep(0)
    stream.truncate()
    stream.truncate()
    result = await waiter
    assert result.status == "truncated" and not result.legal and result.outcome is None
    assert result.sequence == 6 and stream.read() == result
    with pytest.raises(ValueError, match="closed"):
        await stream.wait_newer(result)


async def test_reject_different_streams_duplicate_frames_and_changes_after_a_result():
    stream = FrameStream(START)
    for wrong in (replace(START, owner="other", sequence=1), replace(START, episode="b", sequence=2)):
        with pytest.raises(ValueError):
            stream.publish(wrong)
        with pytest.raises(ValueError):
            await stream.wait_newer(wrong)
    with pytest.raises(ValueError):
        stream.publish(START)
    with pytest.raises(ValueError):
        await stream.wait_newer(replace(START, sequence=12))
    end = replace(START, status="terminated", outcome="done", sequence=1)
    stream.publish(end)
    stream.truncate()
    assert stream.read() == end
    with pytest.raises(ValueError):
        stream.publish(replace(START, sequence=2))

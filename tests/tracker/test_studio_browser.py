"""The real pages in headless Chrome. Its fake camera feeds every tab, so the recorded frame numbers show the sync."""
import asyncio

import numpy as np
import pytest
from studio_tools import Chrome, Server, chrome_path, clock_video, session_clocks, sync_errors

pytestmark = pytest.mark.skipif(not chrome_path(), reason="Chrome is not installed")


def test_three_phones_and_a_wifi_drop(tmp_path):
    video = clock_video(tmp_path / "clock.mjpeg")

    async def go(s):
        async with Chrome(video) as together, Chrome(video) as alone:
            url = s.ready["join_url"]
            tabs = [await together.tab(url), await together.tab(url + "?transport=poll", 390, 844), await alone.tab(url)]
            for t in tabs:
                await t.start_camera()
            op = await together.tab(s.ready["operator_url"], 1440, 900, mobile=False)
            await op.until("document.getElementById('summary').textContent === '3 of 3 cameras ready'")
            await op.js("document.getElementById('name').value = 'Browser'; document.getElementById('rec').click()")
            await asyncio.to_thread(s.wait, lambda x: x["elapsed"] > 2)
            await tabs[2].offline(True)
            await asyncio.to_thread(s.wait, lambda x: x["elapsed"] > 9)
            assert not s.api("state")["cameras"][2]["connected"]
            assert (await tabs[2].js("document.getElementById('state').textContent")).startswith("REC")
            await op.js("document.getElementById('rec').click()")
            await asyncio.sleep(1)
            await tabs[2].offline(False)
            await asyncio.to_thread(s.wait, lambda x: x["phase"] == "idle", 60)
            await op.until("document.querySelector('#last strong').textContent === 'Browser is saved'")
            errors = [x for x in together.log + alone.log if "exceptionThrown" in x or "Refused to" in x]
            assert not errors
            return s.api("state")["last_session"]

    s = Server(tmp_path)
    try:
        last = asyncio.run(go(s))
    finally:
        s.close()
    assert last["complete"], last
    d, clocks = session_clocks(last["path"])
    assert [c["type"] for c in d["cameras"]] == ["phone"] * 3
    middle, worst = sync_errors(clocks)["cam1", "cam2"]
    assert abs(middle) < 5 and worst < 12                      # milliseconds
    for t, n in clocks.values():
        assert t[-1] - t[0] > 8 and (np.diff(t) > 0).all()
        assert (np.diff(n) % 600 != 1).sum() <= 5              # frames that the browser itself skipped

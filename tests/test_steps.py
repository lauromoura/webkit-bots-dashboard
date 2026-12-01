"""Build steps: classification (lib/steps.js) and the step cache (lib/api.js)."""

import re

from synthetic import fulfill_json

STEP_CACHE_MAX = 200


def test_step_cache_keeps_the_newest_entries(open_page):
    rec = open_page()
    rec.goto("pass-ratio.html")
    rec.page.route(re.compile(r".*/api/v2/builds/\d+/steps\?.*"),
                   lambda route: fulfill_json(route, {"steps": [{"number": 0, "name": "compile-webkit",
                                                                 "results": 0, "state_string": "compiled"}]}))
    kept = rec.page.evaluate("""async (max) => {
        const { getBuildSteps } = await import('./lib/api.js');
        localStorage.clear();
        // max + 10 old entries, oldest first; then one fetch adds the newest and prunes.
        for (let i = 0; i < max + 10; i++)
            localStorage.setItem(`stepcache-old-${i}`, JSON.stringify({ steps: [], timestamp: 1000 + i }));
        await getBuildSteps(123456);
        const keys = Object.keys(localStorage).filter(k => k.startsWith('stepcache-'));
        return { count: keys.length, oldestGone: !keys.includes('stepcache-old-10'),
                 newestOldKept: keys.includes('stepcache-old-11') && keys.includes(`stepcache-old-${max + 9}`),
                 fetchedKept: keys.some(k => k.endsWith('123456')) };
    }""", STEP_CACHE_MAX)
    assert kept == {"count": STEP_CACHE_MAX, "oldestGone": True, "newestOldKept": True, "fetchedKept": True}
    assert rec.problems() == []

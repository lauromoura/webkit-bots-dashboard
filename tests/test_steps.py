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


STEP_KIND_JS = """async (names) => {
    const { stepKind, classifyBuildHealth } = await import('./lib/steps.js');
    return Object.fromEntries(names.map(name => [name, {
        kind: stepKind(name),
        // A red build whose only failure is this step, after a good compile.
        buildOk: classifyBuildHealth([
            { name: 'compile-webkit', results: 1 },
            { name, results: 2 },
        ]).buildOk,
    }]));
}"""


def test_test_steps_failing_are_not_a_broken_build(open_page):
    """Failures in test steps (including MVT, benchmark and perf runs) mean
    test failures, not a broken build; a compile failure is a broken build."""
    rec = open_page()
    rec.goto("pass-ratio.html")
    names = ["layout-test", "run-api-tests", "webdriver-test", "MVT-tests", "benchmark-test",
             "perf-test", "layout-test_1"]
    result = rec.page.evaluate(STEP_KIND_JS, names + ["compile-webkit"])
    for name in names:
        assert result[name] == {"kind": "test", "buildOk": True}, name
    assert result["compile-webkit"] == {"kind": "build", "buildOk": False}

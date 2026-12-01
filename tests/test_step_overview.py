"""
Step overview on builder.html: the latest builds of a test bot, one column per
test step. Scenarios are served with synthetic Buildbot responses (builder,
builds, steps) on top of the recorded data for the rest of the page.
"""

import re

import pytest

from synthetic import (FAILURE, SKIPPED, WARNINGS, build, builder_response, builds_response,
                       fulfill_json, step, steps_response)

BUILDER_ID = 40
TABLE_JS = """() => {
    const section = document.querySelector('.step-overview-section');
    if (!section) return null;
    const table = section.querySelector('table.step-overview');
    if (!table) return { text: section.innerText };
    return {
        columns: [...table.querySelectorAll('thead th')].map(th => th.innerText.trim()),
        rows: [...table.querySelectorAll('tbody tr')].map(tr => [...tr.cells].map(c => {
            const a = c.querySelector('a');
            return { text: c.innerText.replace(/\\s+/g, ' ').trim(),
                     cls: a ? a.className : c.className, title: a ? a.title : '' };
        })),
    };
}"""


class Scenario:
    """Serve a synthetic builder with the given builds and their steps."""

    def __init__(self, rec, now, tags=("WPE", "Tests"), name="WPE-Synthetic-Tests"):
        self.rec, self.now, self.tags, self.name = rec, now, tags, name
        self.builds, self.steps, self.fail = [], {}, set()
        self.steps_requests = []

    def add(self, number, steps, **build_fields):
        b = build(BUILDER_ID, number, now=self.now, **build_fields)
        self.builds.append(b)
        self.steps[b["buildid"]] = steps
        return b

    def install(self):
        page = self.rec.page
        builds = sorted(self.builds, key=lambda b: -b["number"])
        page.route(re.compile(r".*/api/v2/builders/%d$" % BUILDER_ID),
                   lambda r: fulfill_json(r, builder_response(BUILDER_ID, self.name, self.tags)))

        def answer_builds(route):
            url = route.request.url
            limit = int(re.search(r"limit=(\d+)", url).group(1))
            offset = int(re.search(r"offset=(\d+)", url).group(1)) if "offset=" in url else 0
            fulfill_json(route, builds_response(*builds[offset:offset + limit]))
        page.route(re.compile(r".*/api/v2/builders/%d/builds\?.*" % BUILDER_ID), answer_builds)

        def answer_steps(route):
            buildid = int(re.search(r"/builds/(\d+)/steps", route.request.url).group(1))
            self.steps_requests.append(buildid)
            if buildid in self.fail:
                route.abort()
            else:
                fulfill_json(route, steps_response(*self.steps[buildid]))
        page.route(re.compile(r".*/api/v2/builds/\d+/steps\?.*"), answer_steps)

    def load(self, query=""):
        self.rec.goto(f"builder.html?builder={BUILDER_ID}{query}")
        self.rec.page.wait_for_function(
            "() => !document.querySelector('.step-overview-loading')", timeout=30000)
        return self.rec.page.evaluate(TABLE_JS)


def finished_test_bot(sc, number, *, layout=None, api=None, compile_ok=True, started_ago=7200):
    """A finished debug-style build: compile, then layout and API tests."""
    now = sc.now
    if not compile_ok:
        return sc.add(number, [
            step("compile-webkit", 10, now=now, results=FAILURE, state_string="compiled (failure)",
                 started_ago=started_ago),
        ], results=FAILURE, started_ago=started_ago, duration=1200)
    steps = [
        step("compile-webkit", 10, now=now, results=WARNINGS, state_string="compiled (warnings)",
             started_ago=started_ago),
        step("layout-test", 14, now=now, started_ago=started_ago - 600,
             **({"results": FAILURE, "state_string": layout} if layout else {})),
        step("generate-s3-url", 15, now=now, started_ago=started_ago - 700),
        step("run-api-tests", 21, now=now, started_ago=started_ago - 800,
             **({"results": FAILURE, "state_string": api} if api else {})),
    ]
    failed = layout or api
    return sc.add(number, steps, results=FAILURE if failed else 0, started_ago=started_ago,
                  duration=3000)


@pytest.fixture
def scenario(open_page, frozen_time):
    return Scenario(open_page(), int(frozen_time.timestamp()))


def test_columns_labels_and_cells(scenario):
    sc = scenario
    finished_test_bot(sc, 105, layout="1 new passes 6 flakes 3 failures",
                      api="4 api tests failed or timed out", started_ago=3600)
    finished_test_bot(sc, 104, compile_ok=False, started_ago=7200)
    finished_test_bot(sc, 103, started_ago=10800)
    sc.add(102, [
        step("compile-webkit", 10, now=sc.now, results=WARNINGS, started_ago=14400),
        step("layout-test", 14, now=sc.now, results=SKIPPED, started_ago=14000),
        step("run-api-tests", 21, now=sc.now, started_ago=13900),
    ], results=0, started_ago=14400)
    finished_test_bot(sc, 101, started_ago=18000)
    sc.install()
    table = sc.load()

    # Compile first, then test steps in run order; noise steps hidden.
    assert table["columns"] == ["Build", "Started", "Duration", "Compile", "Layout", "API"]
    assert [r[0]["text"] for r in table["rows"]] == ["#105", "#104", "#103", "#102", "#101"]
    newest = table["rows"][0]
    assert newest[3]["text"] == "ok(w)" and "r-warnings" in newest[3]["cls"]
    assert newest[4]["text"] == "3 failures" and "r-failure" in newest[4]["cls"]
    layout = newest[4]["title"].split("\n")
    assert layout[0] == "layout-test: 1 new passes 6 flakes 3 failures"
    assert re.fullmatch(r"Started \d\d:\d\d \(50m ago\), took 1m", layout[1]), layout
    assert layout[2] == "Median of last 4 finished: 1m (+0s)"
    assert newest[5]["text"] == "4 failed"
    compile_failed = table["rows"][1]
    assert compile_failed[3]["text"] == "failed" and "r-failure" in compile_failed[3]["cls"]
    assert [c["text"] for c in compile_failed[4:]] == ["—", "—"]
    assert all("r-notrun" in c["cls"] for c in compile_failed[4:])
    assert compile_failed[4]["title"] == ("layout-test: didn't run\n"
                                          "The build stopped at compile-webkit (failed)")
    assert table["rows"][3][4]["text"] == "skipped" and "r-skipped" in table["rows"][3][4]["cls"]
    assert sc.rec.problems() == []


def test_tests_only_bot_has_no_compile_column(scenario):
    sc = scenario
    for number in (205, 204, 203):
        sc.add(number, [
            step("download-built-product", 9, now=sc.now, started_ago=3600 * (206 - number)),
            step("layout-test", 13, now=sc.now, started_ago=3600 * (206 - number) - 60),
            step("webdriver-test", 30, now=sc.now, started_ago=3600 * (206 - number) - 120),
        ], results=0, started_ago=3600 * (206 - number))
    sc.install()
    assert sc.load()["columns"] == ["Build", "Started", "Duration", "Layout", "WebDriver"]


def test_running_builds_pending_and_long_running_steps(scenario):
    """Perf-bot shape: several builds running at once in one long step."""
    sc = scenario
    now = sc.now
    usual = 8760  # benchmark-test took ~2h26m in the finished builds

    def perf_build(number, *, running_for=None, started_ago):
        bench = (step("benchmark-test", 30, now=now, running=True, started_ago=running_for)
                 if running_for is not None else
                 step("benchmark-test", 30, now=now, started_ago=started_ago - 60, duration=usual))
        return sc.add(number, [
            step("check-if-running-cross-target-image-is-updated", 9, now=now, started_ago=started_ago),
            bench,
        ], complete=running_for is None, results=0, started_ago=started_ago, duration=usual + 120)

    perf_build(395, running_for=int(usual * 1.6), started_ago=int(usual * 1.6) + 60)  # too long
    perf_build(394, running_for=3180, started_ago=3240)                               # normal
    perf_build(393, started_ago=20000)
    perf_build(392, started_ago=30000)
    perf_build(391, started_ago=40000)
    sc.tags = ("WPE", "Perf", "Tests")
    sc.install()
    table = sc.load()

    assert table["columns"] == ["Build", "Started", "Duration", "Benchmark"]
    long_run, normal = table["rows"][0], table["rows"][1]
    assert "building" in long_run[0]["cls"] and long_run[2]["text"] == "running"
    assert "r-running" in long_run[3]["cls"] and "r-long" in long_run[3]["cls"]
    assert long_run[3]["text"] == "● 3h 53m"
    lines = long_run[3]["title"].split("\n")
    assert lines[0] == "benchmark-test: running for 3h 53m"
    assert re.fullmatch(r"Started (\w+ \d+, )?\d\d:\d\d", lines[1]), lines
    assert lines[2:] == ["Median of last 3 finished: 2h 26m", "1h 27m over the median"]
    assert "r-running" in normal[3]["cls"] and "r-long" not in normal[3]["cls"]
    assert normal[3]["text"] == "● 53m"
    assert normal[3]["title"].split("\n")[2:] == ["Median of last 3 finished: 2h 26m",
                                                  "Expected to finish in about 1h 33m"]
    assert table["rows"][2][3]["text"] == "ok"


def test_pending_steps_of_a_running_build(scenario):
    sc = scenario
    sc.add(301, [
        step("compile-webkit", 10, now=sc.now, results=WARNINGS, started_ago=1800),
        step("layout-test", 14, now=sc.now, running=True, started_ago=600),
    ], complete=False, started_ago=1800)
    finished_test_bot(sc, 300, started_ago=9000)
    sc.install()
    running = sc.load()["rows"][0]
    assert [c["text"] for c in running[3:]] == ["ok(w)", "● 10m", "pending"]
    assert "r-pending" in running[5]["cls"]
    assert running[5]["title"] == ("run-api-tests: not reached yet\n"
                                   "Usually starts about 13m into the build")


def test_latest_builds_regardless_of_the_job_list_page(scenario):
    sc = scenario
    for number in range(140, 100, -1):
        finished_test_bot(sc, number, started_ago=3600 * (141 - number))
    sc.install()
    table = sc.load("&count=25&page=2")
    assert [r[0]["text"] for r in table["rows"]] == ["#140", "#139", "#138", "#137", "#136"]
    assert any(re.search(r"/builders/%d/builds\?order=-number&limit=5$" % BUILDER_ID, p)
               for p in sc.rec.api_paths)


def test_finished_builds_steps_come_from_the_cache(scenario):
    sc = scenario
    sc.add(501, [step("layout-test", 14, now=sc.now, running=True, started_ago=300)],
           complete=False, started_ago=600)
    for number in (500, 499, 498, 497):
        finished_test_bot(sc, number, started_ago=3600 * (501 - number))
    sc.install()
    sc.load()
    first = list(sc.steps_requests)
    sc.steps_requests.clear()
    sc.load()  # same browser context: localStorage cache survives, like a reload
    running_id = sc.builds[0]["buildid"]
    assert len(first) == 5
    assert sc.steps_requests == [running_id]


def test_failed_steps_request_marks_only_that_build(scenario):
    sc = scenario
    for number in (605, 604, 603):
        finished_test_bot(sc, number, started_ago=3600 * (606 - number))
    sc.fail.add(sc.builds[1]["buildid"])
    sc.install()
    table = sc.load()
    assert table["rows"][1][3]["text"] == "Failed to load this build's steps"
    assert table["rows"][0][4]["text"] == "ok" and table["rows"][2][4]["text"] == "ok"
    # The failed request is the expected problem; nothing else went wrong.
    assert all("steps" in p for p in sc.rec.problems()), sc.rec.problems()


@pytest.mark.parametrize("width, sticky", [
    (400, {"pin-1": True, "pin-2": False, "pin-3": False}),
    (800, {"pin-1": True, "pin-2": True, "pin-3": True}),
])
def test_pinned_columns(open_page, frozen_time, width, sticky):
    rec = open_page(viewport=(width, 800))
    sc = Scenario(rec, int(frozen_time.timestamp()))
    for number in (705, 704, 703):
        finished_test_bot(sc, number, started_ago=3600 * (706 - number))
    sc.install()
    sc.load()
    positions = rec.page.evaluate("""() => Object.fromEntries(['pin-1', 'pin-2', 'pin-3'].map(c =>
        [c, getComputedStyle(document.querySelector('table.step-overview tbody .' + c)).position === 'sticky']))""")
    assert positions == sticky
    assert rec.page.evaluate("document.documentElement.scrollWidth") <= width


@pytest.mark.parametrize("tags", [("WPE", "Build"), ("WPE", "Packaging")])
def test_no_overview_for_bots_without_test_tags(scenario, tags):
    sc = scenario
    sc.tags = tags
    finished_test_bot(sc, 801, started_ago=3600)
    sc.install()
    assert sc.load() is None
    assert sc.steps_requests == []

"""Pages (and URL variants) every smoke run loads."""

SMOKE_PAGES = [
    "index.html",
    "gardening.html",
    "queue.html",
    "ews-queue.html",
    "builder.html?builder=6",
    "builder.html?ews-builder=1",
    "builder.html?builder=14",      # Debug Tests: step overview with Compile
    "builder.html?builder=40",      # Release Tests: step overview, tests only
    "builder.html?builder=2016",    # RPi4 v254 Perf-Tests: benchmark step
    "builder.html?builder=6&count=25&page=2",
    "builder.html?ews-builder=1&count=50&page=3",
    "worker.html?worker=1",
    "worker.html?ews-worker=1",
    "worker.html?worker=1&count=25&page=2",
    "worker.html?ews-worker=1&count=25&page=2",
    "job-duration.html",
    "pass-ratio.html",
    "daily-trend.html",
]

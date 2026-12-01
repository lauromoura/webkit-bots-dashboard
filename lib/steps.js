/**
 * Build-step classification, ported from the gardening tooling.
 *
 * SOURCE OF TRUTH: wk-garden/scripts/bots.py (TEST_STEPS, NOISE_STEPS, step_kind)
 * and wk-garden/scripts/fetch-build-status.py (classify). Keep the sets below in
 * sync with bots.py — they are duplicated across two languages.
 *
 * Why this exists: debug bots now build *and* test in one job, so the job goes red
 * on test failures even when compilation succeeded. "Is the build broken?" has to
 * be answered from the steps, not the job result.
 */

import { RESULT_CODES } from "./results.js";

// Results that do not indicate a problem on their own (bots.py OK_RESULTS).
const OK_RESULTS = [RESULT_CODES.SUCCESS, RESULT_CODES.WARNINGS, RESULT_CODES.SKIPPED];

// Steps that run tests. A failure here is test breakage, not a broken build.
//
// Everything NOT listed here (compile-webkit, jhbuild, download-built-product,
// extract-built-product, clean-and-update-working-directory, ...) counts as a
// build/infrastructure step, and a failure there IS a broken build. This
// build-by-default rule is deliberate: an unknown or renamed step is reported
// loudly as a build break rather than silently ignored.
export const TEST_STEPS = new Set([
    "layout-test",
    "run-api-tests",
    "jscore-test",
    "test262-test",
    "webkitpy-test",
    "webkitperl-test",
    "bindings-generation-tests",
    "builtins-generator-tests",
    "dashboard-tests",
    "webdriver-test",
    "run-javascriptcore-tests",
    "MVT-tests",
    // Perf / benchmark bots (RPi4 Perf-Tests, GTK Release Perf).
    "benchmark-test",
    "perf-test",
]);

// Steps that are pure result plumbing; never interesting either way.
export const NOISE_STEPS = new Set([
    "generate-s3-url",
    "upload-file-to-s3",
    "upload",
    "archive-test-results",
    "extract-test-results",
    "set-permissions",
    "worker_preparation",
]);

export function isOkResult(results) {
    return OK_RESULTS.includes(results);
}

/**
 * Classify a buildbot step as "test", "noise" or "build".
 *
 * Buildbot suffixes duplicate step names (`layout-test_1`), so match the raw name
 * and again with any trailing digits/underscores stripped — the JS equivalent of
 * bots.py's `step_name.rstrip("_0123456789")`.
 *
 * @param {string} stepName
 * @returns {"test"|"noise"|"build"}
 */
export function stepKind(stepName) {
    const base = stepName.replace(/[_0-9]+$/, "") || stepName;
    if (TEST_STEPS.has(stepName) || TEST_STEPS.has(base))
        return "test";
    if (NOISE_STEPS.has(stepName) || NOISE_STEPS.has(base))
        return "noise";
    return "build";
}

/**
 * Decide whether a red build represents broken *build* state, from its steps.
 * Mirrors fetch-build-status.py classify(): build-step failures take precedence
 * over test-step failures.
 *
 * @param {Array<Object>} steps - as returned by getBuildSteps()
 * @returns {{buildOk: boolean, failedBuildSteps: string[], failedTestSteps: string[], reason: string}}
 */
export function classifyBuildHealth(steps) {
    const failed = (steps || []).filter(
        s => s.results !== null && s.results !== undefined && !isOkResult(s.results));

    const failedBuildSteps = failed.filter(s => stepKind(s.name) === "build").map(s => s.name);
    const failedTestSteps = failed.filter(s => stepKind(s.name) === "test").map(s => s.name);

    if (failedBuildSteps.length) {
        return {
            buildOk: false, failedBuildSteps, failedTestSteps,
            reason: `build step failed: ${failedBuildSteps.join(", ")}`,
        };
    }
    if (failedTestSteps.length) {
        return {
            buildOk: true, failedBuildSteps, failedTestSteps,
            // "test step failures only", not "test failures only": in the gardening
            // checklist "failures" is a category of test outcome distinct from
            // crashes and timeouts, so the shorter phrasing reads as a claim about
            // outcomes rather than about which *step* failed.
            reason: `test step failures only (${failedTestSteps.join(", ")})`,
        };
    }
    if (failed.length) {
        // Noise-only failure. fetch-build-status.py flags this as a problem even
        // though NOISE_STEPS are documented as "never interesting"; replicated
        // here for parity rather than diverging silently.
        return {
            buildOk: false, failedBuildSteps, failedTestSteps,
            reason: `step failed: ${failed.map(s => s.name).join(", ")}`,
        };
    }
    // Red build with no red step — unusual; surface rather than swallow.
    return {
        buildOk: false, failedBuildSteps, failedTestSteps,
        reason: "build red but no failing step found",
    };
}

// --- Step overview (builder.html) ---------------------------------------------

/** The compile step; shown as the overview's first column when a job has it. */
export const COMPILE_STEP = "compile-webkit";

/** Short column labels for the step overview; other steps show their raw name. */
export const STEP_LABELS = {
    "compile-webkit": "Compile",
    "layout-test": "Layout",
    "run-api-tests": "API",
    "webdriver-test": "WebDriver",
    "MVT-tests": "MVT",
    "jscore-test": "JSC",
    "run-javascriptcore-tests": "JSC",
    "test262-test": "test262",
    "webkitpy-test": "webkitpy",
    "webkitperl-test": "webkitperl",
    "bindings-generation-tests": "Bindings",
    "builtins-generator-tests": "Builtins",
    "dashboard-tests": "Dashboard",
    "benchmark-test": "Benchmark",
    "perf-test": "Perf",
};

/** How much longer than usual a running step may take before it's flagged. */
export const LONG_RUNNING_FACTOR = 1.5;

export function stepLabel(stepName) {
    const base = stepName.replace(/[_0-9]+$/, "") || stepName;
    return STEP_LABELS[stepName] ?? STEP_LABELS[base] ?? stepName;
}

function isRunningStep(step) {
    return step.results === null || step.results === undefined;
}

/**
 * Columns for the step overview: the compile step if any build ran it, then
 * every test step found in the builds, in the order the bot runs them (the
 * step's position in the newest build that has it).
 *
 * @param {Array<Array<Object>|undefined>} stepLists - each build's steps, newest build first
 * @returns {string[]} step names
 */
export function overviewColumns(stepLists) {
    const position = new Map();
    for (const steps of stepLists) {
        for (const step of steps || []) {
            if (position.has(step.name))
                continue;
            if (step.name === COMPILE_STEP || stepKind(step.name) === "test")
                position.set(step.name, step.number);
        }
    }
    return [...position.keys()].sort((a, b) => {
        if (a === COMPILE_STEP) return -1;
        if (b === COMPILE_STEP) return 1;
        return position.get(a) - position.get(b);
    });
}

/**
 * Short text for a finished step's cell, from its result and Buildbot status
 * text: "ok", "3 failures", "4 failed", "skipped", ... The full status text
 * goes in the cell's tooltip.
 */
export function summarizeStep(step) {
    switch (step.results) {
    case RESULT_CODES.SUCCESS:
    case RESULT_CODES.WARNINGS:
        return "ok";
    case RESULT_CODES.SKIPPED:
        return "skipped";
    case RESULT_CODES.EXCEPTION:
        return "exception";
    case RESULT_CODES.RETRY:
        return "retry";
    case RESULT_CODES.CANCELLED:
        return "cancelled";
    }
    const text = step.state_string || "";
    // "1 new passes 6 flakes 3 failures", "MVT Tests: 2 unexpected failures"
    const failures = text.match(/(\d+) (?:unexpected )?failures?\b/);
    if (failures)
        return `${failures[1]} ${failures[1] === "1" ? "failure" : "failures"}`;
    // "4 api tests failed or timed out", "9 JSC tests failed"
    const failed = text.match(/(\d+) [^\d]*?(?:failed|timed out)/);
    if (failed)
        return `${failed[1]} failed`;
    return "failed";
}

function median(values) {
    const sorted = [...values].sort((a, b) => a - b);
    const mid = Math.floor(sorted.length / 2);
    return sorted.length % 2 ? sorted[mid] : (sorted[mid - 1] + sorted[mid]) / 2;
}

/**
 * Median duration of a step over its finished runs in the builds shown, and
 * how many finished runs that is ("Median of last 4 finished").
 *
 * @param {string} stepName
 * @param {Array<Array<Object>|undefined>} stepLists - steps of the builds shown
 * @returns {{median: number|null, count: number}}
 */
export function stepDurationStats(stepName, stepLists) {
    const durations = [];
    for (const steps of stepLists) {
        for (const s of steps || []) {
            if (s.name === stepName && !isRunningStep(s) && s.started_at != null && s.complete_at != null)
                durations.push(s.complete_at - s.started_at);
        }
    }
    return durations.length ? { median: median(durations), count: durations.length } : { median: null, count: 0 };
}

/**
 * Median time from a build's start to a step's start, over the builds shown
 * that ran the step ("usually starts about 2h 30m into the build").
 *
 * @param {string} stepName
 * @param {Array<Object>} builds - the builds shown, aligned with stepLists
 * @param {Array<Array<Object>|undefined>} stepLists
 * @returns {number|null}
 */
export function stepStartOffset(stepName, builds, stepLists) {
    const offsets = [];
    stepLists.forEach((steps, i) => {
        const step = (steps || []).find(s => s.name === stepName);
        if (step?.started_at != null && builds[i]?.started_at != null)
            offsets.push(step.started_at - builds[i].started_at);
    });
    return offsets.length ? median(offsets) : null;
}

/**
 * Whether a running step has taken more than LONG_RUNNING_FACTOR times its
 * usual (median) duration, judged against the same step in finished runs.
 *
 * @param {Object} step - a running step (no results yet), with started_at
 * @param {Array<Array<Object>|undefined>} stepLists - steps of the builds shown
 * @param {number} now - epoch seconds
 * @returns {{long: boolean, usual: number|null, count: number, elapsed: number}}
 */
export function runningStepStatus(step, stepLists, now) {
    const elapsed = Math.max(0, now - (step.started_at ?? now));
    const { median: usual, count } = stepDurationStats(step.name, stepLists);
    return { long: usual !== null && elapsed > usual * LONG_RUNNING_FACTOR, usual, count, elapsed };
}

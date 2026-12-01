/**
 * Step overview (builder.html): the latest builds of a test bot, one row per
 * build and one column per test step, each cell colored by that step's result,
 * so it's easy to see which step is failing, and whether one is stuck.
 *
 * Columns: the compile step when the job compiles, then the test steps found
 * in the builds (lib/steps.js decides which steps are tests). Running builds
 * show their current step in yellow with its elapsed time, flagged when it has
 * taken over LONG_RUNNING_FACTOR times the step's usual duration; steps a
 * running build hasn't reached yet are "pending".
 */

import { el } from "./_dom.js";
import { buildbotBuildURL } from "../lib/urls.js";
import { RESULT_CODES } from "../lib/results.js";
import {
    overviewColumns, stepLabel, summarizeStep, runningStepStatus, stepDurationStats, stepStartOffset,
    isOkResult,
} from "../lib/steps.js";

/** How many of the latest builds the overview shows. */
export const OVERVIEW_BUILDS = 5;

/** Builder tags (Buildbot) of the bots that get a step overview. */
export const OVERVIEW_TAGS = ["Tests", "BuildAndTest", "Perf"];

export function showsStepOverview(tags) {
    return (tags || []).some(t => OVERVIEW_TAGS.includes(t));
}

/** "45s", "53m", "2h 26m". */
export function shortDuration(seconds) {
    const s = Math.max(0, Math.round(seconds));
    if (s < 60)
        return `${s}s`;
    const m = Math.floor(s / 60);
    if (m < 60)
        return `${m}m`;
    return `${Math.floor(m / 60)}h ${String(m % 60).padStart(2, "0")}m`;
}

/** Wall-clock time in the viewer's time zone; with the date when not today. */
function clockTime(epoch, now) {
    const when = new Date(epoch * 1000);
    const sameDay = when.toDateString() === new Date(now * 1000).toDateString();
    return sameDay
        ? when.toLocaleTimeString([], { hour: "2-digit", minute: "2-digit", hourCycle: "h23" })
        : when.toLocaleString([], { month: "short", day: "numeric", hour: "2-digit", minute: "2-digit",
                                     hourCycle: "h23" });
}

/** "+6m", "-12m", relative to a reference duration. */
function signedDuration(seconds) {
    return `${seconds < 0 ? "-" : "+"}${shortDuration(Math.abs(seconds))}`;
}

function medianLine(stats) {
    return `Median of last ${stats.count} finished: ${shortDuration(stats.median)}`;
}

/**
 * Hover text for a step cell: Buildbot's status text, when the step started
 * and how long it took, against the step's median over the finished runs
 * shown; for running steps how far from that median they are, for pending
 * ones when they usually start, and for steps that didn't run where the
 * build stopped.
 */
export function stepTooltip(name, step, build, steps, builds, stepLists, now) {
    if (!step) {
        if (build.complete) {
            const stopped = steps.find(s => s.results !== null && s.results !== undefined
                && !isOkResult(s.results));
            return `${name}: didn't run`
                + (stopped ? `\nThe build stopped at ${stopped.name} (${summarizeStep(stopped)})` : "");
        }
        const offset = stepStartOffset(name, builds, stepLists);
        return `${name}: not reached yet`
            + (offset !== null ? `\nUsually starts about ${shortDuration(offset)} into the build` : "");
    }

    const stats = stepDurationStats(name, stepLists);
    if (step.results === null || step.results === undefined) {
        const { elapsed } = runningStepStatus(step, stepLists, now);
        const lines = [`${name}: running for ${shortDuration(elapsed)}`];
        if (step.started_at != null)
            lines.push(`Started ${clockTime(step.started_at, now)}`);
        if (stats.median !== null) {
            lines.push(medianLine(stats));
            lines.push(elapsed > stats.median
                ? `${shortDuration(elapsed - stats.median)} over the median`
                : `Expected to finish in about ${shortDuration(stats.median - elapsed)}`);
        }
        return lines.join("\n");
    }

    const lines = [`${name}: ${step.state_string || summarizeStep(step)}`];
    if (step.started_at != null && step.complete_at != null) {
        const took = step.complete_at - step.started_at;
        lines.push(`Started ${clockTime(step.started_at, now)} (${shortDuration(now - step.started_at)} ago),`
            + ` took ${shortDuration(took)}`);
        // Only meaningful with other runs to compare against.
        if (stats.count >= 2)
            lines.push(`${medianLine(stats)} (${signedDuration(took - stats.median)})`);
    }
    return lines.join("\n");
}

const STEP_CLASS = {
    [RESULT_CODES.SUCCESS]: "r-success",
    [RESULT_CODES.WARNINGS]: "r-warnings",
    [RESULT_CODES.FAILURE]: "r-failure",
    [RESULT_CODES.SKIPPED]: "r-skipped",
    [RESULT_CODES.EXCEPTION]: "r-failure",
    [RESULT_CODES.RETRY]: "r-failure",
    [RESULT_CODES.CANCELLED]: "r-skipped",
};

function buildClass(build) {
    if (!build.complete)
        return "building";
    return build.results === RESULT_CODES.SUCCESS || build.results === RESULT_CODES.WARNINGS
        ? "success" : "failure";
}

function stepCell(builderId, build, steps, builds, stepLists, name, now) {
    const href = buildbotBuildURL(builderId, build.number);
    const step = steps.find(s => s.name === name);
    const title = stepTooltip(name, step, build, steps, builds, stepLists, now);
    let className, children;

    if (!step) {
        // Not in the build's steps: a running build hasn't got there yet; a
        // finished one stopped before it.
        if (build.complete) {
            className = "r-notrun";
            children = ["—"];
        } else {
            className = "r-pending";
            children = ["pending"];
        }
    } else if (step.results === null || step.results === undefined) {
        const { long, elapsed } = runningStepStatus(step, stepLists, now);
        className = long ? "r-running r-long" : "r-running";
        children = [el("span", { className: "step-dot", "aria-hidden": "true" }, ["● "]),
            shortDuration(elapsed)];
    } else {
        className = STEP_CLASS[step.results] || "r-failure";
        children = [summarizeStep(step)];
        if (step.results === RESULT_CODES.WARNINGS)
            children.push(el("small", null, ["(w)"]));
    }

    return el("td", null, [
        el("a", { className: `step-cell ${className}`, href, title, target: "_blank" }, children),
    ]);
}

/**
 * @param {number} builderId
 * @param {Array<Object>} builds - latest builds, newest first
 * @param {Array<Array<Object>|undefined>} stepLists - each build's steps, aligned
 *     with builds; undefined when they failed to load
 * @param {number} [now] - epoch seconds
 * @returns {HTMLElement}
 */
export function renderStepOverview(builderId, builds, stepLists, now = Math.floor(Date.now() / 1000)) {
    const columns = overviewColumns(stepLists);
    if (!columns.length)
        return el("p", { className: "step-overview-empty" }, ["No test steps in the latest builds."]);

    const header = el("tr", null, [
        el("th", { className: "pin pin-1", scope: "col" }, ["Build"]),
        el("th", { className: "pin pin-2", scope: "col" }, ["Started"]),
        el("th", { className: "pin pin-3", scope: "col" }, ["Duration"]),
        ...columns.map(name => el("th", { scope: "col", title: name }, [stepLabel(name)])),
    ]);

    const rows = builds.map((build, i) => {
        const steps = stepLists[i];
        const started = build.started_at ? `${shortDuration(now - build.started_at)} ago` : "";
        const duration = build.complete && build.complete_at
            ? shortDuration(build.complete_at - build.started_at) : "running";
        const cells = steps
            ? columns.map(name => stepCell(builderId, build, steps, builds, stepLists, name, now))
            : [el("td", { className: "step-overview-error", colSpan: columns.length },
                ["Failed to load this build's steps"])];
        return el("tr", null, [
            el("th", { className: "pin pin-1", scope: "row" }, [
                el("a", {
                    className: `step-build ${buildClass(build)}`,
                    href: buildbotBuildURL(builderId, build.number),
                    title: build.state_string || "",
                    target: "_blank",
                }, [`#${build.number}`]),
            ]),
            el("td", { className: "info pin pin-2" }, [started]),
            el("td", { className: "info pin pin-3" }, [duration]),
            ...cells,
        ]);
    });

    return el("div", { className: "step-overview-scroll" }, [
        el("table", { className: "step-overview" }, [
            el("thead", null, [header]),
            el("tbody", null, rows),
        ]),
    ]);
}

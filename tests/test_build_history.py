"""Build-history table (builder.html, worker.html): column layout."""

import json
import re

# Stable-branch bots report identifiers like this, much longer than main's
# "326641@main".
BRANCH_IDENTIFIER = "317695.831@webkitglib/2.54"

# Content wider than its cell (table-layout: fixed lets it spill over the
# next column). Measured as the rendered text's width against the cell's
# content box.
OVERFLOWING_CELLS_JS = """() => [...document.querySelectorAll('#jobsList tbody td')].flatMap(td => {
    const range = document.createRange();
    range.selectNodeContents(td);
    const text = range.getBoundingClientRect().width;
    const style = getComputedStyle(td);
    const box = td.clientWidth - parseFloat(style.paddingLeft) - parseFloat(style.paddingRight);
    return text > box + 0.5 ? [`${td.className}: "${td.innerText.trim()}" ${Math.round(text)}px > ${Math.round(box)}px`] : [];
})"""


def test_branch_identifiers_fit_their_column(open_page):
    rec = open_page()

    def branch_identifiers(route):
        response = route.fetch()
        data = response.json()
        for build in data["builds"]:
            build.setdefault("properties", {})["identifier"] = [BRANCH_IDENTIFIER, "Build"]
        route.fulfill(response=response, body=json.dumps(data))

    rec.page.route(re.compile(r".*/builders/6/builds\?limit=\d+&offset=\d+&.*property=identifier.*"),
                   branch_identifiers)
    rec.goto("builder.html?builder=6")
    assert rec.page.locator("#jobsList tbody td.jobIdentifier").first.inner_text() == BRANCH_IDENTIFIER
    assert rec.page.evaluate(OVERFLOWING_CELLS_JS) == []
    assert rec.problems() == []

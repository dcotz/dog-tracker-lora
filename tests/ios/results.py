"""Validate exact XCTest membership and declared failure evidence for both iOS runners."""

def require(condition, detail):
    if not condition:
        raise ValueError(detail)


def test_cases(node):
    if node["nodeType"] == "Test Case":
        yield node
    for child in node.get("children", []):
        yield from test_cases(child)


def score(summary, tree, code, expected, case):
    """Reject incomplete discovery, unrelated failures and infrastructure errors."""
    tests = [test for root in tree["testNodes"] for test in test_cases(root)]
    names = [test["nodeIdentifier"].removesuffix("()") for test in tests]
    require(sorted(names) == expected, f"Unexpected inventory: {names}")
    count = len(expected)
    require(summary["totalTestCount"] == count and summary["skippedTests"] == 0
            and not summary.get("expectedFailures"), "Skipped or incomplete XCTest run")
    failures = summary.get("testFailures", [])
    if code == 0:
        require(summary["result"] == "Passed" and summary["passedTests"] == count
                and not summary["failedTests"] and not failures
                and all(test["result"] == "Passed" for test in tests), "Inconsistent success")
        return "SURVIVED" if case else "PASS"
    require(case and code == 65 and summary["result"] == "Failed"
            and summary["failedTests"] == 1 and summary["passedTests"] == 0
            and tests[0]["result"] == "Failed" and len(failures) == 1,
            f"Unexpected Xcode failure (exit {code})")
    failure = failures[0]
    text = failure["failureText"]
    require(failure["testIdentifierString"].removesuffix("()") == case["test"]
            and case["assertion"] + " failed" in text and case["marker"] in text,
            f"Unexpected failure: {text[:240]}")
    return "DETECTED"

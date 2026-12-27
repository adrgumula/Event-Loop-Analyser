"""Explain a freeze in plain words."""

import re

_RULES: tuple[tuple[str, str], ...] = (
    (r"\bsleep\(", "It pauses with a blocking sleep inside the event loop."),
    (
        r"requests[./]|urllib|http/client|httplib|urlopen",
        "It waits for a web reply inside the event loop.",
    ),
    (
        r"subprocess|check_output|os\.system|Popen",
        "It runs another program and waits for it inside the event loop.",
    ),
    (r"sqlite|cursor|execute\(|pymysql|psycopg", "It waits for a database."),
    (r"import_module|importlib|<frozen importlib", "It loads code from disk."),
    (
        r"socket|\brecv|\bconnect\(|paramiko|serial",
        "It waits for a device or a network connection inside the event loop.",
    ),
    (
        r"\bopen\(|read_text|write_text|read_bytes|write_bytes|listdir|scandir|glob|os\.walk|shutil",
        "It reads or writes files inside the event loop.",
    ),
    (r"json|yaml|pickle", "It converts a large amount of data in one go."),
)


def explain(code: str, function: str, library: str | None, cpu_share: float) -> str:
    """Say what the code was doing."""
    text = f"{code} {library or ''}"
    for pattern, message in _RULES:
        if re.search(pattern, text):
            return message
    if cpu_share >= 0.6:
        return "It does a long calculation without giving other work a turn."
    if cpu_share <= 0.3:
        return "It waits for something, such as a device, disk or network."
    return f"The function {function} takes too long in one go."


def suggest(domain_type: str) -> str:
    """Say what to try."""
    if domain_type == "core":
        return (
            "Look for large templates, automations or scripts that run at that time. "
            "Deep mode may name the integration that started the work."
        )
    if domain_type == "custom":
        return (
            "Check for an update of this integration. If it still happens, send the "
            "copied report to its developer, or disable it for a while to compare."
        )
    return (
        "Update Home Assistant if you can. If it still happens, attach the copied "
        "report to a Home Assistant issue, or disable the integration to compare."
    )

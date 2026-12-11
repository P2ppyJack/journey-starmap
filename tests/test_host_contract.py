"""Every call the backend makes into Hermes must be one the Hermes under test accepts.

The backend imports Hermes functions by name, so a Hermes release can break it by moving a
module, adding a required parameter or dropping a keyword, while every test that stubs those
functions keeps passing. These tests read the backend and the Hermes checkout as source text
(``host_calls.py``) and fail on the first such difference; CI runs them on each supported release.

Run from a Hermes checkout:
    cd <hermes-agent checkout> && PYTHONPATH=. <its python> -m pytest <this repo>/tests -q
"""

from __future__ import annotations

from pathlib import Path

import host_calls

PLUGIN_ROOT = Path(__file__).resolve().parents[1]
BACKEND = PLUGIN_ROOT / "dashboard" / "plugin_api.py"

# Used only behind a ``hasattr`` check: on a Hermes without them the cross-profile insert route
# answers that the action is unavailable (tested in test_provider_cards.py).
OPTIONAL_IN_HERMES = {
    "agent.learning_mutations.memory_node_text",
    "agent.learning_mutations.import_memory_entry",
}


def hermes_root() -> Path:
    from agent import learning_graph

    return Path(learning_graph.__file__).resolve().parents[1]


def findings():
    return host_calls.check(str(hermes_root()), str(BACKEND))


def describe(found) -> str:
    return "\n".join(f"  {item.target} (plugin_api.py:{item.line}): {item.detail}" for item in found)


def test_every_hermes_name_exists_and_every_call_binds():
    broken = [item for item in findings() if item.status == "fail" and item.target not in OPTIONAL_IN_HERMES]

    assert not broken, "this Hermes does not accept these uses:\n" + describe(broken)


def test_no_import_depends_on_the_compat_table():
    """A module found only through ``hermes_agent/compat/moves.py`` resolves in a running Hermes and
    nowhere else, and the old name is due to disappear: import it from its current home."""
    moved = [item for item in findings() if item.status == "moved"]

    assert not moved, "import these from the module that defines them now:\n" + describe(moved)


def test_the_check_reads_the_whole_backend():
    names = [item for item in findings() if item.role == "name"]

    assert len(names) >= 25, f"only {len(names)} imported Hermes names were examined"
    assert {"hermes_cli.web_routers.sessions.get_sessions", "agent.learning_graph.build_learning_graph"} <= {
        item.target for item in names}


def test_a_tree_that_is_not_hermes_is_never_a_pass(tmp_path):
    import pytest

    with pytest.raises(host_calls.NotChecked):
        host_calls.check(str(tmp_path), str(BACKEND))


def test_the_check_catches_a_required_argument_a_missing_name_and_a_moved_module(tmp_path):
    """The check itself, against a small tree with one of each difference."""
    (tmp_path / "hermes_cli").mkdir()
    (tmp_path / "hermes_cli" / "__init__.py").write_text("")
    (tmp_path / "hermes_cli" / "handlers.py").write_text(
        "def listing(request, limit=Query(20), offset=0):\n    return []\n\n"
        "def detail(session_id):\n    return {}\n")
    (tmp_path / "newhome").mkdir()
    (tmp_path / "newhome" / "__init__.py").write_text("")
    (tmp_path / "newhome" / "scan.py").write_text("def scan(text, scope='context'):\n    return []\n")
    (tmp_path / "hermes_agent" / "compat").mkdir(parents=True)
    (tmp_path / "hermes_agent" / "compat" / "moves.py").write_text('MOVES: dict[str, str] = {"tools.scan": "newhome.scan"}\n')
    plugin = tmp_path / "plugin.py"
    plugin.write_text(
        "import asyncio\n\n"
        "async def recent():\n"
        "    from hermes_cli.handlers import listing\n"
        "    return await asyncio.to_thread(listing, offset=0)\n\n"
        "def detail():\n"
        "    from hermes_cli.handlers import detail as host_detail, gone\n"
        "    return host_detail(session_id='a', profile=None), gone\n\n"
        "def scanned(text):\n"
        "    from tools.scan import scan\n"
        "    return scan(text, scope='strict')\n\n"
        "def scanned_either_way(text):\n"
        "    try:\n"
        "        from newhome.scan import scan\n"
        "    except ImportError:\n"
        "        from tools.scan import scan\n"
        "    return scan(text, scope='strict')\n")

    found = host_calls.check(str(tmp_path), str(plugin))
    by_status: dict[str, list[str]] = {}
    for item in found:
        by_status.setdefault(item.status, []).append(f"{item.target}: {item.detail}")

    failures = "\n".join(by_status.get("fail", []))
    assert "missing required argument `request`" in failures
    assert "`limit` left at its FastAPI default Query(20)" in failures
    assert "unknown keyword `profile`" in failures
    assert "hermes_cli.handlers defines no gone" in failures
    assert by_status.get("moved") == ["tools.scan.scan: moved -> newhome.scan"]
    assert any(entry.startswith("newhome.scan.scan") for entry in by_status.get("ok", [])), by_status
    assert host_calls.exit_code(found) == 1

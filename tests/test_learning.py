import socket
from pathlib import Path
from unittest.mock import Mock

import pytest
from mcp.server.fastmcp.exceptions import ToolError

from eyecontrol.daemon.activity import TaskActivity
from eyecontrol.daemon.core import DaemonCore
from eyecontrol.daemon.notes import NotesStore
from eyecontrol.daemon.service import DaemonService
from mcp_server import server, webpage


def test_notes_survive_restart_with_private_permissions(tmp_path: Path) -> None:
    path = tmp_path / "private" / "notes.json"
    store = NotesStore(path)
    note = store.add("Sorting", "Use sorted() for a new list.", "https://docs.python.org/")
    assert NotesStore(path).snapshot() == [note]
    assert path.stat().st_mode & 0o777 == 0o600
    copy = store.snapshot()
    copy[0]["body"] = "changed"
    assert store.snapshot()[0]["body"] == "Use sorted() for a new list."
    assert not list(path.parent.glob(".notes-*"))


def test_notes_failure_never_claims_saved(tmp_path: Path, monkeypatch) -> None:
    path = tmp_path / "notes.json"
    store = NotesStore(path)
    store.add("Before", "Kept", "")
    before = path.read_bytes()
    monkeypatch.setattr(
        "eyecontrol.daemon.notes.os.replace", Mock(side_effect=OSError("disk unavailable"))
    )
    with pytest.raises(OSError, match="disk unavailable"):
        store.add("After", "Not saved", "")
    assert len(store.snapshot()) == 1
    assert path.read_bytes() == before
    assert not list(tmp_path.glob(".notes-*"))


def test_full_notes_store_keeps_existing_notes(tmp_path) -> None:
    store = NotesStore(tmp_path / "notes.json")
    for index in range(100):
        store.add(f"Note {index}", "Saved explicitly", "")
    with pytest.raises(ValueError, match="limit reached"):
        store.add("Overflow", "Must not replace anything", "")
    assert len(NotesStore(store.path).snapshot()) == 100


def test_failed_note_save_does_not_publish_success(tmp_path, monkeypatch) -> None:
    activity = TaskActivity()
    store = NotesStore(tmp_path / "notes.json")
    service = DaemonService(DaemonCore(1000, 800), Mock(), activity=activity, notes=store)
    monkeypatch.setattr(store, "add", Mock(side_effect=OSError("disk full")))
    with pytest.raises(ValueError, match="disk full"):
        service.request("save_note", {"title": "No", "body": "No", "source_url": ""})
    assert not store.snapshot()
    assert "Note saved" not in str(activity.snapshot())


@pytest.mark.parametrize(
    "title,body,url",
    [
        ("", "text", ""),
        ("x", "", ""),
        ("x", "y" * 2001, ""),
        ("x", "y", "javascript:alert(1)"),
        ("x", "y", "https://user:pass@example.com"),
    ],
)
def test_note_validation(tmp_path, title, body, url) -> None:
    with pytest.raises(ValueError):
        NotesStore(tmp_path / "notes.json").add(title, body, url)


def test_invalid_saved_notes_are_reported(tmp_path) -> None:
    path = tmp_path / "notes.json"
    path.write_text('{"unexpected":"data"}')
    with pytest.raises(ValueError, match="Invalid notes"):
        NotesStore(path)


def test_save_note_uses_direct_daemon_path_without_worker_deadlock(tmp_path, monkeypatch) -> None:
    activity = TaskActivity()
    notes = NotesStore(tmp_path / "notes.json")
    service = DaemonService(DaemonCore(1000, 800), Mock(), activity=activity, notes=notes)
    client = Mock()
    client.call.side_effect = service.request
    monkeypatch.setattr(server, "daemon_client", client)
    with pytest.raises(ToolError):
        server.save_note("Test", "Text", "", False)
    assert not notes.snapshot()
    result = server.save_note("Python", "Lists preserve order.", "https://docs.python.org/", True)
    assert result["title"] == "Python"
    assert len(notes.snapshot()) == 1
    assert "Note saved" in str(activity.snapshot()["message"])
    service.request("pause", {})
    with pytest.raises(ValueError, match="paused"):
        service.request("save_note", {"title": "No", "body": "No", "source_url": ""})


def public_dns(monkeypatch, address="93.184.216.34") -> None:
    monkeypatch.setattr(
        socket,
        "getaddrinfo",
        lambda *args, **kwargs: [(socket.AF_INET, socket.SOCK_STREAM, 6, "", (address, 443))],
    )


@pytest.mark.parametrize(
    "url",
    [
        "file:///etc/passwd",
        "http://example.com",
        "https://user:pass@example.com",
        "https://example.com:8443",
        "https://example.com/\nheader",
    ],
)
def test_webpage_rejects_nonpublic_url_forms(url) -> None:
    with pytest.raises(ToolError):
        webpage.public_target(url)


@pytest.mark.parametrize("address", ["127.0.0.1", "10.0.0.1", "169.254.169.254", "::1"])
def test_webpage_blocks_private_dns(monkeypatch, address) -> None:
    public_dns(monkeypatch, address)
    with pytest.raises(ToolError, match="private"):
        webpage.public_target("https://example.com")


def response(
    body=b"<h1>Learn Python</h1><script>do bad things</script><p>A list is ordered.</p>",
    status=200,
    headers=None,
):
    result = Mock()
    result.status = status
    values = {"Content-Type": "text/html", **(headers or {})}
    result.getheader.side_effect = lambda name, default=None: values.get(name, default)
    result.read.return_value = body
    return result


def test_webpage_extraction_and_pinned_destination(monkeypatch) -> None:
    public_dns(monkeypatch)
    connection = Mock()
    connection.getresponse.return_value = response()
    factory = Mock(return_value=connection)
    monkeypatch.setattr(webpage, "_PinnedHTTPS", factory)
    result = webpage.read_public_page("https://example.com/learn")
    assert result["text"] == "Learn Python\nA list is ordered."
    assert not result["truncated"]
    factory.assert_called_once_with("example.com", "93.184.216.34")
    assert connection.request.call_args.args[:2] == ("GET", "/learn")
    assert "Cookie" not in connection.request.call_args.kwargs["headers"]
    connection.close.assert_called_once()


def test_pinned_connection_uses_validated_ip_with_original_tls_hostname(monkeypatch) -> None:
    raw, tls = Mock(), Mock()
    create = Mock(return_value=raw)
    monkeypatch.setattr(socket, "create_connection", create)
    monkeypatch.setattr(webpage.ssl, "create_default_context", Mock(return_value=tls))
    connection = webpage._PinnedHTTPS("example.com", "93.184.216.34")
    connection.connect()
    create.assert_called_once_with(("93.184.216.34", 443), timeout=10)
    tls.wrap_socket.assert_called_once_with(raw, server_hostname="example.com")
    connection.close()


def test_mixed_private_and_public_dns_is_rejected(monkeypatch) -> None:
    monkeypatch.setattr(
        socket,
        "getaddrinfo",
        Mock(
            return_value=[
                (socket.AF_INET, socket.SOCK_STREAM, 6, "", ("93.184.216.34", 443)),
                (socket.AF_INET, socket.SOCK_STREAM, 6, "", ("10.0.0.1", 443)),
            ]
        ),
    )
    with pytest.raises(ToolError, match="private"):
        webpage.public_target("https://example.com")


def test_webpage_text_limit_and_redirect_limit(monkeypatch) -> None:
    public_dns(monkeypatch)
    connection = Mock()
    connection.getresponse.return_value = response(body=b"x" * (webpage.MAX_PAGE_TEXT + 1))
    monkeypatch.setattr(webpage, "_PinnedHTTPS", Mock(return_value=connection))
    result = webpage.read_public_page("https://example.com")
    assert len(result["text"]) == webpage.MAX_PAGE_TEXT
    assert result["truncated"]
    connection.getresponse.return_value = response(status=302, headers={"Location": "/again"})
    with pytest.raises(ToolError, match="Too many"):
        webpage.read_public_page("https://example.com")


def test_redirect_is_revalidated_and_never_fetches_private_target(monkeypatch) -> None:
    public_dns(monkeypatch)
    connection = Mock()
    connection.getresponse.return_value = response(
        status=302, headers={"Location": "https://127.0.0.1/secret"}
    )
    factory = Mock(return_value=connection)
    monkeypatch.setattr(webpage, "_PinnedHTTPS", factory)
    original = webpage.public_target

    def target(url):
        if "127.0.0.1" in url:
            raise ToolError("private destination")
        return original(url)

    monkeypatch.setattr(webpage, "public_target", target)
    with pytest.raises(ToolError, match="private"):
        webpage.read_public_page("https://example.com")
    assert factory.call_count == 1


@pytest.mark.parametrize(
    "reply, message",
    [
        (response(status=403), "HTTP 403"),
        (response(headers={"Content-Type": "application/pdf"}), "Only HTML"),
        (response(body=b"x" * (webpage.MAX_PAGE_BYTES + 1)), "1 MB"),
        (response(body=b""), "No readable"),
    ],
)
def test_webpage_failures_are_explicit(monkeypatch, reply, message) -> None:
    public_dns(monkeypatch)
    connection = Mock()
    connection.getresponse.return_value = reply
    monkeypatch.setattr(webpage, "_PinnedHTTPS", Mock(return_value=connection))
    with pytest.raises(ToolError, match=message):
        webpage.read_public_page("https://example.com")


def test_open_and_read_tools_require_confirmation_and_honor_dry_run(monkeypatch) -> None:
    client = Mock()
    client.call.side_effect = lambda method, params=None: (
        {"mode": "cursor", "paused": False, "dry_run": True} if method == "get_state" else True
    )
    monkeypatch.setattr(server, "daemon_client", client)
    public_dns(monkeypatch)
    opening, reading = Mock(), Mock(return_value={"text": "Explanation"})
    monkeypatch.setattr(server.navigation, "open_target", opening)
    monkeypatch.setattr(webpage, "read_public_page", reading)
    with pytest.raises(ToolError):
        server.read_webpage("https://example.com", False)
    with pytest.raises(ToolError):
        server.open_website("https://example.com", False)
    assert "Dry run" in server.open_website("https://example.com", True)
    opening.assert_not_called()
    assert server.read_webpage("https://example.com", True) == {"text": "Explanation"}

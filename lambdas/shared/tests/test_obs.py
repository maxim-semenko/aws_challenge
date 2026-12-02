"""Unit tests of lambdas/shared/obs.py and the DB subsegment hook in db.py (spec 14; AC-14.1 ... AC-14.6).

No AWS, no X-Ray daemon: the recorder is replaced by RecorderDouble, or the real recorder runs without a segment.
"""

import importlib
import json
import logging

import pg8000.native
import pytest

import db
import envelope
import obs

TRACE_HEADER = "Root=1-6745a1b2-abcdef0123456789abcdef01;Parent=53995c3f42cd8ad8;Sampled=1"
TOKEN = "sentinel-iam-token"


class Context:
    aws_request_id = "req-1"


class SubsegmentDouble:
    def __init__(self, name, namespace):
        self.name, self.namespace = name, namespace
        self.sql = None
        self.exceptions = []

    def set_sql(self, sql):
        self.sql = sql

    def add_exception(self, exception, stack, remote=False):
        self.exceptions.append((type(exception).__name__, str(exception), stack, remote))


class RecorderDouble:
    def __init__(self):
        self.opened = []
        self.ended = 0

    def begin_subsegment(self, name, namespace="local"):
        self.opened.append(SubsegmentDouble(name, namespace))
        return self.opened[-1]

    def end_subsegment(self):
        self.ended += 1


@pytest.fixture
def lines(monkeypatch):
    checker = envelope.install(monkeypatch, "admin")
    yield checker
    checker.assert_clean()


@pytest.fixture
def recorder(monkeypatch):
    double = RecorderDouble()
    monkeypatch.setattr(obs, "_recorder", double)
    return double


def emitted(capsys):
    (text,) = capsys.readouterr().out.splitlines()
    return json.loads(text)


# --- envelope and EMF ----------------------------------------------------------------------------------------------


def test_emit_writes_envelope_fields_and_emf_block_in_one_line(lines, capsys, monkeypatch):
    monkeypatch.setenv("_X_AMZN_TRACE_ID", TRACE_HEADER)
    obs.emit("admin", Context(), {"level": "WARN", "message": "request completed", "status": 400, "durationMs": 7},
             "api-1")

    line = emitted(capsys)
    assert list(line)[:8] == list(envelope.ENVELOPE)
    assert (line["level"], line["message"], line["service"]) == ("WARN", "request completed", "admin")
    assert (line["aws_request_id"], line["correlation_id"]) == ("req-1", "api-1")
    assert line["xray_trace_id"] == "1-6745a1b2-abcdef0123456789abcdef01"
    assert (line["status"], line["durationMs"]) == (400, 7)
    assert line["_aws"] == {
        "Timestamp": line["_aws"]["Timestamp"],
        "CloudWatchMetrics": [{"Namespace": "aws-challenge", "Dimensions": [["service"]],
                               "Metrics": [{"Name": "durationMs", "Unit": "Milliseconds"}]}],
    }
    assert lines.lines == 1


def test_sql_rows_is_listed_only_when_the_key_is_present(capsys):
    obs.emit("chatbot", Context(), {"level": "INFO", "message": "m", "durationMs": 1, "sql_rows": 3})
    metrics = emitted(capsys)["_aws"]["CloudWatchMetrics"][0]["Metrics"]
    assert metrics == [{"Name": "durationMs", "Unit": "Milliseconds"}, {"Name": "sql_rows", "Unit": "Count"}]


def test_timestamp_and_emf_timestamp_are_the_same_instant(capsys):
    obs.emit("sync", Context(), {"level": "INFO", "message": "m", "durationMs": 1})
    line = emitted(capsys)
    assert envelope.TIMESTAMP.fullmatch(line["timestamp"])
    from datetime import datetime, timezone

    stamp = datetime.fromtimestamp(line["_aws"]["Timestamp"] / 1000, timezone.utc)
    assert stamp.isoformat(timespec="milliseconds")[:23] + "Z" == line["timestamp"]


@pytest.mark.parametrize("correlation_id", [None, ""])
def test_correlation_id_falls_back_to_aws_request_id(correlation_id, capsys):
    obs.emit("sync", Context(), {"level": "INFO", "message": "m", "durationMs": 1}, correlation_id)
    assert emitted(capsys)["correlation_id"] == "req-1"


def test_context_without_request_id_gives_nulls(capsys):
    obs.emit("sync", object(), {"level": "INFO", "message": "m", "durationMs": 1})
    line = emitted(capsys)
    assert line["aws_request_id"] is None and line["correlation_id"] is None


def test_cold_start_is_true_only_for_the_first_line_after_loading(capsys):
    importlib.reload(obs)
    for _ in range(3):
        obs.emit("sync", Context(), {"level": "INFO", "message": "m", "durationMs": 1})
    assert [json.loads(t)["cold_start"] for t in capsys.readouterr().out.splitlines()] == [True, False, False]


@pytest.mark.parametrize(
    ("header", "expected"),
    [
        (TRACE_HEADER, "1-6745a1b2-abcdef0123456789abcdef01"),
        ("Parent=53995c3f42cd8ad8; Root=1-a-b ;Sampled=0", "1-a-b"),
        ("Parent=53995c3f42cd8ad8;Sampled=1", None),
        ("Root=", None),
        ("garbage", None),
        (None, None),
    ],
)
def test_trace_id_is_the_root_of_the_trace_header(header, expected, monkeypatch):
    if header is None:
        monkeypatch.delenv("_X_AMZN_TRACE_ID", raising=False)
    else:
        monkeypatch.setenv("_X_AMZN_TRACE_ID", header)
    assert obs.trace_id() == expected


@pytest.mark.parametrize(
    ("event", "expected"),
    [
        ({"requestContext": {"requestId": "api-1"}}, "api-1"),
        ({"requestContext": {"requestId": ""}}, None),
        ({"requestContext": {"requestId": 5}}, None),
        ({"requestContext": "x"}, None),
        ({}, None),
        (None, None),
    ],
)
def test_api_request_id(event, expected):
    assert obs.api_request_id(event) == expected


def test_emit_never_raises(capsys):
    obs.emit("sync", Context(), {"level": "INFO", "message": "m", "durationMs": 1, "bad": object()})
    assert capsys.readouterr().out == ""  # line lost, function result untouched (spec 14 Behaviour 1)


# --- X-Ray ---------------------------------------------------------------------------------------------------------


def test_botocore_is_patched_at_import_and_library_loggers_are_quiet():
    from aws_xray_sdk.core import patcher

    assert "botocore" in patcher._PATCHED_MODULES
    assert obs._recorder is not None
    for name in ("aws_xray_sdk", "botocore"):
        assert logging.getLogger(name).getEffectiveLevel() >= logging.WARNING


def test_without_segment_tracing_is_a_silent_no_op(monkeypatch, caplog):
    monkeypatch.delenv("_X_AMZN_TRACE_ID", raising=False)
    with caplog.at_level(logging.DEBUG):
        subsegment = obs.begin_db("proxy:5432/appdb")
        obs.end_db(subsegment, None)
    assert subsegment is None
    assert [r for r in caplog.records if r.levelno > logging.WARNING] == []


def test_failing_recorder_is_ignored(monkeypatch):
    class Broken:
        def begin_subsegment(self, *args, **kwargs):
            raise RuntimeError("daemon")

        def end_subsegment(self):
            raise RuntimeError("daemon")

    monkeypatch.setattr(obs, "_recorder", Broken())
    assert obs.begin_db("proxy:5432/appdb") is None
    obs.end_db(SubsegmentDouble("x", "remote"), ValueError("v"))  # no exception


@pytest.fixture
def connectable(monkeypatch):
    for name, value in {"AWS_REGION": "eu-west-1", "DB_PROXY_ENDPOINT": "proxy.example.internal",
                        "DB_NAME": "appdb", "DB_USER": "appuser"}.items():
        monkeypatch.setenv(name, value)

    class Rds:
        def generate_db_auth_token(self, **kwargs):
            return TOKEN

    class Conn:
        closed = False

        def close(self):
            self.closed = True

    monkeypatch.setattr(db, "_rds_client", Rds())
    monkeypatch.setattr(pg8000.native, "Connection", lambda **kwargs: Conn())


def test_db_phase_is_one_remote_subsegment_without_credentials(recorder, connectable):
    conn = db.connect()
    assert len(recorder.opened) == 1 and recorder.ended == 0
    db.close_quietly(conn)

    (sub,) = recorder.opened
    assert (sub.name, sub.namespace) == ("aws-challenge-db", "remote")
    assert sub.sql == {"database_type": "PostgreSQL", "url": "proxy.example.internal:5432/appdb"}
    assert recorder.ended == 1 and sub.exceptions == [] and conn.closed
    assert TOKEN not in json.dumps(sub.sql) and "appuser" not in json.dumps(sub.sql)


def test_error_in_the_db_phase_marks_the_subsegment_with_the_class_name_only(recorder, connectable):
    with pytest.raises(pg8000.native.DatabaseError):
        conn = db.connect()
        try:
            raise pg8000.native.DatabaseError({"C": "42P01", "M": "SELECT secret FROM users"})
        finally:
            db.close_quietly(conn)

    (sub,) = recorder.opened
    assert sub.exceptions == [("DatabaseError", "", [], True)]
    assert recorder.ended == 1


def test_connect_failure_closes_the_subsegment_with_the_cause_class(recorder, connectable, monkeypatch):
    def refuse(**kwargs):
        raise ConnectionRefusedError("proxy.example.internal refused")

    monkeypatch.setattr(pg8000.native, "Connection", refuse)
    with pytest.raises(db.DbConnectError):
        db.connect()
    db.close_quietly(None)  # the caller's finally: nothing left to end

    (sub,) = recorder.opened
    assert sub.exceptions == [("ConnectionRefusedError", "", [], True)]
    assert recorder.ended == 1


def test_handled_error_before_close_does_not_mark_the_subsegment(recorder, connectable):
    conn = db.connect()
    try:
        raise KeyError("handled")
    except KeyError:
        pass
    db.close_quietly(conn)
    assert recorder.opened[0].exceptions == []

# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.

import json
import os.path
import os

import pytest

from socorro.external.gcs.crashstorage import build_keys, dict_to_str
from socorro.external.crashstorage_base import CrashIDNotFound, MemoryDumpsMapping
from socorro.lib import MissingArgumentError, BadArgumentError
from socorro.libclass import build_instance_from_settings
from socorro.lib.libdatetime import date_to_string, utc_now
from socorro.lib.libooid import create_new_ooid


CRASHSTORAGE_SETTINGS = {
    "class": "socorro.external.gcs.crashstorage.GcsCrashStorage",
    "options": {
        "bucket": os.environ["CRASHSTORAGE_GCS_BUCKET"],
    },
}


TELEMETRY_SETTINGS = {
    "class": "socorro.external.gcs.crashstorage.TelemetryGcsCrashStorage",
    "options": {
        "bucket": os.environ["TELEMETRY_GCS_BUCKET"],
    },
}


@pytest.mark.parametrize(
    "kind, crashid, expected",
    [
        (
            "raw_crash",
            "0bba929f-8721-460c-dead-a43c20071027",
            [
                "v1/raw_crash/20071027/0bba929f-8721-460c-dead-a43c20071027",
            ],
        ),
        (
            "dump_names",
            "0bba929f-8721-460c-dead-a43c20071027",
            [
                "v1/dump_names/0bba929f-8721-460c-dead-a43c20071027",
            ],
        ),
        (
            "processed_crash",
            "0bba929f-8721-460c-dead-a43c20071027",
            [
                "v1/processed_crash/0bba929f-8721-460c-dead-a43c20071027",
            ],
        ),
        # For telemetry
        (
            "crash_report",
            "0bba929f-8721-460c-dead-a43c20071027",
            [
                "v1/crash_report/20071027/0bba929f-8721-460c-dead-a43c20071027",
            ],
        ),
    ],
)
def test_build_keys(kind, crashid, expected):
    assert build_keys(kind, crashid) == expected


class TestGcsCrashStorage:
    def test_save_raw_crash_no_dumps(self, gcs_helper):
        crashstorage = build_instance_from_settings(CRASHSTORAGE_SETTINGS)
        bucket = CRASHSTORAGE_SETTINGS["options"]["bucket"]
        now = utc_now()
        crash_id = create_new_ooid(timestamp=now)
        original_raw_crash = {"submitted_timestamp": date_to_string(now)}
        gcs_helper.create_bucket(bucket)

        # Run save_raw_crash
        crashstorage.save_raw_crash(
            raw_crash=original_raw_crash,
            # This is an empty set of dumps--no dumps!
            dumps=MemoryDumpsMapping(),
            crash_id=crash_id,
        )

        # Verify the raw_crash made it to the right place and has the right
        # contents
        raw_crash = gcs_helper.download(
            bucket_name=bucket,
            key=f"v1/raw_crash/20{crash_id[-6:]}/{crash_id}",
        )

        assert json.loads(raw_crash) == original_raw_crash

        # Verify dump_names made it to the right place and has the right contents
        dump_names = gcs_helper.download(
            bucket_name=bucket,
            key=f"v1/dump_names/{crash_id}",
        )
        assert json.loads(dump_names) == []

    def test_save_raw_crash_with_dumps(self, gcs_helper):
        crashstorage = build_instance_from_settings(CRASHSTORAGE_SETTINGS)
        bucket = CRASHSTORAGE_SETTINGS["options"]["bucket"]
        now = utc_now()
        crash_id = create_new_ooid(timestamp=now)
        original_raw_crash = {"submitted_timestamp": date_to_string(now)}
        gcs_helper.create_bucket(bucket)

        # Run save_raw_crash
        crashstorage.save_raw_crash(
            raw_crash=original_raw_crash,
            dumps=MemoryDumpsMapping(
                {"dump": b"fake dump", "content_dump": b"fake content dump"}
            ),
            crash_id=crash_id,
        )

        # Verify the raw_crash made it to the right place and has the right contents
        raw_crash = gcs_helper.download(
            bucket_name=bucket,
            key=f"v1/raw_crash/20{crash_id[-6:]}/{crash_id}",
        )

        assert json.loads(raw_crash) == original_raw_crash

        # Verify dump_names made it to the right place and has the right
        # contents
        dump_names = gcs_helper.download(
            bucket_name=bucket,
            key=f"v1/dump_names/{crash_id}",
        )
        assert sorted(json.loads(dump_names)) == ["content_dump", "dump"]

        # Verify dumps
        dump = gcs_helper.download(
            bucket_name=bucket,
            key=f"v1/dump/{crash_id}",
        )
        assert dump == b"fake dump"

        content_dump = gcs_helper.download(
            bucket_name=bucket,
            key=f"v1/content_dump/{crash_id}",
        )
        assert content_dump == b"fake content dump"

    def test_save_processed_crash(self, gcs_helper):
        crashstorage = build_instance_from_settings(CRASHSTORAGE_SETTINGS)
        bucket = CRASHSTORAGE_SETTINGS["options"]["bucket"]
        now = utc_now()
        crash_id = create_new_ooid(timestamp=now)
        original_raw_crash = {"submitted_timestamp": date_to_string(now)}
        original_processed_crash = {
            "uuid": crash_id,
            "completed_datetime": date_to_string(now),
            "signature": "now_this_is_a_signature",
        }

        gcs_helper.create_bucket(bucket)
        crashstorage.save_processed_crash(
            raw_crash=original_raw_crash,
            processed_crash=original_processed_crash,
        )

        # Verify processed crash is saved
        processed_crash = gcs_helper.download(
            bucket_name=bucket,
            key=f"v1/processed_crash/{crash_id}",
        )
        assert json.loads(processed_crash) == original_processed_crash
        # Verify nothing else got saved
        assert gcs_helper.list(bucket_name=bucket) == [f"v1/processed_crash/{crash_id}"]

    def test_get_raw_crash(self, gcs_helper):
        crashstorage = build_instance_from_settings(CRASHSTORAGE_SETTINGS)
        bucket = CRASHSTORAGE_SETTINGS["options"]["bucket"]
        now = utc_now()
        crash_id = create_new_ooid(timestamp=now)
        original_raw_crash = {"submitted_timestamp": date_to_string(now)}

        gcs_helper.create_bucket(bucket)
        gcs_helper.upload(
            bucket_name=bucket,
            key=f"v1/raw_crash/20{crash_id[-6:]}/{crash_id}",
            data=dict_to_str(original_raw_crash).encode("utf-8"),
        )

        result = crashstorage.get_raw_crash(crash_id)
        expected = {
            "submitted_timestamp": original_raw_crash["submitted_timestamp"],
        }
        assert result == expected

    def test_get_raw_crash_not_found(self, gcs_helper):
        crashstorage = build_instance_from_settings(CRASHSTORAGE_SETTINGS)
        bucket = CRASHSTORAGE_SETTINGS["options"]["bucket"]
        crash_id = create_new_ooid()

        gcs_helper.create_bucket(bucket)
        with pytest.raises(CrashIDNotFound):
            crashstorage.get_raw_crash(crash_id)

    def test_get_raw_dump(self, gcs_helper):
        """test fetching the raw dump without naming it"""
        crashstorage = build_instance_from_settings(CRASHSTORAGE_SETTINGS)
        bucket = CRASHSTORAGE_SETTINGS["options"]["bucket"]
        crash_id = create_new_ooid()

        gcs_helper.create_bucket(bucket)
        gcs_helper.upload(
            bucket_name=bucket,
            key=f"v1/dump/{crash_id}",
            data=b"this is a raw dump",
        )

        result = crashstorage.get_raw_dump(crash_id)
        assert result == b"this is a raw dump"

    def test_get_raw_dump_not_found(self, gcs_helper):
        crashstorage = build_instance_from_settings(CRASHSTORAGE_SETTINGS)
        bucket = CRASHSTORAGE_SETTINGS["options"]["bucket"]
        crash_id = create_new_ooid()

        gcs_helper.create_bucket(bucket)
        with pytest.raises(CrashIDNotFound):
            crashstorage.get_raw_dump(crash_id)

    def test_get_raw_dump_upload_file_minidump(self, gcs_helper):
        """test fetching the raw dump, naming it 'upload_file_minidump'"""
        crashstorage = build_instance_from_settings(CRASHSTORAGE_SETTINGS)
        bucket = CRASHSTORAGE_SETTINGS["options"]["bucket"]
        crash_id = create_new_ooid()

        gcs_helper.create_bucket(bucket)
        gcs_helper.upload(
            bucket_name=bucket,
            key=f"v1/dump/{crash_id}",
            data=b"this is a raw dump",
        )

        result = crashstorage.get_raw_dump(crash_id, name="upload_file_minidump")
        assert result == b"this is a raw dump"

    def test_get_raw_dump_empty_string(self, gcs_helper):
        """test fetching the raw dump, naming it with empty string"""
        crashstorage = build_instance_from_settings(CRASHSTORAGE_SETTINGS)
        bucket = CRASHSTORAGE_SETTINGS["options"]["bucket"]
        crash_id = create_new_ooid()

        gcs_helper.create_bucket(bucket)
        gcs_helper.upload(
            bucket_name=bucket,
            key=f"v1/dump/{crash_id}",
            data=b"this is a raw dump",
        )

        result = crashstorage.get_raw_dump(crash_id, name="")
        assert result == b"this is a raw dump"

    def test_get_dumps(self, gcs_helper):
        crashstorage = build_instance_from_settings(CRASHSTORAGE_SETTINGS)
        bucket = CRASHSTORAGE_SETTINGS["options"]["bucket"]
        crash_id = create_new_ooid()

        gcs_helper.create_bucket(bucket)
        gcs_helper.upload(
            bucket_name=bucket,
            key=f"v1/dump_names/{crash_id}",
            data=b'["dump", "content_dump", "city_dump"]',
        )
        gcs_helper.upload(
            bucket_name=bucket,
            key=f"v1/dump/{crash_id}",
            data=b'this is "dump", the first one',
        )
        gcs_helper.upload(
            bucket_name=bucket,
            key=f"v1/content_dump/{crash_id}",
            data=b'this is "content_dump", the second one',
        )
        gcs_helper.upload(
            bucket_name=bucket,
            key=f"v1/city_dump/{crash_id}",
            data=b'this is "city_dump", the last one',
        )

        result = crashstorage.get_dumps(crash_id)
        assert result == {
            "dump": b'this is "dump", the first one',
            "content_dump": b'this is "content_dump", the second one',
            "city_dump": b'this is "city_dump", the last one',
        }

    def test_get_dumps_not_found(self, gcs_helper):
        crashstorage = build_instance_from_settings(CRASHSTORAGE_SETTINGS)
        bucket = CRASHSTORAGE_SETTINGS["options"]["bucket"]
        crash_id = create_new_ooid()

        gcs_helper.create_bucket(bucket)
        with pytest.raises(CrashIDNotFound):
            crashstorage.get_dumps(crash_id)

    def test_get_dumps_as_files(self, gcs_helper, tmp_path):
        crashstorage = build_instance_from_settings(CRASHSTORAGE_SETTINGS)
        bucket = CRASHSTORAGE_SETTINGS["options"]["bucket"]
        crash_id = create_new_ooid()

        gcs_helper.create_bucket(bucket)
        gcs_helper.upload(
            bucket_name=bucket,
            key=f"v1/dump_names/{crash_id}",
            data=b'["dump", "content_dump", "city_dump"]',
        )
        gcs_helper.upload(
            bucket_name=bucket,
            key=f"v1/dump/{crash_id}",
            data=b'this is "dump", the first one',
        )
        gcs_helper.upload(
            bucket_name=bucket,
            key=f"v1/content_dump/{crash_id}",
            data=b'this is "content_dump", the second one',
        )
        gcs_helper.upload(
            bucket_name=bucket,
            key=f"v1/city_dump/{crash_id}",
            data=b'this is "city_dump", the last one',
        )

        result = crashstorage.get_dumps_as_files(
            crash_id=crash_id, tmpdir=str(tmp_path)
        )

        expected = {
            "content_dump": os.path.join(
                str(tmp_path),
                f"{crash_id}.content_dump.TEMPORARY.dump",
            ),
            "city_dump": os.path.join(
                str(tmp_path),
                f"{crash_id}.city_dump.TEMPORARY.dump",
            ),
            "upload_file_minidump": os.path.join(
                str(tmp_path),
                f"{crash_id}.upload_file_minidump.TEMPORARY.dump",
            ),
        }
        assert result == expected

    def test_get_processed_crash(self, gcs_helper):
        crashstorage = build_instance_from_settings(CRASHSTORAGE_SETTINGS)
        bucket = CRASHSTORAGE_SETTINGS["options"]["bucket"]
        crash_id = create_new_ooid()
        gcs_helper.create_bucket(bucket)

        processed_crash = {
            "a": {"b": {"c": 11}},
            "sensitive": {"x": 2},
            "not_url": "not a url",
            "url": "http://example.com",
            "json_dump": {"sensitive": 22},
        }

        gcs_helper.upload(
            bucket_name=bucket,
            key=f"v1/processed_crash/{crash_id}",
            data=dict_to_str(processed_crash).encode("utf-8"),
        )

        result = crashstorage.get_processed_crash(crash_id)
        assert result == processed_crash

    def test_get_processed_not_found(self, gcs_helper):
        crashstorage = build_instance_from_settings(CRASHSTORAGE_SETTINGS)
        bucket = CRASHSTORAGE_SETTINGS["options"]["bucket"]
        crash_id = create_new_ooid()

        gcs_helper.create_bucket(bucket)
        with pytest.raises(CrashIDNotFound):
            crashstorage.get_processed_crash(crash_id)

    def test_catalog_crash(self, gcs_helper):
        crashstorage = build_instance_from_settings(CRASHSTORAGE_SETTINGS)
        bucket = CRASHSTORAGE_SETTINGS["options"]["bucket"]

        now = utc_now()
        crash_id = create_new_ooid(timestamp=now)
        gcs_helper.create_bucket(bucket)

        # Save crash data
        raw_crash = {"submitted_timestamp": date_to_string(now)}
        dumps = {
            "dump": b"fake data",
            "memory_report": b"fake data",
        }
        processed_crash = {
            "uuid": crash_id,
            "completed_datetime": date_to_string(now),
            "signature": "now_this_is_a_signature",
        }

        crashstorage.save_raw_crash(
            raw_crash=raw_crash,
            dumps=MemoryDumpsMapping(dumps),
            crash_id=crash_id,
        )
        crashstorage.save_processed_crash(
            raw_crash=raw_crash,
            processed_crash=processed_crash,
        )

        assert crashstorage.catalog_crash(crash_id=crash_id) == [
            "gcs_dump_dump",
            "gcs_dump_memory_report",
            "gcs_dump_names",
            "gcs_processed_crash",
            "gcs_raw_crash",
        ]

    def test_delete_crash(self, gcs_helper):
        crashstorage = build_instance_from_settings(CRASHSTORAGE_SETTINGS)
        bucket = CRASHSTORAGE_SETTINGS["options"]["bucket"]

        now = utc_now()
        crash_id = create_new_ooid(timestamp=now)
        gcs_helper.create_bucket(bucket)

        # Save crash data
        raw_crash = {"submitted_timestamp": date_to_string(now)}
        dumps = {
            "dump": b"fake data",
            "memory_report": b"fake data",
        }
        processed_crash = {
            "uuid": crash_id,
            "completed_datetime": date_to_string(now),
            "signature": "now_this_is_a_signature",
        }

        crashstorage.save_raw_crash(
            raw_crash=raw_crash,
            dumps=MemoryDumpsMapping(dumps),
            crash_id=crash_id,
        )
        crashstorage.save_processed_crash(
            raw_crash=raw_crash,
            processed_crash=processed_crash,
        )

        # Verify the data was saved
        assert gcs_helper.list(bucket_name=bucket) == [
            f"v1/dump/{crash_id}",
            f"v1/dump_names/{crash_id}",
            f"v1/memory_report/{crash_id}",
            f"v1/processed_crash/{crash_id}",
            f"v1/raw_crash/20{crash_id[-6:]}/{crash_id}",
        ]

        # Delete the crash data
        crashstorage.delete_crash(crash_id=crash_id)

        # Asssert it's all gone
        assert gcs_helper.list(bucket_name=bucket) == []

    def test_delete_crash_doesnt_exist(self, gcs_helper):
        crashstorage = build_instance_from_settings(CRASHSTORAGE_SETTINGS)
        bucket = CRASHSTORAGE_SETTINGS["options"]["bucket"]
        crash_id = create_new_ooid()
        gcs_helper.create_bucket(bucket)

        # Delete the crash data
        crashstorage.delete_crash(crash_id=crash_id)


class TestGetMethod:
    def test_get_processed(self, gcs_helper):
        crashdata = build_instance_from_settings(CRASHSTORAGE_SETTINGS)

        bucket = CRASHSTORAGE_SETTINGS["options"]["bucket"]
        crash_id = create_new_ooid()
        gcs_helper.create_bucket(bucket)

        gcs_helper.upload(
            bucket_name=bucket,
            key=f"v1/processed_crash/{crash_id}",
            data=json.dumps({"foo": "bar"}).encode("utf-8"),
        )

        result = crashdata.get(uuid=crash_id, datatype="processed")
        assert result == {"foo": "bar"}

    def test_get_processed_not_found(self, gcs_helper):
        crashdata = build_instance_from_settings(CRASHSTORAGE_SETTINGS)

        bucket = CRASHSTORAGE_SETTINGS["options"]["bucket"]
        crash_id = create_new_ooid()
        gcs_helper.create_bucket(bucket)

        with pytest.raises(CrashIDNotFound):
            crashdata.get(uuid=crash_id, datatype="processed")

    def test_get_raw_dump(self, gcs_helper):
        crashdata = build_instance_from_settings(CRASHSTORAGE_SETTINGS)

        bucket = CRASHSTORAGE_SETTINGS["options"]["bucket"]
        crash_id = create_new_ooid()
        gcs_helper.create_bucket(bucket)

        gcs_helper.upload(
            bucket_name=bucket,
            key=f"v1/dump/{crash_id}",
            data=b"\xa0",
        )

        result = crashdata.get(uuid=crash_id, datatype="raw")
        assert result == b"\xa0"

    def test_get_raw_dump_not_found(self, gcs_helper):
        crashdata = build_instance_from_settings(CRASHSTORAGE_SETTINGS)

        bucket = CRASHSTORAGE_SETTINGS["options"]["bucket"]
        crash_id = create_new_ooid()
        gcs_helper.create_bucket(bucket)

        with pytest.raises(CrashIDNotFound):
            crashdata.get(uuid=crash_id, datatype="raw")

    def test_get_raw_crash_not_found(self, gcs_helper):
        crashdata = build_instance_from_settings(CRASHSTORAGE_SETTINGS)

        bucket = CRASHSTORAGE_SETTINGS["options"]["bucket"]
        crash_id = create_new_ooid()
        gcs_helper.create_bucket(bucket)

        with pytest.raises(CrashIDNotFound):
            crashdata.get(uuid=crash_id, datatype="meta")

    def test_bad_arguments(self):
        crashdata = build_instance_from_settings(CRASHSTORAGE_SETTINGS)

        crash_id = create_new_ooid()

        with pytest.raises(MissingArgumentError):
            crashdata.get()

        with pytest.raises(MissingArgumentError):
            crashdata.get(uuid=crash_id)

        with pytest.raises(BadArgumentError):
            crashdata.get(uuid=crash_id, datatype="junk")


class TestTelemetryGcsCrashStorage:
    def test_save_processed_crash(self, gcs_helper):
        crashstorage = build_instance_from_settings(TELEMETRY_SETTINGS)
        bucket = TELEMETRY_SETTINGS["options"]["bucket"]
        now = utc_now()
        crash_id = create_new_ooid(timestamp=now)
        original_raw_crash = {"submitted_timestamp": date_to_string(now)}
        gcs_helper.create_bucket(bucket)

        # Run save_processed_crash
        crashstorage.save_processed_crash(
            raw_crash=original_raw_crash,
            processed_crash={
                "uuid": crash_id,
                "completed_datetime": date_to_string(now),
                "signature": "now_this_is_a_signature",
                "os_name": "Linux",
                "some_random_key": "should not appear",
                "json_dump": {
                    "crash_info": {
                        "address": "0x6357737b",
                        "some_random_key": "should not appear",
                    },
                    "crashing_thread": {
                        "frames": [
                            {
                                "frame": 0,
                                "module": "xul.dll",
                                "function": None,
                                "some_random_key": "should not appear",
                            },
                        ],
                    },
                },
            },
        )

        # Get the crash data we just saved from the bucket and verify it's contents
        crash_data = gcs_helper.download(
            bucket_name=bucket,
            key=f"v1/crash_report/20{crash_id[-6:]}/{crash_id}",
        )
        assert json.loads(crash_data) == {
            "platform": "Linux",
            "signature": "now_this_is_a_signature",
            "uuid": crash_id,
            "json_dump": {
                "crash_info": {
                    "address": "0x6357737b",
                },
                "crashing_thread": {
                    "frames": [
                        {
                            "frame": 0,
                            "function": None,
                            "module": "xul.dll",
                        },
                    ],
                },
            },
        }

    @pytest.mark.parametrize(
        "processed_crash, expected",
        [
            pytest.param({"submission_type": "report"}, True, id="crash_report"),
            # Crash reports processed before ``submission_type`` was added don't have
            # it. They can still be saved here, e.g. when reprocessed with the
            # ``regenerate_signature`` ruleset, which only regenerates the signature
            # of the existing processed crash and doesn't run any of the other
            # default processing rules like ``SubmissionTypeRule``.
            pytest.param({}, True, id="legacy_crash_report"),
            pytest.param({"submission_type": "ping"}, False, id="crash_ping"),
        ],
    )
    def test_should_save_processed_crash(self, processed_crash, expected):
        crashstorage = build_instance_from_settings(TELEMETRY_SETTINGS)

        assert crashstorage.should_save_processed_crash(processed_crash) is expected

    def test_save_processed_crash_excludes_crash_pings(self, gcs_helper):
        # The processor skips destinations based on ``should_save_processed_crash``,
        # but ``save_processed_crash`` also checks it in case it's called directly
        crashstorage = build_instance_from_settings(TELEMETRY_SETTINGS)
        bucket = TELEMETRY_SETTINGS["options"]["bucket"]
        now = utc_now()
        crash_id = create_new_ooid(timestamp=now)
        gcs_helper.create_bucket(bucket)

        crashstorage.save_processed_crash(
            raw_crash={"submitted_timestamp": date_to_string(now)},
            processed_crash={
                "uuid": crash_id,
                "completed_datetime": date_to_string(now),
                "signature": "now_this_is_a_signature",
                "submission_type": "ping",
            },
        )

        assert gcs_helper.list(bucket_name=bucket) == []

    def test_get_processed_crash(self, gcs_helper):
        crashstorage = build_instance_from_settings(TELEMETRY_SETTINGS)
        bucket = TELEMETRY_SETTINGS["options"]["bucket"]
        crash_id = create_new_ooid()
        gcs_helper.create_bucket(bucket)

        crash_data = {
            "platform": "Linux",
            "signature": "now_this_is_a_signature",
            "uuid": crash_id,
        }

        # Save the data to GCS so we have something to get
        gcs_helper.upload(
            bucket_name=bucket,
            key=f"v1/crash_report/20{crash_id[-6:]}/{crash_id}",
            data=json.dumps(crash_data).encode("utf-8"),
        )

        # Get the crash and assert it's the same data
        data = crashstorage.get_processed_crash(crash_id=crash_id)
        assert data == crash_data


class TestTelemetryGetMethod:
    def test_get_data(self, gcs_helper):
        crashdata = build_instance_from_settings(TELEMETRY_SETTINGS)

        bucket = TELEMETRY_SETTINGS["options"]["bucket"]
        crash_id = create_new_ooid()

        gcs_helper.create_bucket(bucket)
        gcs_helper.upload(
            bucket_name=bucket,
            key=f"v1/crash_report/20{crash_id[-6:]}/{crash_id}",
            data=json.dumps({"foo": "bar"}).encode("utf-8"),
        )

        result = crashdata.get(uuid=crash_id)
        assert result == {"foo": "bar"}

    def test_get_data_not_found(self, gcs_helper):
        crashdata = build_instance_from_settings(TELEMETRY_SETTINGS)

        bucket = TELEMETRY_SETTINGS["options"]["bucket"]
        crash_id = create_new_ooid()

        gcs_helper.create_bucket(bucket)
        with pytest.raises(CrashIDNotFound):
            crashdata.get(uuid=crash_id)

    def test_bad_arguments(self):
        crashdata = build_instance_from_settings(TELEMETRY_SETTINGS)

        with pytest.raises(MissingArgumentError):
            crashdata.get()

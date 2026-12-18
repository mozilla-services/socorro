# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.

import copy
import json
from unittest import mock

import pytest
import tomllib
from markus.testing import AnyTagValue, MetricsMock

from socorro import settings
from socorro.lib.libsocorrodataschema import get_schema, validate_instance
from socorro.processor.pipeline import Status
from socorro.processor.rules.breakpad import (
    CommandError,
    CrashingThreadInfoRule,
    HasGuardPageAccessRule,
    MinidumpSha256HashRule,
    MinidumpStackwalkRule,
    PossibleBitFlipsRule,
    SymbolicateRule,
    ThreadCountRule,
    TruncateStacksRule,
    execute_process,
    get_version_json_suffix,
)

PROCESSED_CRASH_SCHEMA = get_schema("processed_crash.schema.yaml")


example_uuid = "00000000-0000-0000-0000-000002140504"
canonical_standard_raw_crash = {
    "uuid": example_uuid,
    "InstallTime": "1335439892",
    "AdapterVendorID": "0x1002",
    "TotalVirtualMemory": "4294836224",
    "Comments": "why did my browser crash?  #fail",
    "Theme": "classic/1.0",
    "Version": "12.0",
    "Vendor": "Mozilla",
    "EMCheckCompatibility": "true",
    "id": "{ec8030f7-c20a-464f-9b0e-13a3a9e97384}",
    "buildid": "20120420145725",
    "AvailablePageFile": "10641510400",
    "version": "12.0",
    "AdapterDeviceID": "0x7280",
    "ReleaseChannel": "release",
    "submitted_timestamp": "2012-05-08T23:26:33.454482+00:00",
    "URL": "http://www.mozilla.com",
    "Notes": (
        "AdapterVendorID: 0x1002, AdapterDeviceID: 0x7280, "
        "AdapterSubsysID: 01821043, "
        "AdapterDriverVersion: 8.593.100.0\nD3D10 Layers? D3D10 "
        "Layers- D3D9 Layers? D3D9 Layers- "
    ),
    "CrashTime": "1336519554",
    "AvailablePhysicalMemory": "2227773440",
    "StartupTime": "1336499438",
    "Add-ons": (
        "adblockpopups@jessehakanen.net:0.3,"
        "dmpluginff%40westbyte.com:1%2C4.8,"
        "firebug@software.joehewitt.com:1.9.1,"
        "killjasmin@pierros14.com:2.4,"
        "support@surfanonymous-free.com:1.0,"
        "uploader@adblockfilters.mozdev.org:2.1,"
        "{a0d7ccb3-214d-498b-b4aa-0e8fda9a7bf7}:20111107,"
        "{d10d0bf8-f5b5-c8b4-a8b2-2b9879e08c5d}:2.0.3,"
        "anttoolbar@ant.com:2.4.6.4,"
        "{972ce4c6-7e08-4474-a285-3208198ce6fd}:12.0,"
        "elemhidehelper@adblockplus.org:1.2.1"
    ),
    "BuildID": "20120420145725",
    "SecondsSinceLastCrash": "86985",
    "ProductName": "Firefox",
    "AvailableVirtualMemory": "3812708352",
    "SystemMemoryUsePercentage": "48",
    "ProductID": "{ec8030f7-c20a-464f-9b0e-13a3a9e97384}",
    "Distributor": "Mozilla",
    "Distributor_version": "12.0",
}


canonical_stackwalker_output = {
    "crash_info": {
        "address": "0x0000000000000000",
        "crashing_thread": 0,
        "type": "EXC_BAD_ACCESS / KERN_INVALID_ADDRESS",
    },
    "crashing_thread": {
        "frames": [
            {
                "file": "hg:hg.mozilla.org/releases/mozilla-release:memory/mozjemalloc/jemalloc.c:44234f451065",  # noqa
                "frame": 0,
                "function": "arena_malloc",
                "function_offset": "0x1e3",
                "line": 3067,
                "module": "libmozglue.dylib",
                "module_offset": "0x7883",
                "offset": "0x10000e883",
                "registers": {
                    "r10": "0x0000000000000003",
                    "r11": "0x0000000117fa0400",
                    "r12": "0x0000000000000020",
                    "r13": "0x0000000100200210",
                    "r14": "0x0000000000000000",
                    "r15": "0x0000000100200040",
                    "r8": "0x0000000100200040",
                    "r9": "0x000000000000000e",
                    "rax": "0x0000000100200220",
                    "rbp": "0x0000000000000020",
                    "rbx": "0x0000000000000020",
                    "rcx": "0x0000000000000000",
                    "rdi": "0x0000000100200218",
                    "rdx": "0x0000000000000000",
                    "rip": "0x000000010000e883",
                    "rsi": "0x0000000000000020",
                    "rsp": "0x00007fff5fbfc170",
                },
                "trust": "context",
            },
            {
                "file": "hg:hg.mozilla.org/releases/mozilla-release:memory/mozjemalloc/jemalloc.c:44234f451065",  # noqa
                "frame": 1,
                "function": "je_realloc",
                "function_offset": "0x5a1",
                "line": 4752,
                "module": "libmozglue.dylib",
                "module_offset": "0x2141",
                "offset": "0x100009141",
                "trust": "cfi",
            },
            {
                "frame": 2,
                "function": "malloc_zone_realloc",
                "function_offset": "0x5b",
                "module": "libSystem.B.dylib",
                "module_offset": "0x8b7a",
                "offset": "0x7fff82a27b7a",
                "trust": "context",
            },
            {
                "file": "hg:hg.mozilla.org/releases/mozilla-release:memory/mozjemalloc/jemalloc.c:44234f451065",  # noqa
                "frame": 1,
                "function": "je_realloc",
                "function_offset": "0x5a1",
                "line": 4752,
                "module": "libmozglue.dylib",
                "module_offset": "0x2141",
                "offset": "0x100009141",
                "trust": "cfi",
            },
            {
                "frame": 2,
                "function": "malloc_zone_realloc",
                "function_offset": "0x5b",
                "module": "libSystem.B.dylib",
                "module_offset": "0x8b7a",
                "offset": "0x7fff82a27b7a",
            },
        ]
    },
    "status": "OK",
    "system_info": {
        "cpu_arch": "amd64",
        "cpu_count": 2,
        "cpu_info": "family 6 model 23 stepping 10",
        "os": "Mac OS X",
        "os_ver": "10.6.8 10K549",
    },
    "thread_count": 48,
    # ...
}
canonical_stackwalker_output_str = json.dumps(canonical_stackwalker_output)


def test_execute_process():
    ret = execute_process("echo foo")
    assert ret["stdout"] == b"foo\n"
    assert ret["stderr"] == b""
    assert ret["returncode"] == 0


def test_execute_process_timeout():
    ret = execute_process("sleep 10", timeout=1)
    assert ret["stdout"] == b""
    assert ret["stderr"] == b""
    assert ret["returncode"] == -9


def test_execute_process_list():
    # A list of arguments is passed as is
    ret = execute_process(["echo", "foo 'bar' baz"])
    assert ret["stdout"] == b"foo 'bar' baz\n"
    assert ret["stderr"] == b""
    assert ret["returncode"] == 0


class TestGetVersionJsonSuffix:
    def test_version_json(self, tmp_path):
        command_path = str(tmp_path / "some-binary")
        with open(command_path + ".version.json", "w") as fp:
            json.dump({"sha": "v0.26.0", "date": "2025-06-20"}, fp)

        assert get_version_json_suffix(command_path) == "(2025-06-20 v0.26.0)"

    def test_sha_truncated(self, tmp_path):
        command_path = str(tmp_path / "some-binary")
        with open(command_path + ".version.json", "w") as fp:
            json.dump({"sha": "81af30e2c0ffee", "date": "2026-11-23"}, fp)

        assert get_version_json_suffix(command_path) == "(2026-11-23 81af30e2)"

    def test_no_version_json(self, tmp_path):
        command_path = str(tmp_path / "some-binary")

        assert get_version_json_suffix(command_path) == ""

    def test_empty_version_json(self, tmp_path):
        command_path = str(tmp_path / "some-binary")
        with open(command_path + ".version.json", "w") as fp:
            json.dump({}, fp)

        assert get_version_json_suffix(command_path) == ""


class TestCrashingThreadInfoRule:
    @pytest.mark.parametrize(
        "json_dump, expected",
        [
            # Test basic case
            (
                {
                    "crash_info": {
                        "crashing_thread": 0,
                        "address": "0x00007fff0b54a5d7",
                        "type": "EXC_BAD_ACCESS / KERN_INVALID_ADDRESS",
                    },
                    "crashing_thread": {
                        "thread_name": "MainThread",
                        "last_error_value": "ERROR_COMMITMENT_LEVEL",
                    },
                },
                {
                    "crashing_thread": 0,
                    "crashing_thread_name": "MainThread",
                    "address": "0x00007fff0b54a5d7",
                    "reason": "EXC_BAD_ACCESS / KERN_INVALID_ADDRESS",
                    "last_error_value": "ERROR_COMMITMENT_LEVEL",
                },
            ),
            # json_dump is missing
            (
                None,
                {},
            ),
            # empty json_dump
            (
                {},
                {
                    "crashing_thread": None,
                    "crashing_thread_name": None,
                    "address": None,
                    "reason": "",
                },
            ),
        ],
    )
    def test_scenarios(self, tmp_path, json_dump, expected):
        raw_crash = copy.deepcopy(canonical_standard_raw_crash)
        dumps = {}
        if json_dump is None:
            processed_crash = {}
        else:
            processed_crash = {"json_dump": json_dump}
            expected["json_dump"] = json_dump
        validate_instance(processed_crash, PROCESSED_CRASH_SCHEMA)
        status = Status()

        rule = CrashingThreadInfoRule()
        rule.act(raw_crash, dumps, processed_crash, str(tmp_path), status)

        assert processed_crash == expected

    @pytest.mark.parametrize(
        "json_dump, expected",
        [
            # use "address" value if "adjusted_address" doesn't exist
            (
                {
                    "crash_info": {
                        "crashing_thread": 0,
                        "address": "0x00007fff0b54a5d7",
                        "type": "EXC_BAD_ACCESS / KERN_INVALID_ADDRESS",
                    },
                    "crashing_thread": {
                        "thread_name": "MainThread",
                    },
                },
                {
                    "crashing_thread": 0,
                    "crashing_thread_name": "MainThread",
                    "address": "0x00007fff0b54a5d7",
                    "reason": "EXC_BAD_ACCESS / KERN_INVALID_ADDRESS",
                },
            ),
            # use "address" value if "adjusted_address" is null
            (
                {
                    "crash_info": {
                        "crashing_thread": 0,
                        "address": "0x00007fff0b54a5d7",
                        "adjusted_address": None,
                        "type": "EXC_BAD_ACCESS / KERN_INVALID_ADDRESS",
                    },
                    "crashing_thread": {
                        "thread_name": "MainThread",
                    },
                },
                {
                    "crashing_thread": 0,
                    "crashing_thread_name": "MainThread",
                    "address": "0x00007fff0b54a5d7",
                    "reason": "EXC_BAD_ACCESS / KERN_INVALID_ADDRESS",
                },
            ),
            # use null (32-bit) if adjusted_address.kind is "null-pointer"
            (
                {
                    "crash_info": {
                        "crashing_thread": 0,
                        "address": "0x00000048",
                        "adjusted_address": {
                            "kind": "null-pointer",
                            "offset": "0x00000048",
                        },
                        "type": "EXCEPTION_ACCESS_VIOLATION_READ",
                    },
                    "crashing_thread": {
                        "thread_name": "MainThread",
                    },
                },
                {
                    "crashing_thread": 0,
                    "crashing_thread_name": "MainThread",
                    "address": "0x00000000",
                    "reason": "EXCEPTION_ACCESS_VIOLATION_READ",
                },
            ),
            # use null (64-bit) if adjusted_address.kind is "null-pointer"
            (
                {
                    "crash_info": {
                        "crashing_thread": 0,
                        "address": "0x0000000000000048",
                        "adjusted_address": {
                            "kind": "null-pointer",
                            "offset": "0x0000000000000048",
                        },
                        "type": "EXCEPTION_ACCESS_VIOLATION_READ",
                    },
                    "crashing_thread": {
                        "thread_name": "MainThread",
                    },
                },
                {
                    "crashing_thread": 0,
                    "crashing_thread_name": "MainThread",
                    "address": "0x0000000000000000",
                    "reason": "EXCEPTION_ACCESS_VIOLATION_READ",
                },
            ),
            # use adjusted_address.address if adjusted_address.kind is "non-canonical"
            (
                {
                    "crash_info": {
                        "crashing_thread": 0,
                        "address": "0xffffffffffffffff",
                        "adjusted_address": {
                            "address": "0xe5e5e5e5e5e5e61d",
                            "kind": "non-canonical",
                        },
                        "type": "EXCEPTION_ACCESS_VIOLATION_READ",
                    },
                    "crashing_thread": {
                        "thread_name": "MainThread",
                    },
                },
                {
                    "crashing_thread": 0,
                    "crashing_thread_name": "MainThread",
                    "address": "0xe5e5e5e5e5e5e61d",
                    "reason": "EXCEPTION_ACCESS_VIOLATION_READ",
                },
            ),
        ],
    )
    def test_address_scenarios(self, tmp_path, json_dump, expected):
        raw_crash = copy.deepcopy(canonical_standard_raw_crash)
        dumps = {}
        if json_dump is None:
            processed_crash = {}
        else:
            processed_crash = {"json_dump": json_dump}
            expected["json_dump"] = json_dump
        validate_instance(processed_crash, PROCESSED_CRASH_SCHEMA)
        status = Status()

        rule = CrashingThreadInfoRule()
        rule.act(raw_crash, dumps, processed_crash, str(tmp_path), status)

        assert processed_crash == expected


class TestHasGuardPageAccessRule:
    def test_no_data(self, tmp_path):
        raw_crash = {}
        dumps = {}
        processed_crash = {}
        status = Status()

        rule = HasGuardPageAccessRule()

        rule.act(raw_crash, dumps, processed_crash, str(tmp_path), status)

        assert "has_guard_page_access" not in processed_crash

    def test_no_memory_accesses(self, tmp_path):
        raw_crash = {}
        dumps = {}
        processed_crash = {"json_dump": {"crash_info": {"memory_accesses": []}}}
        status = Status()

        rule = HasGuardPageAccessRule()

        rule.act(raw_crash, dumps, processed_crash, str(tmp_path), status)

        assert "has_guard_page_access" not in processed_crash

    def test_false(self, tmp_path):
        raw_crash = {}
        dumps = {}
        processed_crash = {
            "json_dump": {
                "crash_info": {"memory_accesses": [{"is_likely_guard_page": False}, {}]}
            }
        }
        status = Status()

        rule = HasGuardPageAccessRule()

        rule.act(raw_crash, dumps, processed_crash, str(tmp_path), status)

        assert "has_guard_page_access" not in processed_crash

    def test_first_true(self, tmp_path):
        raw_crash = {}
        dumps = {}
        processed_crash = {
            "json_dump": {
                "crash_info": {
                    "memory_accesses": [
                        {"is_likely_guard_page": False},
                        {},
                        {"is_likely_guard_page": True},
                    ]
                }
            }
        }
        status = Status()

        rule = HasGuardPageAccessRule()

        rule.act(raw_crash, dumps, processed_crash, str(tmp_path), status)

        assert processed_crash["has_guard_page_access"] is True


class TestPossibleBitFlipsRule:
    def test_no_data(self, tmp_path):
        raw_crash = {}
        dumps = {}
        processed_crash = {}
        status = Status()

        rule = PossibleBitFlipsRule()

        rule.act(raw_crash, dumps, processed_crash, str(tmp_path), status)

        assert "possible_bit_flips_max_confidence" not in processed_crash

    def test_null(self, tmp_path):
        raw_crash = {}
        dumps = {}
        processed_crash = {"json_dump": {"crash_info": {"possible_bit_flips": None}}}
        status = Status()

        rule = PossibleBitFlipsRule()

        rule.act(raw_crash, dumps, processed_crash, str(tmp_path), status)

        assert "possible_bit_flips_max_confidence" not in processed_crash

    def test_empty_array(self, tmp_path):
        raw_crash = {}
        dumps = {}
        processed_crash = {"json_dump": {"crash_info": {"possible_bit_flips": []}}}
        status = Status()

        rule = PossibleBitFlipsRule()

        rule.act(raw_crash, dumps, processed_crash, str(tmp_path), status)

        assert "possible_bit_flips_max_confidence" not in processed_crash

    def test_max(self, tmp_path):
        raw_crash = {}
        dumps = {}
        processed_crash = {
            "json_dump": {
                "crash_info": {
                    "possible_bit_flips": [
                        {
                            "address": "0x00007ffdaf60bf90",
                            "confidence": 0.625,
                            "details": {
                                "is_null": False,
                                "nearby_registers": 1,
                                "poison_registers": False,
                                "was_low": False,
                                "was_non_canonical": False,
                            },
                            "source_register": None,
                        },
                        {
                            "address": "0x00007ffdaf60ef90",
                            "confidence": 0.25,
                            "details": {
                                "is_null": False,
                                "nearby_registers": 0,
                                "poison_registers": False,
                                "was_low": False,
                                "was_non_canonical": False,
                            },
                            "source_register": None,
                        },
                    ]
                }
            }
        }
        status = Status()

        rule = PossibleBitFlipsRule()

        rule.act(raw_crash, dumps, processed_crash, str(tmp_path), status)

        # NOTE(willkg): max is int(0.625 * 100)
        assert processed_crash["possible_bit_flips_max_confidence"] == 62


class TestTruncateStacksRule:
    def test_truncate_json_dump(self, tmp_path):
        frames = [
            {
                "frame": 0,
                "file": "hg:hg.mozilla.org/000",
                "function": "js::something",
                "function_offset": "0x00",
                "line": 1000,
                "module": "xul.dll",
                "module_offset": "0x000000",
                "offset": "0x00000000",
                "registers": {
                    "eax": "0x00000001",
                    "ebp": "0x00000002",
                    "ebx": "0x00000003",
                    "ecx": "0x00000004",
                    "edi": "0x00000005",
                    "edx": "0x00000006",
                    "efl": "0x00000007",
                    "eip": "0x00000008",
                    "esi": "0x00000009",
                    "esp": "0x0000000a",
                },
                "trust": "context",
            },
            {
                "frame": 1,
                "file": "hg:hg.mozilla.org/bbb",
                "function": "js::somethingelse",
                "function_offset": "0xbb",
                "line": 1001,
                "module": "xul.dll",
                "module_offset": "0xbbbbbb",
                "offset": "0xbbbbbbbb",
                "trust": "frame_pointer",
            },
        ]

        # Now we make the stack 1,002 frames long
        frame_template = frames[-1]
        for i in range(1000):
            new_frame = copy.deepcopy(frame_template)
            new_frame["frame"] = i + 2
            frames.append(new_frame)

        raw_crash = {}
        dumps = {}
        processed_crash = {
            "json_dump": {
                "crashing_thread": {
                    "threads_index": 0,
                    "frame_count": len(frames),
                    "frames": copy.deepcopy(frames),
                },
                "threads": [
                    {
                        "frame_count": len(frames),
                        "frames": copy.deepcopy(frames),
                    },
                    {
                        "frame_count": 100,
                        "frames": copy.deepcopy(frames)[0:100],
                    },
                ],
                "modules": [],
            }
        }

        validate_instance(instance=processed_crash, schema=PROCESSED_CRASH_SCHEMA)
        status = Status()

        rule = TruncateStacksRule()
        rule.act(raw_crash, dumps, processed_crash, str(tmp_path), status)

        json_dump = processed_crash["json_dump"]

        # Check crashing thread is truncated
        assert len(json_dump["crashing_thread"]["frames"]) == 500
        assert json_dump["crashing_thread"]["truncated"] is True
        assert json_dump["threads"][0]["frames"][250] == {
            "truncated": {"msg": "502 frames truncated"}
        }

        # Check thread 0 is truncated
        assert len(json_dump["threads"][0]["frames"]) == 500
        assert json_dump["threads"][0]["truncated"] is True
        assert json_dump["threads"][0]["frames"][250] == {
            "truncated": {"msg": "502 frames truncated"}
        }

        # Check thread 1 is not truncated
        assert len(json_dump["threads"][1]["frames"]) == 100
        assert "truncated" not in json_dump["threads"][1]

        validate_instance(instance=processed_crash, schema=PROCESSED_CRASH_SCHEMA)

    def test_truncate_upload_file_minidump_browser(self, tmp_path):
        frames = [
            {
                "frame": 0,
                "file": "hg:hg.mozilla.org/000",
                "function": "js::something",
                "function_offset": "0x00",
                "line": 1000,
                "module": "xul.dll",
                "module_offset": "0x000000",
                "offset": "0x00000000",
                "registers": {
                    "eax": "0x00000001",
                    "ebp": "0x00000002",
                    "ebx": "0x00000003",
                    "ecx": "0x00000004",
                    "edi": "0x00000005",
                    "edx": "0x00000006",
                    "efl": "0x00000007",
                    "eip": "0x00000008",
                    "esi": "0x00000009",
                    "esp": "0x0000000a",
                },
                "trust": "context",
            },
            {
                "frame": 1,
                "file": "hg:hg.mozilla.org/bbb",
                "function": "js::somethingelse",
                "function_offset": "0xbb",
                "line": 1001,
                "module": "xul.dll",
                "module_offset": "0xbbbbbb",
                "offset": "0xbbbbbbbb",
                "trust": "frame_pointer",
            },
        ]

        # Now we make the stack 1,002 frames long
        frame_template = frames[-1]
        for i in range(1000):
            new_frame = copy.deepcopy(frame_template)
            new_frame["frame"] = i + 2
            frames.append(new_frame)

        raw_crash = {}
        dumps = {}
        processed_crash = {
            "upload_file_minidump_browser": {
                "json_dump": {
                    "crashing_thread": {
                        "threads_index": 0,
                        "frame_count": len(frames),
                        "frames": copy.deepcopy(frames),
                    },
                    "threads": [
                        {
                            "frame_count": len(frames),
                            "frames": copy.deepcopy(frames),
                        },
                        {
                            "frame_count": 100,
                            "frames": copy.deepcopy(frames)[0:100],
                        },
                    ],
                    "modules": [],
                }
            }
        }

        validate_instance(instance=processed_crash, schema=PROCESSED_CRASH_SCHEMA)
        status = Status()

        rule = TruncateStacksRule()
        rule.act(raw_crash, dumps, processed_crash, str(tmp_path), status)

        json_dump = processed_crash["upload_file_minidump_browser"]["json_dump"]

        # Check crashing thread is truncated
        assert len(json_dump["crashing_thread"]["frames"]) == 500
        assert json_dump["crashing_thread"]["truncated"] is True
        assert json_dump["threads"][0]["frames"][250] == {
            "truncated": {"msg": "502 frames truncated"}
        }

        # Check thread 0 is truncated
        assert len(json_dump["threads"][0]["frames"]) == 500
        assert json_dump["threads"][0]["truncated"] is True
        assert json_dump["threads"][0]["frames"][250] == {
            "truncated": {"msg": "502 frames truncated"}
        }

        # Check thread 1 is not truncated
        assert len(json_dump["threads"][1]["frames"]) == 100
        assert "truncated" not in json_dump["threads"][1]

        validate_instance(instance=processed_crash, schema=PROCESSED_CRASH_SCHEMA)


class TestMinidumpSha256HashRule:
    def test_no_dump_checksum(self, tmp_path):
        raw_crash = {}
        dumps = {}
        processed_crash = {}
        status = Status()

        rule = MinidumpSha256HashRule()
        rule.act(raw_crash, dumps, processed_crash, str(tmp_path), status)
        assert processed_crash["minidump_sha256_hash"] == ""

    def test_copy_over(self, tmp_path):
        raw_crash = {"metadata": {"dump_checksums": {"upload_file_minidump": "hash"}}}
        dumps = {}
        processed_crash = {}
        status = Status()

        rule = MinidumpSha256HashRule()
        rule.act(raw_crash, dumps, processed_crash, str(tmp_path), status)
        assert processed_crash["minidump_sha256_hash"] == "hash"


class ProcessCompletedMock:
    def __init__(self, returncode, stdout, stderr):
        self.returncode = returncode
        assert isinstance(stdout, bytes)
        self.stdout = stdout
        assert isinstance(stderr, bytes)
        self.stderr = stderr


MINIMAL_STACKWALKER_OUTPUT = {
    "status": "OK",
    "crash_info": {
        "address": "0x0000000000000000",
        "assertion": None,
        "crashing_thread": 0,
        "type": "EXC_BAD_ACCESS / KERN_INVALID_ADDRESS",
    },
    "crashing_thread": {
        "frame_count": 1,
        "last_error_value": "ERROR_SUCCESS",
        "thread_index": 0,
        "thread_name": None,
        "frames": [
            {
                "file": None,
                "frame": 0,
                "function": "NtWaitForMultipleObjects",
                "function_offset": "0x000000000000000a",
                "line": None,
                "missing_symbols": False,
                "module": "ntdll.dll",
                "module_offset": "0x0000000000069d5a",
                "offset": "0x0000000077539d5a",
                "registers": {
                    "r10": "0xfefefefefefefeff",
                    "r11": "0x8080808080808080",
                    "r12": "0x0000000000000000",
                    "r13": "0x000000000086c180",
                    "r14": "0x0000000000000000",
                    "r15": "0x0000000080000000",
                    "r8": "0x0000000000000000",
                    "r9": "0x0000000000000008",
                    "rax": "0x0000000000000058",
                    "rbp": "0x0000000000000002",
                    "rbx": "0x000000000086c210",
                    "rcx": "0x0000000000000002",
                    "rdi": "0x0000000000000002",
                    "rdx": "0x000000000086c180",
                    "rip": "0x0000000077539d5a",
                    "rsi": "0x0000000000000001",
                    "rsp": "0x000000000086c0d8",
                },
                "trust": "context",
            },
        ],
    },
    "lsb_release": None,
    "mac_crash_info": None,
    "main_module": 0,
    "modules": [
        {
            "base_addr": "0x00000000774d0000",
            "cert_subject": "Microsoft Windows",
            "code_id": "5E0EB67F19f000",
            "corrupt_symbols": False,
            "debug_file": "ntdll.pdb",
            "debug_id": "0A682A2081CD49B19C5CB941603074381",
            "end_addr": "0x000000007766f000",
            "filename": "ntdll.dll",
            "loaded_symbols": True,
            "missing_symbols": False,
            "symbol_url": "https://symbols.mozilla.org/try/ntdll.pdb/0A682A2081CD49B19C5CB941603074381/ntdll.sym",
            "version": "6.1.7601.24545",
        },
    ],
    "system_info": {
        "cpu_arch": "amd64",
        "cpu_count": 2,
        "cpu_info": "family 6 model 23 stepping 10",
        "cpu_microcode_version": None,
        "os": "Windows NT",
        "os_ver": "6.1.7601 Service Pack 1",
    },
    "thread_count": 1,
    "threads": [
        {
            "frame_count": 1,
            "last_error_value": "ERROR_SUCCESS",
            "thread_name": None,
            "frames": [
                {
                    "file": None,
                    "frame": 0,
                    "function": "NtWaitForMultipleObjects",
                    "function_offset": "0x000000000000000a",
                    "line": None,
                    "missing_symbols": False,
                    "module": "ntdll.dll",
                    "module_offset": "0x0000000000069d5a",
                    "offset": "0x0000000077539d5a",
                    "registers": {
                        "r10": "0xfefefefefefefeff",
                        "r11": "0x8080808080808080",
                        "r12": "0x0000000000000000",
                        "r13": "0x000000000086c180",
                        "r14": "0x0000000000000000",
                        "r15": "0x0000000080000000",
                        "r8": "0x0000000000000000",
                        "r9": "0x0000000000000008",
                        "rax": "0x0000000000000058",
                        "rbp": "0x0000000000000002",
                        "rbx": "0x000000000086c210",
                        "rcx": "0x0000000000000002",
                        "rdi": "0x0000000000000002",
                        "rdx": "0x000000000086c180",
                        "rip": "0x0000000077539d5a",
                        "rsi": "0x0000000000000001",
                        "rsp": "0x000000000086c0d8",
                    },
                    "trust": "context",
                },
            ],
        },
    ],
    "unloaded_modules": [],
}
MINIMAL_STACKWALKER_OUTPUT_STR = json.dumps(MINIMAL_STACKWALKER_OUTPUT)


class TestMinidumpStackwalkRule:
    def test_default_command_line_match_settings(self, tmp_path):
        # Only tests use the rule's default command line, but we want to be sure we're using
        # the same command as in prod from settings.
        rule = MinidumpStackwalkRule(
            symbol_tmp_path=str(tmp_path / "tmp"),
            symbol_cache_path=str(tmp_path / "cache"),
        )
        assert rule.command_line == settings.STACKWALKER["command_line"]

    def test_everything_we_hoped_for(self, tmp_path):
        rule = MinidumpStackwalkRule(
            symbol_tmp_path=str(tmp_path / "tmp"),
            symbol_cache_path=str(tmp_path / "cache"),
        )

        dumppath = tmp_path / "dumpfile.dmp"
        dumppath.write_text("abcde")

        raw_crash = {"uuid": example_uuid}
        dumps = {rule.dump_field: str(dumppath)}
        processed_crash = {}
        status = Status()

        with MetricsMock() as mm:
            with mock.patch(
                "socorro.processor.rules.breakpad.subprocess"
            ) as mock_subprocess:
                mock_subprocess.run.return_value = ProcessCompletedMock(
                    returncode=0,
                    stdout=MINIMAL_STACKWALKER_OUTPUT_STR.encode("utf-8"),
                    stderr=b"",
                )

                # We mocked the subprocess, so we have to generate the output files we're
                # expecting.
                output_path = tmp_path / f"{example_uuid}.{rule.dump_field}.json"
                output_path.write_text(MINIMAL_STACKWALKER_OUTPUT_STR)
                log_path = tmp_path / f"{example_uuid}.{rule.dump_field}.log"
                log_path.write_text("")

                rule.act(raw_crash, dumps, processed_crash, str(tmp_path), status)

            expected_output = copy.deepcopy(MINIMAL_STACKWALKER_OUTPUT)

            assert processed_crash["mdsw_return_code"] == 0
            assert processed_crash["mdsw_status_string"] == "OK"
            assert processed_crash["success"] is True
            assert processed_crash["json_dump"] == expected_output
            assert processed_crash["stackwalk_version"] == rule.stackwalk_version

            mm.assert_incr(
                "socorro.processor.minidumpstackwalk.run",
                tags=["outcome:success", "exitcode:0", AnyTagValue("host")],
            )

    def test_stackwalker_timeout(self, tmp_path):
        # NOTE(willkg): we run the stackwalker with a "timeout --signal KILL ..." When
        # stackwalker exceeds the amount of time allotted, timeout kills it with a
        # SIGKILL (9) and subprocess denotes that using a negative exit code of -9.
        # This tests that.
        rule = MinidumpStackwalkRule(
            symbol_tmp_path=str(tmp_path / "tmp"),
            symbol_cache_path=str(tmp_path / "cache"),
        )

        dumppath = tmp_path / "dumpfile.dmp"
        dumppath.write_text("abcde")

        raw_crash = {"uuid": example_uuid}
        dumps = {rule.dump_field: str(dumppath)}
        processed_crash = {}
        status = Status()

        with MetricsMock() as mm:
            with mock.patch(
                "socorro.processor.rules.breakpad.subprocess"
            ) as mock_subprocess:
                mock_subprocess.run.return_value = ProcessCompletedMock(
                    returncode=-9, stdout=b"{}\n", stderr=b""
                )

                rule.act(raw_crash, dumps, processed_crash, str(tmp_path), status)

            assert processed_crash["mdsw_return_code"] == -9
            assert processed_crash["mdsw_status_string"] == "unknown error"
            assert processed_crash["stackwalk_version"] == rule.stackwalk_version
            assert processed_crash["success"] is False
            assert status.notes == [
                "MinidumpStackwalkRule: minidump-stackwalk: timeout (SIGKILL)"
            ]

            mm.assert_incr(
                "socorro.processor.minidumpstackwalk.run",
                tags=["outcome:fail", "exitcode:-9", AnyTagValue("host")],
            )

    def test_stackwalker_bad_output(self, tmp_path):
        rule = MinidumpStackwalkRule(
            symbol_tmp_path=str(tmp_path / "tmp"),
            symbol_cache_path=str(tmp_path / "cache"),
        )

        dumppath = tmp_path / "dumpfile.dmp"
        dumppath.write_text("abcde")

        raw_crash = {"uuid": example_uuid}
        dumps = {rule.dump_field: str(dumppath)}
        processed_crash = {}
        status = Status()

        with mock.patch(
            "socorro.processor.rules.breakpad.subprocess"
        ) as mock_subprocess:
            mock_subprocess.run.return_value = ProcessCompletedMock(
                returncode=-1, stdout=b"{ff", stderr=b"boo hiss"
            )

            # We mocked the subprocess, so we have to generate the output files we're
            # expecting.
            output_path = tmp_path / f"{example_uuid}.{rule.dump_field}.json"
            output_path.write_text("{ff")
            log_path = tmp_path / f"{example_uuid}.{rule.dump_field}.log"
            log_path.write_text("boo hiss")

            rule.act(raw_crash, dumps, processed_crash, str(tmp_path), status)

        assert processed_crash["mdsw_return_code"] == -1
        assert processed_crash["mdsw_status_string"] == "unknown error"
        assert processed_crash["mdsw_stderr"] == "boo hiss"
        assert processed_crash["stackwalk_version"] == rule.stackwalk_version
        assert not processed_crash["success"]
        assert (
            status.notes[0]
            == "MinidumpStackwalkRule: minidump-stackwalk: failed: -1: unknown error"
        )

    def test_empty_minidump_shortcut(self, tmp_path):
        rule = MinidumpStackwalkRule(
            symbol_tmp_path=str(tmp_path / "tmp"),
            symbol_cache_path=str(tmp_path / "cache"),
        )

        # Write a 0-byte minidump file with the correct name
        dumppath = tmp_path / "upload_file_minidump"
        dumppath.write_text("")

        raw_crash = {"uuid": example_uuid}
        dumps = {rule.dump_field: str(dumppath)}
        processed_crash = {}
        status = Status()

        rule.act(raw_crash, dumps, processed_crash, str(tmp_path), status)

        assert processed_crash["mdsw_status_string"] == "EmptyMinidump"
        assert processed_crash["mdsw_stderr"] == "Shortcut for 0-bytes minidump."

    @pytest.mark.parametrize(
        "dump_names, expected",
        [
            pytest.param(["upload_file_minidump"], True, id="minidump"),
            pytest.param(
                ["upload_file_minidump_browser"], True, id="additional_minidump"
            ),
            # e.g. crash pings and Java crash reports
            pytest.param([], False, id="no_dumps"),
            pytest.param(["memory_report"], False, id="no_minidump"),
        ],
    )
    def test_predicate(self, tmp_path, dump_names, expected):
        rule = MinidumpStackwalkRule(
            symbol_tmp_path=str(tmp_path / "tmp"),
            symbol_cache_path=str(tmp_path / "cache"),
        )
        raw_crash = {"uuid": example_uuid}
        dumps = {name: str(tmp_path / name) for name in dump_names}
        status = Status()

        ret = rule.predicate(raw_crash, dumps, {}, str(tmp_path), status)
        assert ret is expected

    def test_get_version_with_version_json(self, tmp_path):
        command_path = str(tmp_path / "minidump-stackwalk")
        with open(command_path + ".version.json", "w") as fp:
            json.dump({"sha": "v0.26.0", "date": "2025-06-20"}, fp)

        with mock.patch(
            "socorro.processor.rules.breakpad.execute_process"
        ) as mock_execute_process:
            mock_execute_process.return_value = {
                "stdout": b"minidump-stackwalk 0.26.0\n",
                "stderr": b"",
                "returncode": 0,
            }
            rule = MinidumpStackwalkRule(
                command_path=command_path,
                symbol_tmp_path=str(tmp_path / "tmp"),
                symbol_cache_path=str(tmp_path / "cache"),
            )

        assert (
            rule.stackwalk_version == "minidump-stackwalk 0.26.0 (2025-06-20 v0.26.0)"
        )

    def test_get_version_without_version_json(self, tmp_path):
        command_path = str(tmp_path / "minidump-stackwalk")

        with mock.patch(
            "socorro.processor.rules.breakpad.execute_process"
        ) as mock_execute_process:
            mock_execute_process.return_value = {
                "stdout": b"minidump-stackwalk 0.26.0\n",
                "stderr": b"",
                "returncode": 0,
            }
            rule = MinidumpStackwalkRule(
                command_path=command_path,
                symbol_tmp_path=str(tmp_path / "tmp"),
                symbol_cache_path=str(tmp_path / "cache"),
            )

        # No trailing space when there's no ``version.json`` file
        assert rule.stackwalk_version == "minidump-stackwalk 0.26.0"


# Fake ``StackTraces`` crash annotation. The structure follows the ``StackTraces``
# Glean object schema in Firefox's ``CrashAnnotations.yaml``, minus the optional
# ``main_module`` and ``error`` fields:
# https://github.com/mozilla-firefox/firefox/blob/0a8b275f07ab736d8d16f06232ec190270d51f25/toolkit/crashreporter/CrashAnnotations.yaml#L1360-L1428
STACK_TRACES = json.dumps(
    {
        "crash_type": "EXCEPTION_ACCESS_VIOLATION_READ",
        "crash_address": "0x0000000000000000",
        "crash_thread": 0,
        "modules": [
            {
                "base_address": "0x00007ffb12340000",
                "end_address": "0x00007ffb12350000",
                "filename": "xul.dll",
                "debug_file": "xul.pdb",
                "debug_id": "0123456789ABCDEF0123456789ABCDEF1",
                "code_id": "5F0E2C8B10000",
                "version": "",
            }
        ],
        "threads": [
            {
                "frames": [
                    {
                        "ip": "0x00007ffb12341234",
                        "module_index": 0,
                        "trust": "context",
                    }
                ]
            }
        ],
    }
)


# Minimal symbolicate-stacks output. symbolicate-stacks outputs the crash data
# structure that signature generation takes as input (see
# ``socorro/signature/schema.rst``), rather than the ``json_dump`` structure. The
# structure follows the ``Symbolicated`` and ``Input`` structs in symbolicate-stacks
# 0.4.0:
# https://github.com/mozilla/symbolicate-stacks/blob/029fef6b64c50912e7d98ae90b1c63f00234b808/lib/src/symbolicator/mod.rs#L381-L421
# https://github.com/mozilla/symbolicate-stacks/blob/029fef6b64c50912e7d98ae90b1c63f00234b808/lib/src/signature.rs#L38-L62
MINIMAL_SYMBOLICATE_OUTPUT = {
    "reason": "EXCEPTION_ACCESS_VIOLATION_READ",
    "crashing_thread": 0,
    "threads": [
        {
            "frames": [
                {
                    "offset": "0x00007ffb12341234",
                    "module": "xul.dll",
                    "module_offset": "0x0000000000001234",
                    "function": "mozilla::dom::Foo::Bar()",
                    "function_offset": "0x0000000000000010",
                    "file": "dom/base/Foo.cpp",
                    "line": 42,
                }
            ]
        }
    ],
    "os": "Windows NT",
}
MINIMAL_SYMBOLICATE_OUTPUT_STR = json.dumps(MINIMAL_SYMBOLICATE_OUTPUT)


class TestSymbolicateRule:
    def test_default_command_line_match_settings(self, tmp_path):
        # Only tests use the rule's default command line, but we want to be sure we're using
        # the same command as in prod from settings.
        symbolicate_rule = SymbolicateRule(
            symbol_cache_path=str(tmp_path / "symbolicate-cache")
        )
        assert symbolicate_rule.command_line == settings.SYMBOLICATOR["command_line"]

    @pytest.mark.parametrize(
        "raw_crash, processed_crash, expected",
        [
            # The rule runs independent of ``submission_type``.
            pytest.param(
                {"uuid": example_uuid, "StackTraces": STACK_TRACES},
                {"submission_type": "report"},
                True,
                id="crash_report",
            ),
            pytest.param(
                {"uuid": example_uuid, "StackTraces": STACK_TRACES},
                {},
                True,
                id="no_submission_type_i.e._legacy_crash_report",
            ),
            pytest.param(
                {"uuid": example_uuid, "StackTraces": STACK_TRACES},
                {"submission_type": "ping"},
                True,
                id="crash_ping",
            ),
            # The rule is skipped for Java crashes
            pytest.param(
                {
                    "uuid": example_uuid,
                    "JavaStackTrace": "java.lang.RuntimeException: uh oh",
                },
                {},
                False,
                id="java_crash_with_java_stack_trace",
            ),
            pytest.param(
                {"uuid": example_uuid, "JavaException": '{"exception": {"values": []}'},
                {},
                False,
                id="java_crash_with_java_exception",
            ),
        ],
    )
    def test_predicate(self, tmp_path, raw_crash, processed_crash, expected):
        rule = SymbolicateRule(symbol_cache_path=str(tmp_path / "cache"))
        status = Status()

        ret = rule.predicate(raw_crash, {}, processed_crash, str(tmp_path), status)
        assert ret is expected

    @pytest.mark.parametrize(
        "raw_crash_extra, expected_symbolicate_ran, expected_processor_notes",
        [
            pytest.param({"StackTraces": STACK_TRACES}, True, [], id="stack_traces"),
            pytest.param(
                # No ``threads``, but ``crash_type`` still gets symbolicate-stacks
                # to set ``reason``.
                {"StackTraces": json.dumps({"crash_type": "SIGSEGV"})},
                True,
                [],
                id="stack_traces_no_threads",
            ),
            # Native crashes should have ``StackTraces``, so a missing (or empty)
            # ``StackTraces`` gets a note
            pytest.param(
                {},
                False,
                ["SymbolicateRule: StackTraces is missing"],
                id="missing_stack_traces",
            ),
            pytest.param(
                {"StackTraces": ""},
                False,
                ["SymbolicateRule: StackTraces is missing"],
                id="empty_stack_traces",
            ),
            # Java crashes don't have ``StackTraces``, so a missing ``StackTraces`` is
            # skipped without a note when either Java crash annotation is present
            pytest.param(
                {"JavaException": '{"exception": {"values": []}}'},
                False,
                [],
                id="missing_stack_traces_java_exception",
            ),
            pytest.param(
                {"JavaStackTrace": "java.lang.NullPointerException: ..."},
                False,
                [],
                id="missing_stack_traces_java_stack_trace",
            ),
            # In practice, we don't expect crash pings' ``StackTraces`` to have the
            # following values thanks to Glean schema validation, but crash reports'
            # ``StackTraces`` is a plain string from the client and may be more
            # variable.
            pytest.param(
                {"StackTraces": "not json"},
                False,
                [
                    "SymbolicateRule: StackTraces is not valid JSON: Expecting value: "
                    + "line 1 column 1 (char 0)"
                ],
                id="invalid_json",
            ),
            pytest.param(
                {"StackTraces": "null"},
                False,
                ["SymbolicateRule: StackTraces is not a JSON object"],
                id="null",
            ),
            pytest.param(
                {"StackTraces": "[]"},
                False,
                ["SymbolicateRule: StackTraces is not a JSON object"],
                id="not_an_object",
            ),
        ],
    )
    def test_action_stack_traces(
        self,
        tmp_path,
        raw_crash_extra,
        expected_symbolicate_ran,
        expected_processor_notes,
    ):
        rule = SymbolicateRule(symbol_cache_path=str(tmp_path / "cache"))
        raw_crash = {"uuid": example_uuid, **raw_crash_extra}
        processed_crash = {"submission_type": "ping"}
        status = Status()

        with mock.patch(
            "socorro.processor.rules.breakpad.subprocess"
        ) as mock_subprocess:
            mock_subprocess.run.return_value = ProcessCompletedMock(
                returncode=0, stdout=b"", stderr=b""
            )
            output_path = tmp_path / f"{example_uuid}.symbolicate.json"
            output_path.write_text(MINIMAL_SYMBOLICATE_OUTPUT_STR)

            rule.act(raw_crash, {}, processed_crash, str(tmp_path), status)

        assert mock_subprocess.run.called is expected_symbolicate_ran
        assert status.notes == expected_processor_notes

    def test_get_version_with_version_json(self, tmp_path):
        command_path = str(tmp_path / "symbolicate-stacks")
        with open(command_path + ".version.json", "w") as fp:
            json.dump({"sha": "0.4.0", "date": "2026-12-01"}, fp)

        with mock.patch(
            "socorro.processor.rules.breakpad.execute_process"
        ) as mock_execute_process:
            mock_execute_process.return_value = {
                "stdout": b"symbolicate-stacks 0.4.0\n",
                "stderr": b"",
                "returncode": 0,
            }
            rule = SymbolicateRule(
                command_path=command_path,
                symbol_cache_path=str(tmp_path / "cache"),
            )

        assert rule.symbolicate_version == "symbolicate-stacks 0.4.0 (2026-12-01 0.4.0)"

    def test_get_version_without_version_json(self, tmp_path):
        command_path = str(tmp_path / "symbolicate-stacks")

        with mock.patch(
            "socorro.processor.rules.breakpad.execute_process"
        ) as mock_execute_process:
            mock_execute_process.return_value = {
                "stdout": b"symbolicate-stacks 0.4.0\n",
                "stderr": b"",
                "returncode": 0,
            }
            rule = SymbolicateRule(
                command_path=command_path,
                symbol_cache_path=str(tmp_path / "cache"),
            )

        # No trailing space when there's no ``version.json`` file
        assert rule.symbolicate_version == "symbolicate-stacks 0.4.0"

    def test_get_version_fails(self, tmp_path):
        command_path = str(tmp_path / "symbolicate-stacks")

        with mock.patch(
            "socorro.processor.rules.breakpad.execute_process"
        ) as mock_execute_process:
            mock_execute_process.return_value = {
                "stdout": b"",
                "stderr": b"error while loading shared libraries",
                "returncode": 127,
            }
            with pytest.raises(CommandError):
                SymbolicateRule(
                    command_path=command_path,
                    symbol_cache_path=str(tmp_path / "cache"),
                )

    def test_expand_commandline(self, tmp_path):
        symbol_cache_path = str(tmp_path / "cache")
        rule = SymbolicateRule(
            # The leading space checks that urls get stripped
            symbols_urls=[
                "https://symbols.mozilla.org/try",
                " http://symbolsserver:8070",
            ],
            symbol_cache_path=symbol_cache_path,
        )

        command_line = rule.expand_commandline(
            input_path="/tmp/crash-id.json",
            output_path="/tmp/crash-id.symbolicate.json",
        )

        symbols_urls = (
            '["https://symbols.mozilla.org/try", "http://symbolsserver:8070"]'
        )
        assert command_line == [
            "/stackwalk-rust/symbolicate-stacks",
            "--input-file=/tmp/crash-id.json",
            "--output-file=/tmp/crash-id.symbolicate.json",
            f"symbol_servers.breakpad = {symbols_urls}",
            f"symbol_servers.windows = {symbols_urls}",
            f'cache.directory = "{symbol_cache_path}"',
            'symbolicate.frame_limit = "none"',
        ]

    def test_expand_commandline_no_symbols_urls(self, tmp_path):
        rule = SymbolicateRule(
            symbols_urls=[], symbol_cache_path=str(tmp_path / "cache")
        )

        command_line = rule.expand_commandline(
            input_path="/tmp/crash-id.json",
            output_path="/tmp/crash-id.symbolicate.json",
        )

        assert "symbol_servers.breakpad = []" in command_line
        assert "symbol_servers.windows = []" in command_line

    def test_expand_commandline_toml_args(self, tmp_path):
        # symbolicate-stacks reads each config argument as one line of TOML. This
        # checks that each config argument parses as TOML to the expected value.
        symbol_cache_path = str(tmp_path / "cache")
        symbols_urls = ["https://symbols.mozilla.org/try", "http://symbolsserver:8070"]
        rule = SymbolicateRule(
            symbols_urls=symbols_urls, symbol_cache_path=symbol_cache_path
        )

        command_line = rule.expand_commandline(
            input_path="/tmp/crash-id.json",
            output_path="/tmp/crash-id.symbolicate.json",
        )

        assert command_line[:3] == [
            "/stackwalk-rust/symbolicate-stacks",
            "--input-file=/tmp/crash-id.json",
            "--output-file=/tmp/crash-id.symbolicate.json",
        ]
        assert [tomllib.loads(arg) for arg in command_line[3:]] == [
            {"symbol_servers": {"breakpad": symbols_urls}},
            {"symbol_servers": {"windows": symbols_urls}},
            {"cache": {"directory": symbol_cache_path}},
            {"symbolicate": {"frame_limit": "none"}},
        ]

    def test_run_symbolicate_everything_we_hoped_for(self, tmp_path):
        rule = SymbolicateRule(symbol_cache_path=str(tmp_path / "cache"))

        raw_crash = {"uuid": example_uuid, "StackTraces": STACK_TRACES}
        processed_crash = {"submission_type": "ping"}
        status = Status()

        with MetricsMock() as mm:
            with mock.patch(
                "socorro.processor.rules.breakpad.subprocess"
            ) as mock_subprocess:
                mock_subprocess.run.return_value = ProcessCompletedMock(
                    returncode=0, stdout=b"", stderr=b""
                )

                # We mocked the subprocess, so we have to generate the output file
                # we're expecting.
                output_path = tmp_path / f"{example_uuid}.symbolicate.json"
                output_path.write_text(MINIMAL_SYMBOLICATE_OUTPUT_STR)

                rule.act(raw_crash, {}, processed_crash, str(tmp_path), status)

            assert processed_crash["symbolicate_exit_code"] == 0
            assert processed_crash["symbolicate_status_string"] == "OK"
            assert processed_crash["symbolicate_success"] is True
            assert processed_crash["symbolicate_stderr"] == ""
            assert processed_crash["symbolicate_version"] == rule.symbolicate_version
            assert processed_crash["json_dump"] == {
                "crash_info": {
                    "type": "EXCEPTION_ACCESS_VIOLATION_READ",
                    "crashing_thread": 0,
                },
                "threads": MINIMAL_SYMBOLICATE_OUTPUT["threads"],
                "system_info": {"os": "Windows NT"},
            }
            # The rule only adds ``json_dump`` and the ``symbolicate_*`` fields to the
            # processed crash (``submission_type`` is copied over separately).
            assert set(processed_crash.keys()) == {
                "submission_type",
                "json_dump",
                "symbolicate_exit_code",
                "symbolicate_status_string",
                "symbolicate_success",
                "symbolicate_version",
                "symbolicate_stderr",
            }
            assert status.notes == []

            mm.assert_incr(
                "socorro.processor.symbolicate.run",
                tags=["outcome:success", "exitcode:0", AnyTagValue("host")],
            )

    def test_run_symbolicate_timeout(self, tmp_path):
        # When symbolicate-stacks exceeds ``kill_timeout``, ``subprocess.run`` kills it
        # with a SIGKILL (9) and raises ``TimeoutExpired``, which ``execute_process``
        # turns into a -9 exit code. See:
        # https://docs.python.org/3.11/library/subprocess.html#subprocess.run
        # https://docs.python.org/3.11/library/subprocess.html#subprocess.Popen.kill
        rule = SymbolicateRule(symbol_cache_path=str(tmp_path / "cache"))

        raw_crash = {"uuid": example_uuid, "StackTraces": STACK_TRACES}
        processed_crash = {"submission_type": "ping"}
        status = Status()

        with MetricsMock() as mm:
            with mock.patch(
                "socorro.processor.rules.breakpad.subprocess"
            ) as mock_subprocess:
                mock_subprocess.run.return_value = ProcessCompletedMock(
                    returncode=-9, stdout=b"", stderr=b""
                )

                rule.act(raw_crash, {}, processed_crash, str(tmp_path), status)

            assert processed_crash["symbolicate_exit_code"] == -9
            assert processed_crash["symbolicate_status_string"] == "unknown error"
            assert processed_crash["symbolicate_success"] is False
            assert processed_crash["symbolicate_version"] == rule.symbolicate_version
            # Like ``MinidumpStackwalkRule``, ``json_dump`` is set even when it fails
            assert processed_crash["json_dump"] == {}
            assert status.notes == [
                "SymbolicateRule: symbolicate-stacks: timeout (SIGKILL)"
            ]

            mm.assert_incr(
                "socorro.processor.symbolicate.run",
                tags=["outcome:fail", "exitcode:-9", AnyTagValue("host")],
            )

    @pytest.mark.parametrize(
        "returncode, output, expected_processor_note, expected_logs",
        [
            pytest.param(
                1,
                None,
                "SymbolicateRule: symbolicate-stacks: failed: 1: unknown error",
                [],
                id="symbolication_failed",
            ),
            pytest.param(
                101,
                None,
                "SymbolicateRule: symbolicate-stacks: failed: 101: unknown error",
                [],
                id="panic",
            ),
            pytest.param(
                -6,
                None,
                "SymbolicateRule: symbolicate-stacks: failed: -6: killed by subprocess "
                + "signal 6",
                [],
                id="killed_by_signal",
            ),
            # symbolicate-stacks creates the output file before symbolicating and
            # panics (exit code 101) if it can't, so it never exits 0 without one:
            # https://github.com/mozilla/symbolicate-stacks/blob/029fef6b64c50912e7d98ae90b1c63f00234b808/src/main.rs#L194-L209
            # But if ``--output-file`` were ever dropped from the ``command_line``
            # config, it would write to stdout and exit 0, leaving no output file.
            pytest.param(
                0,
                None,
                "SymbolicateRule: symbolicate-stacks: failed: 0: missing output",
                [],
                id="missing_output",
            ),
            # symbolicate-stacks writes its output in a single write and panics (exit
            # code 101) if that fails:
            # https://github.com/mozilla/symbolicate-stacks/blob/029fef6b64c50912e7d98ae90b1c63f00234b808/src/main.rs#L202
            # So this shouldn't happen in practice, but ``run_symbolicate`` handles it
            # in case that ever changes. Unlike
            # ``MinidumpStackwalkRule``'s ``test_stackwalker_bad_output`` (which uses a
            # non-zero exit code, so the output is never read), this uses exit code 0 so
            # the output actually gets parsed.
            pytest.param(
                0,
                "{ff",
                "SymbolicateRule: symbolicate-stacks: failed: 0: non-json output: "
                + "Expecting property name enclosed in double quotes: line 1 column 2 "
                + "(char 1)",
                [],
                id="non_json_output",
            ),
            # symbolicate-stacks always outputs a JSON object (its ``Input`` struct
            # serialized):
            # https://github.com/mozilla/symbolicate-stacks/blob/029fef6b64c50912e7d98ae90b1c63f00234b808/lib/src/lib.rs#L64-L65
            # https://github.com/mozilla/symbolicate-stacks/blob/029fef6b64c50912e7d98ae90b1c63f00234b808/lib/src/signature.rs#L38-L62
            # So this shouldn't happen in practice, but ``run_symbolicate`` handles it
            # in case that ever changes.
            pytest.param(
                0,
                "[]",
                "SymbolicateRule: symbolicate-stacks: failed: 0: unexpected output",
                [f"SymbolicateRule: unexpected output ({example_uuid}): []"],
                id="unexpected_output",
            ),
        ],
    )
    def test_run_symbolicate_failures(
        self,
        tmp_path,
        caplogpp,
        returncode,
        output,
        expected_processor_note,
        expected_logs,
    ):
        caplogpp.set_level("DEBUG")
        rule = SymbolicateRule(symbol_cache_path=str(tmp_path / "cache"))

        raw_crash = {"uuid": example_uuid, "StackTraces": STACK_TRACES}
        processed_crash = {"submission_type": "ping"}
        status = Status()

        with MetricsMock() as mm:
            with mock.patch(
                "socorro.processor.rules.breakpad.subprocess"
            ) as mock_subprocess:
                mock_subprocess.run.return_value = ProcessCompletedMock(
                    returncode=returncode, stdout=b"", stderr=b""
                )

                if output is not None:
                    output_path = tmp_path / f"{example_uuid}.symbolicate.json"
                    output_path.write_text(output)

                rule.act(raw_crash, {}, processed_crash, str(tmp_path), status)

            assert processed_crash["symbolicate_exit_code"] == returncode
            assert processed_crash["symbolicate_status_string"] == "unknown error"
            assert processed_crash["symbolicate_success"] is False
            assert processed_crash["json_dump"] == {}
            assert status.notes == [expected_processor_note]

            msgs = [rec.message for rec in caplogpp.records]
            for expected_log in expected_logs:
                assert expected_log in msgs

            mm.assert_incr(
                "socorro.processor.symbolicate.run",
                tags=["outcome:fail", f"exitcode:{returncode}", AnyTagValue("host")],
            )

    def test_run_symbolicate_stderr_truncated(self, tmp_path):
        # symbolicate-stacks logs to stderr rather than a log file like rust-minidump.
        # This tests that we correctly include the last 10 lines of the decoded stderr
        # output.
        rule = SymbolicateRule(symbol_cache_path=str(tmp_path / "cache"))

        raw_crash = {"uuid": example_uuid, "StackTraces": STACK_TRACES}
        processed_crash = {"submission_type": "ping"}
        status = Status()

        stderr_lines = [f"[ERROR symbolicate_stacks] error {i}" for i in range(15)]

        with mock.patch(
            "socorro.processor.rules.breakpad.subprocess"
        ) as mock_subprocess:
            mock_subprocess.run.return_value = ProcessCompletedMock(
                returncode=1,
                stdout=b"",
                stderr="\n".join(stderr_lines).encode("utf-8"),
            )

            rule.act(raw_crash, {}, processed_crash, str(tmp_path), status)

        assert processed_crash["symbolicate_stderr"] == "\n".join(
            ["..."] + stderr_lines[-10:]
        )

    @pytest.mark.parametrize(
        "output, expected",
        [
            pytest.param(
                MINIMAL_SYMBOLICATE_OUTPUT,
                {
                    "crash_info": {
                        "type": "EXCEPTION_ACCESS_VIOLATION_READ",
                        "crashing_thread": 0,
                    },
                    "threads": MINIMAL_SYMBOLICATE_OUTPUT["threads"],
                    "system_info": {"os": "Windows NT"},
                },
                id="all_mapped_keys",
            ),
            pytest.param(
                # These fields are part of symbolicate-stacks' output, but they're also
                # separate crash annotations that other processor rules copy into the
                # processed crash, so they aren't mapped into ``json_dump``. They're
                # also not part of a processed crash report's ``json_dump``, which
                # we're trying to mirror. See:
                # https://github.com/mozilla/symbolicate-stacks/blob/029fef6b64c50912e7d98ae90b1c63f00234b808/lib/src/signature.rs#L11-L35
                {
                    **MINIMAL_SYMBOLICATE_OUTPUT,
                    "java_exception": {"exception": {"values": []}},
                    "oom_allocation_size": 1024,
                    "hang": "1",
                },
                {
                    "crash_info": {
                        "type": "EXCEPTION_ACCESS_VIOLATION_READ",
                        "crashing_thread": 0,
                    },
                    "threads": MINIMAL_SYMBOLICATE_OUTPUT["threads"],
                    "system_info": {"os": "Windows NT"},
                },
                id="annotation_keys_not_mapped",
            ),
            pytest.param(
                # e.g. ``StackTraces`` with only ``crash_type``; symbolicate-stacks
                # omits ``threads`` when there are none
                {"reason": "SIGSEGV", "crashing_thread": 0},
                {"crash_info": {"type": "SIGSEGV", "crashing_thread": 0}},
                id="no_threads",
            ),
            pytest.param(
                # ``run_symbolicate`` returns ``{}`` when symbolicate-stacks fails
                {},
                {},
                id="empty_output",
            ),
        ],
    )
    def test_convert_to_json_dump(self, tmp_path, output, expected):
        # Keys missing from the output are omitted from ``json_dump`` rather than
        # included but empty
        rule = SymbolicateRule(symbol_cache_path=str(tmp_path / "cache"))

        assert rule.convert_to_json_dump(output) == expected

    def test_action_input_and_command_line(self, tmp_path):
        # The other tests check the fields ``action`` sets in the processed crash;
        # this checks the input file and command line it passes to symbolicate-stacks
        symbol_cache_path = str(tmp_path / "cache")
        rule = SymbolicateRule(symbol_cache_path=symbol_cache_path)

        raw_crash = {
            "uuid": example_uuid,
            "StackTraces": STACK_TRACES,
            "OOMAllocationSize": "1024",
        }
        processed_crash = {"submission_type": "ping"}
        status = Status()

        raw_crash_path = tmp_path / f"{example_uuid}.json"
        output_path = tmp_path / f"{example_uuid}.symbolicate.json"

        with mock.patch(
            "socorro.processor.rules.breakpad.subprocess"
        ) as mock_subprocess:
            mock_subprocess.run.return_value = ProcessCompletedMock(
                returncode=0, stdout=b"", stderr=b""
            )
            output_path.write_text(MINIMAL_SYMBOLICATE_OUTPUT_STR)

            rule.act(raw_crash, {}, processed_crash, str(tmp_path), status)

        mock_subprocess.run.assert_called_once_with(
            [
                "/stackwalk-rust/symbolicate-stacks",
                f"--input-file={raw_crash_path}",
                f"--output-file={output_path}",
                "symbol_servers.breakpad = []",
                "symbol_servers.windows = []",
                f'cache.directory = "{symbol_cache_path}"',
                'symbolicate.frame_limit = "none"',
            ],
            timeout=rule.kill_timeout,
            capture_output=True,
        )
        assert json.loads(raw_crash_path.read_text()) == raw_crash

    @pytest.mark.parametrize(
        "returncode, output, expected_json_dump",
        [
            pytest.param(
                0,
                MINIMAL_SYMBOLICATE_OUTPUT_STR,
                {
                    # Keys only in the existing ``json_dump`` are kept
                    "modules": [{"filename": "xul.dll"}],
                    # Dicts are merged, with symbolicate-stacks' values taking
                    # precedence
                    "crash_info": {
                        "address": "0x0000000000000000",
                        "type": "EXCEPTION_ACCESS_VIOLATION_READ",
                        "crashing_thread": 0,
                    },
                    "system_info": {"cpu_arch": "amd64", "os": "Windows NT"},
                    # Other values are replaced
                    "threads": MINIMAL_SYMBOLICATE_OUTPUT["threads"],
                },
                id="success",
            ),
            pytest.param(
                1,
                None,
                {
                    # If symbolicate-stacks fails, the existing ``json_dump`` is
                    # unchanged
                    "modules": [{"filename": "xul.dll"}],
                    "crash_info": {"address": "0x0000000000000000", "type": "OLD"},
                    "system_info": {"cpu_arch": "amd64", "os": "OLD"},
                    "threads": [{"frames": [{"function": "old_function"}]}],
                },
                id="failure",
            ),
        ],
    )
    def test_action_merges_into_existing_json_dump(
        self, tmp_path, returncode, output, expected_json_dump
    ):
        rule = SymbolicateRule(symbol_cache_path=str(tmp_path / "cache"))

        raw_crash = {"uuid": example_uuid, "StackTraces": STACK_TRACES}
        processed_crash = {
            "submission_type": "ping",
            "json_dump": {
                "modules": [{"filename": "xul.dll"}],
                "crash_info": {"address": "0x0000000000000000", "type": "OLD"},
                "system_info": {"cpu_arch": "amd64", "os": "OLD"},
                "threads": [{"frames": [{"function": "old_function"}]}],
            },
        }
        status = Status()

        with mock.patch(
            "socorro.processor.rules.breakpad.subprocess"
        ) as mock_subprocess:
            mock_subprocess.run.return_value = ProcessCompletedMock(
                returncode=returncode, stdout=b"", stderr=b""
            )
            if output is not None:
                output_path = tmp_path / f"{example_uuid}.symbolicate.json"
                output_path.write_text(output)

            rule.act(raw_crash, {}, processed_crash, str(tmp_path), status)

        assert processed_crash["json_dump"] == expected_json_dump


class TestThreadCountRule:
    @pytest.mark.parametrize(
        "processed, expected",
        [
            # Happy path
            (
                {"json_dump": {"thread_count": 2}},
                {"json_dump": {"thread_count": 2}, "thread_count": 2},
            ),
            # No json_dump.thread_count
            (
                {"json_dump": {}},
                {"json_dump": {}, "thread_count": None},
            ),
            # No json_dump
            (
                {},
                {"thread_count": None},
            ),
        ],
    )
    def test_thread_count_action(self, tmp_path, processed, expected):
        raw_crash = {}
        dumps = {}
        status = Status()

        rule = ThreadCountRule()
        rule.act(raw_crash, dumps, processed, str(tmp_path), status)

        assert processed == expected

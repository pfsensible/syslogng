# Copyright (c) 2026, Orion Poplawski <orion@nwra.com>
# GNU General Public License v3.0+ (see COPYING or https://www.gnu.org/licenses/gpl-3.0.txt)

from __future__ import absolute_import, division, print_function

__metaclass__ = type

import pytest

from ansible_collections.pfsensible.syslogng.plugins.module_utils.syslogng import RESYNC
from ansible_collections.pfsensible.syslogng.plugins.modules import pfsense_syslogng_advanced_aggregate as aggregate

OBJECTS = [
    dict(objectname="local", objecttype="log", objectparameters="{ source(_DEFAULT); destination(local); };"),
    dict(objectname="local", objecttype="destination", objectparameters='{ file("/var/syslog-ng/local.log"); };'),
]
ROOT_PATH = "installedpackages/syslogngadvanced/config"


def test_apply_batch_once(appliance):
    initial = [
        dict(objectname="local", objecttype="destination", objectparameters='{ file("/var/syslog-ng/old.log"); };', description="Local log"),
        dict(objectname="old", objectparameters="{ keep-hostname(yes); };"),
        dict(objectname="unlisted", objectparameters="{ use-dns(no); };"),
    ]
    assert appliance.run(aggregate, objects=initial)["changed"]
    objects = [*OBJECTS, dict(objectname="old", state="absent")]
    result = appliance.run(aggregate, objects=objects, _ansible_diff=True)
    assert result["changed"]
    assert len(result["commands"]) == len(result["diff"]) == 3
    assert result["diff"][0]["after"]["objectparameters"] == OBJECTS[0]["objectparameters"]
    assert result["diff"][1]["before"]["objectparameters"] == initial[0]["objectparameters"]
    assert result["diff"][1]["after"]["description"] == "Local log"
    assert result["diff"][2]["before"]["objecttype"] == "options"
    candidate = appliance.candidates[-1]
    assert OBJECTS[0]["objectparameters"] in candidate
    assert OBJECTS[1]["objectparameters"] in candidate
    assert initial[0]["objectparameters"] not in candidate
    assert initial[1]["objectparameters"] not in candidate
    assert {(elt.findtext("objecttype"), elt.findtext("objectname")) for elt in appliance.root().findall(ROOT_PATH)} == {
        ("source", "_DEFAULT"),
        ("log", "local"),
        ("destination", "local"),
        ("options", "unlisted"),
    }
    assert appliance.run(aggregate, objects=objects)["changed"] is False
    assert appliance.run(aggregate, objects=[])["changed"] is False
    assert appliance.writes == len(appliance.candidates) == 2
    assert appliance.reloads == [RESYNC, RESYNC]


def test_check_mode_validates_batch(appliance):
    original = appliance.path.read_bytes()
    result = appliance.run(aggregate, objects=OBJECTS, _ansible_check_mode=True, _ansible_diff=True)
    assert result["changed"] and len(result["diff"]) == 2
    assert len(appliance.candidates) == 1
    assert all(entry["objectparameters"] in appliance.candidates[0] for entry in OBJECTS)
    assert appliance.path.read_bytes() == original
    assert not appliance.writes and not appliance.reloads


def test_syntax_failure_skips_entire_batch(appliance):
    original = appliance.path.read_bytes()
    appliance.syntax_result = (1, "", "unexpected token")
    result = appliance.run(aggregate, objects=OBJECTS)
    assert result["failed"]
    assert result["msg"] == "Syslog-ng syntax check failed"
    assert len(appliance.candidates) == 1
    assert appliance.path.read_bytes() == original
    assert not appliance.writes and not appliance.reloads


@pytest.mark.parametrize(
    ("invalid", "message"),
    [
        (dict(objectname="missing_body"), "objectparameters"),
        (dict(objectname=None, state="absent"), "objectname"),
        (dict(objectname="", state="absent"), "objectname must be nonempty"),
        (dict(objectname="_DEFAULT", state="absent"), "reserved"),
        (dict(objectname="local", objecttype="log", state="absent"), "Duplicate syslog-ng object"),
    ],
)
def test_invalid_entry_skips_entire_batch(appliance, invalid, message):
    original = appliance.path.read_bytes()
    result = appliance.run(aggregate, objects=[*OBJECTS, invalid])
    assert result["failed"]
    assert message in result["msg"]
    assert appliance.path.read_bytes() == original
    assert not appliance.candidates and not appliance.writes and not appliance.reloads

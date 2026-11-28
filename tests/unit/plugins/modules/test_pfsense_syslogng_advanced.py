# Copyright (c) 2026, Orion Poplawski <orion@nwra.com>
# GNU General Public License v3.0+ (see COPYING or https://www.gnu.org/licenses/gpl-3.0.txt)

from __future__ import absolute_import, division, print_function

__metaclass__ = type

import base64
from xml.etree import ElementTree as ET

import pytest

from ansible_collections.pfsensible.syslogng.plugins.modules import pfsense_syslogng_advanced as advanced

ROOT_PATH = "installedpackages/syslogngadvanced"
BODIES = {
    "options": "{ keep-hostname(yes); };",
    "source": "{ internal(); };",
    "destination": '{ file("/var/syslog-ng/server.log"); };',
    "log": "{ source(_DEFAULT); destination(_DEFAULT); flags(final); };",
    "filter": "{ level(info..emerg); };",
    "parser": "{ json-parser(); };",
    "rewrite": '{ set("example", value("HOST")); };',
    "template": '{ template("café: ${MESSAGE}\\n"); };',
}


@pytest.mark.parametrize("kind", list(BODIES))
def test_manage_object(appliance, kind):
    body = BODIES[kind]
    params = dict(objectname="custom", objecttype=kind, objectparameters=body, description="Managed")
    result = appliance.run(advanced, **params)
    assert result["changed"]
    assert result["diff"]["after"]["objectparameters"] == body
    objects = appliance.root().findall(f"{ROOT_PATH}/config")
    saved = next(elt for elt in objects if elt.findtext("objectname") == "custom")
    assert saved.findtext("objectparameters") == base64.b64encode(body.encode()).decode()
    assert saved.findtext("description") == "Managed"
    assert '@include "scl.conf"' in appliance.candidates[0]
    object_header = kind if kind in ("log", "options") else f"{kind} custom"
    assert f"{object_header} {body}" in appliance.candidates[0]
    assert appliance.run(advanced, **params)["changed"] is False
    assert appliance.writes == len(appliance.reloads) == len(appliance.candidates) == 1

    result = appliance.run(advanced, objectname="custom", objecttype=kind, state="absent")
    assert result["changed"]
    assert result["diff"]["before"]["objectparameters"] == body
    assert result["commands"] == [f"delete syslogng_advanced 'custom', objecttype='{kind}'"]
    assert f"{object_header} {body}" not in appliance.candidates[-1]
    assert appliance.run(advanced, objectname="custom", objecttype=kind, state="absent")["changed"] is False
    assert appliance.writes == len(appliance.reloads) == len(appliance.candidates) == 2


def test_same_name_different_types_and_update(appliance):
    name = 'collector\'s "primary"'
    for kind in ("log", "options"):
        assert appliance.run(advanced, objectname=name, objecttype=kind, objectparameters=BODIES[kind], description=kind)["changed"]
    new_body = "{ source(_DEFAULT); flags(final); };"
    result = appliance.run(advanced, objectname=name, objecttype="log", objectparameters=new_body)
    assert result["changed"]
    assert result["diff"]["before"]["objectparameters"] == BODIES["log"]
    assert result["diff"]["after"]["objectparameters"] == new_body
    assert result["diff"]["after"]["description"] == "log"
    assert appliance.run(advanced, objectname=name, state="absent")["changed"]
    objects = [elt for elt in appliance.root().findall(f"{ROOT_PATH}/config") if elt.findtext("objectname") == name]
    assert len(objects) == 1 and objects[0].findtext("objecttype") == "log"


@pytest.mark.parametrize(
    ("params", "message"),
    [
        ({"objectparameters": BODIES["options"]}, "objectname"),
        ({"objectname": "example"}, "objectparameters"),
        ({"objectname": "_DEFAULT", "state": "absent"}, "reserved"),
        ({"objectname": "  ", "state": "absent"}, "nonempty"),
        ({"objectname": "example", "objectparameters": " \n "}, "nonempty"),
        ({"objectname": "example", "objectparameters": "ab\0cd"}, "nonempty"),
        ({"objectname": "example", "objecttype": "bad", "state": "absent"}, "objecttype"),
    ],
)
def test_invalid_advanced_params(appliance, params, message):
    result = appliance.run(advanced, **params)
    assert result["failed"]
    assert message in result["msg"]
    assert not appliance.writes and not appliance.reloads and not appliance.commands


def test_missing_section_and_check_mode(appliance):
    root = appliance.root()
    root.find("installedpackages").remove(root.find(ROOT_PATH))
    appliance.save(root)
    original = appliance.path.read_bytes()
    assert appliance.run(advanced, objectname="nothing", state="absent")["changed"] is False
    params = dict(objectname="custom", objectparameters=BODIES["options"])
    result = appliance.run(advanced, **params, _ansible_check_mode=True)
    assert result["changed"]
    assert result["diff"]["after"]["objecttype"] == "options"
    assert result["diff"]["after"]["objectparameters"] == BODIES["options"]
    assert appliance.path.read_bytes() == original
    assert not appliance.writes and not appliance.reloads

    assert appliance.run(advanced, **params)["changed"]
    assert appliance.root().findtext(f"{ROOT_PATH}/config/objectname") == "custom"


def test_duplicate_identity(appliance):
    root = appliance.root()
    for description in ("first", "second"):
        entry = ET.SubElement(root.find(ROOT_PATH), "config")
        ET.SubElement(entry, "objectname").text = "duplicate"
        ET.SubElement(entry, "objecttype").text = "source"
        ET.SubElement(entry, "description").text = description
    appliance.save(root)
    result = appliance.run(advanced, objectname="duplicate", objecttype="source", state="absent")
    assert result["failed"]
    assert "Multiple syslog-ng objects" in result["msg"]
    assert not appliance.writes and not appliance.reloads


def test_syntax_failure_during_check_mode(appliance):
    original = appliance.path.read_bytes()
    appliance.syntax_result = (1, "", "unexpected token")
    result = appliance.run(advanced, objectname="bad", objectparameters="{ invalid;", _ansible_check_mode=True)
    assert result["failed"]
    assert result["msg"] == "Syslog-ng syntax check failed"
    assert result["stderr"] == "unexpected token"
    assert appliance.path.read_bytes() == original
    assert not appliance.writes and not appliance.reloads

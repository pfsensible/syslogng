# Copyright (c) 2026, Orion Poplawski <orion@nwra.com>
# GNU General Public License v3.0+ (see COPYING or https://www.gnu.org/licenses/gpl-3.0.txt)

from __future__ import absolute_import, division, print_function

__metaclass__ = type

import base64
import io
import json
import re
from pathlib import Path
from unittest.mock import Mock
from xml.etree import ElementTree as ET

import pytest
from ansible.module_utils.basic import AnsibleModule
from ansible_collections.community.internal_test_tools.tests.unit.plugins.modules.utils import (
    AnsibleExitJson,
    AnsibleFailJson,
    exit_json,
    fail_json,
    set_module_args,
)
from ansible_collections.pfsensible.core.plugins.module_utils import module_base
from ansible_collections.pfsensible.core.plugins.module_utils.pfsense import PFSenseModule
from ansible_collections.pfsensible.syslogng.plugins.module_utils import syslogng
from ansible_collections.pfsensible.syslogng.plugins.modules import pfsense_syslogng_advanced_aggregate

FIXTURE = Path(__file__).parent / "fixtures" / "syslogng.xml"


class Appliance:
    """Run the modules against XML with mocked pfSense and syslog-ng commands."""

    def __init__(self, path, monkeypatch):
        self.path = path
        self.path.write_bytes(FIXTURE.read_bytes())
        self.writes = 0
        self.reloads = []
        self.commands = []
        self.candidates = []
        self.listener_rows = []
        self.syntax_result = (0, "", "")
        monkeypatch.setattr(module_base, "PFSenseModule", self.open_config)
        monkeypatch.setattr(pfsense_syslogng_advanced_aggregate, "PFSenseModule", self.open_config)
        monkeypatch.setattr(syslogng, "CONFIG_DIR", str(path.parent))
        monkeypatch.setattr(AnsibleModule, "exit_json", exit_json)
        monkeypatch.setattr(AnsibleModule, "fail_json", fail_json)
        # Keep Ansible's host syslog handling from intercepting malformed test input.
        monkeypatch.setattr(AnsibleModule, "log", Mock())
        monkeypatch.setattr(AnsibleModule, "run_command", self.run_command)

    def open_config(self, module):
        helper = PFSenseModule.__new__(PFSenseModule)
        helper.module = module
        helper.tree = ET.parse(str(self.path))
        helper.root = helper.tree.getroot()
        helper.interfaces = helper.root.find("interfaces")
        helper.ifgroups = None
        helper.debug = io.StringIO()

        def write_config(descr):
            self.writes += 1
            helper.tree.write(str(self.path), encoding="utf-8")

        def phpshell(command):
            assert self.writes
            self.reloads.append(command)
            return 0, "", ""

        def php(command):
            assert "syslogng_get_real_interface_address" in command
            encoded = re.search(r'base64_decode\("([^"]+)"\)', command).group(1)
            interface_ids = json.loads(base64.b64decode(encoded))
            addresses = {"lan": "192.0.2.1", "wan": "198.51.100.1", "opt1": "203.0.113.1", "lo0": "127.0.0.1"}
            return [addresses[item] for item in interface_ids if item in addresses]

        helper.write_config = write_config
        helper.phpshell = phpshell
        helper.php = php
        return helper

    def run_command(self, args, **kwargs):
        self.commands.append(args)
        if args[0] == "/usr/bin/sockstat":
            return 0, "\n".join(["USER COMMAND PID FD PROTO LOCAL ADDRESS FOREIGN ADDRESS", *self.listener_rows]), ""
        if args == [syslogng.SYSLOGNG, "--version"]:
            return 0, "syslog-ng 4 (4.8.2)\nConfig version: 4.2\nInstaller-Version: 4.8.2\n", ""
        assert args[:3] == [syslogng.SYSLOGNG, "--syntax-only", "--cfgfile"]
        candidate = Path(args[3])
        assert candidate.parent == self.path.parent
        assert kwargs["cwd"] == str(candidate.parent)
        self.candidates.append(candidate.read_text(encoding="utf-8"))
        return self.syntax_result

    def run(self, module, **params):
        with set_module_args(params), pytest.raises((AnsibleExitJson, AnsibleFailJson)) as result:
            module.main()
        assert not list(self.path.parent.glob(".pfsensible-syslog-ng-*"))
        return result.value.args[0]

    def root(self):
        return ET.parse(str(self.path)).getroot()

    def save(self, root):
        ET.ElementTree(root).write(str(self.path), encoding="utf-8")


@pytest.fixture
def appliance(tmp_path, monkeypatch):
    return Appliance(tmp_path / "config.xml", monkeypatch)

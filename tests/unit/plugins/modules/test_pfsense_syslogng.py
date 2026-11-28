# Copyright (c) 2026, Orion Poplawski <orion@nwra.com>
# GNU General Public License v3.0+ (see COPYING or https://www.gnu.org/licenses/gpl-3.0.txt)

from __future__ import absolute_import, division, print_function

__metaclass__ = type

import pytest

from ansible_collections.pfsensible.syslogng.plugins.modules import pfsense_syslogng as general

CONFIG_PATH = "installedpackages/syslogng/config"


def test_all_settings_and_idempotence(appliance):
    params = dict(
        enable=True,
        interfaces=["LAN", "Server Network", "loopback", "lan"],
        default_protocol="tls",
        default_port=6514,
        dca="Internal CA",
        certificate="Firewall's Syslog",
        default_logdir="/srv/syslog-ng/remote",
        default_logfile="firewalls.log",
        archive_frequency="weekly",
        compress_archives=False,
        compress_type="bz2",
        max_archives=0,
        include_scl=False,
    )
    result = appliance.run(general, **params)
    assert result["changed"]
    settings = appliance.root().find(CONFIG_PATH)
    assert {item.tag: item.text for item in settings} == {
        "enable": "on",
        "interfaces": "lan,opt1,lo0",
        "default_protocol": "tls",
        "default_port": "6514",
        "dca": "ca01",
        "certificate": "cert01",
        "default_logdir": "/srv/syslog-ng/remote",
        "default_logfile": "firewalls.log",
        "archive_frequency": "weekly",
        "compress_archives": "off",
        "compress_type": "bz2",
        "max_archives": "0",
        "include_scl": "off",
    }
    candidate = appliance.candidates[0]
    assert candidate.startswith("@version:4.8\n")
    for address in ("192.0.2.1", "203.0.113.1", "127.0.0.1"):
        assert f"transport(tls) port(6514) ip({address}) tls(" in candidate
    assert 'file("/srv/syslog-ng/remote/firewalls.log")' in candidate
    assert '@include "scl.conf"' not in candidate
    assert appliance.commands[0] == ["/usr/bin/sockstat", "-4", "-l", "-P", "tcp", "-p", "6514"]
    assert appliance.reloads == ['require_once("syslog-ng.inc");\nsyslogng_resync();']
    assert appliance.run(general, **params)["changed"] is False
    assert appliance.writes == len(appliance.reloads) == len(appliance.candidates) == 1


def test_partial_updates_and_clearing_tls(appliance):
    assert appliance.run(general, default_protocol="tls", certificate="cert01", dca="ca01")["changed"]
    result = appliance.run(general, max_archives=4, enable=False)
    assert result["changed"]
    assert "enable=False" in result["commands"][0]
    settings = appliance.root().find(CONFIG_PATH)
    assert settings.findtext("certificate") == "cert01"
    assert settings.findtext("dca") == "ca01"
    assert settings.findtext("default_protocol") == "tls"
    assert settings.findtext("enable") == "off"
    assert settings.findtext("compress_archives") == "on"
    assert settings.findtext("max_archives") == "4"
    assert '@include "scl.conf"' in appliance.candidates[-1]

    result = appliance.run(general, default_protocol="tcp", dca="", certificate="")
    assert result["changed"]
    settings = appliance.root().find(CONFIG_PATH)
    assert settings.findtext("certificate") == ""
    assert settings.findtext("dca") == ""
    assert appliance.run(general, default_protocol="tcp", dca="", certificate="")["changed"] is False


def test_create_missing_general_section(appliance):
    root = appliance.root()
    installed = root.find("installedpackages")
    installed.remove(installed.find("syslogng"))
    appliance.save(root)
    assert appliance.run(general, max_archives=2)["changed"]
    settings = appliance.root().find(CONFIG_PATH)
    assert settings.findtext("interfaces") == "lan"
    assert settings.findtext("default_port") == "5140"
    assert settings.findtext("max_archives") == "2"
    assert appliance.run(general, max_archives=2)["changed"] is False


@pytest.mark.parametrize(
    ("params", "message"),
    [
        ({"interfaces": []}, "at least one interface"),
        ({"interfaces": ["missing"]}, "not an assigned pfSense interface"),
        ({"default_protocol": "http"}, "default_protocol"),
        ({"default_port": 0}, "between 1 and 65535"),
        ({"default_port": 65536}, "between 1 and 65535"),
        ({"default_port": "not a port"}, "default_port"),
        ({"default_logdir": "logs"}, "absolute path"),
        ({"default_logdir": "/some/path/"}, "trailing slash"),
        ({"default_logdir": "//var/./log"}, "cannot be / or /var/log"),
        ({"default_logdir": "/var/../tmp"}, "parent traversal"),
        ({"default_logfile": "foo/bar.log"}, "must be a file name"),
        ({"default_logfile": 'foo".log'}, "special characters"),
        ({"archive_frequency": "yearly"}, "archive_frequency"),
        ({"compress_type": "zip"}, "compress_type"),
        ({"max_archives": -1}, "max_archives"),
        ({"max_archives": 2147483648}, "max_archives"),
        ({"default_protocol": "tls"}, "certificate is required"),
        ({"certificate": "No private key"}, "private key"),
        ({"certificate": "missing"}, "unique pfSense cert reference"),
        ({"dca": "missing"}, "unique pfSense ca reference"),
    ],
)
def test_invalid_general_settings(appliance, params, message):
    original = appliance.path.read_bytes()
    result = appliance.run(general, **params)
    assert result["failed"]
    assert message in result["msg"]
    assert appliance.path.read_bytes() == original
    assert not appliance.writes and not appliance.reloads and not appliance.commands


def test_port_conflicts_only_on_selected_interface(appliance):
    appliance.listener_rows = [
        "root syslog-ng 1 2 tcp4 192.0.2.1:6514 *:*",
        "root other 3 4 tcp4 198.51.100.1:6514 *:*",
    ]
    assert appliance.run(general, default_protocol="tcp", default_port=6514)["changed"]
    result = appliance.run(general, interfaces=["WAN"], _ansible_check_mode=True)
    assert result["failed"]
    assert "already in use" in result["msg"]
    assert appliance.writes == len(appliance.reloads) == 1


def test_check_mode_and_syntax_failure(appliance):
    original = appliance.path.read_bytes()
    result = appliance.run(general, default_port=65535, _ansible_check_mode=True)
    assert result["changed"]
    assert result["diff"]["after"]["default_port"] == "65535"
    assert not appliance.writes and not appliance.reloads

    appliance.syntax_result = (1, "", "configuration rejected")
    result = appliance.run(general, default_port=65535)
    assert result["failed"]
    assert result["msg"] == "Syslog-ng syntax check failed"
    assert result["stderr"] == "configuration rejected"
    assert appliance.path.read_bytes() == original
    assert not appliance.writes and not appliance.reloads


def test_omitted_options_and_missing_package(appliance):
    assert appliance.run(general)["changed"] is False
    root = appliance.root()
    installed = root.find("installedpackages")
    installed.remove(installed.find("package"))
    appliance.save(root)
    assert "Unable to find package syslog-ng" in appliance.run(general, enable=False)["msg"]
    assert not appliance.writes and not appliance.reloads and not appliance.commands

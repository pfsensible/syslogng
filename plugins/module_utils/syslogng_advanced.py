# Copyright (c) 2026, Orion Poplawski <orion@nwra.com>
# GNU General Public License v3.0+ (see COPYING or https://www.gnu.org/licenses/gpl-3.0.txt)

from __future__ import absolute_import, division, print_function

__metaclass__ = type

import base64
import binascii

from ansible_collections.pfsensible.core.plugins.module_utils.module_base import PFSenseModuleBase
from ansible_collections.pfsensible.syslogng.plugins.module_utils.syslogng import RESYNC, validate_config

SYSLOGNG_ADVANCED_ARGUMENT_SPEC = dict(
    description=dict(type="str"),
    state=dict(type="str", default="present", choices=["present", "absent"]),
    objectname=dict(type="str", required=True),
    objecttype=dict(type="str", choices=["options", "source", "destination", "log", "filter", "parser", "rewrite", "template"], default="options"),
    objectparameters=dict(type="str"),
)

SYSLOGNG_ADVANCED_REQUIRED_IF = [
    ["state", "present", ["objectparameters"]],
]


def parse_parameters(self, name, params, obj):
    obj[name] = base64.b64encode(params[name].encode()).decode()


class PFSensesyslogngAdvancedModule(PFSenseModuleBase):
    """Manage syslog-ng objects by type and name."""

    @staticmethod
    def get_argument_spec():
        return SYSLOGNG_ADVANCED_ARGUMENT_SPEC

    def __init__(self, module, pfsense=None, validate_syntax=True):
        super().__init__(
            module,
            pfsense,
            package="syslog-ng",
            name="pfsense_syslogng_advanced",
            root="syslogngadvanced",
            create_root=True,
            node="config",
            key="objectname",
            arg_route=dict(objectparameters=dict(parse=parse_parameters)),
            update_php=RESYNC,
        )
        self.argument_spec = SYSLOGNG_ADVANCED_ARGUMENT_SPEC
        self.validate_syntax = validate_syntax

    def _validate_params(self):
        name = self.params["objectname"]
        if not name or not name.strip() or any(ord(char) < 32 for char in name):
            self.module.fail_json(msg="objectname must be nonempty and contain no control characters")
        if name.strip() == "_DEFAULT":
            self.module.fail_json(msg="objectname _DEFAULT is reserved for the syslog-ng package")

        body = self.params.get("objectparameters")
        if self.params["state"] == "present" and (not body or not body.strip() or "\0" in body):
            self.module.fail_json(msg="objectparameters must contain a nonempty syslog-ng configuration body")

    def _find_target(self):
        name = self.params["objectname"]
        kind = self.params["objecttype"]
        matches = [elt for elt in self.elements if elt.findtext("objectname") == name and elt.findtext("objecttype") == kind]
        if len(matches) > 1:
            self.module.fail_json(msg=f"Multiple syslog-ng objects match objectname={name!r} and objecttype={kind!r}")
        return matches[0] if matches else None

    def _log_fields_delete(self):
        return self.format_cli_field(self.params, "objecttype")

    def _run_post(self):
        if self.validate_syntax and self.result["changed"]:
            validate_config(self.module, self.pfsense)
        # Replace the diff entries without modifying the encoded XML object.
        for side, values in self.diff.items():
            if "objectparameters" in values:
                try:
                    decoded = base64.b64decode(values["objectparameters"] or "").decode("utf-8", errors="replace")
                except (ValueError, binascii.Error):
                    decoded = "<invalid base64 syslog-ng configuration>"
                self.diff[side] = dict(values, objectparameters=decoded)

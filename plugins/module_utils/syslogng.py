# Copyright (c) 2026, Orion Poplawski <orion@nwra.com>
# GNU General Public License v3.0+ (see COPYING or https://www.gnu.org/licenses/gpl-3.0.txt)

from __future__ import absolute_import, division, print_function

__metaclass__ = type

import base64
import binascii
import json
import re
import tempfile

DEFAULT_SETTINGS = dict(
    enable="off",
    interfaces="lan",
    default_protocol="udp",
    default_port="5140",
    default_logdir="/var/syslog-ng",
    default_logfile="default.log",
    archive_frequency="daily",
    compress_archives="on",
    compress_type="gz",
    max_archives="30",
)

RESYNC = 'require_once("syslog-ng.inc");\nsyslogng_resync();'
SYSLOGNG = "/usr/local/sbin/syslog-ng"
CONFIG_DIR = "/usr/local/etc"


def validate_config(module, pfsense, check_listener=False):
    """Syntax-check the resulting XML using a temporary syslog-ng configuration."""
    settings = DEFAULT_SETTINGS.copy()
    general = pfsense.root.find("installedpackages/syslogng/config")
    if general is not None:
        settings.update(pfsense.element_to_dict(general))

    # Resolve addresses through the package, including addresses assigned at runtime.
    interfaces = str(settings["interfaces"]).split(",")
    encoded = base64.b64encode(json.dumps(interfaces).encode()).decode()
    addresses = pfsense.php(
        'require_once("syslog-ng.inc");\n'
        f'$interfaces = json_decode(base64_decode("{encoded}"), true);\n'
        "$addresses = [];\n"
        "foreach ($interfaces as $interface) {\n"
        "    $addresses[] = syslogng_get_real_interface_address($interface)[0];\n"
        "}\n"
        "echo json_encode(array_values(array_filter($addresses)));"
    )

    protocol = settings["default_protocol"]
    port = settings["default_port"]
    if check_listener and settings["enable"] == "on" and addresses:
        # The package uses IPv4 addresses for its default sources. TLS uses TCP sockets.
        transport = "tcp" if protocol == "tls" else protocol
        rc, stdout, stderr = module.run_command(["/usr/bin/sockstat", "-4", "-l", "-P", transport, "-p", port])
        if rc:
            module.fail_json(msg="Unable to check syslog-ng listener port", rc=rc, stderr=stderr)
        for line in stdout.splitlines()[1:]:
            fields = line.split()
            if len(fields) >= 6 and fields[1] != "syslog-ng" and fields[5].rsplit(":", 1)[0] in [*addresses, "*", "0.0.0.0"]:
                module.fail_json(msg=f"Syslog-ng {transport} port {port} is already in use on {fields[5]}")

    rc, stdout, stderr = module.run_command([SYSLOGNG, "--version"])
    version = re.search(r"^Installer-Version:\s*(\d+\.\d+)", stdout, re.MULTILINE)
    if rc or version is None:
        module.fail_json(msg="Unable to determine the installed syslog-ng version", rc=rc, stderr=stderr)

    tls = ""
    if protocol == "tls":
        tls = " tls(key-file('/var/etc/syslog-ng/syslog-ng.key') cert-file('/var/etc/syslog-ng/syslog-ng.cert') ca-dir('/var/etc/syslog-ng/ca.d'))"
    listeners = "".join(f" syslog(transport({protocol}) port({port}) ip({address}){tls});" for address in addresses)
    log_path = f"{settings['default_logdir']}/{settings['default_logfile']}"
    # The package generates these objects at resync, overriding any stored copies.
    objects = [
        ("source", "_DEFAULT", f"{{ internal();{listeners} }};".encode()),
        ("destination", "_DEFAULT", f'{{ file("{log_path}"); }};'.encode()),
        ("log", "_DEFAULT", b"{ source(_DEFAULT); destination(_DEFAULT); };"),
    ]
    for elt in pfsense.root.findall("installedpackages/syslogngadvanced/config"):
        name = elt.findtext("objectname")
        kind = elt.findtext("objecttype")
        if name == "_DEFAULT" and kind in ("source", "destination", "log"):
            continue
        try:
            body = base64.b64decode(elt.findtext("objectparameters", ""))
        except (ValueError, binascii.Error):
            module.fail_json(msg=f"Invalid saved syslog-ng parameters for {kind} {name}")
        objects.append((kind, name, body))

    lines = [f"@version:{version.group(1)}".encode()]
    if settings.get("include_scl") == "on":
        lines.append(b'@include "scl.conf"')
    for kind, name, body in sorted(objects, key=lambda item: (item[0] or "", item[1] == "_DEFAULT", item[1] or "")):
        if not kind or not name or not body.strip():
            module.fail_json(msg=f"Incomplete saved syslog-ng object {kind} {name}")
        header = kind if kind in ("log", "options") else f"{kind} {name}"
        lines.append(header.encode() + b" " + body)

    try:
        # Keep relative includes in the same directory as the live configuration.
        with tempfile.NamedTemporaryFile(dir=CONFIG_DIR, prefix=".pfsensible-syslog-ng-") as candidate:
            candidate.write(b"\n".join(lines) + b"\n")
            candidate.flush()
            rc, stdout, stderr = module.run_command([SYSLOGNG, "--syntax-only", "--cfgfile", candidate.name], cwd=CONFIG_DIR)
    except OSError as exc:
        module.fail_json(msg=f"Unable to check syslog-ng configuration: {exc}")
    if rc:
        module.fail_json(msg="Syslog-ng syntax check failed", rc=rc, stdout=stdout, stderr=stderr)

# Ansible Collection - pfsensible.syslogng

This is a set of modules to allow you to configure Syslog-ng on pfSense firewalls with ansible.

## Installation using ansible galaxy

This collection requires ansible-core 2.14 or later.

To install:

```
ansible-galaxy collection install pfsensible.syslogng
```

Optionally, you can specify the path of the collection installation with the `-p` option.

```
ansible-galaxy collection install pfsensible.syslogng -p ./collections
```

Additionally, you can set the `collections_paths` option in your `ansible.cfg` file to automatically designate install locations.

```ini
# ansible.cfg
[defaults]
collections_paths=collections
```

## Configuration

Current versions of ansible should automatically detect the version of Python on the pfSense system.  If Python discovery fails, you can set
ansible_python_interpreter in your playbook or hosts vars, e.g.:

```
ansible_python_interpreter: /usr/local/bin/python3.11
```

Modules must run as root in order to make changes to the system.  By default pfSense does not have sudo capability so `become` will not work.  You can install it with:
```
  - name: "Install packages"
    package:
      name:
        - pfSense-pkg-sudo
      state: present
```
and then configure sudo so that your user has permission to use sudo.

This package assumes that the Syslog-ng pfSense package has been installed.
```
  - name: Install Syslog-ng
    package:
      name:
        - pfSense-pkg-syslog-ng
      state: present
```

## Modules
The following modules are currently available:

* [pfsense_syslogng](plugins/modules/pfsense_syslogng.py) manages the service, listeners, TLS, and log rotation.
* [pfsense_syslogng_advanced](plugins/modules/pfsense_syslogng_advanced.py) manages custom syslog-ng configuration objects.
* [pfsense_syslogng_advanced_aggregate](plugins/modules/pfsense_syslogng_advanced_aggregate.py) manages a list of custom objects with one syntax check and one service resync when changes are applied.

## License

GPLv3.0 or later

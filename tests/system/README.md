# pfSense system tests

The playbook installs syslog-ng, configures TCP listeners on LAN and loopback
port 5514, and checks that the PID in the syslog-ng PID file owns both sockets.
It sends a unique syslog message to each listener and checks that the messages
reach both the default log and a log added through the advanced module. It
then disables the service and checks that the process exits.

## Appliance image

Reuse a prepared `pfsensible.core` test image, or prepare a dedicated disposable
pfSense VM with a BIOS boot, a VirtIO disk, WAN on `vtnet0` using DHCP, and LAN on
`vtnet1` at `192.168.100.2/24`. Enable SSH with root public-key login. The guest
needs PF, `/usr/local/bin/php`, and Python 3.7–3.12 under `/usr/local/bin`.

Install `files/seed.sh` in the guest as `/usr/local/etc/rc.d/pfsensible-ci.sh`
with mode `0700`, and create `/root/pfsensible-ci-appliance`. At boot, the script
reads the run's generated SSH public key from the seed CD. Shut down the guest
and export a self-contained qcow2 image. Use synthetic configuration and keep
production credentials out of the image.

## Package selection

The runner defaults to `pfSense-pkg-syslog-ng`. Use `--package` or
`PFSENSE_PACKAGE` to select a different package name. Use `--package ''` to
run only the appliance startup and SSH checks.

When a package is selected, the runner allows outbound traffic on the VM's WAN.
If the package is missing, the guest's configured repository must provide it and
its dependencies for the image's release. The playbook refreshes the package
catalogues before installing and retries while another process holds the lock.

## Run locally

Install the host packages listed in `apt-packages.txt` and install the Python
requirements. Pass an uncompressed image to the runner.

```sh
python3 -m pip install -r tests/system/requirements.txt
python3 tests/system/run.py --image /path/to/pfsense-ci.qcow2
```

The runner boots a temporary overlay and writes logs to `tests/output/system`.
For another run, use `--output` to select a new or empty directory.

Install the `pfsensible.core` dependency with
`ansible-galaxy collection install 'pfsensible.core:>=0.7.2'` or set
`ANSIBLE_COLLECTIONS_PATH` to the directory containing its `ansible_collections`
tree. The runner searches the checkout under test first.

## Run in GitHub Actions

Set the repository Actions variables `PFSENSE_VM_IMAGE_URL` to an HTTPS URL
and `PFSENSE_VM_IMAGE_SHA256` to the SHA-256 of the downloaded file. The download
may be an uncompressed qcow2 image or one compressed with gzip or xz. The job
skips when the URL is unset and uploads its logs as `pfsense-system-evidence`.
Set the optional `PFSENSE_PACKAGE` Actions variable to override the inferred
package name.

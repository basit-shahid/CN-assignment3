# One-Command Isolated Linux Lab

This package lets the Ubuntu operator run the current checks without cloning the repository, installing Python packages, or editing code. It uses Docker Compose to build an Ubuntu 24.04 userspace image and run the tests in an isolated network namespace.

## What it does

- Builds the project into an Ubuntu-based container with Python and the Linux tools used by the current scripts.
- Runs with `network_mode: none`: the container has loopback networking for the local client/server checks and no external network connection.
- Adds only `NET_ADMIN` and `NET_RAW` capabilities for loopback traffic emulation and packet capture; it does not use privileged mode or host networking.
- Raises the container file-descriptor limit to 65,535 for later load tests.
- Saves outputs under the shared `results/` and `logs/` folders on the Ubuntu host.

Docker Compose supports adding Linux capabilities such as `NET_ADMIN`, and its `none` network mode disables external container networking. The container still shares the Ubuntu host's Linux kernel, so record that tests ran in a container and disclose the shared host CPU and kernel. [Compose container capabilities](https://docs.docker.com/reference/compose-file/services/#cap_add) [Compose network modes](https://docs.docker.com/compose/how-tos/networking/#network_mode)

## What the operator needs

- An Ubuntu host with Docker Engine and the Docker Compose plugin.
- Internet access once, to download the project ZIP, Ubuntu base image, and build packages.
- Sufficient disk space and permission to run Docker.

If Compose is missing but Docker Engine is installed, Docker documents installing the plugin with `sudo apt-get install docker-compose-plugin`. [Docker Compose installation](https://docs.docker.com/compose/install/linux/)

## Operator steps (no Git clone)

1. On GitHub, open the project and choose **Code → Download ZIP**. Extract the ZIP on the Ubuntu machine.
2. Open a terminal in the extracted project directory.
3. Build the image and run all currently available checks:

   ```bash
   bash run_linux_container.sh all
   ```

   The first run may take several minutes because Docker downloads Ubuntu and installs tools. It runs the sanity check, unit tests, threaded and asyncio smoke flows, and crash/restart recovery.

4. For individual checks, use one of:

   ```bash
   bash run_linux_container.sh syntax
   bash run_linux_container.sh sanity
   bash run_linux_container.sh tests
   bash run_linux_container.sh smoke
   bash run_linux_container.sh crash
   ```

5. Send the project owner the full terminal output, extracted project commit ID if available, and files created in `results/` and `logs/`.

## Host information still needs one short host-side check

The container reports its Ubuntu userspace and shared Linux kernel, but values such as host CPU, memory, Docker version, and host sysctls should be recorded on the Ubuntu host. The operator should run these on the host terminal (outside the container) and append the output to `docs/environment.md`:

```bash
date -Is
lsb_release -a
uname -a
docker version
docker compose version
nproc
free -h
ulimit -n
sysctl net.core.somaxconn net.ipv4.tcp_max_syn_backlog net.ipv4.tcp_syncookies net.ipv4.tcp_fin_timeout net.ipv4.ip_local_port_range net.ipv4.tcp_congestion_control
```

Do not run host-level qdisc changes from this guide. The container lab applies emulation only inside its own loopback namespace. If any measurement needs to describe host-wide sockets or host network settings, capture it separately on the Ubuntu host and label its scope.

## Evidence limits and safety

- Container smoke and crash tests are Linux-kernel tests in an isolated network namespace. Preserve the output and label it as containerized.
- Results still share the physical host's CPU, memory, disk, and kernel; they are not independent-machine exam-day capacity results.
- `tc netem` may fail if the host kernel lacks the `sch_netem` qdisc. Record the failure and stop; do not switch to host networking or privileged mode to bypass it.
- This setup is suitable for local development checks and a contained lab. Do not use it to send attack traffic to any external or campus system.
- The E1–E5 measured harness has run on the Ubuntu host and summaries are tracked in `results/processed/`. E6 heterogeneous path emulation and E7 security tests remain outstanding; this container workflow does not substitute for an approved isolated security lab or packet-level host evidence.

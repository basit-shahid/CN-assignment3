# Phase 0: Environment and repository setup

Completed: Git repository initialized on main; GitHub origin configured; .gitattributes and .gitignore added; project folders and starter README/config/environment notes created; Windows virtual environment reports Python 3.13.3. Initial skeleton commit: 05007c0.

Ubuntu check deferred until the test machine is available. A friend will run the commands below on Ubuntu and update docs/environment.md. Do not use Windows results as performance evidence.

python3 --version
uname -r
ss -s
nstat -az
sudo tc qdisc add dev lo root netem delay 10ms
sudo tc qdisc del dev lo root
tcpdump --version
ulimit -n
nproc
free -h

Record the date, machine details, outputs, and failures. Remove the test netem rule after checking.
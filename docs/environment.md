# Ubuntu test environment

Fill this file from the Ubuntu test machine. Do not use Windows values as performance results.

- Collection date/time:
- Machine model / VM or physical:
- Ubuntu version:
- Python version:
- Kernel (`uname -r`):
- CPU cores (`nproc`):
- Memory (`free -h`):
- File descriptor limit (`ulimit -n`):
- `ss -s` output:
- `nstat -az` output:
- `tcpdump --version`:
- Loopback `tc netem` add/remove check (include errors if any):

Commands to run:

```bash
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
```

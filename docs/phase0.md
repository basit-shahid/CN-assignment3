# Phase 0: Environment and repository setup

Completed: Git repository initialized on main; GitHub origin configured; .gitattributes and .gitignore added; project folders and starter README/config/environment notes created; Windows virtual environment reports Python 3.13.3. Initial skeleton commit: 05007c0.

The initial Ubuntu check was deferred until the test machine became available;
the documented Ubuntu-host results are now in `docs/environment.md`. The
separate Linux Mint development checks are labeled there and are not Ubuntu
performance evidence.

Record the date, machine details, outputs, and failures using the read-only
environment commands in `docs/linux-runbook.md`. Do not run qdisc changes from
this checklist. The optional loopback netem procedure is documented in the
runbook with a precondition to inspect the existing qdisc and only remove a
rule added successfully by that same run.

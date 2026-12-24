# National routing on the RobCore VM

> **Retired as the default approach (2026-10-26).** The application now calls
> [IGN directly from the user's device](routing-ign.md). No graph preparation,
> routing tunnel or VM routing container is needed. The former preparation job
> has been stopped and its temporary swap released; downloaded inputs are retained.
> `python scripts/provision-routing.py stop` disables further automatic activation
> and stops only app-owned routing containers. The instructions below describe
> the previous optional local experiment, not the current deployment.

The dedicated OSRM service covers metropolitan France + Corsica, which contains
all current Fuellytics stations. It uses the full Geofabrik France extract,
independently of the HTTP server, fuel importer and RobCore core services.

## Preparation and activation

Use Anaconda Fuellytics and the running clean VM:

```powershell
python scripts/provision-routing.py prepare
python scripts/provision-routing.py status
# After preparation succeeds:
python scripts/provision-routing.py start
# Alternatively wait for completion, then probe/activate automatically:
python scripts/provision-routing.py wait
```

The tool reuses RobCore's verified VM address, SSH identity and host key. It
installs only its app-owned scripts under `/srv/fuellytics-routing` and starts a
dedicated systemd preparation job. It never stops the VM or other services.

Preparation downloads the national PBF over HTTPS, verifies its checksum,
filters highways, ferries and turn restrictions with Osmium (preserving node
references/tags), then runs the OSRM car profile, MLD partition and customization.
The pinned image is v5.27.1. Checkpoints avoid repeating completed stages.

Reserve at least 40 GB free before the initial download, including temporary
swap and graph outputs. The initial national build on this 8 GB VM is I/O-bound
and can exceed one hour. It is independent of map requests and fuel refreshes;
the waiting tool observes the preparation job's three-hour deadline.

Containers use at most 2 CPU and 4 GB resident RAM. A dedicated 16 GB swap file
allows the national working set while retaining RobCore's memory headroom.
Swap is released only after serving/verification succeeds. An initial attempt
limited filtering to 2 GB and stopped at that limit; filtering now uses the
same 4 GB RAM policy as extraction. Extraction also exceeded an initial 10 GB
combined memory/swap limit; preparation now allows 20 GB combined. Failed jobs remain unactivated and
retain resumable inputs.

This is an initial-install/resume script. Future map updates must be built in
a separate versioned data directory, then switch the runtime mount after
verification; never overwrite files mapped by a live routing engine.

## Runtime and private connection

The separate compose project binds only guest loopback **55000**, with a
read-only filesystem and graph, dropped capabilities, two CPU and 3 GB RAM.
OSRM's `--mmap` maps the national data rather than loading it into private RAM.
Request-level logs are suppressed to avoid logging coordinates.

`start` verifies actual return trips in Ventabren, Paris, Lille, Brest, Biarritz,
Strasbourg, Lyon, Bastia and Ajaccio, plus cross-country Paris–Marseille and
Brest–Strasbourg journeys. Only after those checks does it publish
`.private/robcore.routing.json`. `benchmarks/osrm-france.json` records results,
latencies, image digest, source checksum and preparation date.

The normal `scripts/robcore-db.py run -- …` wrapper reads that handoff and opens
a second private SSH tunnel beside PostgreSQL. It injects `ROUTING_OSRM_URL`
and `ROUTING_SELF_HOSTED=1`; restart the web wrapper after activation. The
calculator uses Fuellytics' own engine, without sending departures to a public
service. External providers still need the separate consent checkbox.
No DB migration or production credential change is required.

`GET /trips/config` then exposes `enabled: true`, `provider: osrm`,
`self_hosted: true`. Results contain road distance and estimated driving time,
without live traffic. A failure falls back clearly to straight-line distances
for the whole comparison. Routes are cached in memory for five minutes.
Waypoints must snap to a car-accessible road within 300 m; positions outside the
graph cannot silently snap many kilometers away and produce a false saving.

Rollback: stop only the routing compose project, rename/remove its local private
handoff, and restart the web wrapper. PostgreSQL handoffs, prices and the
straight-line fallback remain usable.

Primary sources: [OSRM](https://github.com/Project-OSRM/osrm-backend),
[Geofabrik France](https://download.geofabrik.de/europe/france.html),
[Osmium filtering](https://docs.osmcode.org/osmium/latest/osmium-tags-filter.html).

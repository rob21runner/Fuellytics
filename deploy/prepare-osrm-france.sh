#!/usr/bin/env bash
# Run on the verified RobCore VM; independent of Fuellytics HTTP/price imports.
set -euo pipefail
ROOT=/srv/fuellytics-routing
DATA="$ROOT/data"
IMAGE=ghcr.io/project-osrm/osrm-backend:v5.27.1
mkdir -p "$DATA"
exec 9>"$ROOT/prepare.lock"
flock -n 9 || exit 0
stage() { printf '%s %s\n' "$(date --iso-8601=seconds)" "$*"; }
free_kb=$(df -Pk "$ROOT" | awk 'NR==2 {print $4}')
required_kb=40000000
if [ -f "$DATA/france-latest.osm.pbf" ]; then required_kb=34000000; fi
if [ -f "$ROOT/build.swap" ]; then required_kb=12000000; fi
if [ "$free_kb" -lt "$required_kb" ]; then stage "Insufficient free disk: need $required_kb KB for remaining stages"; exit 1; fi
stage 'Pulling pinned OSRM image'
docker pull "$IMAGE"
stage 'Downloading France metropolitan + Corsica extract and checksum'
if [ ! -f "$DATA/france-latest.osm.pbf" ]; then
    curl --fail --location --retry 3 --connect-timeout 15 --max-time 7200 --output "$DATA/france-latest.osm.pbf.part" https://download.geofabrik.de/europe/france-latest.osm.pbf
    curl --fail --location --retry 3 --connect-timeout 15 --max-time 120 --output "$DATA/france-latest.osm.pbf.md5" https://download.geofabrik.de/europe/france-latest.osm.pbf.md5
    expected=$(awk '{print $1}' "$DATA/france-latest.osm.pbf.md5")
    actual=$(md5sum "$DATA/france-latest.osm.pbf.part" | awk '{print $1}')
    [ "$expected" = "$actual" ] || { stage 'Checksum mismatch'; exit 1; }
    mv "$DATA/france-latest.osm.pbf.part" "$DATA/france-latest.osm.pbf"
fi
# Bounded container RAM and dedicated swap protect existing RobCore services.
SWAP="$ROOT/build.swap"
if [ -f "$SWAP" ] && [ "$(stat -c %s "$SWAP")" -lt 17179869184 ]; then
    if swapon --show=NAME --noheadings | grep -Fxq "$SWAP"; then swapoff "$SWAP"; fi
    fallocate -l 16G "$SWAP"
    chmod 600 "$SWAP"
    mkswap "$SWAP"
fi
if ! swapon --show=NAME --noheadings | grep -Fxq "$SWAP"; then
    if [ ! -f "$SWAP" ]; then fallocate -l 16G "$SWAP"; chmod 600 "$SWAP"; mkswap "$SWAP"; fi
    swapon "$SWAP"
fi
if [ ! -f "$DATA/france-roads.osm.pbf" ]; then
    stage 'Filtering road, ferry and turn-restriction objects; preserving referenced nodes'
    docker run --rm --name fuellytics-osmium --cpus=2 --memory=4g --memory-swap=20g -e DEBIAN_FRONTEND=noninteractive -v "$DATA:/data" python:3.12-slim sh -c \
      'apt-get update -qq && apt-get install -y --no-install-recommends osmium-tool >/dev/null && osmium tags-filter /data/france-latest.osm.pbf w/highway w/route=ferry r/type=restriction r/route=ferry --overwrite -o /data/france-roads.part.osm.pbf && mv /data/france-roads.part.osm.pbf /data/france-roads.osm.pbf'
fi
stage 'Extracting road graph (2 CPU, 4 GB RAM, at most 16 GB extra swap)'
if [ ! -f "$DATA/extract.done" ]; then
    docker run --rm --name fuellytics-osrm-extract --cpus=2 --memory=4g --memory-swap=20g -v "$DATA:/data" "$IMAGE" osrm-extract --threads 2 -p /opt/car.lua /data/france-roads.osm.pbf
    touch "$DATA/extract.done"
fi
if [ ! -f "$DATA/partition.done" ]; then
    stage 'Partitioning national graph'
    docker run --rm --name fuellytics-osrm-partition --cpus=2 --memory=4g --memory-swap=20g -v "$DATA:/data" "$IMAGE" osrm-partition --threads 2 /data/france-roads.osrm
    touch "$DATA/partition.done"
fi
if [ ! -f "$DATA/customize.done" ]; then
    stage 'Customizing national car graph'
    docker run --rm --name fuellytics-osrm-customize --cpus=2 --memory=4g --memory-swap=20g -v "$DATA:/data" "$IMAGE" osrm-customize --threads 2 /data/france-roads.osrm
    touch "$DATA/customize.done"
fi
stage 'National graph ready'
docker image inspect "$IMAGE" --format '{{index .RepoDigests 0}}' > "$ROOT/image-digest.txt"
date --iso-8601=seconds > "$DATA/ready"

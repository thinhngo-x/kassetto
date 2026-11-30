#!/bin/sh
# Regenerates docs/screenshots/*.webp: a throwaway demo install (compose.yml), made-up listening (seed.py), pictures
# (shoot.js), then everything removed. Needs Docker and YouTube Music to be reachable; takes a few minutes.
#   tools/screenshots/run.sh
# PUID / PGID (default: you) own the written files. Songs and search results come from YouTube Music, so
# the pictures change a little each time; look at them before committing.
set -eu
cd "$(dirname "$0")"
export PUID="${PUID:-$(id -u)}" PGID="${PGID:-$(id -g)}"
dc="docker compose -f compose.yml"
trap '$dc --profile shoot down --remove-orphans >/dev/null 2>&1 || true' EXIT

$dc up -d --build --wait kassetto
$dc exec -T kassetto python - < seed.py
$dc --profile shoot run --rm shoot
ls -l ../../docs/screenshots

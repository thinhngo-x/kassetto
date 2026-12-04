#!/bin/sh
# The databases of released versions, for tests/unit/test_upgrade.py: each release's image sets up an empty data
# folder as it did at startup (init_old.py) and stores made-up listening through its own code (fill_old.py); the
# result is dumped as SQL to tests/fixtures/upgrade/<version>.sql. Needs Docker and python3; run from anywhere.
# Run it once per release that changes the database (add the version below) and commit the new .sql file.
set -eu
here=$(cd "$(dirname "$0")" && pwd)
out="$here/../../tests/fixtures/upgrade"
work=$(mktemp -d)
mkdir -p "$out"
cp "$here/people-madeup.json" "$out/people-madeup.json"
for v in "$@"; do
  mkdir -p "$work/$v"
  cp "$here/people-madeup.json" "$work/$v/people.json"
  for step in init_old fill_old; do
    docker run --rm -u "$(id -u):$(id -g)" --network none -v "$work/$v:/data" -v "$here/$step.py:/$step.py:ro" \
      -e KASSETTO_DB=/data/kassetto.db -e KASSETTO_PEOPLE=/data/people.json \
      --entrypoint python "ghcr.io/thinhngo-x/kassetto:$v" "/$step.py"
  done
  python3 "$here/dump.py" "$work/$v/kassetto.db" "$out/v$v.sql"
done
echo "fixtures in $out (temporary files left in $work)"

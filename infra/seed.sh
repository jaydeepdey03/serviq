#!/usr/bin/env sh
# Loads sample policies into a running compose stack, then prints how to add staff.
set -eu
docker compose run --rm backend python -m app.cli ingest data/sample_policies
echo "Create a staff account (password is prompted, never passed on the command line):"
echo "  docker compose run --rm backend python -m app.cli create-user agent@example.com --role agent"

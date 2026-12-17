#!/bin/sh
# One command: build the Sinclair demo database and print its https link.
#   DEMO_PASSWORD='choose-one' sh deploy.sh
# Safe to re-run: it rebuilds the demo database from scratch.
set -e
cd "$(dirname "$0")"
[ -n "$DEMO_PASSWORD" ] || { echo "Set DEMO_PASSWORD first: DEMO_PASSWORD='...' sh deploy.sh"; exit 1; }
export DEMO_PASSWORD
git pull -q --ff-only || true   # this kit lives in the repo it deploys
echo "1/5 database server"; docker compose up -d db; sleep 8
docker compose stop odoo >/dev/null 2>&1 || true
docker compose exec -T db psql -U odoo -d postgres -qc "DROP DATABASE IF EXISTS sinclair_demo"
RUN="docker compose run --rm -T odoo odoo -d sinclair_demo --stop-after-init --log-level=warn"
SHELL_="docker compose run --rm -T odoo odoo shell -d sinclair_demo --log-level=warn"
echo "2/5 base install";            $RUN -i base --without-demo=True
echo "3/5 company + modules";       echo "exec(open('/kit/company.py').read()); env.cr.commit()" | $SHELL_
                                    $RUN -i l10n_ae,sinclaire_base,c2p_property_lease,c2p_ceo_command_center,sinclaire_workspace
echo "4/5 users, sample portfolio, demo records"
echo "exec(open('/kit/setup_demo.py').read()); env.cr.commit()" | $SHELL_
echo "exec(open('/kit/stage_demo.py').read()); env.cr.commit()" | $SHELL_
echo "5/5 starting Odoo and the https link"; docker compose up -d odoo tunnel
for i in $(seq 1 30); do URL=$(docker compose logs tunnel 2>/dev/null | grep -o 'https://[a-z0-9-]*\.trycloudflare\.com' | tail -1); [ -n "$URL" ] && break; sleep 2; done
echo; echo "Demo is up:  ${URL:-(tunnel link not found yet: run 'docker compose logs tunnel')}"
echo "Logins: bd, finance, ceo, admin.pm, leasing, leasing.manager, accounts, admin   (password: the DEMO_PASSWORD you chose)"

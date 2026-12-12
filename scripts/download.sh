#!/usr/bin/env bash
# Fetch the last 420 days of 15 minute bid and ask prices for the three indexes with dukascopy-node.
# Same options as the downloads already run by hand. The files land in ./data.
set -euo pipefail
mkdir -p data
cd data
FROM=$(date -u -d "420 days ago" +%F)
TO=$(date -u -d "tomorrow" +%F)
declare -A MARKETS=( [US500]=usa500idxusd [NAS100]=usatechidxusd [US30]=usa30idxusd )
for NAME in US500 NAS100 US30; do
  for SIDE in bid ask; do
    npx --yes dukascopy-node@1.52.0 -i "${MARKETS[$NAME]}" -from "$FROM" -to "$TO" -t m15 -p "$SIDE" -v -f csv -dir . -fn "${NAME}_M15_${SIDE}" -ch -r 3
    test -s "${NAME}_M15_${SIDE}.csv" || { echo "No data came back for ${NAME} ${SIDE}"; exit 1; }
    echo "${NAME} ${SIDE}: $(wc -l < "${NAME}_M15_${SIDE}.csv") rows"
  done
done

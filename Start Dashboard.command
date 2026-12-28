#!/bin/sh
cd "$(dirname "$0")" || exit 1
if [ -x .web-env/bin/python ]; then
    .web-env/bin/python -m backend.tracking_service --trusted-lan && exit 0
else
    echo "Complete First launch in backend/tracking_service/README.md to create .web-env."
fi
printf 'Press Return to close.'
read -r answer

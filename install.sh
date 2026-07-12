#!/usr/bin/env bash
set -euo pipefail
STAGE="$1"
mkdir -p "$STAGE/usr/bin" "$STAGE/usr/share/alinix-jinstaller" "$STAGE/usr/share/applications"
cp jinstaller.py "$STAGE/usr/bin/jinstaller"
chmod 755 "$STAGE/usr/bin/jinstaller"
cp com.alinix.jinstaller.desktop "$STAGE/usr/share/applications/"
if [ -f alinix_logo.jpg ]; then
    cp alinix_logo.jpg "$STAGE/usr/share/alinix-jinstaller/"
fi
if [ -d ubiquity-fork ]; then
    cp -r ubiquity-fork "$STAGE/usr/share/alinix-jinstaller/"
fi

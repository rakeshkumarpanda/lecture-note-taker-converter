#!/bin/bash
# Double-click this file on a Mac to build the installer.
cd "$(dirname "$0")/.."
bash scripts/build-installer.sh
echo
read -n 1 -s -r -p "Press any key to close this window."

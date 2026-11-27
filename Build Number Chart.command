#!/bin/bash
# Double-click to build Number Chart.app and Number Chart.dmg into the dist folder.
cd "$(dirname "$0")"
echo "Building Number Chart for this Mac. First build takes 5-10 minutes (downloads)."
if bash macos/build_dmg.sh; then
  echo; echo "Done! Opening the dist folder…"; open dist
else
  echo; echo "Build failed. The log is in dist/build.log."
fi
echo; read -n 1 -s -r -p "Press any key to close this window."

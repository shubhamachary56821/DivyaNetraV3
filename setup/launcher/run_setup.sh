#!/usr/bin/env bash
# Runs setup and keeps the terminal open afterwards.
HERE=$(cd "$(dirname "$(readlink -f "${BASH_SOURCE[0]}")")" && pwd)
"$HERE/../divyanetra-setup.sh"
rc=$?
echo
read -r -p "Finished (exit code $rc). Press Enter to close. " _
exit "$rc"

#!/usr/bin/env bash
# Print the version of the one gain-core wheel in a directory. With
# --sha, print the gain commit of that version instead.
#
# Usage: gain_wheel_version.sh [--sha] <dir>
#
# The `Conda packages` stage of the root Jenkinsfile runs the script on
# dist/gain/ (gpf#1589). A wheel name has the form
# gain_core-<version>-py3-none-any.whl, and a gain master wheel has a
# version such as 2026.11.2.post1.dev39+g58c5f6797.d20261208. The
# commit is the part after "+g", without the ".d<date>" part.
#
# The script fails when <dir> holds no gain-core wheel or more than
# one, or when the version has no "+g<sha>" part.
set -euo pipefail

usage() {
    echo "usage: gain_wheel_version.sh [--sha] <dir>" >&2
    exit 2
}

print_sha=false
if [ "${1:-}" = "--sha" ]; then
    print_sha=true
    shift
fi
[ $# -eq 1 ] || usage
dir=$1

shopt -s nullglob
wheels=("$dir"/gain_core-*.whl)
if [ ${#wheels[@]} -ne 1 ]; then
    echo "gain_wheel_version.sh: expected one gain_core-*.whl in" \
         "$dir, found ${#wheels[@]}" >&2
    exit 1
fi

name=$(basename "${wheels[0]}" .whl)
name=${name#gain_core-}
version=${name%%-*}

if [[ ! "$version" =~ \+g([0-9a-f]+)(\.d[0-9]+)?$ ]]; then
    echo "gain_wheel_version.sh: version $version of ${wheels[0]}" \
         "has no +g<sha> part" >&2
    exit 1
fi

if $print_sha; then
    echo "${BASH_REMATCH[1]}"
else
    echo "$version"
fi

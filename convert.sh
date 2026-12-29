#!/usr/bin/env bash
# Mac and Linux: converts the PDFs or folders given to it. The first run also installs what is needed.
here="$(cd "$(dirname "$0")" && pwd)"
app="$here/.venv/bin/rpg2epub"

if [ $# -eq 0 ]; then
    echo "Nothing to convert. Type:  bash  then a space, drag this file in, then drag in a PDF or a folder of PDFs."
    exit 1
fi

# Also set up again if the folder was moved, which breaks the installed copy.
if ! "$app" --help >/dev/null 2>&1; then
    python=""
    for name in python3 python3.14 python3.13 python3.12 python3.11; do
        if "$name" -c 'import sys; sys.exit(sys.version_info < (3, 11))' >/dev/null 2>&1; then python="$name"; break; fi
    done
    if [ -z "$python" ]; then
        echo "Python 3.11 or newer is needed. Get it from https://www.python.org/downloads/ and run this again."
        exit 1
    fi
    echo "Setting up. This happens once and takes a minute or two..."
    if ! "$python" -m venv --clear "$here/.venv"; then
        echo "Setup failed. On Ubuntu or Debian, run:  sudo apt install python3-venv  and try again."
        exit 1
    fi
    if ! "$here/.venv/bin/python" -m pip install --quiet --disable-pip-version-check -e "$here"; then
        echo "Setup failed. Check that you are connected to the internet and try again."
        exit 1
    fi
fi

"$app" -o "$here/epubs" "$@"

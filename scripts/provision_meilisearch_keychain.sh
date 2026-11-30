#!/bin/bash
# File: scripts/provision_meilisearch_keychain.sh
# Description: Generate and store a fresh MyRAGDB Meilisearch key in the macOS login Keychain.
# Author: Libor Ballaty <libor@arionetworks.com>
# Created: 2026-11-30

set -euo pipefail

SERVICE="com.arionetworks.myragdb.meilisearch.master-key"
ACCOUNT="${USER:?USER must be set to provision the MyRAGDB Keychain item}"

if ! command -v security >/dev/null 2>&1 || ! command -v openssl >/dev/null 2>&1 || ! command -v expect >/dev/null 2>&1; then
    echo "Required macOS Keychain, OpenSSL, or Expect command is unavailable." >&2
    exit 1
fi

if security find-generic-password -a "$ACCOUNT" -s "$SERVICE" >/dev/null 2>&1; then
    echo "A MyRAGDB Meilisearch Keychain item already exists; refusing to replace it." >&2
    exit 1
fi

new_key="$(openssl rand -base64 48)"
if [ -z "$new_key" ]; then
    echo "Could not generate a new MyRAGDB Meilisearch key." >&2
    exit 1
fi

if MYRAGDB_NEW_KEY="$new_key" expect <<'EXPECT'
log_user 0
set timeout 15
spawn /usr/bin/security add-generic-password -a $env(USER) -s com.arionetworks.myragdb.meilisearch.master-key -T /usr/bin/security -w
expect {
    -re {(?i)password.*:} {
        send -- "$env(MYRAGDB_NEW_KEY)\r"
        expect eof
    }
    timeout {
        exit 2
    }
    eof {
        exit 3
    }
}
set outcome [wait]
if {[lindex $outcome 3] != 0} {
    exit 4
}
EXPECT
then
    unset new_key
    echo "Created a fresh MyRAGDB Meilisearch key in the default Keychain. The key was not displayed."
else
    result=$?
    unset new_key
    echo "Could not store a new MyRAGDB Meilisearch key in the default Keychain (provisioning status $result)." >&2
    exit 1
fi

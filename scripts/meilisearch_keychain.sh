#!/bin/bash
# File: scripts/meilisearch_keychain.sh
# Description: Read MyRAGDB's Meilisearch key from the macOS login Keychain.
# Author: Libor Ballaty <libor@arionetworks.com>
# Created: 2026-11-30

myragdb_read_meilisearch_key() {
    local account service key
    account="${USER:?USER must be set to read the MyRAGDB Keychain item}"
    service="com.arionetworks.myragdb.meilisearch.master-key"

    if ! command -v security >/dev/null 2>&1; then
        echo "macOS Keychain access is unavailable; cannot read the MyRAGDB Meilisearch key." >&2
        return 1
    fi

    if ! key="$(security find-generic-password -a "$account" -s "$service" -w 2>/dev/null)" || [ -z "$key" ]; then
        echo "MyRAGDB's Meilisearch key is missing from the login Keychain (service: $service)." >&2
        return 1
    fi

    printf '%s' "$key"
}

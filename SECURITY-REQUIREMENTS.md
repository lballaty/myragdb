# Security and assurance requirements

**File:** /Users/liborballaty/LocalProjects/GitHubProjectsDocuments/myragdb/SECURITY-REQUIREMENTS.md
**Description:** Repository-owned security requirements and evidence obligations
**Author:** Libor Ballaty (user mandate), recorded by Codex
**Created:** 2026-09-08

## Audit location and scope — 8 September 2026

**Repository root:** `/Users/liborballaty/LocalProjects/GitHubProjectsDocuments/myragdb/`

**Security owner:** `/Users/liborballaty/LocalProjects/GitHubProjectsDocuments/myragdb/SECURITY-REQUIREMENTS.md`

Selected inspected source/contract files (not a whole-repository coverage claim):

- [/Users/liborballaty/LocalProjects/GitHubProjectsDocuments/myragdb/src/myragdb/api/models.py](/Users/liborballaty/LocalProjects/GitHubProjectsDocuments/myragdb/src/myragdb/api/models.py)
- [/Users/liborballaty/LocalProjects/GitHubProjectsDocuments/myragdb/src/myragdb/api/server.py](/Users/liborballaty/LocalProjects/GitHubProjectsDocuments/myragdb/src/myragdb/api/server.py)
- [/Users/liborballaty/LocalProjects/GitHubProjectsDocuments/aidevops/server/modules/knowledge/router.js](/Users/liborballaty/LocalProjects/GitHubProjectsDocuments/aidevops/server/modules/knowledge/router.js)
- [/Users/liborballaty/LocalProjects/GitHubProjectsDocuments/aidevops/server/modules/knowledge/indexer.js](/Users/liborballaty/LocalProjects/GitHubProjectsDocuments/aidevops/server/modules/knowledge/indexer.js)

Static review compared search fields, reindex scope, authentication assumptions and accepted-versus-completed/error semantics. Earlier read-only health sampling showed a healthy service after startup; it did not verify actual search content, indexing completion or data isolation. A separate synthetic consumer retrieval-mapping diagnostic used an upstream-shaped fixture without calling MyRAGDB. No provider suite or full MyRAGDB security audit was performed.

Contract audit: [/Users/liborballaty/LocalProjects/GitHubProjectsDocuments/aidevops/design/DEPENDENCY-CONTRACT-AUDIT-2026-09-08.md](/Users/liborballaty/LocalProjects/GitHubProjectsDocuments/aidevops/design/DEPENDENCY-CONTRACT-AUDIT-2026-09-08.md)

Earlier deep audit: [/Users/liborballaty/LocalProjects/GitHubProjectsDocuments/aidevops/design/DEEP-CODE-STATUS-AUDIT-2026-09-08.md](/Users/liborballaty/LocalProjects/GitHubProjectsDocuments/aidevops/design/DEEP-CODE-STATUS-AUDIT-2026-09-08.md)

Full audit scope/location map: [/Users/liborballaty/LocalProjects/GitHubProjectsDocuments/aidevops/design/AUDIT-SCOPE-AND-LOCATION-MAP-2026-09-08.md](/Users/liborballaty/LocalProjects/GitHubProjectsDocuments/aidevops/design/AUDIT-SCOPE-AND-LOCATION-MAP-2026-09-08.md)


These paths identify this local checkout. Concurrent source changes and different deployed versions require revalidation. The security mandate below states required future acceptance; it does not expand the historical audit coverage.

**Mandate SEC-2026-09-08 — user direction, adopted 8 September 2026.** This repository must meet the most stringent applicable data, AI, personal-data and government-security controls for each supported deployment. The target is broad USA, UK and EU coverage through a common baseline plus jurisdiction, agency, sector and classification overlays. Applicability and conflicting obligations must be resolved for the actual deployment; this is not a claim of universal compliance, certification, accreditation or completed implementation. Classified processing is not authorized by this mandate.

The repository owns its requirements, enforcement and evidence. Before protected use, record the deployment owner, principals and tenants/products, data classes and purposes, jurisdictions, agency/sector profile, hosting and processors, applicable obligations, control mapping and required approvals. An unresolved material requirement blocks that protected capability. Exceptional risk decisions must be explicit, scoped, time-bound and reviewed; they cannot waive law, an agency condition or a stricter existing rule.

The baseline requires:

- Classification, purpose limitation and minimization from ingestion through derived data; explicit residency, transfers, retention, deletion, logs and backup handling. Deletion must address caches, exports, derivatives and restored backups with applicable preservation duties recorded.
- Authenticated human and service principals, least privilege, tenant/product isolation, revocation, protected secrets and managed keys. A network location, shared header or model instruction is not an authorization boundary.
- Controls outside the model for prompt injection, poisoned retrieval, output handling, tool authority and egress. Untrusted content cannot grant permissions; protected actions fail closed when identity, policy or required dependencies cannot be verified.
- Pinned and evidenced dependencies, including enhanced source variants; provenance, integrity and vulnerability handling. Security and adverse-path tests must prove the deployed configuration, isolation, revocation, deletion and dependency failures.
- A maintained control/evidence register with owner, applicability, implementation status, tested revision/configuration, result and gaps; incident response, recovery and restore evidence. Documentation or a passing health check is not proof of these controls.

The [AIDevOps platform security requirements](../aidevops/design/SECURITY-AND-ASSURANCE-REQUIREMENTS.md) provide integration context only. They are not a runtime dependency or a substitute for this repository's own requirements. Existing defects and missing evidence remain open until independently verified; adoption of this document closes none of them.

## MyRAGDB responsibilities and open evidence

MyRAGDB owns access control over source repositories and directories, ingestion, search results and citations, embeddings, Meilisearch/ChromaDB stores, exports and any configured model/provider egress. Preserve data classification and principal/tenant scope in all derivatives; enforce retrieval authorization before results reach a model or caller. Reindexing must neither broaden the requested scope nor erase access boundaries. Define source identity, provenance, poisoning defenses, freshness and deletion propagation across both indexes and backups.

The reviewed `/search/hybrid` and `/reindex` interfaces have no route authentication dependency; registering separate authentication routes does not prove those interfaces protected. Their public or sensitive use requires enforced principal/service authorization and deployment-specific evidence. Preserve documented response fields (`snippet`, `file_path`) and explicit accepted/running/completed/failed semantics; a started background index is not a completed security or freshness check. AIDevOps consumer mapping and lifecycle defects are separate open integration gaps, not reasons to weaken the provider contract.

Required evidence includes cross-tenant/source denial, revoked source access, poisoned-document and prompt-injection handling, bounded query/ingest resources, unauthorized reindex rejection, backend failure, cache/index deletion and restore behavior. Provider credentials, raw queries and retrieved personal data must not enter diagnostic logs without an approved purpose and minimization policy. No claim is made that these controls are implemented or tested today.

Interface ownership remains in [API models](src/myragdb/api/models.py), [API implementation](src/myragdb/api/server.py) and [system architecture](docs/myragdb-SYSTEM_ARCHITECTURE.md); reconcile these surfaces when implementing the requirements.

# Security Architecture — Google Cloud

> **Document**: 07_security.md
> **Purpose**: Multi-layered security architecture covering IAM, network design, encryption, secrets management, and audit logging.

---

## A. IAM Hierarchy

```mermaid
flowchart TB
    subgraph Org["Organization"]
        ORG_POL[Organization Policies\nDomain restriction\nTrusted images\nLocation restrictions]
    end

    subgraph Folders["Folders"]
        F_SEC[Folder: Security]\n
        F_DATA[Folder: Data Platform\n]
        F_NET[Folder: Networking\n]
    end

    subgraph Projects["Projects"]
        P_SEC[Project: Security-Central\nKMS, Secret Manager, DLP]\n
        P_NET[Project: Shared-Networking\nVPC, Cloud NAT, Interconnect]\n
        P_DEV[Project: Data-Dev\nNon-prod resources]\n
        P_STG[Project: Data-Staging\nPre-prod resources]\n
        P_PROD[Project: Data-Prod\nProduction resources]\n
        P_MON[Project: Monitoring-Logs\nAudit logs, Metrics]\n
    end

    subgraph Roles["Key IAM Roles"]
        R_ADMIN[roles/Admin\nOrg admins only]
        R_SA[roles/iam.serviceAccountAdmin\nPlatform team]
        R_DATA[roles/bigquery.admin\ndataplatform-admin@]
        R_SEC[roles/security.admin\nsecurity-team@]
        R_MON[roles/monitoring.admin\nsre-team@]
        R_BI[roles/bigquery.dataViewer\nanalyst-group@]
    end

    Org --> F_SEC
    Org --> F_DATA
    Org --> F_NET

    F_SEC --> P_SEC
    F_NET --> P_NET
    F_DATA --> P_DEV
    F_DATA --> P_STG
    F_DATA --> P_PROD
    F_DATA --> P_MON

    P_SEC --> R_SEC
    P_NET --> R_ADMIN
    P_PROD --> R_DATA
    P_PROD --> R_SA
    P_PROD --> R_MON
    P_PROD --> R_BI

    style Org fill:#fce4ec,color:#000,stroke:#b71c1c
    style Folders fill:#f5f5f5,color:#000,stroke:#666
    style Projects fill:#e3f2fd,color:#000,stroke:#1a73e8
    style Roles fill:#e8f5e9,color:#000,stroke:#34a853
```

### IAM — Principle of Least Privilege

| Identity | Scope | Roles | Justification |
|----------|-------|-------|---------------|
| **security-team@** | Organization | `roles/securityadmin`, `roles/orgpolicy.policyAdmin` | Central security team manages org policies |
| **dataplatform-admin@** | Data-* projects | `roles/editor` (project level) | Platform engineering team |
| **analyst-group@** | BigQuery datasets | `roles/bigquery.dataViewer`, `roles/bigquery.jobUser` | Read-only: run queries, see results |
| **pipeline-sa@** | Data-Prod | `roles/bigquery.dataEditor`, `roles/storage.objectAdmin` | Service account for Dataflow pipelines |
| **ingest-sa@** | Data-Prod | `roles/pubsub.subscriber`, `roles/storage.objectCreator` | Only push to Pub/Sub and write to raw bucket |
| **sre-team@** | Monitoring-Logs | `roles/monitoring.admin`, `roles/logging.admin` | Incident response and observability |

---

## B. Network Architecture

```mermaid
flowchart TB
    subgraph OnPrem["On-Premises"]
        DC[Data Center\n10.0.0.0/8]
    end

    subgraph VPC_Shared["Shared VPC (Host Project)"]
        subgraph Subnets["Subnets"]
            PRIVATE["Private Subnet\n10.10.0.0/20\nPrivate Google Access: Enabled"]
            PROXY["Proxy-Only Subnet\n10.10.16.0/20\nFor Envoy / Internal LB"]
            PSC["PSC Subnet\n10.10.32.0/24\nPrivate Service Connect"]
        end

        subgraph GCP_Services["GCP Services"]
            GCE[Compute Engine\nDataflow, Dataproc]
            GKE[GKE Clusters]
            CLOUD_SQL[Cloud SQL / AlloyDB]
            BQ_NET[BigQuery\nVia Private Access]
            GCS_NET[Cloud Storage\nVia Private Access]
            PS_NET[Pub/Sub\nVia Private Access]
        end

        FW[Cloud Firewall\nIngress: 10.0.0.0/8, 35.199.0.0/16\nEgress: All denied,\nExcept googleapis.com:443]
        NAT[Cloud NAT\nFor internet-based dependencies]
    end

    subgraph VPC_Service_Controls["VPC Service Controls"]
        PERIMETER[Perimeter:\ndata-platform-prod]
        P_BQ[BigQuery]
        P_GCS[GCS]
        P_PS[Pub/Sub]
        P_DF[Dataflow]
    end

    OnPrem -->|"Cloud VPN\n10 Gbps IPSec"| PRIVATE
    PRIVATE --> FW
    FW --> GCE
    FW --> GKE
    GCE --> NAT
    GKE --> NAT

    PRIVATE -.->|Private Google Access| BQ_NET
    PRIVATE -.->|Private Google Access| GCS_NET
    PRIVATE -.->|Private Google Access| PS_NET

    VPC_Service_Controls -.->|Data exfiltration prevention| P_BQ
    VPC_Service_Controls -.->|Data exfiltration prevention| P_GCS
    VPC_Service_Controls -.->|Data exfiltration prevention| P_PS
    VPC_Service_Controls -.->|Data exfiltration prevention| P_DF

    style OnPrem fill:#f5f5f5,color:#000,stroke:#666
    style VPC_Shared fill:#e8f0fe,color:#000,stroke:#1a73e8
    style Subnets fill:#e3f2fd,color:#000,stroke:#0d47a1
    style GCP_Services fill:#fff3e0,color:#000,stroke:#e65100
    style VPC_Service_Controls fill:#fce4ec,color:#000,stroke:#c62828
```

### Network Security Controls

| Control | Implementation | Rationale |
|---------|---------------|-----------|
| **Shared VPC** | Host project with subnets | Centralized network management; service projects attach without owning networking |
| **Private Google Access** | Enabled on all subnets | GCP services accessed via internal IP — no internet egress |
| **Cloud NAT** | Regional NAT gateway | Outbound internet for updates, Docker images; no inbound exposure |
| **VPC Service Controls** | Perimeter around data projects | Prevents data exfiltration — services inside perimeter deny data movement outside |
| **Cloud Firewall** | Least-privilege rules | Default deny egress; allow only googleapis.com:443 for GCP API access |
| **Private Service Connect** | PSC subnet | Internal access to managed services without public IPs |
| **TLS everywhere** | TLS 1.3 enforced | All inter-service communication encrypted |

---

## C. Encryption at Rest and in Transit

```mermaid
flowchart TB
    subgraph AtRest["Encryption at Rest"]
        KMS_CMEK[Cloud KMS\nCMEK Keys]
        subgraph KeyHierarchy["Key Hierarchy"]
            KEK[Key Encryption Key\nCMEK - Software/Hardware HSM]
            DEK[Data Encryption Key\nPer object / table]
            KEK -->|Wraps/Unwraps| DEK
        end
        subgraph Services["Services"]
            GCS_ENC[GCS\nCMEK per bucket]
            BQ_ENC[BigQuery\nCMEK per dataset]
            PS_ENC[Pub/Sub\nCMEK per topic]
            DISK_ENC[Persistent Disk\nCMEK per disk]
        end
        KMS_CMEK --> KEK
        DEK --> Services
    end

    subgraph InTransit["Encryption in Transit"]
        TLS[TLS 1.3\nAll external APIs]
        GRPC[gRPC with TLS\nService-to-service]
        VPN[Cloud VPN\nIPSec with AES-256]
        ALTS[ALTS\nInternal GCP traffic]
    end

    subgraph KeyMgmt["Key Management"]
        ROTATION[Automatic Rotation\nEvery 90 days]
        ACCESS_IAM[IAM on KMS\nroles/cloudkms.cryptoKeyEncrypterDecrypter]
        AUDIT_KMS[Audit Logs\nEvery key use logged]
    end

    ROTATION --> KMS_CMEK
    ACCESS_IAM --> KMS_CMEK
    AUDIT_KMS --> KMS_CMEK

    style AtRest fill:#e3f2fd,color:#000,stroke:#1a73e8
    style InTransit fill:#e8f5e9,color:#000,stroke:#34a853
    style KeyMgmt fill:#fff3e0,color:#000,stroke:#fbbc04
```

### Encryption Decision Matrix

| Resource | Encryption Type | Key Management | Key Rotation |
|----------|----------------|----------------|--------------|
| **Cloud Storage** | CMEK (bucket-level) | Cloud KMS | 90 days (automatic) |
| **BigQuery** | CMEK (dataset-level) | Cloud KMS | 90 days (automatic) |
| **Pub/Sub** | CMEK (topic-level) | Cloud KMS | 90 days (automatic) |
| **Persistent Disk** | CMEK (disk-level) | Cloud KMS | 90 days (automatic) |
| **Cloud SQL** | CMEK (instance-level) | Cloud KMS | 90 days (automatic) |
| **Secret Manager** | CMEK (automatic) | Cloud KMS | 90 days (automatic) |
| **In transit (external)** | TLS 1.3 | Google-managed certs | 90 days (automatic) |
| **In transit (internal)** | ALTS | Google-internal | Automatic |

---

## D. Secret Manager Workflow

```mermaid
flowchart LR
    subgraph SecretSources["Secret Sources"]
        CI[CI/CD Pipeline\nGitHub Actions OIDC]
        ADMIN[Security Team\nManual rotation]
        AUTO[Automatic\nRotation Scheduler]
    end

    subgraph SecretManager["Secret Manager"]
        SM_API[Secret Manager API]
        SECRETS["Secrets:\n- db-password\n- api-key\n- jwt-secret\n- dataflow-sa-key\n- registry-token"]
        VERSIONS["Versioning:\nv1 (active)\nv2 (enabled)\nv3 (disabled)\nv4 (destroyed)"]
    end

    subgraph ConsumersSM["Consumers"]
        CLOUD_RUN[Cloud Run\nMount as env / volume]
        CLOUD_FUNC[Cloud Functions\nAccess via SDK]
        DATAFLOW[Dataflow\nAccess via SDK]
        GKE_SM[GKE\nExternal Secrets Operator]
    end

    subgraph SecuritySM["Security Controls"]
        IAM_SM[IAM:\nroles/secretmanager.secretAccessor\nroles/secretmanager.admin]
        AUDIT_SM[Audit Logs:\nList of secret access times]
        ACCESS_APPROVAL[Access Approval\nRequire approval for prod secrets]
    end

    CI -->|"Create/Update\nversion"| SM_API
    ADMIN -->|"Emergency rotation"| SM_API
    AUTO -->|"Rotate every 30d"| SM_API

    SM_API --> SECRETS
    SECRETS --> VERSIONS

    SM_API -->|"Secret Accessor"| CLOUD_RUN
    SM_API -->|"Secret Accessor"| CLOUD_FUNC
    SM_API -->|"Secret Accessor"| DATAFLOW
    SM_API -->|"External Secret"| GKE_SM

    IAM_SM -.-> SM_API
    AUDIT_SM -.-> SM_API
    ACCESS_APPROVAL -.-> SM_API

    style SecretSources fill:#f5f5f5,color:#000,stroke:#666
    style SecretManager fill:#e8f0fe,color:#000,stroke:#1a73e8
    style ConsumersSM fill:#e8f5e9,color:#000,stroke:#34a853
    style SecuritySM fill:#fce4ec,color:#000,stroke:#c62828
```

### Secret Manager — Design Decisions

| Decision | Rationale |
|----------|-----------|
| **CMEK for Secret Manager** | Customer-managed keys — GCP admins cannot access secrets without KMS permissions |
| **30-day rotation for DB passwords** | Compliance requirement; automated via Cloud Scheduler + Cloud Function |
| **Version pinning in deployments** | Deployments reference a specific version, not "latest" — prevents unexpected secret changes |
| **No secret in environment variables at rest** | Cloud Run and GKE use volume mounts (tmpfs) — secrets never written to disk |
| **Access Approval for prod secrets** | Every access to production secrets requires explicit approval from security team |

---

## E. Audit Logging

```mermaid
flowchart TB
    subgraph SourcesAL["Audit Sources"]
        ADMIN_ACT[Admin Activity Logs\nResource creation, deletion, IAM changes]
        DATA_ACCESS[Data Access Logs\nRead/Write data events]
        SYSTEM_EVENT[System Events\nAutomated actions, Composer DAG runs]
        POLICY[Policy Denied\nIAM denial, Org policy blocks]
    end

    subgraph SinksAL["Log Sinks"]
        BQ_LOGS[BigQuery Dataset\naudit_logs\nPartitioned by date\nClustered by service]
        GCS_LOGS[GCS Bucket\n/audit-archive/\nRetention: 7 years]
        PUBSUB_LOGS[Pub/Sub Topic\nReal-time stream\nto SIEM]
    end

    subgraph RetentionAL["Retention & Access"]
        BQ_RET[BigQuery: Active 365 days\nThen table expiration]
        GCS_RET[GCS: Coldline for 6 years\nThen Archive forever]
        SIEM[SIEM: Splunk / Chronicle\nReal-time analysis]
    end

    subgraph AnalysisAL["Analysis & Alerting"]
        DASH[Monitoring Dashboard\nAdmin activity by user\nData access patterns]
        ALERTS_AL[Log-Based Metrics + Alerts\nSensitive bucket access\nIAM changes by non-admin]
        FORENSIC[Forensic Analysis\nWho accessed what\nWhen and from where]
    end

    ADMIN_ACT -->|Required log sink| BQ_LOGS
    DATA_ACCESS -->|Selective logging| BQ_LOGS
    SYSTEM_EVENT --> BQ_LOGS
    POLICY --> BQ_LOGS

    BQ_LOGS --> BQ_RET
    BQ_LOGS --> GCS_LOGS
    BQ_LOGS --> PUBSUB_LOGS

    GCS_LOGS --> GCS_RET
    PUBSUB_LOGS --> SIEM

    BQ_LOGS --> DASH
    BQ_LOGS --> ALERTS_AL
    BQ_LOGS --> FORENSIC

    style SourcesAL fill:#f5f5f5,color:#000,stroke:#666
    style SinksAL fill:#e3f2fd,color:#000,stroke:#1a73e8
    style RetentionAL fill:#fff3e0,color:#000,stroke:#fbbc04
    style AnalysisAL fill:#fce4ec,color:#000,stroke:#c62828
```

### Audit Logging Configuration

| Log Type | Enabled? | Retention | Sink Destination | Cost |
|----------|----------|-----------|-----------------|------|
| **Admin Activity** | Always (default) | 400 days (default) | BigQuery + GCS archive | Free |
| **Data Access (BigQuery)** | Per-dataset opt-in | 365 days | BigQuery + SIEM | ~$50/TB scanned |
| **Data Access (GCS)** | Per-bucket opt-in | 365 days | BigQuery + SIEM | ~$0.01/100K read |
| **Data Access (Pub/Sub)** | Per-topic opt-in | 365 days | BigQuery + SIEM | ~$0.01/100K read |
| **Policy Denied** | Always | 365 days | BigQuery + Alarm | Free |

---

## F. Security Compliance Checklist

| Requirement | Implementation | Audit Evidence |
|-------------|---------------|----------------|
| **Encryption at rest** | CMEK on all storage services | KMS key version list |
| **Encryption in transit** | TLS 1.3 + ALTS | Network policy config |
| **Least privilege IAM** | Custom roles, no primitive roles | IAM policy audit |
| **No public access** | VPC-SC, no public IPs on services | VPC-SC perimeter list |
| **Secret rotation** | 30-90 day rotation schedule | Secret Manager audit log |
| **Audit logging** | Admin + Data Access + Policy | Log sink exports |
| **Data retention** | 7 year archive policy | GCS lifecycle rules |
| **Access approval** | Prod secrets + sensitive data | Approval requests log |
| **Vulnerability scanning** | Container scanning in Artifact Registry | Scan reports |

---

> **Next**: [08_cost_optimization.md](./08_cost_optimization.md) — Cost Optimization

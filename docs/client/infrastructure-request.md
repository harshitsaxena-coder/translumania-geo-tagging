# Infrastructure request

To run Geo Tagging we need the items below for **staging** (testing with your team) and
**production** (live use). Please tick what you will provide, or tell us if you would like us to
arrange it.

## 1. Servers

| Item | Staging | Production | Provided by |
|---|---|---|---|
| Virtual machine, Ubuntu 24.04 LTS | 4 vCPU, 8 GB RAM, 80 GB SSD | 4–8 vCPU, 16 GB RAM, 150 GB SSD (or a managed equivalent) | |
| Database | On the same machine is fine | Managed PostgreSQL 16 with daily backups and point-in-time recovery preferred | |
| Photo storage | On the same machine is fine | S3-compatible object storage with versioning, ~50 GB to start | |
| Backups | Nightly | Nightly, kept 30 days, restore tested before go-live | |

The system runs as Docker containers. No software licences are needed; everything used is open
source.

## 2. Domains and certificates

| Item | Example | Notes |
|---|---|---|
| Dashboard address | `geotag-admin.<your-domain>` | For administrators and client viewers |
| Field app address | `geotag.<your-domain>` | For sales and engineers |
| **NFC tag address** | `tag.<your-domain>` | **Written permanently onto every tag; cannot change after tags are written.** A short address you will keep for the life of the consoles |
| TLS certificates | For each address | Let's Encrypt (free, automatic) is fine, or your corporate certificates |
| Staging addresses | `geotag-admin-staging.<your-domain>`, `geotag-staging.<your-domain>` | Staging uses test tags only |

## 3. Email and SMS for alerts

| Item | Details |
|---|---|
| Email relay (SMTP with TLS) | e.g. Microsoft 365 or Google Workspace: an account such as `alerts@<your-domain>`, its app password, and SPF/DKIM for that address |
| SMS (optional) | Either a phone running the open-source SMS Gateway app (low volume), or an Indian SMS provider registered for DLT (recommended for production) |
| Who receives alerts | All active administrators by default; can be limited by severity in Settings |

## 4. Network

| Item | Details |
|---|---|
| Inbound | 443 (https) and 80 (redirects to https) to the server; SSH (22) only from our team's addresses or your VPN |
| Outbound from the server | HTTPS to your email relay and SMS provider; to OpenStreetMap's address lookup (hospital import) unless you host your own |
| Dashboard restriction | See [Network restriction](network-restriction.md): office/VPN address ranges if you choose the allowlist |
| Load balancer (if you use one) | Tell us; we will configure it to pass the visitor's address so rate limits and the allowlist work |

## 5. Access for our team

| Item | Details |
|---|---|
| Server access | An SSH account for deployments (key-based; no passwords) |
| Who approves production releases | Name and contact |
| Monitoring contact | Who we inform about incidents and maintenance |

## Contacts

| Topic | Name | Email / phone |
|---|---|---|
| IT / infrastructure | | |
| Email and DNS | | |
| Security / compliance | | |

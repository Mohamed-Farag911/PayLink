# Deployment Comparison: Local Compose vs VM vs Managed Containers

Costs are qualitative because exact prices depend on region, provider, sizing, storage, data transfer, and discounts. The team should insert dated provider quotes if the course requires numeric estimates.

| Dimension | Local Docker Compose | Cloud VM | Managed container service |
|---|---|---|---|
| Relative cost | Lowest for development; uses existing team hardware, but incurs electricity/maintenance | Low-to-medium fixed compute and storage cost; additional backup/network charges | Medium-to-high; service, load balancer, registry, logs, and managed dependencies may add cost |
| Scaling | Vertical/manual; limited to team machine resources | Vertical resizing and manual horizontal scaling | Easier horizontal scaling, health-based replacement, and rolling deployments |
| Availability | Depends on one laptop/office network; unsuitable for production | Depends on VM zone/instance; can add replicas and backups at added cost | Better platform-level scheduling/health management; still requires multi-zone design and managed DB/broker choices |
| Operations | Simple and transparent; team handles Docker, data backup, updates | Team patches OS, secures host, monitors disk, configures firewall and backups | Less host maintenance; more platform/IAM/network configuration and possible vendor lock-in |
| Security | Development secrets and local ports; keep private | Must harden SSH, firewall, updates, IAM, TLS, and secret storage | IAM/service identity and secret manager integration; configuration is more complex |
| Best fit | Phase 2 development, marking, reproducible demo | Small pilot or low-cost always-on deployment | Production scale or teams needing managed orchestration |

## Recommendation

Use Docker Compose as the required reproducible local deployment for the course. It starts the API, PostgreSQL, RabbitMQ, mock billers, and worker processes together. For a real production service, compare a hardened VM deployment and a managed container platform using actual workload estimates, HA requirements, and current provider prices. This report does not claim that a cloud deployment has been provisioned.

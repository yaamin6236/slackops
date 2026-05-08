# Infrastructure Team

The Infrastructure Team owns all cloud infrastructure, deployment pipelines, observability, and platform reliability.

## Services Owned

- **Kubernetes Clusters** — EKS clusters for production, staging, and development environments
- **CI/CD Pipelines** — GitHub Actions workflows, deployment automation, blue-green releases
- **Secrets Management** — AWS Secrets Manager, Vault integration, secret rotation
- **Monitoring & Alerting** — Datadog dashboards, PagerDuty alerting, SLO/SLA tracking
- **Logging** — ELK stack (Elasticsearch, Logstash, Kibana), log retention policies
- **Networking** — VPC configuration, load balancers, DNS management, CDN (CloudFront)
- **Database Infrastructure** — RDS PostgreSQL clusters, Redis ElastiCache, backup policies
- **Security** — WAF rules, DDoS protection, SSL certificate management, IAM policies
- **Cost Management** — cloud spend tracking, rightsizing, reserved instance planning

## Technologies

AWS (EKS, RDS, ElastiCache, CloudFront, S3, Secrets Manager), Kubernetes, Terraform, Datadog, PagerDuty

## On-Call Contacts

- Primary: @infra-oncall (24/7 PagerDuty rotation)
- Slack: #infra-eng, #incidents

## Common Ticket Types

- Service outages or high error rates (P0/P1 incidents)
- Deployment pipeline failures (CI/CD, rollback requests)
- Database connection pool exhaustion or replication lag
- Kubernetes pod OOMKilled or CrashLoopBackOff issues
- SSL certificate expiry warnings
- Unusual cloud cost spikes
- Network connectivity issues between services
- Secret rotation or permissions access requests
- Scaling events — request to increase resource limits

## Known Dependencies

- All other teams depend on Infra for compute and connectivity
- On-call escalation point for production incidents

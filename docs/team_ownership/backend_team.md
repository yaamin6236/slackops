# Backend Team

The Backend Team owns all server-side services, REST APIs, and data processing pipelines.

## Services Owned

- **Auth Service** — user authentication, JWT issuance, OAuth integrations (Google, GitHub)
- **User Service** — user profiles, preferences, account management
- **Order Service** — order creation, lifecycle management, payment processing hooks
- **Notification Service** — email, SMS, and push notification dispatch
- **API Gateway** — rate limiting, routing, request validation for all public APIs
- **Webhook Worker** — outbound webhook delivery with retry logic
- **Background Job Queue** — Celery-based task queue for async processing

## Technologies

Python (FastAPI, Celery), PostgreSQL, Redis, RabbitMQ, Kafka

## On-Call Contacts

- Primary: @backend-oncall (PagerDuty rotation)
- Slack: #backend-eng

## Common Ticket Types

- API endpoint returning unexpected status codes or responses
- Database query performance regressions
- Authentication or session handling bugs
- Background job failures or queue backlogs
- Payment processing errors or webhook delivery failures
- Rate limiting false positives or configuration issues

## Known Dependencies

- Depends on: Infra Team (infrastructure, Kubernetes, secrets management)
- Consumed by: Frontend Team (via REST API), Data Team (via Kafka events)

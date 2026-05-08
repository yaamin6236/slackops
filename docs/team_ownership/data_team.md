# Data Team

The Data Team owns all data infrastructure, analytics pipelines, and ML model serving.

## Services Owned

- **Data Warehouse** — Snowflake DWH, dbt transformations, data models
- **ETL Pipelines** — Airflow-orchestrated pipelines for event ingestion, enrichment, and export
- **Analytics API** — Internal API for dashboard metrics, aggregations, and reporting data
- **ML Platform** — model training infrastructure, feature store, model registry
- **Recommendation Engine** — product recommendations, personalisation models
- **Search Service** — Elasticsearch-backed full-text and faceted search
- **Fraud Detection** — real-time transaction scoring models
- **A/B Testing Service** — experiment assignment, results analysis

## Technologies

Python, Airflow, dbt, Snowflake, Elasticsearch, Spark, MLflow, Kafka

## On-Call Contacts

- Primary: @data-oncall
- Slack: #data-eng

## Common Ticket Types

- Dashboard metrics showing incorrect or stale data
- ETL pipeline failures or data freshness SLA breaches
- Search returning irrelevant or missing results
- Recommendation quality degradation
- ML model serving latency spikes
- A/B test assignment bugs or result calculation errors
- Data schema changes needed for new product features
- Fraud detection false positives or missed fraudulent transactions

## Known Dependencies

- Depends on: Backend Team (Kafka event streams), Infra Team (compute, storage)
- Consumes: All product event streams via Kafka

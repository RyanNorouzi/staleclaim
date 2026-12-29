# Acme Analytics Platform

Welcome to Acme Analytics, the **fastest** data processing platform on the market today. Our platform currently processes over 10 billion events per day with sub-millisecond latency.

## Getting Started

The latest version is 3.2.1 and includes significant performance improvements. You can install it via pip:

```bash
pip install acme-analytics==3.2.1
```

## Configuration

The default configuration file lives at `$HOME/.acme/config.yaml`. You can override settings using environment variables:

```python
import os
os.environ['ACME_API_KEY'] = 'your-key-here'
currently = "this should not be flagged"
```

Note that the `v2.1` API is still supported but deprecated. Please migrate to v3.

## Features

- Real-time streaming ingestion
- The platform is **in beta** for the new ML-powered anomaly detection feature
- We plan to add support for Apache Iceberg tables next quarter
- Automatic schema evolution is the **most robust** in the industry

## Support

For help, visit our documentation at https://docs.acme.example.com/latest/guide.html or join our Discord community.
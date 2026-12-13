"""Load YAML config + environment ONCE per process (memoised, validated with pydantic). Only `env.py`
here may read os.environ.
"""

"""READ-ONLY database engine: singleton pool per worker (SET SESSION TRANSACTION READ ONLY), query
runner (guard -> params only -> LIMIT -> timeout -> log), BaseModel that every domain model extends.
"""

"""API-READY. Small HTTP client: login (given by the caller), token refresh on 401, host guard on
every request and redirect, redacted request/response capture. Used by API setup cooks now and by
the api layer later.
"""

from sgauto.core.http.client import Auth, BearerAuth, HttpClient, HttpExchange, HttpResponse

__all__ = ["Auth", "BearerAuth", "HttpClient", "HttpExchange", "HttpResponse"]

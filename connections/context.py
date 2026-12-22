from django.conf import settings


def mcp(request):
    return {"mcp_enabled": settings.MCP_ENABLED}

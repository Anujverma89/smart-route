from mcp import Client

class WhatsAppMCPClient:

    def __init__(self):
        self.client = None

    async def connect(self):
        self.client = Client(
            "http://localhost:8001/mcp"
        )
        await self.client.__aenter__()

    async def get_tools(self):
        return await self.client.list_tools()

    async def call_tool(self, name, arguments):
        return await self.client.call_tool(
            name,
            arguments
        )

    async def close(self):
        if self.client:
            await self.client.__aexit__(
                None, None, None
            )
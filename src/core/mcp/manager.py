from fastmcp import Client


class MCPManager:

    def __init__(self, server_url: str):
        self.server_url = server_url
        self.client = Client(server_url)
        self.tools = []

    async def connect(self):
        await self.client.__aenter__()

        self.tools = await self.client.list_tools()

        print("Connected to WhatsApp MCP server")
        print("Available tools:")

        for tool in self.tools:
            print(tool.name)

    async def disconnect(self):
        await self.client.__aexit__(
            None, None, None
        )

    def get_ollama_tools(self):
        """
        Convert MCP tool schemas into
        Ollama function tool schemas.
        """

        result = []

        for tool in self.tools:

            result.append({
                "type": "function",
                "function": {
                    "name": tool.name,
                    "description": tool.description or "",
                    "parameters": tool.inputSchema
                }
            })

        return result

    async def execute(
        self,
        name: str,
        arguments: dict
    ):
        result = await self.client.call_tool(
            name,
            arguments
        )

        if result.isError:
            raise RuntimeError(
                f"MCP tool failed: {result.content}"
            )

        if result.data is not None:
            return result.data

        return [
            item.model_dump()
            for item in result.content
        ]
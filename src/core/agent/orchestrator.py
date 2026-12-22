import json

from .prompt import SYSTEM_PROMPT


class AgentOrchestrator:

    def __init__(self, llm, mcp):
        self.llm = llm
        self.mcp = mcp

    async def run(
        self, user_message: str, conversation_id: str, sender_phone: str | None = None
    ):

        messages = [
            {"role": "system", "content": SYSTEM_PROMPT},
            {"role": "user", "content": user_message},
        ]

        tools = self.mcp.get_ollama_tools()

        for iteration in range(5):

            response = await self.llm.chat(messages=messages, tools=tools)

            assistant_message = response.message

            messages.append(assistant_message)

            tool_calls = assistant_message.tool_calls or []

            # No more tools required
            if not tool_calls:
                return assistant_message.content

            for tool_call in tool_calls:

                name = tool_call.function.name

                arguments = tool_call.function.arguments

                # Security boundary
                if name != "send_message":
                    raise PermissionError(f"Tool not permitted: {name}")

                # Incoming messages may only reply
                # to their original sender.
                if sender_phone:
                    if arguments.get("recipient") != sender_phone:
                        raise PermissionError(
                            "Incoming conversation can only "
                            "reply to its original sender."
                        )

                result = await self.mcp.execute(name=name, arguments=arguments)

                messages.append(
                    {"role": "tool", "tool_name": name, "content": json.dumps(result)}
                )

        raise RuntimeError("Agent exceeded maximum tool iterations")

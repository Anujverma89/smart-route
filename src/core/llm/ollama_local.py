from ollama import AsyncClient

ollama_client = AsyncClient(
    host="http://localhost:11434"
)

MODEL = "llama3.2:3b"


async def generate(messages, tools):
    response = await ollama_client.chat(
        model=MODEL,
        messages=messages,
        tools=tools,
        # Repeatable tool calls matter more here than varied wording.
        options={"temperature": 0},
    )

    return response
# Connect a chat app

The server has no bot of its own, but any bot can use it: send the message to
[`POST /chat`](API.md) and post the `parts` that come back. These two examples are
complete, and small on purpose.

- **Limit who can use it.** There are no usage limits, so each question spends your model
  credit. Both examples answer only in the chats you list.
- Run the bot on the same machine and the server can stay on `127.0.0.1`. Both apps are
  polled from your side, so nothing has to be opened to the internet.
- Give each chat its own `conversation_id`, such as `telegram-<chat id>`.
- If the server has an `API_KEY`, add `headers={"X-API-Key": ...}` to the requests.

## Telegram

Get a token from [@BotFather](https://t.me/BotFather). `pip install httpx`, then:

```python
import os
import httpx

JUDGE = "http://localhost:8000"
TELEGRAM = f"https://api.telegram.org/bot{os.environ['TELEGRAM_TOKEN']}"
ALLOWED_CHATS = {123456789}  # the bot prints the id of any chat not listed here

http = httpx.Client(timeout=330)


def answer(chat: int, text: str) -> list[str]:
    conversation = f"telegram-{chat}"
    if text == "/new":
        http.delete(f"{JUDGE}/conversations/{conversation}")
        return ["Starting over."]
    try:
        reply = http.post(f"{JUDGE}/chat", json={
            "query": text, "conversation_id": conversation,
            "format": "plain", "max_length": 4096,
        }).json()
    except httpx.HTTPError:
        return ["The judge is not available right now."]
    return reply.get("parts") or [reply["detail"]]


offset = 0
while True:
    updates = http.get(f"{TELEGRAM}/getUpdates", params={"timeout": 50, "offset": offset})
    for update in updates.json().get("result", []):
        offset = update["update_id"] + 1
        message = update.get("message", {})
        if "text" not in message:
            continue
        chat = message["chat"]["id"]
        if chat not in ALLOWED_CHATS:
            print("Ignored chat", chat)
            continue
        for part in answer(chat, message["text"]):
            http.post(f"{TELEGRAM}/sendMessage", json={"chat_id": chat, "text": part})
```

It answers one message at a time, which is enough for a few people.

## Discord

Create a bot in the [developer portal](https://discord.com/developers/applications) and
invite it to your server. It answers when mentioned, so it needs no privileged intents.
`pip install discord.py httpx`, then:

```python
import os
import re
import discord
import httpx

JUDGE = "http://localhost:8000"
ALLOWED_SERVERS = {123456789012345678}

client = discord.Client(intents=discord.Intents.default())


@client.event
async def on_message(message: discord.Message) -> None:
    if message.author.bot or client.user not in message.mentions:
        return
    if message.guild is None or message.guild.id not in ALLOWED_SERVERS:
        return
    question = re.sub(r"<@!?\d+>", "", message.content).strip()
    conversation = f"discord-{message.channel.id}"
    async with message.channel.typing(), httpx.AsyncClient(timeout=330) as http:
        try:
            if question == "new":
                await http.delete(f"{JUDGE}/conversations/{conversation}")
                parts = ["Starting over."]
            else:
                reply = (await http.post(f"{JUDGE}/chat", json={
                    "query": question, "conversation_id": conversation, "max_length": 2000,
                })).json()
                parts = reply.get("parts") or [reply["detail"]]
        except httpx.HTTPError:
            parts = ["The judge is not available right now."]
    for part in parts:
        await message.channel.send(part, allowed_mentions=discord.AllowedMentions.none())


client.run(os.environ["DISCORD_TOKEN"])
```

Everyone in a channel shares one conversation. Use a thread for a separate one.

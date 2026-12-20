"""read a saved conversation from the top. The FIRST wrong line names the failing layer:
tool selection -> retrieval -> generation.

    python -m labs.trace <conversation_id>      (or no argument: the latest conversation)
"""
import sys

from sqlalchemy import select

from app.db.models import Conversation, Message
from app.db.session import new_session

LABEL = {"user": "You", "assistant": "Agent", "tool": "tool ←"}


def main() -> None:
    with new_session() as db:
        if len(sys.argv) > 1:
            conv_id = sys.argv[1]
        else:
            conv_id = db.scalar(select(Conversation.id).order_by(Conversation.started_at.desc()).limit(1))
        for m in db.scalars(select(Message).where(Message.conversation_id == conv_id).order_by(Message.id)):
            if m.tool_calls:
                for c in m.tool_calls:
                    print(f"model →  {c['function']['name']}({c['function']['arguments']})")
            if m.content:
                print(f"{LABEL[m.role]:7}  {m.content[:400]}")


if __name__ == "__main__":
    main()

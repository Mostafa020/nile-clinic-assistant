import uuid

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.models import Conversation, Message


class ConversationRepository:
    def __init__(self, db: Session):
        self.db = db

    def get_or_create(self, conversation_id: uuid.UUID | None) -> Conversation:
        if conversation_id:
            conv = self.db.get(Conversation, conversation_id)
            if conv:
                return conv
        conv = Conversation()
        self.db.add(conv)
        self.db.flush()
        return conv

    def last_messages(self, conversation_id: uuid.UUID, limit: int) -> list[Message]:
        rows = list(self.db.scalars(select(Message).where(Message.conversation_id == conversation_id)
                                    .order_by(Message.id.desc()).limit(limit)))
        rows.reverse()
        # Cut the window at a patient's message: a tool result without its call confuses the model.
        while rows and rows[0].role != "user":
            rows.pop(0)
        return rows

    def add_message(self, conversation_id: uuid.UUID, role: str, content: str | None = None,
                    tool_calls: list | None = None, tool_call_id: str | None = None) -> Message:
        msg = Message(conversation_id=conversation_id, role=role, content=content, tool_calls=tool_calls,
                      tool_call_id=tool_call_id)
        self.db.add(msg)
        self.db.flush()
        return msg

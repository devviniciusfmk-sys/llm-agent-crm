"""Who sees what, in one place. Queries use the aliases d (deals) and c (conversations).

Parameters: %(uid)s is the signed-in user, %(manager)s is true for managers.
"""
from __future__ import annotations

DEAL_VISIBLE = "(%(manager)s OR d.owner_id = %(uid)s OR d.owner_id IS NULL)"

# A seller sees a conversation when they see a deal of that contact or are its assignee.
# Archiving takes a deal off the board but keeps its history, the conversation included.
CONVERSATION_VISIBLE = """(%(manager)s OR c.assignee_id = %(uid)s OR EXISTS (
  SELECT 1 FROM deals v WHERE v.contact_id = c.contact_id
    AND (v.owner_id = %(uid)s OR v.owner_id IS NULL)))"""

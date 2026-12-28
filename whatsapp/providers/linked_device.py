"""
whatsapp/providers/linked_device.py — the 'bridge' provider's sending side: a neonize (whatsmeow) client that is a
linked device of the bot's number. whatsapp/bridge.py owns the session, the pairing and the inbound callbacks; it
hands its client to this class and drains the outbox through it (whatsapp/providers/base.drain_outbox).

The neonize helpers are passed in, so this file imports nothing from neonize and is tested with a fake client.
"""
from __future__ import annotations

import logging
from pathlib import Path

from .base import Provider

log = logging.getLogger('wa_bridge')


class LinkedDeviceProvider(Provider):
    name = 'bridge'
    streaming = True

    def __init__(self, client, build_jid, reply_message=None):
        """client: a connected neonize NewClient · build_jid(user, server) · reply_message(text, quote) → a Message
        that quotes another one (whatsapp/bridge.reply_message)."""
        self.client, self.build_jid, self.reply_message = client, build_jid, reply_message

    def _jid(self, chat: str):
        user, _, server = chat.partition('@')
        return self._to_lid(self.build_jid(user, server or 's.whatsapp.net'))

    def _to_lid(self, to):
        """A person's chat may live on their LID. A send to their phone number can then report success and never be seen,
        so a phone target whose LID WhatsApp already gave us goes to the LID. None known, or it fails → the phone."""
        try:
            if getattr(to, 'Server', '') != 's.whatsapp.net':
                return to
            lid = self.client.get_lid_from_pn(to)
            if lid is not None and getattr(lid, 'User', '') and getattr(lid, 'Server', '') == 'lid':
                return lid
        except Exception as e:
            log.warning('LID lookup failed, sending to the phone number: %s', e)
        return to

    def send_text(self, chat: str, text: str, quote: dict | None = None) -> str:
        to = self._jid(chat)
        if quote and self.reply_message and getattr(to, 'Server', '') == 'g.us':
            try:                                       # an answer in a group quotes the message it answers
                return getattr(self.client.send_message(to, self.reply_message(text, quote)), 'ID', '')
            except Exception as e:
                log.warning('quoted send failed, sending plain: %s', e)
        return getattr(self.client.send_message(to, text), 'ID', '')

    def send_file(self, chat: str, path, caption: str = '', kind: str = 'document') -> str:
        to = self._jid(chat)
        if kind == 'video':
            resp = self.client.send_video(to, str(path), caption=caption or None)
        elif kind == 'image':
            resp = self.client.send_image(to, str(path), caption=caption or None)
        else:
            resp = self.client.send_document(to, str(path), caption=caption or None, filename=Path(path).name)
        return getattr(resp, 'ID', '')

# -*- coding: utf-8 -*-
"""Private-server chat review and social gates for the original client.

The original lobby/combat chat path runs client-side gates before it sends:

* ``common.env_mgr.review_chat`` asks native ``game3d.review_words`` and only
  forwards the message when it returns ``PASSED``.

Friend search results pass through ``common.env_mgr.review_name``
(``game3d.review_nickname``); the add-friend panel drops a result before the
list refresh when that review does not pass.

On a private/embedded endpoint those remote moderation services have no
authority over the local account, so the private build answers them locally.
Nothing here fabricates a chat message: ``chat_mgr.send_chat`` still runs and
still emits the real ``s_player_chat`` / ``s_player_combat_chat`` RPC. Only the
pre-send gate is satisfied. Official servers keep the original behaviour.
"""

from __future__ import unicode_literals

_INSTALLED = []

def _is_private_endpoint():
    try:
        import local_identity
        return local_identity._on_custom_endpoint()
    except Exception:
        return False


def install():
    """Idempotently relax only the private-endpoint chat/review gates."""
    if _INSTALLED:
        return
    try:
        from common import env_mgr
    except Exception:
        # A packed build without these modules keeps its original behaviour.
        return

    original_review_chat = env_mgr.review_chat
    original_review_name = env_mgr.review_name

    def review_chat(*args, **kwargs):
        if _is_private_endpoint():
            return env_mgr.PASSED
        return original_review_chat(*args, **kwargs)

    def review_name(*args, **kwargs):
        if _is_private_endpoint():
            return True
        return original_review_name(*args, **kwargs)

    review_chat._astracraft_local_social_wrapped = True
    review_name._astracraft_local_social_wrapped = True
    env_mgr.review_chat = review_chat
    env_mgr.review_name = review_name
    _INSTALLED.append(env_mgr)

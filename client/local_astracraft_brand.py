# -*- coding: utf-8 -*-
"""Use the engine's immediate continuation instead of the publisher timeline."""


def install(namespace):
    # show_logo imports this panel before testing SKIP_LOGO. The manager owns
    # the callback and can finish even before the game's timer loop starts.
    from common import logo_mgr
    logo_mgr.SKIP_LOGO = True
    import os
    import game3d
    marker = os.path.join(game3d.get_doc_dir(), "multiple-universe-screen.ready")
    try:
        with open(marker, "wb") as stream:
            stream.write(b"ready")
    except IOError as error:
        print("[astracraft-brand] cover handoff unavailable: %s" % error)
    print("[astracraft-brand] using direct logo continuation")

# Python 2.7 source loaded by the original NeoX PyImporter.
# This marker establishes script execution; it does not declare offline gameplay.
import os
import game3d

BOOTSTRAP_VERSION = 8

with open(os.path.join(game3d.get_doc_dir(), "local-bootstrap.txt"), "w") as marker:
    marker.write("original-local bootstrap version 8\n")

def install(namespace):
    # The NeoX importer publishes net_mgr only after its module code returns.
    # The injected call supplies that module's actual globals without importing it.
    original_init = namespace["init"]

    def init():
        result = original_init()
        # Auth200 carries a local credential, so the original protocol logger
        # stays off in every build. Diagnostics keep only the private
        # [local-id] state trace, which carries no endpoint or credential.
        diagnostics_marker = os.path.join(
            game3d.get_doc_dir(), "local-diagnostics.enable")
        namespace["network"].set_log_message(False)
        import local_client_ui
        import local_identity
        import local_gameplay
        import local_social
        import local_lobby
        import local_room_tools
        print("[original-local] doc dir=%s diagnostics=%s" % (
            game3d.get_doc_dir(), os.path.exists(diagnostics_marker)))

        local_client_ui.install()
        try:
            import client_update
            client_update.install()
        except Exception as error:
            print("[client-update] unavailable: %s" % error)
        local_identity.install()
        for extension in ("local_profile", "local_cosmetic_inventory",
                          "local_editor_search", "local_editor_variants",
                          "local_contact_camera", "local_vehicle_sync",
                          "local_scene_compat", "local_entry_notices"):
            try:
                __import__(extension).install()
            except Exception as error:
                print("[original-local] %s unavailable: %s" % (extension, error))
        local_social.install()
        local_lobby.install_lobby()
        local_room_tools.install()
        try:
            import local_workbench_mods
            local_workbench_mods.install()
        except Exception as error:
            print("[original-local] workbench mods unavailable: %s" % error)
        local_gameplay.install(namespace)
        try:
            import local_skill_groups
            local_skill_groups.install()
        except Exception as error:
            print("[original-local] skill groups unavailable: %s" % error)
        try:
            import local_rotary
            local_rotary.install(namespace)
        except Exception as error:
            print("[original-local] local_rotary unavailable: %s" % error)
        try:
            import local_rotary_play
            local_rotary_play.install(namespace)
        except Exception as error:
            print("[original-local] local_rotary_play unavailable: %s" % error)
        # Verbose scene/block probes stay behind a marker file so shipped
        # builds run without the extra callbacks.
        if os.path.exists(diagnostics_marker):
            import local_diag
            local_diag.install()
        print("[original-local] private hooks installed version 8")
        return result

    namespace["init"] = init

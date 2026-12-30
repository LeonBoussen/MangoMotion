# Copyright 2026 Leon Boussen. All Rights Reserved.
import sys
import unreal

# The MCP tools are optional: they need Epic's experimental ToolsetRegistry plugin.
if hasattr(unreal, "ToolsetRegistry") and hasattr(unreal, "ToolsetDefinition"):
    before, sys.dont_write_bytecode = sys.dont_write_bytecode, True  # nothing is written in the plugin folder
    try:
        from mangomotion_ue.toolset import MangoMotionToolset
        unreal.ToolsetRegistry.register_toolset_class(MangoMotionToolset)
        unreal.log("Mango Motion MCP toolset registered")
    except Exception as e:  # another version of that plugin must not bother people who only use the panel
        unreal.log(f"Mango Motion MCP toolset not available: {e!r}")
    finally:
        sys.dont_write_bytecode = before

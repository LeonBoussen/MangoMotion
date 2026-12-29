import unreal

# The MCP tools are optional: they need Epic's experimental ToolsetRegistry plugin.
if hasattr(unreal, "ToolsetRegistry") and hasattr(unreal, "ToolsetDefinition"):
    from vidmocap_ue.toolset import VidMocapToolset
    unreal.ToolsetRegistry.register_toolset_class(VidMocapToolset)
    unreal.log("VidMocap MCP toolset registered")

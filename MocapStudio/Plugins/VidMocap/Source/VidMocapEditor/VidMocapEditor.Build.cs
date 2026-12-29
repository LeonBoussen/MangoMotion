using UnrealBuildTool;

public class VidMocapEditor : ModuleRules
{
	public VidMocapEditor(ReadOnlyTargetRules Target) : base(Target)
	{
		PCHUsage = PCHUsageMode.UseExplicitOrSharedPCHs;
		bUseUnity = false;		// a new install compiles exactly like a developer's folder
		PublicDependencyModuleNames.AddRange(new string[] { "Core", "CoreUObject", "Engine", "VidMocap", "EditorSubsystem" });
		PrivateDependencyModuleNames.AddRange(new string[] {
			"UnrealEd", "Slate", "SlateCore", "InputCore", "ToolMenus", "WorkspaceMenuStructure", "DesktopPlatform", "PropertyEditor",
			"AssetRegistry", "Json", "HTTP", "ImageCore", "Projects", "LiveLinkInterface", "LevelSequence", "MovieScene", "MovieSceneTracks", "LevelEditor", "LevelSequenceEditor", "Sequencer" });
	}
}

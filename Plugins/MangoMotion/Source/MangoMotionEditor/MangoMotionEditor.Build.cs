// Copyright 2026 Leon Boussen. All Rights Reserved.
using UnrealBuildTool;

public class MangoMotionEditor : ModuleRules
{
	public MangoMotionEditor(ReadOnlyTargetRules Target) : base(Target)
	{
		PCHUsage = PCHUsageMode.UseExplicitOrSharedPCHs;
		bUseUnity = false;		// a new install compiles exactly like a developer's folder
		PublicDependencyModuleNames.AddRange(new string[] { "Core", "CoreUObject", "Engine", "MangoMotion", "EditorSubsystem" });
		PrivateDependencyModuleNames.AddRange(new string[] {
			"UnrealEd", "Slate", "SlateCore", "InputCore", "ToolMenus", "WorkspaceMenuStructure", "DesktopPlatform", "PropertyEditor",
			"AssetRegistry", "Json", "HTTP", "ImageCore", "Projects", "LiveLinkInterface", "LevelSequence", "MovieScene", "MovieSceneTracks", "LevelEditor", "LevelSequenceEditor", "Sequencer" });
		PublicSystemLibraries.Add("bcrypt.lib");
	}
}

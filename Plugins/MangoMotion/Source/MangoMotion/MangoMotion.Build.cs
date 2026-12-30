// Copyright 2026 Leon Boussen. All Rights Reserved.
using UnrealBuildTool;

public class MangoMotion : ModuleRules
{
	public MangoMotion(ReadOnlyTargetRules Target) : base(Target)
	{
		PCHUsage = PCHUsageMode.UseExplicitOrSharedPCHs;
		bUseUnity = false;		// a new install compiles exactly like a developer's folder
		PublicDependencyModuleNames.AddRange(new string[] { "Core", "CoreUObject", "Engine", "LiveLinkInterface", "DeveloperSettings" });
		PrivateDependencyModuleNames.AddRange(new string[] { "Json", "Networking", "Sockets", "Projects", "LiveLinkAnimationCore" });
	}
}

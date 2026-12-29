using UnrealBuildTool;

public class VidMocap : ModuleRules
{
	public VidMocap(ReadOnlyTargetRules Target) : base(Target)
	{
		PCHUsage = PCHUsageMode.UseExplicitOrSharedPCHs;
		bUseUnity = false;		// a new install compiles exactly like a developer's folder
		PublicDependencyModuleNames.AddRange(new string[] { "Core", "CoreUObject", "Engine", "LiveLinkInterface", "DeveloperSettings" });
		PrivateDependencyModuleNames.AddRange(new string[] { "Json", "Networking", "Sockets", "Projects", "LiveLinkAnimationCore" });
	}
}

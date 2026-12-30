// Copyright 2026 Leon Boussen. All Rights Reserved.
#include "MangoMotionProjectCheck.h"
#include "MangoMotionProcess.h"
#include "AssetRegistry/AssetRegistryModule.h"
#include "Editor.h"
#include "Engine/RendererSettings.h"
#include "HAL/IConsoleManager.h"
#include "Interfaces/IPluginManager.h"
#include "Interfaces/IProjectManager.h"
#include "Misc/ConfigCacheIni.h"
#include "Misc/PackageName.h"

#define LOCTEXT_NAMESPACE "MangoMotionProjectCheck"

namespace
{
	const FName PluginIssue(TEXT("MetaHumanPlugin")), SettingsIssue(TEXT("MetaHumanSettings")), BodyIssue(TEXT("BodyMesh")), FaceIssue(TEXT("FaceMesh"));
	const TCHAR* MetaHumanPlugin = TEXT("MetaHumanCharacter");
	const TCHAR* IniSection = TEXT("MangoMotion");
	const TCHAR* HiddenKey = TEXT("HiddenChecks");
	TSet<FName> FixedNow;

	bool ComesFromPlugin(const FSoftObjectPath& Mesh) { return Mesh.GetLongPackageName().StartsWith(TEXT("/MetaHumanCharacter/")); }
	bool Exists(const FSoftObjectPath& Mesh) { return !FPackageName::GetPackageMountPoint(Mesh.GetLongPackageName()).IsNone() && FPackageName::DoesPackageExist(Mesh.GetLongPackageName()); }
	bool IsMetaHuman(const FSoftObjectPath& Mesh)
	{
		if (Mesh.IsNull() || !Exists(Mesh)) { return false; }
		if (ComesFromPlugin(Mesh)) { return true; }
		// The skeleton is in the asset's tags, so nothing has to be loaded.
		FString Skeleton;
		const FAssetData Data = FModuleManager::LoadModuleChecked<FAssetRegistryModule>(TEXT("AssetRegistry")).Get().GetAssetByObjectPath(Mesh);
		return Data.GetTagValue(TEXT("Skeleton"), Skeleton) && (Skeleton.Contains(TEXT("Face_Archetype_Skeleton")) || Skeleton.Contains(TEXT("metahuman_base_skel")));
	}
	bool IsOff(const TCHAR* Name) { const IConsoleVariable* V = IConsoleManager::Get().FindConsoleVariable(Name); return V && V->GetInt() == 0; }
	bool SkinCacheOff() { return IsOff(TEXT("r.SkinCache.CompileShaders")); }
	bool InfluencesOff() { return IsOff(TEXT("r.GPUSkin.UnlimitedBoneInfluences")); }
	TArray<FString> Hidden()
	{
		TArray<FString> Ids;
		GConfig->GetArray(IniSection, HiddenKey, Ids, GEditorPerProjectIni);
		return Ids;
	}
}

TArray<FMangoMotionIssue> FMangoMotionProjectCheck::Find(const FSoftObjectPath& Body, const FSoftObjectPath& Face)
{
	TArray<FMangoMotionIssue> Found;
	const TArray<FString> Skip = Hidden();
	const TSharedPtr<IPlugin> Plugin = IPluginManager::Get().FindPlugin(MetaHumanPlugin);
	const bool bNeedsPlugin = (ComesFromPlugin(Body) || ComesFromPlugin(Face)) && !(Plugin && Plugin->IsEnabled());
	if (bNeedsPlugin && Plugin)
	{
		Found.Add({ PluginIssue, LOCTEXT("Plugin", "The MetaHuman character is switched off in this project"),
			LOCTEXT("PluginWhy", "Mango Motion starts with Epic's MetaHuman as its character, which is in the plugin MetaHuman Creator. Fix switches that plugin on. You use another character, such as Manny? Choose it under Settings at the bottom."), LOCTEXT("PluginFix", "Fix: switch on") });
	}
	else if (bNeedsPlugin)
	{
		Found.Add({ PluginIssue, LOCTEXT("NoPlugin", "This Unreal has no MetaHuman character"),
			LOCTEXT("NoPluginWhy", "Choose another character, such as Manny, under Settings at the bottom."), FText() });
	}
	const FText Choose = LOCTEXT("MeshWhy", "It was moved, deleted or not installed. Choose another one under Settings at the bottom.");
	if (!Body.IsNull() && !Exists(Body) && !(ComesFromPlugin(Body) && bNeedsPlugin)) { Found.Add({ BodyIssue, FText::Format(LOCTEXT("Body", "The body mesh {0} was not found"), FText::FromString(Body.GetAssetName())), Choose, FText() }); }
	if (!Face.IsNull() && !Exists(Face) && !(ComesFromPlugin(Face) && bNeedsPlugin)) { Found.Add({ FaceIssue, FText::Format(LOCTEXT("Face", "The face mesh {0} was not found"), FText::FromString(Face.GetAssetName())), Choose, FText() }); }
	// Two of the settings that Epic lists for MetaHuman faces. The others on that list have no effect in 5.8.
	if ((bNeedsPlugin && Plugin && !Skip.Contains(PluginIssue.ToString()) || IsMetaHuman(Body) || IsMetaHuman(Face)) && (SkinCacheOff() || InfluencesOff()))
	{
		Found.Add({ SettingsIssue, LOCTEXT("Settings", "MetaHumans can look wrong in this project"),
			LOCTEXT("SettingsWhy", "Epic advises two project settings for MetaHuman skin that are off here: Skin Cache Shader Support and Use Unlimited Bone Influences. Fix switches them on. After the restart Unreal prepares its shaders again, which can take a while."), LOCTEXT("SettingsFix", "Fix: switch on") });
	}
	Found.RemoveAll([&Skip](const FMangoMotionIssue& I) { return FixedNow.Contains(I.Id) || Skip.Contains(I.Id.ToString()); });
	return Found;
}

bool FMangoMotionProjectCheck::Fix(FName Id, FString& OutError)
{
	bool bOk = false;
	if (Id == PluginIssue)
	{
		FText Why;
		bOk = IProjectManager::Get().SetPluginEnabled(MetaHumanPlugin, true, Why) && (!IProjectManager::Get().IsCurrentProjectDirty() || IProjectManager::Get().SaveCurrentProjectToDisk(Why));
		if (!bOk) { OutError = FString::Printf(TEXT("The project file could not be changed. Is it read-only? %s"), *Why.ToString()); }
	}
	else if (Id == SettingsIssue)
	{
		URendererSettings* Settings = GetMutableDefault<URendererSettings>();
		const FString File = Settings->GetDefaultConfigFilename();
		if (SkinCacheOff())
		{
			Settings->SkinningShaderSupport = ESkinningShaderSupportMode::InlineAndSkinCacheShaders;
			Settings->UpdateSinglePropertyInConfigFile(URendererSettings::StaticClass()->FindPropertyByName(GET_MEMBER_NAME_CHECKED(URendererSettings, SkinningShaderSupport)), File);
		}
		if (InfluencesOff())
		{
			Settings->bUseUnlimitedBoneInfluences = true;
			Settings->UpdateSinglePropertyInConfigFile(URendererSettings::StaticClass()->FindPropertyByName(TEXT("bUseUnlimitedBoneInfluences")), File);
		}
		// Read it back from disk: a read-only file fails without an error.
		FConfigFile Now;
		FString A, B;
		Now.Read(File);
		bOk = Now.GetString(TEXT("/Script/Engine.RendererSettings"), TEXT("r.SkinCache.CompileShaders"), A) && Now.GetString(TEXT("/Script/Engine.RendererSettings"), TEXT("r.GPUSkin.UnlimitedBoneInfluences"), B);
		if (!bOk) { OutError = FString::Printf(TEXT("The settings could not be saved. Is this file read-only? %s"), *FPaths::ConvertRelativePathToFull(File)); }
	}
	if (bOk) { FixedNow.Add(Id); }
	UE_LOG(LogMangoMotionTracker, Display, TEXT("Project check: fix %s: %s"), *Id.ToString(), bOk ? TEXT("done, restart needed") : *OutError);
	return bOk;
}

void FMangoMotionProjectCheck::Hide(FName Id)
{
	TArray<FString> Ids = Hidden();
	Ids.AddUnique(Id.ToString());
	GConfig->SetArray(IniSection, HiddenKey, Ids, GEditorPerProjectIni);
	GConfig->Flush(false, GEditorPerProjectIni);
}

bool FMangoMotionProjectCheck::NeedsRestart() { return !FixedNow.IsEmpty(); }
#undef LOCTEXT_NAMESPACE

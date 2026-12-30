// Copyright 2026 Leon Boussen. All Rights Reserved.
#include "CoreMinimal.h"
#include "Modules/ModuleManager.h"
#include "UObject/CoreRedirects.h"

class FMangoMotionModule : public IModuleInterface
{
	/** The plugin was called VidMocap before: levels and Blueprints made with it keep working. An ini file in a plugin is read too late for this. */
	virtual void StartupModule() override
	{
		TArray<FCoreRedirect> Redirects;
		auto Add = [&Redirects](ECoreRedirectFlags Type, const TCHAR* Old, const TCHAR* New) { Redirects.Emplace(Type, FString(Old), FString(New)); };
		Add(ECoreRedirectFlags::Type_Class, TEXT("/Script/VidMocap.VidMocapLiveLinkSourceFactory"), TEXT("/Script/MangoMotion.MangoMotionLiveLinkSourceFactory"));
		Add(ECoreRedirectFlags::Type_Class, TEXT("/Script/VidMocap.VidMocapPerformer"), TEXT("/Script/MangoMotion.MangoMotionPerformer"));
		Add(ECoreRedirectFlags::Type_Class, TEXT("/Script/VidMocap.VidMocapSettings"), TEXT("/Script/MangoMotion.MangoMotionSettings"));
		Add(ECoreRedirectFlags::Type_Class, TEXT("/Script/VidMocapEditor.VidMocapEditorLibrary"), TEXT("/Script/MangoMotionEditor.MangoMotionEditorLibrary"));
		Add(ECoreRedirectFlags::Type_Class, TEXT("/Script/VidMocapEditor.VidMocapStudioSubsystem"), TEXT("/Script/MangoMotionEditor.MangoMotionStudioSubsystem"));
		Add(ECoreRedirectFlags::Type_Class, TEXT("/Script/VidMocapEditor.VidMocapTrackerSubsystem"), TEXT("/Script/MangoMotionEditor.MangoMotionTrackerSubsystem"));
		Add(ECoreRedirectFlags::Type_Struct, TEXT("/Script/VidMocapEditor.VidMocapCamera"), TEXT("/Script/MangoMotionEditor.MangoMotionCamera"));
		Add(ECoreRedirectFlags::Type_Struct, TEXT("/Script/VidMocapEditor.VidMocapStudioState"), TEXT("/Script/MangoMotionEditor.MangoMotionStudioState"));
		Add(ECoreRedirectFlags::Type_Struct, TEXT("/Script/VidMocapEditor.VidMocapUsbDevice"), TEXT("/Script/MangoMotionEditor.MangoMotionUsbDevice"));
		Add(ECoreRedirectFlags::Type_Struct, TEXT("/Script/VidMocapEditor.VidMocapCameraQuality"), TEXT("/Script/MangoMotionEditor.MangoMotionCameraQuality"));
		Add(ECoreRedirectFlags::Type_Struct, TEXT("/Script/VidMocapEditor.VidMocapQuality"), TEXT("/Script/MangoMotionEditor.MangoMotionQuality"));
		Add(ECoreRedirectFlags::Type_Enum, TEXT("/Script/VidMocapEditor.EVidMocapStudioPhase"), TEXT("/Script/MangoMotionEditor.EMangoMotionStudioPhase"));
		Add(ECoreRedirectFlags::Type_Enum, TEXT("/Script/VidMocapEditor.EVidMocapJob"), TEXT("/Script/MangoMotionEditor.EMangoMotionJob"));
		FCoreRedirects::AddRedirectList(Redirects, TEXT("MangoMotion"));
	}
};

IMPLEMENT_MODULE(FMangoMotionModule, MangoMotion)

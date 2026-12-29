#pragma once

#include "Engine/DeveloperSettings.h"
#include "Misc/Paths.h"
#include "VidMocapSettings.generated.h"

class USkeletalMesh;

UCLASS(config=Game, defaultconfig, BlueprintType, meta=(DisplayName="VidMocap"))
class VIDMOCAP_API UVidMocapSettings : public UDeveloperSettings
{
	GENERATED_BODY()
public:
	/** Folder with the Python tracker (contains .venv and the vidmocap package). Relative paths are relative to the project. */
	UPROPERTY(config, EditAnywhere, BlueprintReadWrite, Category="Tracker")
	FString TrackerDirectory = TEXT("../tracker");

	/** Where take files go. Relative paths are relative to the project. */
	UPROPERTY(config, EditAnywhere, BlueprintReadWrite, Category="Tracker")
	FString TakesDirectory = TEXT("Takes");

	/** IP address of this PC on the Wi-Fi, for phones. Leave empty to find it; fill it in when a VPN or second network confuses that. */
	UPROPERTY(config, EditAnywhere, BlueprintReadWrite, Category="Cameras")
	FString PhoneNetworkAddress;

	UPROPERTY(config, EditAnywhere, Category="Live", meta=(ClampMin=1024, ClampMax=65535))
	int32 LivePort = 54321;

	/** Mesh the live body subject is solved for: use the one you are driving, proportions matter. */
	UPROPERTY(config, EditAnywhere, Category="Live")
	TSoftObjectPtr<USkeletalMesh> LiveBodyMesh = TSoftObjectPtr<USkeletalMesh>(FSoftObjectPath(TEXT("/MetaHumanCharacter/Body/IdentityTemplate/SKM_Body.SKM_Body")));

	/** Face mesh the VidMocap panel and new performers start with. Should belong to the same MetaHuman as the body mesh. */
	UPROPERTY(config, EditAnywhere, Category="Defaults")
	TSoftObjectPtr<USkeletalMesh> DefaultFaceMesh = TSoftObjectPtr<USkeletalMesh>(FSoftObjectPath(TEXT("/MetaHumanCharacter/Face/SKM_Face.SKM_Face")));

	/** Body mesh the VidMocap panel and new performers start with. */
	UPROPERTY(config, EditAnywhere, Category="Defaults")
	TSoftObjectPtr<USkeletalMesh> DefaultBodyMesh = TSoftObjectPtr<USkeletalMesh>(FSoftObjectPath(TEXT("/MetaHumanCharacter/Body/IdentityTemplate/SKM_Body.SKM_Body")));

	/** Let the live face subject turn the head. Leave off when the body is tracked too, it already moves the head. */
	UPROPERTY(config, EditAnywhere, Category="Live")
	bool bLiveHeadRotation = false;

	/** A setting as an absolute path; relative ones start at the project folder. */
	static FString ResolvePath(const FString& Dir)
	{
		FString Full = FPaths::ConvertRelativePathToFull(FPaths::IsRelative(Dir) ? FPaths::ProjectDir() / Dir : Dir);
		FPaths::CollapseRelativeDirectories(Full);
		return Full;
	}

	virtual FName GetCategoryName() const override { return TEXT("Plugins"); }
};

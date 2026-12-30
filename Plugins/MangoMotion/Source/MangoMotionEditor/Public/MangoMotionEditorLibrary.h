// Copyright 2026 Leon Boussen. All Rights Reserved.
#pragma once

#include "Kismet/BlueprintFunctionLibrary.h"
#include "MangoMotionEditorLibrary.generated.h"

class UAnimSequence;
class ULevelSequence;
class USkeletalMesh;
class USkeletalMeshComponent;

/** Take files -> AnimSequences -> cutscene. Callable from Blueprint, Python and MCP. */
UCLASS()
class MANGOMOTIONEDITOR_API UMangoMotionEditorLibrary : public UBlueprintFunctionLibrary
{
	GENERATED_BODY()
public:
	/**
	 * Bake a *.vmtake.json into an AnimSequence (created or overwritten).
	 * Body takes need a mesh with Epic bone names. Face takes write MetaHuman CTRL_expressions curves on MetaHuman
	 * faces and plain ARKit curves on other meshes.
	 * @param bRootMotion Body: put horizontal travel on the root bone.
	 * @param bHeadRotation Face: also write head rotation. Leave off when layering over a body take, which already moves the head.
	 */
	UFUNCTION(BlueprintCallable, Category="Mango Motion")
	static UAnimSequence* ImportTake(const FString& TakeFile, USkeletalMesh* Mesh, const FString& PackageFolder, const FString& AssetName, bool bRootMotion = false, bool bHeadRotation = false);

	/** Create or update a Level Sequence with the body animation on Actor's body mesh, and optionally the face layer. */
	UFUNCTION(BlueprintCallable, Category="Mango Motion")
	static ULevelSequence* BuildCutscene(const FString& PackageFolder, const FString& AssetName, AActor* Actor, UAnimSequence* BodyAnim, UAnimSequence* FaceAnim = nullptr);

	/** Add or replace only the face animation; the body layer is left alone. OffsetSeconds shifts it to sync with the body. */
	UFUNCTION(BlueprintCallable, Category="Mango Motion")
	static bool SetFaceLayer(ULevelSequence* Sequence, AActor* Actor, UAnimSequence* FaceAnim, float OffsetSeconds = 0.f);

	UFUNCTION(BlueprintCallable, Category="Mango Motion")
	static bool SetBodyLayer(ULevelSequence* Sequence, AActor* Actor, UAnimSequence* BodyAnim, float OffsetSeconds = 0.f);

	UFUNCTION(BlueprintPure, Category="Mango Motion")
	static USkeletalMeshComponent* FindBodyComponent(AActor* Actor);
	UFUNCTION(BlueprintPure, Category="Mango Motion")
	static USkeletalMeshComponent* FindFaceComponent(AActor* Actor);

	/** Save this one asset to disk. Other unsaved work, such as the level, is left alone. */
	UFUNCTION(BlueprintCallable, Category="Mango Motion")
	static bool SaveAsset(UObject* Asset);

	/**
	 * Export an animation as FBX (binary, 2018 format) for Blender, Maya, Unity and others.
	 * Body: skeleton, animation and, with bWithMesh, the character. Face: the 52 ARKit weights as animated properties on the root bone.
	 */
	UFUNCTION(BlueprintCallable, Category="Mango Motion|Export")
	static bool ExportFbx(UAnimSequence* Anim, const FString& FilePath, bool bWithMesh = true);

	/** Take file an animation was baked from, or empty when it is unknown or gone. */
	UFUNCTION(BlueprintPure, Category="Mango Motion|Export")
	static FString FindTakeFile(UAnimSequence* Anim);

	/** Make sure the Mango Motion Live Link source exists. */
	UFUNCTION(BlueprintCallable, Category="Mango Motion")
	static bool EnsureLiveLinkSource();
};

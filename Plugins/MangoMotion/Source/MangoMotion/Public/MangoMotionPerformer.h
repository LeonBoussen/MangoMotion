// Copyright 2026 Leon Boussen. All Rights Reserved.
#pragma once

#include "GameFramework/Actor.h"
#include "MangoMotionPerformer.generated.h"

class UAnimInstance;
class USkeletalMesh;
class USkeletalMeshComponent;

/**
 * A character ready for both layers: a Body mesh and a Face mesh that follows the body and adds its own expression.
 * Defaults to the MetaHuman archetype that ships with the engine. Tick "Live Preview" to see the webcam move it in the editor.
 */
UCLASS()
class MANGOMOTION_API AMangoMotionPerformer : public AActor
{
	GENERATED_BODY()
public:
	AMangoMotionPerformer();
	virtual void OnConstruction(const FTransform& Transform) override;
	virtual void PostRegisterAllComponents() override;
	virtual void Tick(float DeltaSeconds) override;
	virtual bool ShouldTickIfViewportsOnly() const override { return bLivePreview; }

	UFUNCTION(BlueprintCallable, Category="Mango Motion")
	void SetLivePreview(bool bEnabled);

	/** Re-evaluate body, then face. Only needed where the editor does not tick, such as offscreen rendering scripts. */
	UFUNCTION(BlueprintCallable, Category="Mango Motion")
	void RefreshPose();

	UPROPERTY(VisibleAnywhere, BlueprintReadOnly, Category="Mango Motion") TObjectPtr<USkeletalMeshComponent> Body;
	UPROPERTY(VisibleAnywhere, BlueprintReadOnly, Category="Mango Motion") TObjectPtr<USkeletalMeshComponent> Face;

	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category="Mango Motion") TSoftObjectPtr<USkeletalMesh> BodyMesh;
	/** Leave empty for bodies with a built-in head, such as Manny. */
	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category="Mango Motion") TSoftObjectPtr<USkeletalMesh> FaceMesh;
	/** Copies the body pose onto the face and runs RigLogic. */
	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category="Mango Motion", AdvancedDisplay) TSoftClassPtr<UAnimInstance> FacePostProcess;

	/** Drive the character from the live tracker instead of from animations. */
	UPROPERTY(EditAnywhere, BlueprintReadOnly, Transient, Category="Mango Motion") bool bLivePreview = false;

private:
	void Refresh();
	void UpdateDrive();
	void OnBodyPosed();
	static void RefreshComponent(USkeletalMeshComponent* C);
	FDelegateHandle BodyPosedHandle;
	bool bFollowingBody = false;
};
